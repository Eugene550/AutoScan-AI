import cv2
from ultralytics import YOLO

model = YOLO("backend/weights/best_960m.pt")

CLASS_CONFIG = {
    "scratch":       {"base": 0.20, "scale": 12.0, "max": 0.65},
    "dent":          {"base": 0.40, "scale": 15.0, "max": 0.85},
    "crack":         {"base": 0.55, "scale": 18.0, "max": 0.95},
    "lamp broken":   {"base": 0.80, "scale": 10.0, "max": 1.00},
    "glass shatter": {"base": 0.90, "scale": 10.0, "max": 1.00},
    "tire flat":     {"base": 0.92, "scale":  5.0, "max": 1.00},
}

def assess_damage(img_path, conf_thres=0.40, save_path="severity_result.jpg"):
    res = model.predict(img_path, imgsz=960, conf=conf_thres, verbose=False)[0]
    if res.masks is None or len(res.boxes) == 0:
        return []

    # Draw masks without YOLO's default raw confidence labels
    annotated = res.plot(conf=False, labels=False)
    assessments = []

    for i, box in enumerate(res.boxes):
        cls_name = model.names[int(box.cls)]
        mask = res.masks.data[i].cpu().numpy()
        mask_area_ratio = float(mask.sum()) / float(mask.size)

        cfg = CLASS_CONFIG[cls_name]
        severity_score = min(cfg["max"], cfg["base"] + (mask_area_ratio * cfg["scale"]))

        if severity_score < 0.35:
            tier = "Minor"
        elif severity_score < 0.60:
            tier = "Moderate"
        elif severity_score < 0.85:
            tier = "Severe"
        else:
            tier = "Critical"

        # Draw custom severity label on the bounding box
        x1, y1, _, _ = map(int, box.xyxy[0])
        label_text = f"{cls_name} | Severity: {severity_score:.2f} ({tier})"
        cv2.putText(
            annotated, label_text, (x1, max(y1 - 10, 20)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2
        )

        assessments.append({
            "damage_type": cls_name,
            "severity_score": round(severity_score, 2),
            "severity_tier": tier,
            "area_percentage": round(mask_area_ratio * 100, 2),
            "internal_confidence": round(float(box.conf), 2),
        })

    if save_path:
        cv2.imwrite(save_path, annotated)

    return assessments

if __name__ == "__main__":
    results = assess_damage("test.jpg")
    print("Assessment Results:", results)
    print("Saved annotated image to severity_result.jpg")