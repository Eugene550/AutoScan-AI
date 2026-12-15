import os
from pathlib import Path
import cv2
import torch
from ultralytics import YOLO

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL_PATH = BASE_DIR.parents[1] / "backend" / "weights" / "best_640m.pt"
MODEL_PATH = Path(os.environ.get("MODEL_PATH", str(DEFAULT_MODEL_PATH)))

IMAGE_SIZE = 640
CONF_THRESHOLD = 0.40

# Base severity weight per damage class
CLASS_BASE_WEIGHTS = {
    "scratch": 0.20,
    "dent": 0.35,
    "crack": 0.55,
    "lamp broken": 0.70,
    "lamp_broken": 0.70,
    "tire flat": 0.80,
    "tire_flat": 0.80,
    "glass shatter": 0.85,
    "glass_shatter": 0.85,
}

_model = None


def get_model():
    """Load the YOLO11m-seg model once and reuse it across requests."""
    global _model

    if _model is None:
        if not MODEL_PATH.exists():
            raise FileNotFoundError(
                f"YOLO model weights not found at: {MODEL_PATH}"
            )

        _model = YOLO(str(MODEL_PATH))

    return _model


def get_device():
    """Use GPU if available, otherwise fall back to CPU."""
    return 0 if torch.cuda.is_available() else "cpu"


def get_severity_tier(score):
    if score < 0.35:
        return "Minor"

    if score < 0.60:
        return "Moderate"

    if score < 0.80:
        return "Severe"

    return "Critical"


def calculate_severity(damage_type, area_percentage):
    """
    Compute a 0.00-1.00 severity score from class criticality
    and mask area percentage.
    """
    key = damage_type.strip().lower()
    base_weight = CLASS_BASE_WEIGHTS.get(key, 0.30)

    # Scale up based on defect surface area percentage
    area_contribution = min(0.45, area_percentage * 0.12)

    score = min(1.00, base_weight + area_contribution)
    score = round(float(score), 2)

    return score, get_severity_tier(score)


def determine_overall_status(overall_severity):
    if overall_severity == 0.0:
        return "Pass"

    if overall_severity < 0.35:
        return "Minor Wear"

    return "Damage Flagged"


def analyze_zone_frames(zone_folder, output_image_path):
    """
    Run YOLO11m-seg on accepted frames in a zone folder.

    Deduplicate detections per damage type by keeping
    the peak severity instance and save the best
    annotated frame to output_image_path.
    """

    zone_folder = Path(zone_folder)
    output_image_path = Path(output_image_path)

    output_image_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    MAX_CPU_FRAMES_PER_ZONE = int(
        os.environ.get("MAX_CPU_FRAMES_PER_ZONE", "4")
    )

    frame_paths = sorted(zone_folder.glob("*.jpg"))

    # Return if no accepted frames are available
    if not frame_paths:
        return {
            "defects": [],
            "has_annotated_image": False,
        }

    # Load model and initialize device before using it
    model = get_model()
    device = get_device()

    # Limit the number of frames processed on CPU
    if device == "cpu" and len(frame_paths) > MAX_CPU_FRAMES_PER_ZONE:
        step = len(frame_paths) / float(MAX_CPU_FRAMES_PER_ZONE)

        frame_paths = [
            frame_paths[int(i * step)]
            for i in range(MAX_CPU_FRAMES_PER_ZONE)
        ]

    # Store peak severity detection for each damage type
    best_defects = {}
    best_frame_score = -1.0
    best_annotated_img = None

    for frame_path in frame_paths:

        results = model.predict(
            source=str(frame_path),
            imgsz=IMAGE_SIZE,
            conf=CONF_THRESHOLD,
            device=device,
            retina_masks=True,
            verbose=False,
        )

        res = results[0]

        if res.boxes is None or len(res.boxes) == 0:
            continue

        boxes = res.boxes
        masks = res.masks
        frame_peak_score = -1.0

        for idx in range(len(boxes)):

            cls_id = int(boxes.cls[idx].item())
            damage_type = str(model.names[cls_id])
            internal_conf = float(boxes.conf[idx].item())

            # Prefer exact pixel mask area
            # Fall back to bounding box area if mask is absent
            if masks is not None and idx < len(masks.data):

                mask_tensor = masks.data[idx]

                area_ratio = (
                    float(mask_tensor.sum().item())
                    / float(mask_tensor.numel())
                )

            else:

                x1, y1, x2, y2 = boxes.xyxy[idx].tolist()
                img_h, img_w = res.orig_shape

                area_ratio = (
                    (x2 - x1) * (y2 - y1)
                ) / float(img_h * img_w)

            area_percentage = round(area_ratio * 100.0, 2)

            severity_score, severity_tier = calculate_severity(
                damage_type,
                area_percentage
            )

            if severity_score > frame_peak_score:
                frame_peak_score = severity_score

            # Keep only the highest-severity instance
            # per damage class in this zone
            existing = best_defects.get(damage_type)

            if existing is None or severity_score > existing["severity_score"]:

                best_defects[damage_type] = {
                    "damage_type": damage_type,
                    "severity_score": severity_score,
                    "severity_tier": severity_tier,
                    "area_percentage": area_percentage,
                    "internal_confidence": round(internal_conf, 4),
                }

        # Keep the annotated frame showing the most severe defect
        if frame_peak_score > best_frame_score:

            best_frame_score = frame_peak_score

            best_annotated_img = res.plot(
                conf=False,
                labels=True,
                boxes=True,
                masks=True
            )

    # If no defects were detected, save the middle frame
    # as a clean preview
    if best_annotated_img is None:

        mid_frame = frame_paths[len(frame_paths) // 2]

        best_annotated_img = cv2.imread(str(mid_frame))

    saved = False

    if best_annotated_img is not None:

        saved = bool(
            cv2.imwrite(
                str(output_image_path),
                best_annotated_img
            )
        )

    # Sort defects from highest severity to lowest
    sorted_defects = sorted(
        best_defects.values(),
        key=lambda d: d["severity_score"],
        reverse=True,
    )

    return {
        "defects": sorted_defects,
        "has_annotated_image": saved,
    }
