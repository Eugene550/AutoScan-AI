import os
from pathlib import Path
import cv2
import torch
from ultralytics import YOLO

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL_PATH = BASE_DIR.parents[1] / "backend" / "weights" / "best_640m.pt"
DEFAULT_CLS_MODEL_PATH = BASE_DIR.parents[1] / "backend" / "weights" / "cls_gatekeeper.pt"

MODEL_PATH = Path(os.environ.get("MODEL_PATH", str(DEFAULT_MODEL_PATH)))
CLS_MODEL_PATH = Path(os.environ.get("CLS_MODEL_PATH", str(DEFAULT_CLS_MODEL_PATH)))

IMAGE_SIZE = 640
CONF_THRESHOLD = 0.45   # Base predict floor; per-class filtering runs below
IOU_THRESHOLD = 0.50    # Explicit NMS IoU threshold

# Stage 1 Gatekeeper settings
CLS_IMAGE_SIZE = 224
HEALTHY_CONF_THRESHOLD = float(os.environ.get("HEALTHY_CONF_THRESHOLD", "0.85"))

# Stage 2 per-class confidence thresholds (normalized to lowercase)
CLASS_CONF_THRESHOLDS = {
    "scratch": 0.45,        
    "dent": 0.50,
    "crack": 0.50,
    "lamp broken": 0.70,
    "lamp_broken": 0.70,
    "glass shatter": 0.75,
    "glass_shatter": 0.75,
    "tire flat": 0.65,
    "tire_flat": 0.65,
}
DEFAULT_CLASS_CONF_THRESHOLD = 0.55

# Stage 2 per-class minimum mask area % (normalized to lowercase)
CLASS_MIN_AREA_PCT = {
    "crack": 0.02,
    "scratch": 0.05,        
    "dent": 0.20,
    "lamp broken": 0.20,
    "lamp_broken": 0.20,
    "glass shatter": 0.25,
    "glass_shatter": 0.25,
    "tire flat": 0.25,
    "tire_flat": 0.25,
}
DEFAULT_MIN_AREA_PCT = 0.25
MAX_AREA_PCT = 35.0         # Raised from 15.0 so large bumper/panel damage is kept

# Base severity weight per damage class (normalized to lowercase)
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
_cls_model = None


def get_gatekeeper_model():
    """Load the YOLO11s-cls gatekeeper model once and reuse it across requests."""
    global _cls_model
    if _cls_model is None:
        if not CLS_MODEL_PATH.exists():
            raise FileNotFoundError(f"Gatekeeper weights not found at: {CLS_MODEL_PATH}")
        _cls_model = YOLO(str(CLS_MODEL_PATH))
    return _cls_model


def get_model():
    """Load both YOLO11s-cls gatekeeper and YOLO11m-seg once and reuse it across requests."""
    global _model
    get_gatekeeper_model()
    if _model is None:
        if not MODEL_PATH.exists():
            raise FileNotFoundError(f"YOLO model weights not found at: {MODEL_PATH}")
        _model = YOLO(str(MODEL_PATH))
    return _model


def get_device():
    """Use local RTX 3050 GPU if available, otherwise fall back to CPU."""
    return 0 if torch.cuda.is_available() else "cpu"


def get_severity_tier(score):
    if score < 0.35:
        return "Minor"
    if score < 0.60:
        return "Moderate"
    if score < 0.85:
        return "Severe"
    return "Critical"


def calculate_severity(damage_type, area_percentage):
    """
    Compute a 0.00-1.00 severity score from class criticality and mask area %.
    Modular so it can be replaced with a scikit-fuzzy engine if needed later.
    """
    key = damage_type.strip().lower()
    base_weight = CLASS_BASE_WEIGHTS.get(key, 0.30)

    # Scale up based on defect surface area percentage (capped contribution)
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


def is_frame_healthy(cls_model, frame_path, device):
    """
    Stage 1 Gatekeeper: return (True, healthy_prob) if the frame is confidently healthy,
    meaning we can safely skip YOLO11m-seg.
    """
    cls_res = cls_model.predict(
        source=str(frame_path),
        imgsz=CLS_IMAGE_SIZE,
        device=device,
        verbose=False,
    )[0]

    probs = cls_res.probs
    if probs is None:
        return False, 0.0

    healthy_idx = next(
        (idx for idx, name in cls_model.names.items() if str(name).strip().lower() == "healthy"),
        None,
    )
    if healthy_idx is None:
        return False, 0.0

    healthy_prob = float(probs.data[healthy_idx].item())
    return healthy_prob >= HEALTHY_CONF_THRESHOLD, healthy_prob


def analyze_zone_frames(zone_folder, output_image_path):
    """
    Two-stage pipeline per zone:
      1. YOLO11s-cls gatekeeper filters out confidently healthy frames.
      2. YOLO11m-seg runs only on frames not cleared as healthy.
    Requires multi-frame consensus (>= 2 frames) to suppress transient reflections,
    deduplicates detections per damage_type, and saves a preview image synced strictly
    to the accepted defects.
    """
    zone_folder = Path(zone_folder)
    output_image_path = Path(output_image_path)
    output_image_path.parent.mkdir(parents=True, exist_ok=True)
    MAX_CPU_FRAMES_PER_ZONE = int(os.environ.get("MAX_CPU_FRAMES_PER_ZONE", "4"))

    frame_paths = sorted(zone_folder.glob("*.jpg"))
    if not frame_paths:
        return {
            "defects": [],
            "has_annotated_image": False,
        }

    cls_model = get_gatekeeper_model()
    model = get_model()
    device = get_device()
    if device == "cpu" and len(frame_paths) > MAX_CPU_FRAMES_PER_ZONE:
        step = len(frame_paths) / float(MAX_CPU_FRAMES_PER_ZONE)
        frame_paths = [frame_paths[int(i * step)] for i in range(MAX_CPU_FRAMES_PER_ZONE)]

    # Track detections across frames: damage_type -> list of detection dicts
    detections_by_type = {}
    # Store candidate frames (res, list of (box_idx, damage_type, severity_score))
    frame_candidates = []

    for frame_path in frame_paths:
        # Stage 1: Gatekeeper check
        healthy, healthy_prob = is_frame_healthy(cls_model, frame_path, device)
        print(
            f"[Gatekeeper] {zone_folder.name}/{frame_path.name}: "
            f"healthy={healthy_prob:.2f} -> {'SKIP seg' if healthy else 'RUN seg'}"
        )
        if healthy:
            continue

        # Stage 2: Segmentation (runs only if gatekeeper did not clear the frame)
        results = model.predict(
            source=str(frame_path),
            imgsz=IMAGE_SIZE,
            conf=CONF_THRESHOLD,
            iou=IOU_THRESHOLD,
            device=device,
            retina_masks=True,
            verbose=False,
        )

        res = results[0]
        if res.boxes is None or len(res.boxes) == 0:
            continue

        boxes = res.boxes
        masks = res.masks
        kept_entries = []

        for idx in range(len(boxes)):
            cls_id = int(boxes.cls[idx].item())
            damage_type = str(model.names[cls_id])
            internal_conf = float(boxes.conf[idx].item())

            # Prefer exact pixel mask area; fall back to bounding box area if mask is absent
            if masks is not None and idx < len(masks.data):
                mask_tensor = masks.data[idx]
                area_ratio = float(mask_tensor.sum().item()) / float(mask_tensor.numel())
            else:
                x1, y1, x2, y2 = boxes.xyxy[idx].tolist()
                img_h, img_w = res.orig_shape
                area_ratio = ((x2 - x1) * (y2 - y1)) / float(img_h * img_w)

            area_percentage = round(area_ratio * 100.0, 2)
            key = damage_type.strip().lower()

            # 1. Per-class confidence gate
            min_conf = CLASS_CONF_THRESHOLDS.get(key, DEFAULT_CLASS_CONF_THRESHOLD)
            if internal_conf < min_conf:
                print(
                    f"[Seg Drop] {zone_folder.name}/{frame_path.name} "
                    f"{damage_type}: conf={internal_conf:.2f} < {min_conf:.2f}"
                )
                continue

            # 2. Per-class surface area gate (keeps thin cracks, drops tiny scratch glare & huge glare)
            min_area = CLASS_MIN_AREA_PCT.get(key, DEFAULT_MIN_AREA_PCT)
            if area_percentage < min_area or area_percentage > MAX_AREA_PCT:
                print(
                    f"[Seg Drop] {zone_folder.name}/{frame_path.name} "
                    f"{damage_type}: area={area_percentage:.2f}% (allowed {min_area:.2f}%-{MAX_AREA_PCT:.1f}%)"
                )
                continue

            # 3. Filter out intact circular wheels falsely flagged as 'tire flat'
            if key in ("tire flat", "tire_flat"):
                x1, y1, x2, y2 = boxes.xyxy[idx].tolist()
                box_w = max(1.0, x2 - x1)
                box_h = max(1.0, y2 - y1)
                if (box_w / box_h) < 1.22:
                    print(
                        f"[Seg Drop] {zone_folder.name}/{frame_path.name} "
                        f"{damage_type}: aspect={box_w / box_h:.2f} < 1.22"
                    )
                    continue

            severity_score, severity_tier = calculate_severity(damage_type, area_percentage)
            print(
                f"[Seg Keep] {zone_folder.name}/{frame_path.name} "
                f"{damage_type}: conf={internal_conf:.2f}, area={area_percentage:.2f}%, "
                f"score={severity_score:.2f} ({severity_tier})"
            )

            kept_entries.append((idx, damage_type, severity_score))
            detections_by_type.setdefault(damage_type, []).append({
                "damage_type": damage_type,
                "severity_score": severity_score,
                "severity_tier": severity_tier,
                "area_percentage": area_percentage,
                "internal_confidence": round(internal_conf, 4),
            })

        if kept_entries:
            frame_candidates.append((res, kept_entries))

    # 4. Temporal consensus: require defect to persist in >= 2 frames (when >= 2 frames exist)
    min_frames = 2 if len(frame_paths) >= 2 else 1
    best_defects = {}
    for damage_type, det_list in detections_by_type.items():
        if len(det_list) >= min_frames:
            best_defects[damage_type] = max(det_list, key=lambda d: d["severity_score"])

    # 5. Render preview strictly from boxes that passed both per-class gates AND temporal consensus
    best_annotated_img = None
    if best_defects and frame_candidates:
        best_rank = (-1, -1.0)
        best_res = None
        best_valid_indices = []

        for res, kept_entries in frame_candidates:
            valid = [e for e in kept_entries if e[1] in best_defects]
            if not valid:
                continue
            unique_types = len({e[1] for e in valid})
            peak_score = max(e[2] for e in valid)
            rank = (unique_types, peak_score)
            if rank > best_rank:
                best_rank = rank
                best_res = res
                best_valid_indices = [e[0] for e in valid]

        if best_res is not None and best_valid_indices:
            # conf=False hides raw YOLO confidence; slicing removes dropped/unconfirmed boxes
            best_annotated_img = best_res[best_valid_indices].plot(
                conf=False, labels=True, boxes=True, masks=True
            )

    # If no defects passed temporal consensus (or all frames were healthy), save clean middle frame
    if best_annotated_img is None:
        mid_frame = frame_paths[len(frame_paths) // 2]
        best_annotated_img = cv2.imread(str(mid_frame))

    saved = False
    if best_annotated_img is not None:
        saved = bool(cv2.imwrite(str(output_image_path), best_annotated_img))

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