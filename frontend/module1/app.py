import os
from io import BytesIO
from tempfile import TemporaryDirectory
from pathlib import Path
from uuid import uuid4
from flask import Flask, render_template, request, jsonify, send_file
from werkzeug.utils import secure_filename

from preprocessing import process_video
from models import db, Vehicle, Inspection, ZoneAssessment, DetectedDefect
from inference import analyze_zone_frames, determine_overall_status, get_model

from valuation import get_body_panels, calculate_total_repair_cost, create_inspection_certificate

app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent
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

        return jsonify({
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
        })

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
        "inspections": [insp.to_dict() for insp in vehicle.inspections],
    })


@app.route("/api/inspections", methods=["GET"])
def list_recent_inspections():
    inspections = (
        Inspection.query.order_by(Inspection.created_at.desc())
        .limit(20)
        .all()
    )
    return jsonify({
        "inspections": [insp.to_dict() for insp in inspections]
    })


# --- Module 4: Repair valuation and PDF certificate ---
@app.route('/api/body-panels', methods=['GET'])
def api_body_panels():
    try:
        return jsonify({'panels': get_body_panels(request.args.get('zone'))})
    except ValueError as error:
        return jsonify({'message': str(error)}), 400
    except Exception:
        app.logger.exception('Body panel lookup failed')
        return jsonify({'message': 'Body panel catalog unavailable.'}), 500


def eligible_defects(inspection):
    return {
        d.id: (z.zone_name, d.damage_type.lower())
        for z in inspection.zones for d in z.defects
        if d.is_new_damage
    }


def confirmed_inputs(inspection):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get('defects'), list):
        raise ValueError('Provide a defects list.')
    expected = eligible_defects(inspection)
    seen = set()
    confirmed = []
    for item in payload['defects']:
        if not isinstance(item, dict):
            raise ValueError('Invalid defect entry.')
        defect_id = item.get('defect_id')
        panel_id = item.get('panel_id')
        area = item.get('surface_area_cm2')
        if type(defect_id) is not int or defect_id not in expected or defect_id in seen:
            raise ValueError('Invalid or duplicate flagged defect.')
        if type(panel_id) is not int or type(area) not in (int, float):
            raise ValueError('Select a panel and enter a numeric measured area.')
        zone, damage = expected[defect_id]
        confirmed.append({'zone_name': zone, 'defect_type': damage,
                          'panel_id': panel_id, 'surface_area_cm2': area})
        seen.add(defect_id)
    if seen != set(expected):
        raise ValueError('Confirm every flagged defect before calculating costs.')
    return confirmed


@app.route('/api/valuation/<inspection_id>', methods=['GET', 'POST'])
def api_valuation(inspection_id):
    inspection = db.session.get(Inspection, inspection_id)
    if inspection is None:
        return jsonify({'message': 'Inspection not found.'}), 404
    if inspection.inspection_type != 'return':
        return jsonify({'message': 'Valuation is available for return inspections only.'}), 400
    try:
        if request.method == 'GET':
            return jsonify({'defects': [
                {'defect_id': d.id, 'zone_name': z.zone_name,
                 'defect_type': d.damage_type, 'area_percentage': d.area_percentage}
                for z in inspection.zones for d in z.defects if d.is_new_damage
            ]})
        return jsonify(calculate_total_repair_cost(confirmed_inputs(inspection)))
    except (ValueError, TypeError, OverflowError) as error:
        return jsonify({'message': str(error)}), 400
    except Exception:
        app.logger.exception('Repair valuation failed')
        return jsonify({'message': 'Repair valuation failed. Check the server log.'}), 500


@app.route('/api/certificate/<inspection_id>', methods=['POST'])
def api_certificate(inspection_id):
    inspection = db.session.get(Inspection, inspection_id)
    if inspection is None:
        return jsonify({'message': 'Inspection not found.'}), 404
    if inspection.inspection_type != 'return':
        return jsonify({'message': 'Certificate is available for return inspections only.'}), 400
    try:
        confirmed = confirmed_inputs(inspection)
        with TemporaryDirectory() as folder:
            output = Path(folder) / 'certificate.pdf'
            create_inspection_certificate(
                inspection.vehicle.plate_number,
                inspection.vehicle.car_model,
                inspection.created_at.isoformat(),
                confirmed,
                output
            )
            pdf = BytesIO(output.read_bytes())
        return send_file(pdf, mimetype='application/pdf', as_attachment=True,
                         download_name=f'AutoScan-{inspection.id}.pdf')
    except (ValueError, TypeError, OverflowError) as error:
        return jsonify({'message': str(error)}), 400
    except Exception:
        app.logger.exception('Certificate generation failed')
        return jsonify({'message': 'Certificate generation failed. Check the server log.'}), 500


@app.errorhandler(413)
def file_too_large(error):
    return jsonify({
        "message": "Total upload size exceeds 500 MB."
    }), 413


if __name__ == "__main__":
    print("Pre-loading YOLO11m-seg model...")
    get_model()
    print("Model ready. Starting AutoScan AI server...")
    app.run(host="0.0.0.0", port=5000, debug=False)