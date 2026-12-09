"""Prepare the Roboflow CarDD (YOLO segmentation) dataset for AutoScan AI.

What it does:
  1. Remaps the labels by class NAME to fixed ids (the source order is different):
         --classes 3 (default): 0 = scratch, 1 = dent, 2 = crack
         --classes 6          : 0 = scratch, 1 = dent, 2 = crack,
                                3 = glass shatter, 4 = lamp broken, 5 = tire flat
     (ids 0-2 are the same in both versions)
  2. With --classes 3, removes glass shatter, lamp broken and tire flat instances.
     In both versions, images that end up with no labels are dropped.
  3. The source has no validation set, so it takes a validation set out of train
     (split by image, fixed seed). Images that contain a crack are split separately
     so crack appears in train and validation.
  4. Keeps the official test set unchanged.
  5. Writes data.yaml (absolute path) and dataset_report.txt.

Usage:
    python prepare_cardd.py --src /path/to/CarDD_v2i_yolov11 --out cardd_3class
    python prepare_cardd.py --src /path/to/CarDD_v2i_yolov11 --classes 6 --out cardd_6class
"""
import argparse
import random
import re
import shutil
from collections import Counter
from pathlib import Path

CLASSES_3 = ["scratch", "dent", "crack"]                         # new ids 0, 1, 2
CLASSES_6 = CLASSES_3 + ["glass shatter", "lamp broken", "tire flat"]   # new ids 0-5
DEFAULT_SOURCE_NAMES = ["crack", "dent", "glass shatter", "lamp broken", "scratch", "tire flat"]
IMAGE_EXTS = (".jpg", ".jpeg", ".png")


def read_source_names(src):
    """Read the class names from the source data.yaml (falls back to the known order)."""
    yaml_path = src / "data.yaml"
    if yaml_path.exists():
        match = re.search(r"names:\s*\[(.*?)\]", yaml_path.read_text(encoding="utf-8"), re.S)
        if match:
            names = [n.strip().strip("'\"").lower() for n in match.group(1).split(",")]
            if names:
                return names
    print("Note: could not read class names from data.yaml, using the default CarDD order.")
    return DEFAULT_SOURCE_NAMES


def find_image(img_dir, stem):
    for ext in IMAGE_EXTS:
        candidate = img_dir / f"{stem}{ext}"
        if candidate.exists():
            return candidate
    return None


def load_split(src, split, source_names, target_id):
    """Return (kept_items, dropped_images, ignored_counter, bad_lines) for one source split."""
    img_dir, lbl_dir = src / split / "images", src / split / "labels"
    items, dropped, ignored, bad_lines = [], 0, Counter(), 0
    for lbl in sorted(lbl_dir.glob("*.txt")):
        image = find_image(img_dir, lbl.stem)
        if image is None:
            continue
        kept_lines, kept = [], Counter()
        for line in lbl.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if not parts:
                continue
            if len(parts) < 7 or len(parts) % 2 == 0:       # class + at least 3 (x, y) pairs
                bad_lines += 1
                continue
            name = source_names[int(parts[0])]
            if name in target_id:
                new_id = target_id[name]
                kept_lines.append(f"{new_id} " + " ".join(parts[1:]))
                kept[name] += 1
            else:
                ignored[name] += 1
        if kept_lines:
            items.append({"image": image, "lines": kept_lines, "kept": kept})
        else:
            dropped += 1
    return items, dropped, ignored, bad_lines


def split_train_val(items, val_ratio, rng):
    """Split by image; crack images are split separately so crack appears in both."""
    crack_items = [it for it in items if it["kept"]["crack"] > 0]
    other_items = [it for it in items if it["kept"]["crack"] == 0]
    train, val = [], []
    for group in (crack_items, other_items):
        rng.shuffle(group)
        n_val = round(len(group) * val_ratio)
        val += group[:n_val]
        train += group[n_val:]
    return train, val


def write_split(out, split, items):
    (out / "images" / split).mkdir(parents=True, exist_ok=True)
    (out / "labels" / split).mkdir(parents=True, exist_ok=True)
    counts = Counter()
    for it in items:
        shutil.copy2(it["image"], out / "images" / split / it["image"].name)
        (out / "labels" / split / f"{it['image'].stem}.txt").write_text(
            "\n".join(it["lines"]) + "\n", encoding="utf-8")
        counts.update(it["kept"])
    return counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", required=True, help="Roboflow folder containing train/ and test/")
    parser.add_argument("--classes", type=int, choices=[3, 6], default=3,
                        help="3 = scratch/dent/crack, 6 = all CarDD classes")
    parser.add_argument("--out", default=None, help="default: cardd_3class or cardd_6class")
    parser.add_argument("--val", type=float, default=0.15, help="fraction of train used for validation")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--overwrite", action="store_true", help="delete --out first if it exists")
    args = parser.parse_args()

    target_names = CLASSES_6 if args.classes == 6 else CLASSES_3
    target_id = {name: i for i, name in enumerate(target_names)}
    src = Path(args.src)
    out = Path(args.out) if args.out else Path(f"cardd_{args.classes}class")
    for split in ("train", "test"):
        if not (src / split / "labels").is_dir():
            raise SystemExit(f"Missing {src / split / 'labels'}. Check --src.")
    if out.exists():
        if not args.overwrite:
            raise SystemExit(f"{out} already exists. Use --overwrite to replace it.")
        shutil.rmtree(out)

    source_names = read_source_names(src)
    missing = [n for n in target_names if n not in source_names]
    if missing:
        raise SystemExit(f"Classes {missing} not found in the source classes {source_names}.")
    train_all, drop_train, ign_train, bad_train = load_split(src, "train", source_names, target_id)
    test_items, drop_test, ign_test, bad_test = load_split(src, "test", source_names, target_id)
    train_items, val_items = split_train_val(train_all, args.val, random.Random(args.seed))

    result = {"train": train_items, "val": val_items, "test": test_items}
    report = [f"Source: {src}", f"Source classes: {source_names}",
              f"Target classes: {dict(enumerate(target_names))}",
              f"Validation fraction taken from train: {args.val}, seed {args.seed}", ""]
    for split, items in result.items():
        counts = write_split(out, split, items)
        report.append(f"{split}: {len(items)} images | " +
                      ", ".join(f"{n} {counts[n]}" for n in target_names))
        for name in target_names:
            if counts[name] == 0:
                report.append(f"  WARNING: no {name} instances in {split}")
    report += ["",
               f"Images dropped (no labels left): train {drop_train}, test {drop_test}",
               f"Ignored instances: train {dict(ign_train)}, test {dict(ign_test)}",
               f"Malformed label lines skipped: {bad_train + bad_test}"]

    names_block = "\n".join(f"  {i}: {n}" for i, n in enumerate(target_names))
    (out / "data.yaml").write_text(
        f"path: {out.resolve().as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\n"
        f"names:\n{names_block}\n", encoding="utf-8")
    (out / "dataset_report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))


if __name__ == "__main__":
    main()