import os
import sys
from io import BytesIO
from tempfile import TemporaryDirectory
from pathlib import Path
from uuid import uuid4
from werkzeug.utils import secure_filename

from preprocessing import process_video
from models import db, Vehicle, Inspection, ZoneAssessment, DetectedDefect
from inference import analyze_zone_frames, determine_overall_status, get_model
from flask import Flask, render_template, request, jsonify, send_file, send_from_directory

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.fuzzy.fuzzy_engine import AutoScanFuzzyEngine
from backend.fuzzy.pdf_generator import generate_inspection_pdf

app = Flask(__name__)

UPLOAD_FOLDER = BASE_DIR / "uploads"
FRAME_FOLDER = BASE_DIR / "frames"
RESULT_FOLDER = BASE_DIR / "static" / "results"

UPLOAD_FOLDER.mkdir(exist_ok=True)
FRAME_FOLDER.mkdir(exist_ok=True)
RESULT_FOLDER.mkdir(parents=True, exist_ok=True)

app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL", "sqlite:///autoscan.db"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)

with app.app_context():
    db.create_all()

ZONES = ["front", "left", "right", "rear", "upper"]
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".avi", ".webm", ".mkv"}

# Flag an existing defect as new/worsened on return if severity rises by >= 0.15
SEVERITY_INCREASE_THRESHOLD = 0.15

_fuzzy_engine = AutoScanFuzzyEngine()

# Default Malaysian part replacement values (RM) per zone from backend/db.py
ZONE_PART_VALUE_RM = {
    "front": 450.0,   # Front bumper / assembly
    "left": 750.0,    # Left door / side panel
    "right": 750.0,   # Right door / side panel
    "rear": 420.0,    # Rear bumper / assembly
    "upper": 950.0,   # Roof panel / windshield
}

ZONE_DEFAULT_PANEL = {
    "front": "front_zone_panel",
    "left": "left_side_panel",
    "right": "right_side_panel",
    "rear": "rear_zone_panel",
    "upper": "upper_roof_panel",
}


def attach_fuzzy_cost(defect_dict, zone_name):
    """Run Module 4 Mamdani FIS on a defect dict and attach RM cost estimates."""
    area_pct = float(defect_dict.get("area_percentage", 1.0))
    # Convert frame mask % (~1.5 m2 zone view = 15,000 cm2) to estimated cm2
    est_area_cm2 = round(max(5.0, area_pct * 150.0), 2)
    part_val_rm = ZONE_PART_VALUE_RM.get(zone_name.lower(), 500.0)

    fuzzy_res = _fuzzy_engine.evaluate_damage(
        defect_type_str=defect_dict["damage_type"],
        surface_area_cm2=est_area_cm2,
        part_value_rm=part_val_rm,
    )
    defect_dict["estimated_cost_min_rm"] = fuzzy_res["estimated_cost_min_rm"]
    defect_dict["estimated_cost_max_rm"] = fuzzy_res["estimated_cost_max_rm"]
    defect_dict["cost_range_str"] = fuzzy_res["cost_range_str"]
    return defect_dict


def enrich_inspection_payload(payload):
    """Attach fuzzy RM costs per defect and compute total billable RM range."""
    total_min = 0.0
    total_max = 0.0
    insp_type = (payload.get("inspection_type") or "").lower()
    zone_list = payload.get("results") or payload.get("zones") or []

    for z in zone_list:
        z_name = z.get("zone") or z.get("zone_name") or "front"
        for d in z.get("defects", []):
            attach_fuzzy_cost(d, z_name)
            # On Return inspections, bill only NEW DAMAGE; on Checkout, show baseline valuation
            if insp_type != "return" or d.get("is_new_damage"):
                total_min += d["estimated_cost_min_rm"]
                total_max += d["estimated_cost_max_rm"]

    payload["total_cost_min_rm"] = round(total_min, 0)
    payload["total_cost_max_rm"] = round(total_max, 0)
    payload["total_cost_range_str"] = (
        f"RM {total_min:.0f} – {total_max:.0f}" if total_max > 0 else "RM 0"
    )
    return payload


def get_checkout_baseline_map(vehicle_id):
    """
    Fetch the most recent checkout inspection for this vehicle and map
    (zone_name, damage_type) -> highest recorded severity_score.
    """
    latest_checkout = (
        Inspection.query.filter_by(
            vehicle_id=vehicle_id,
            inspection_type="checkout",
        )
        .order_by(Inspection.created_at.desc())
        .first()
    )

    if latest_checkout is None:
        return None, {}

    baseline_map = {}
    for zone_rec in latest_checkout.zones:
        for defect in zone_rec.defects:
            key = (zone_rec.zone_name, defect.damage_type.lower())
            prev = baseline_map.get(key, 0.0)
            if defect.severity_score > prev:
                baseline_map[key] = defect.severity_score

    return latest_checkout, baseline_map


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/inspect", methods=["POST"])
def inspect():
    plate = request.form.get("plate", "").strip().upper()
    car_model = request.form.get("model", "").strip()
    inspection_type = request.form.get("inspection_type", "").strip().lower()

    if not plate or not car_model:
        return jsonify({
            "message": "Please complete the vehicle information."
        }), 400

    if inspection_type not in ["checkout", "return"]:
        return jsonify({
            "message": "Invalid inspection type."
        }), 400

    # --- Strict Return Validation: Require an existing Checkout record ---
    baseline_checkout = None
    baseline_map = {}

    if inspection_type == "return":
        existing_vehicle = Vehicle.query.filter_by(plate_number=plate).first()
        if existing_vehicle is None:
            return jsonify({
                "message": (
                    f"Plate number '{plate}' was not found in the system. "
                    "Please enter a valid previously checked-out plate number, "
                    "or run a Checkout Inspection first."
                )
            }), 404

        baseline_checkout, baseline_map = get_checkout_baseline_map(existing_vehicle.id)
        if baseline_checkout is None:
            return jsonify({
                "message": (
                    f"No prior Checkout Inspection found for plate '{plate}'. "
                    "Please complete a Checkout Inspection before submitting a Return Inspection."
                )
            }), 400

    videos = {}

    for zone in ZONES:
        video = request.files.get(zone)

        if not video or not video.filename:
            return jsonify({
                "message": f"Missing video for {zone} zone."
            }), 400

        filename = secure_filename(video.filename)
        extension = Path(filename).suffix.lower()

        if extension not in ALLOWED_EXTENSIONS:
            return jsonify({
                "message": f"Unsupported video format for {zone}."
            }), 400

        videos[zone] = (video, extension)

    inspection_id = uuid4().hex

    inspection_folder = UPLOAD_FOLDER / inspection_id
    inspection_folder.mkdir(exist_ok=True)

    output_folder = FRAME_FOLDER / inspection_id
    output_folder.mkdir(exist_ok=True)

    result_folder = RESULT_FOLDER / inspection_id
    result_folder.mkdir(exist_ok=True)

    preprocessing_results = []
    total_frames = 0
    total_rejected = 0

    try:
        for zone, (video, extension) in videos.items():
            video_path = inspection_folder / f"{zone}{extension}"
            video.save(str(video_path))

            zone_folder = output_folder / zone
            result = process_video(video_path, zone_folder, zone)

            preprocessing_results.append(result)
            total_frames += result["accepted"]
            total_rejected += result["rejected"]
            print(f"[Preprocess] {zone}: {result}")

    except Exception as error:
        app.logger.exception("Video processing failed")
        return jsonify({
            "message": f"Video processing failed: {error}"
        }), 400

    failed_zones = [
        r["zone"] for r in preprocessing_results if r["accepted"] == 0
    ]

    if failed_zones:
        return jsonify({
            "message": "Please record clearer videos for: "
                       + ", ".join(failed_zones),
            "results": preprocessing_results,
            "total_frames": total_frames
        }), 422

    # --- AI Inference & Database Persistence ---
    try:
        vehicle = Vehicle.query.filter_by(plate_number=plate).first()
        if vehicle is None:
            vehicle = Vehicle(plate_number=plate, car_model=car_model)
            db.session.add(vehicle)
            db.session.flush()
        else:
            vehicle.car_model = car_model

        baseline_checkout = None
        baseline_map = {}
        comparison_note = None

        if inspection_type == "return":
            baseline_checkout, baseline_map = get_checkout_baseline_map(vehicle.id)
            if baseline_checkout is None:
                comparison_note = (
                    "No prior checkout inspection found for this plate. "
                    "Defects are recorded without checkout comparison."
                )

        inspection = Inspection(
            id=inspection_id,
            vehicle_id=vehicle.id,
            inspection_type=inspection_type,
            overall_severity=0.0,
            overall_status="Pass",
        )
        db.session.add(inspection)
        db.session.flush()

        zone_outputs = []
        max_severity = 0.0
        new_damage_count = 0

        for pre_res in preprocessing_results:
            zone = pre_res["zone"]
            zone_folder = output_folder / zone
            annotated_file = result_folder / f"{zone}.jpg"

            ai_res = analyze_zone_frames(zone_folder, annotated_file)

            web_image_path = (
                f"/static/results/{inspection_id}/{zone}.jpg"
                if ai_res["has_annotated_image"]
                else None
            )

            zone_record = ZoneAssessment(
                inspection_id=inspection.id,
                zone_name=zone,
                accepted_frames=pre_res["accepted"],
                rejected_frames=pre_res["rejected"],
                annotated_image_path=web_image_path,
            )
            db.session.add(zone_record)
            db.session.flush()

            saved_defects = []

            for defect in ai_res["defects"]:
                score = defect["severity_score"]
                if score > max_severity:
                    max_severity = score

                is_new = False
                if inspection_type == "return" and baseline_checkout is not None:
                    key = (zone, defect["damage_type"].lower())
                    prev_score = baseline_map.get(key)
                    if prev_score is None or (score - prev_score) >= SEVERITY_INCREASE_THRESHOLD:
                        is_new = True
                        new_damage_count += 1

                defect_record = DetectedDefect(
                    zone_assessment_id=zone_record.id,
                    damage_type=defect["damage_type"],
                    severity_score=score,
                    severity_tier=defect["severity_tier"],
                    area_percentage=defect["area_percentage"],
                    internal_confidence=defect["internal_confidence"],
                    is_new_damage=is_new,
                )
                db.session.add(defect_record)
                saved_defects.append(defect_record.to_dict())

            zone_outputs.append({
                "zone": zone,
                "accepted": pre_res["accepted"],
                "rejected": pre_res["rejected"],
                "annotated_image_path": web_image_path,
                "defects": saved_defects,
            })

        inspection.overall_severity = round(max_severity, 2)
        inspection.overall_status = determine_overall_status(inspection.overall_severity)

        db.session.commit()

        return jsonify(enrich_inspection_payload({
            "message": "AI vehicle inspection completed successfully!",
            "inspection_id": inspection.id,
            "plate": vehicle.plate_number,
            "model": vehicle.car_model,
            "inspection_type": inspection.inspection_type,
            "overall_severity": inspection.overall_severity,
            "overall_status": inspection.overall_status,
            "new_damage_count": new_damage_count,
            "baseline_checkout_id": baseline_checkout.id if baseline_checkout else None,
            "comparison_note": comparison_note,
            "total_frames": total_frames,
            "total_rejected": total_rejected,
            "results": zone_outputs,
        }))

    except Exception as error:
        db.session.rollback()
        app.logger.exception("AI inference or database save failed")
        return jsonify({
            "message": f"AI inspection failed: {error}"
        }), 500


@app.route("/api/history/<plate>", methods=["GET"])
def get_vehicle_history(plate):
    normalized_plate = plate.strip().upper()
    vehicle = Vehicle.query.filter_by(plate_number=normalized_plate).first()

    if vehicle is None:
        return jsonify({
            "message": f"No inspection records found for plate '{normalized_plate}'."
        }), 404

    return jsonify({
        "vehicle": vehicle.to_dict(),
        "inspections": [enrich_inspection_payload(insp.to_dict()) for insp in vehicle.inspections],
    })


@app.route("/api/inspections", methods=["GET"])
def list_recent_inspections():
    inspections = (
        Inspection.query.order_by(Inspection.created_at.desc())
        .limit(20)
        .all()
    )
    return jsonify({
        "inspections": [enrich_inspection_payload(insp.to_dict()) for insp in inspections]
    })


# --- Module 4: 1-Click Automatic PDF Certificate ---
@app.route("/api/certificate/<inspection_id>", methods=["GET", "POST"])
def api_certificate(inspection_id):
    inspection = db.session.get(Inspection, inspection_id)
    if inspection is None:
        return jsonify({"message": "Inspection not found."}), 404
    if inspection.inspection_type != "return":
        return jsonify({"message": "Certificate is available for return inspections only."}), 400

    try:
        pdf_defects = []
        for z in inspection.zones:
            z_name = z.zone_name.lower()
            part_val_rm = ZONE_PART_VALUE_RM.get(z_name, 500.0)
            panel_name = ZONE_DEFAULT_PANEL.get(z_name, f"{z_name}_panel")

            for d in z.defects:
                if not d.is_new_damage:
                    continue
                area_pct = float(d.area_percentage or 1.0)
                est_area_cm2 = round(max(5.0, area_pct * 150.0), 2)
                pdf_defects.append({
                    "zone_name": z_name,
                    "panel_name": panel_name,
                    "defect_type": d.damage_type.lower(),
                    "surface_area": est_area_cm2,
                    "part_value": part_val_rm,
                })

        inspection_data = {
            "vehicle_id": inspection.vehicle.plate_number,
            "vehicle_model": inspection.vehicle.car_model,
            "inspection_timestamp": (
                inspection.created_at.isoformat() if inspection.created_at else ""
            ),
            "customer_name": "N/A",
            "new_defects": pdf_defects,
        }

        with TemporaryDirectory() as folder:
            output = Path(folder) / "certificate.pdf"
            generate_inspection_pdf(inspection_data, str(output))
            pdf = BytesIO(output.read_bytes())

        return send_file(
            pdf,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=f"AutoScan-{inspection.id}.pdf",
        )
    except Exception:
        app.logger.exception("Certificate generation failed")
        return jsonify({"message": "Certificate generation failed. Check the server log."}), 500


@app.errorhandler(413)
def file_too_large(error):
    return jsonify({
        "message": "Total upload size exceeds 500 MB."
    }), 413


@app.route("/manifest.json")
def manifest():
    return send_from_directory("static", "manifest.json", mimetype="application/manifest+json")

@app.route("/sw.js")
def service_worker():
    return send_from_directory("static", "sw.js", mimetype="application/javascript")


if __name__ == "__main__":
    print("Pre-loading YOLO11m-seg model...")
    get_model()
    print("Model ready. Starting AutoScan AI server...")
    app.run(host="0.0.0.0", port=5000, debug=False)