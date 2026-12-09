import argparse
import ast
import csv
import time
from pathlib import Path

import yaml
from ultralytics import YOLO


def parse_extra(pairs: list[str]) -> dict:
    """Parse key=value CLI overrides (e.g., cache=ram copy_paste=0.3 overlap_mask=False)."""
    extra = {}
    for item in pairs:
        if "=" not in item:
            raise ValueError(f"Invalid --extra item '{item}'. Expected format: key=value")
        key, raw_val = item.split("=", 1)
        key = key.strip()
        raw_val = raw_val.strip()

        low = raw_val.lower()
        if low == "true":
            val = True
        elif low == "false":
            val = False
        elif low == "none":
            val = None
        else:
            try:
                val = ast.literal_eval(raw_val)
            except (ValueError, SyntaxError):
                val = raw_val
        extra[key] = val
    return extra


def load_class_names(data_yaml: str) -> dict[int, str]:
    """Load class index -> name mapping from a YOLO data.yaml file."""
    with open(data_yaml, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}

    names = cfg.get("names", {})
    if isinstance(names, list):
        return {i: str(name) for i, name in enumerate(names)}
    if isinstance(names, dict):
        return {int(k): str(v) for k, v in names.items()}
    return {}


def append_csv_row(csv_path: Path, row: dict) -> None:
    """Append a row to results CSV, safely expanding columns if new fields are added."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)

    if not csv_path.exists():
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(row.keys()))
            writer.writeheader()
            writer.writerow(row)
        return

    with open(csv_path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        existing_fields = list(reader.fieldnames or [])
        existing_rows = list(reader)

    new_fields = [k for k in row.keys() if k not in existing_fields]
    if not new_fields:
        with open(csv_path, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=existing_fields)
            writer.writerow({k: row.get(k, "") for k in existing_fields})
        return

    merged_fields = existing_fields + new_fields
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=merged_fields)
        writer.writeheader()
        for old_row in existing_rows:
            writer.writerow({k: old_row.get(k, "") for k in merged_fields})
        writer.writerow({k: row.get(k, "") for k in merged_fields})


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train and evaluate YOLO-seg on 6-class CarDD.")
    parser.add_argument("--data", type=str, required=True, help="Path to data.yaml")
    parser.add_argument("--model", type=str, default="yolo11s-seg.pt", help="Pretrained weights or .yaml")
    parser.add_argument("--name", type=str, required=True, help="Experiment run name")
    parser.add_argument("--project", type=str, default="runs/segment", help="Output directory")
    parser.add_argument("--epochs", type=int, default=150, help="Maximum training epochs")
    parser.add_argument("--patience", type=int, default=30, help="Early stopping patience")
    parser.add_argument("--imgsz", type=int, default=640, help="Input image size")
    parser.add_argument("--batch", type=int, default=16, help="Batch size")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--device", type=str, default="0", help="CUDA device(s), e.g. '0' or '0,1'")
    parser.add_argument(
        "--eval-test",
        action="store_true",
        help="Evaluate best.pt on the test split (default evaluates on val to prevent test leakage)",
    )
    parser.add_argument(
        "--extra",
        nargs="*",
        default=[],
        help="Additional Ultralytics train args as key=value pairs (e.g. cache=ram copy_paste=0.3)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    project = Path(args.project)
    extra_kwargs = parse_extra(args.extra)
    class_names = load_class_names(args.data)

    start_time = time.time()
    model = YOLO(args.model)

    train_kwargs = {
        "data": args.data,
        "epochs": args.epochs,
        "patience": args.patience,
        "imgsz": args.imgsz,
        "batch": args.batch,
        "seed": args.seed,
        "device": args.device,
        "project": str(project),
        "name": args.name,
        "exist_ok": False,
        **extra_kwargs,
    }

    model.train(**train_kwargs)
    elapsed_hours = round((time.time() - start_time) / 3600.0, 3)

    # Read actual runtime metadata (accounts for folder auto-increment, OOM batch drop, early stopping)
    save_dir = Path(model.trainer.save_dir)
    actual_run = save_dir.name
    actual_batch = int(getattr(model.trainer, "batch_size", args.batch))
    epochs_ran = int(getattr(model.trainer, "epoch", args.epochs - 1)) + 1

    best_weights = save_dir / "weights" / "best.pt"
    if not best_weights.exists():
        best_weights = save_dir / "weights" / "last.pt"

    eval_split = "test" if args.eval_test else "val"
    best_model = YOLO(str(best_weights))
    metrics = best_model.val(
        data=args.data,
        split=eval_split,
        imgsz=args.imgsz,
        batch=actual_batch,
        device=args.device,
        project=str(project),
        name=f"{actual_run}_{eval_split}",
        exist_ok=True,
        plots=True,
    )

    row = {
        "run": actual_run,
        "split": eval_split,
        "model": args.model,
        "imgsz": args.imgsz,
        "requested_batch": args.batch,
        "actual_batch": actual_batch,
        "epochs_target": args.epochs,
        "epochs_ran": epochs_ran,
        "seed": args.seed,
        "hours": elapsed_hours,
        "box_mAP50": round(float(metrics.box.map50), 4),
        "box_mAP50-95": round(float(metrics.box.map), 4),
        "mask_mAP50": round(float(metrics.seg.map50), 4),
        "mask_mAP50-95": round(float(metrics.seg.map), 4),
    }

    # Log per-class mask mAP50 and mAP50-95 safely using ap_class_index
    ap_class_idx = getattr(metrics, "ap_class_index", [])
    seg_ap50 = getattr(metrics.seg, "ap50", [])
    seg_ap = getattr(metrics.seg, "ap", [])

    per_class_ap50 = {int(c): float(v) for c, v in zip(ap_class_idx, seg_ap50)}
    per_class_ap = {int(c): float(v) for c, v in zip(ap_class_idx, seg_ap)}

    for cls_id in sorted(class_names.keys()):
        col_name = class_names[cls_id].replace(" ", "_")
        row[f"{col_name}_mask_mAP50"] = (
            round(per_class_ap50[cls_id], 4) if cls_id in per_class_ap50 else ""
        )
        row[f"{col_name}_mask_mAP50-95"] = (
            round(per_class_ap[cls_id], 4) if cls_id in per_class_ap else ""
        )

    row["extra"] = " ".join(args.extra)

    csv_path = project / "results_6class.csv"
    append_csv_row(csv_path, row)

    print(f"\nSaved {eval_split} metrics for '{actual_run}' to {csv_path}")
    print(
        f"Summary -> actual_batch={actual_batch}, epochs_ran={epochs_ran}/{args.epochs}, "
        f"mask_mAP50={row['mask_mAP50']}, mask_mAP50-95={row['mask_mAP50-95']}"
    )


if __name__ == "__main__":
    main()