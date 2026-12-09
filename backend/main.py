import io
from collections import Counter
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from PIL import Image
from ultralytics import YOLO

from backend.database import queries
from backend.database.compare import compare_inspection
from backend.database.db import init_database
from backend.fuzzy.fuzzy_engine import AutoScanFuzzyEngine
from backend.fuzzy.pdf_generator import generate_inspection_pdf

BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / "weights" / "best.pt"
REPORTS_DIR = BASE_DIR / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

# Reference panel area (cm^2) to convert normalized mask pixel ratio into estimated cm^2
STANDARD_PANEL_AREA_CM2 = 2500.0

app = FastAPI(
    title="AutoScan AI — Integrated Vehicle Inspection API",
    description="Module 2 (YOLOv11-seg) + Module 3 (SQLite Baseline Comparison) + Module 4 (Mamdani Fuzzy & PDF)",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

if not MODEL_PATH.exists():
    raise RuntimeError(f"Model file not found at '{MODEL_PATH}'.")

# Ensure autoscan.db exists on startup
if not queries.DB_PATH.exists():
    init_database()

model = YOLO(str(MODEL_PATH))
fuzzy_engine = AutoScanFuzzyEngine()


def read_image(file_bytes: bytes) -> Image.Image:
    try:
        return Image.open(io.BytesIO(file_bytes)).convert("RGB")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid image file: {exc}")


def get_or_create_vehicle(plate_number: str, make: str = "Perodua", model_name: str = "Myvi") -> dict:
    plate = plate_number.strip().upper()
    with queries.get_connection() as conn:
        row = conn.execute("SELECT * FROM vehicles WHERE plate_number = ?", (plate,)).fetchone()
        if row:
            return dict(row)
    vid = queries.add_vehicle(plate, make, model_name)
    return {"vehicle_id": vid, "plate_number": plate, "make": make, "model": model_name}


def get_panel_info(panel_name: str) -> dict:
    with queries.get_connection() as conn:
        row = conn.execute(
            """
            SELECT p.panel_id, p.panel_name, p.part_value, z.zone_name
            FROM body_panels p
            JOIN zones z ON p.zone_id = z.zone_id
            WHERE p.panel_name = ?
            """,
            (panel_name.strip().lower(),),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=400, detail=f"Unknown panel_name '{panel_name}'.")
    return dict(row)


def run_yolo_detections(image: Image.Image, conf: float = 0.25) -> list[dict]:
    """Run YOLOv11-seg and return detections formatted for Module 3 (normalized top-left bbox + cm^2 area)."""
    results = model.predict(source=image, imgsz=640, conf=conf, verbose=False)
    r = results[0]
    img_w, img_h = image.size
    total_pixels = float(img_w * img_h)

    detections = []
    if r.boxes is None:
        return detections

    for i, box in enumerate(r.boxes):
        cls_id = int(box.cls[0])
        cls_name = model.names[cls_id]
        score = round(float(box.conf[0]), 4)

        # Normalized [cx, cy, w, h] -> normalized top-left [x, y, w, h] for compare.py
        cx, cy, bw, bh = [float(v) for v in box.xywhn[0].tolist()]
        tl_x = round(max(0.0, cx - bw / 2.0), 4)
        tl_y = round(max(0.0, cy - bh / 2.0), 4)
        bw_r = round(bw, 4)
        bh_r = round(bh, 4)

        # Estimate damaged surface area (cm^2) from segmentation mask area ratio
        if r.masks is not None and i < len(r.masks.data):
            mask_ratio = float(r.masks.data[i].float().mean().item())
        else:
            mask_ratio = bw * bh
        area_cm2 = round(max(1.0, min(500.0, mask_ratio * STANDARD_PANEL_AREA_CM2)), 2)

        detections.append({
            "class_id": cls_id,
            "defect_type": cls_name,
            "confidence": score,
            "bbox_topleft": (tl_x, tl_y, bw_r, bh_r),
            "surface_area_cm2": area_cm2,
        })
    return detections


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "model": str(MODEL_PATH),
        "database": str(queries.DB_PATH),
        "classes": model.names,
    }


@app.post("/predict")
async def predict_json(
    file: UploadFile = File(...),
    conf: float = Query(0.25, ge=0.05, le=0.95),
):
    image = read_image(await file.read())
    results = model.predict(source=image, imgsz=640, conf=conf, verbose=False)
    r = results[0]

    detections = []
    if r.boxes is not None:
        for i, box in enumerate(r.boxes):
            cls_id = int(box.cls[0])
            cls_name = model.names[cls_id]
            score = round(float(box.conf[0]), 4)
            x1, y1, x2, y2 = [round(float(v), 1) for v in box.xyxy[0].tolist()]
            item = {
                "id": i + 1,
                "class_id": cls_id,
                "damage_type": cls_name,
                "confidence": score,
                "bbox_xyxy": [x1, y1, x2, y2],
            }
            if r.masks is not None and i < len(r.masks.xy):
                item["mask_points_count"] = len(r.masks.xy[i])
            detections.append(item)

    return {
        "filename": file.filename,
        "image_size": {"width": image.width, "height": image.height},
        "total_detections": len(detections),
        "damage_summary": dict(Counter(d["damage_type"] for d in detections)),
        "detections": detections,
    }


@app.post("/predict/image")
async def predict_image(
    file: UploadFile = File(...),
    conf: float = Query(0.25, ge=0.05, le=0.95),
):
    image = read_image(await file.read())
    results = model.predict(source=image, imgsz=640, conf=conf, verbose=False)
    plotted_rgb = Image.fromarray(results[0].plot()[..., ::-1])
    buf = io.BytesIO()
    plotted_rgb.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")


@app.post("/inspect/checkout")
async def record_checkout_inspection(
    plate_number: str = Form("MCB 4821"),
    panel_name: str = Form("front_bumper"),
    make: str = Form("Perodua"),
    car_model: str = Form("Myvi 1.5 AV"),
    conf: float = Form(0.25),
    file: UploadFile = File(...),
):
    """Step 1 (Before Rental): Record baseline defects for a vehicle panel at checkout."""
    image = read_image(await file.read())
    vehicle = get_or_create_vehicle(plate_number, make, car_model)
    panel = get_panel_info(panel_name)

    inspection_id = queries.create_inspection(vehicle["vehicle_id"], "checkout")
    detections = run_yolo_detections(image, conf=conf)

    saved = []
    for det in detections:
        defect_id = queries.add_defect(
            inspection_id=inspection_id,
            panel_id=panel["panel_id"],
            defect_type=det["defect_type"],
            bbox=det["bbox_topleft"],
            surface_area=det["surface_area_cm2"],
            confidence=det["confidence"],
            status="pre-existing",
            keyframe_path=file.filename,
        )
        saved.append({"defect_id": defect_id, **det})

    return {
        "status": "checkout_recorded",
        "checkout_inspection_id": inspection_id,
        "vehicle": vehicle,
        "panel": panel,
        "baseline_defects_count": len(saved),
        "baseline_defects": saved,
    }


@app.post("/inspect/return")
async def record_return_inspection(
    plate_number: str = Form("MCB 4821"),
    panel_name: str = Form("front_bumper"),
    checkout_inspection_id: int = Form(...),
    customer_name: str = Form("Rental Customer"),
    conf: float = Form(0.25),
    file: UploadFile = File(...),
):
    """Step 2 (After Rental): Compare return image vs. checkout baseline, estimate fuzzy costs, and build PDF."""
    image = read_image(await file.read())
    vehicle = get_or_create_vehicle(plate_number)
    panel = get_panel_info(panel_name)

    return_id = queries.create_inspection(
        vehicle["vehicle_id"], "return", previous_inspection_id=checkout_inspection_id
    )
    detections = run_yolo_detections(image, conf=conf)

    for det in detections:
        queries.add_defect(
            inspection_id=return_id,
            panel_id=panel["panel_id"],
            defect_type=det["defect_type"],
            bbox=det["bbox_topleft"],
            surface_area=det["surface_area_cm2"],
            confidence=det["confidence"],
            status="new",
            keyframe_path=file.filename,
        )

    # Module 3: Classify each return defect as 'pre-existing', 'new', or 'dirt'
    new_defect_rows = compare_inspection(return_id)
    all_return_rows = [dict(r) for r in queries.get_defects_by_inspection(return_id)]

    # Module 4: Fuzzy cost evaluation on 'new' defects only
    new_defects_dicts = [dict(r) for r in new_defect_rows]
    fuzzy_assessments = []
    total_min_rm, total_max_rm = 0.0, 0.0

    for item in new_defects_dicts:
        est = fuzzy_engine.evaluate_damage(
            defect_type_str=item["defect_type"],
            surface_area_cm2=item["surface_area"],
            part_value_rm=item["part_value"],
        )
        total_min_rm += est["estimated_cost_min_rm"]
        total_max_rm += est["estimated_cost_max_rm"]
        fuzzy_assessments.append({
            "panel_name": item["panel_name"],
            "zone_name": item["zone_name"],
            **est,
        })

    # Generate PDF Certificate
    pdf_filename = f"inspection_{vehicle['plate_number'].replace(' ', '_')}_ret{return_id}.pdf"
    pdf_path = REPORTS_DIR / pdf_filename
    generate_inspection_pdf(
        {
            "vehicle_id": vehicle["plate_number"],
            "vehicle_model": f"{vehicle['make']} {vehicle['model']}",
            "customer_name": customer_name,
            "inspection_timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "new_defects": new_defects_dicts,
        },
        str(pdf_path),
    )

    return {
        "status": "return_evaluated",
        "return_inspection_id": return_id,
        "linked_checkout_id": checkout_inspection_id,
        "vehicle": vehicle,
        "all_classified_defects": all_return_rows,
        "new_billable_defects": fuzzy_assessments,
        "total_estimated_cost_rm": f"RM {total_min_rm:.0f} - RM {total_max_rm:.0f}",
        "pdf_download_url": f"/reports/{pdf_filename}",
    }


@app.get("/reports/{filename}")
def download_report(filename: str):
    pdf_path = REPORTS_DIR / filename
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="Report not found.")
    return FileResponse(path=str(pdf_path), media_type="application/pdf", filename=filename)