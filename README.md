# AutoScan AI — Intelligent Vehicle Exterior Damage Inspection & Cost Estimation System

**BAXU3923 Workshop II (Group 5) — Universiti Teknikal Malaysia Melaka (UTeM)**  
Supervised by **Dr. Akhtar** | Developed by **BAXI Group 5**

AutoScan AI is an automated rental-vehicle inspection system that combines a **two-stage YOLOv11 vision pipeline** (classification gatekeeper + instance segmentation), **temporal consensus filtering**, **Checkout vs. Return baseline comparison**, and a **Mamdani Fuzzy Inference System (FIS)** to detect exterior damage, estimate repair costs in Malaysian Ringgit (RM), and generate downloadable PDF inspection certificates.

---

## System Pipeline

```text
[Zone Walk-Around Video]
        │
        ▼
1. Preprocessing (preprocessing.py)
   ├── Frame sampling (2 FPS) & quality checks (blur, brightness)
   ├── Optional LAB-channel highlight/glare suppression & CLAHE
   └── 640×640 letterbox resizing
        │
        ▼
2. Two-Stage AI Inference (inference.py)
   ├── Stage 1: YOLO11s-cls Gatekeeper (cls_gatekeeper.pt) — skips confidently healthy frames
   └── Stage 2: YOLO11m-seg Segmentation (best_640m.pt) — detects 6 exterior damage classes
        │
        ▼
3. Post-Processing & Filtering
   ├── Per-class confidence & minimum mask area % gates
   ├── Aspect-ratio check for intact wheels (tire flat filtering)
   └── Multi-frame temporal consensus (>= 2 frames) + synced preview rendering
        │
        ▼
4. Comparison, Cost Estimation & Reporting
   ├── Checkout vs. Return comparison (Baseline vs. NEW / WORSENED)
   ├── Mamdani Fuzzy FIS cost estimation in MYR (fuzzy_engine.py)
   └── Downloadable PDF Inspection Certificate (pdf_generator.py)
```

### Supported Damage Classes (`CarDD` 6-Class)

| Class ID | Damage Type | Severity Category |
| :--- | :--- | :--- |
| `0` | `scratch` | Cosmetic Scratch |
| `1` | `dent` | Panel Dent |
| `2` | `crack` | Structural Crack |
| `3` | `glass shatter` | Critical Breakage |
| `4` | `lamp broken` | Critical Breakage |
| `5` | `tire flat` | Tire / Wheel Damage |

---

## Project Directory Structure

```text
car_damage_project/
├── backend/
│   ├── main.py                  # FastAPI backend entry point
│   ├── database/                # SQLite3 catalog, schema & comparison logic
│   │   ├── __init__.py
│   │   ├── autoscan.db          # Seeded Malaysian vehicle parts & pricing DB
│   │   ├── compare.py
│   │   ├── db.py
│   │   ├── queries.py
│   │   └── schema.sql
│   ├── fuzzy/                   # Mamdani FIS cost estimator & PDF generator
│   │   ├── __init__.py
│   │   ├── fuzzy_engine.py
│   │   └── pdf_generator.py
│   └── weights/                 # Trained YOLOv11 model weights
│       ├── best_640m.pt         # Stage 2: YOLO11m-seg (6-class damage segmentation)
│       └── cls_gatekeeper.pt    # Stage 1: YOLO11s-cls (healthy vs. damaged gatekeeper)
├── frontend/
│   └── module1/                 # Flask web application & video inference pipeline
│       ├── app.py               # Main Flask server & inspection routes
│       ├── inference.py         # Two-stage YOLO inference & temporal consensus
│       ├── models.py            # SQLAlchemy database models for inspection history
│       ├── preprocessing.py     # Video frame extraction, quality check & glare suppression
│       ├── requirements.txt
│       ├── static/
│       │   ├── script.js
│       │   └── style.css
│       └── templates/
│           └── index.html
├── shared_outputs/
│   └── sample_inspection_report.pdf
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Prerequisites

- **OS:** Windows 10/11, macOS, or Linux
- **Python:** **Python 3.11** (recommended via Anaconda / Miniconda)
- **GPU (Optional):** NVIDIA CUDA-compatible GPU (automatically detected; falls back to CPU if unavailable)
- **Model Weights:** `backend/weights/best_640m.pt` and `backend/weights/cls_gatekeeper.pt`

---

## Setup & Installation

### 1. Clone the Repository
```bash
git clone [https://github.com/Eugene550/AutoScan-AI.git](https://github.com/Eugene550/AutoScan-AI.git)
cd AutoScan-AI
```

### 2. Create & Activate a Python 3.11 Environment
```bash
conda create -n autoscan python=3.11 -y
conda activate autoscan
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. (Optional) Verify Database & Fuzzy/PDF Modules
Run from the project root folder:
```bash
python backend/database/db.py
python -m backend.fuzzy.fuzzy_engine
python -m backend.fuzzy.pdf_generator
```

---

## Running the Web Application

1. Navigate to the Flask app directory and start the server:
   ```bash
   cd frontend/module1
   python app.py
   ```
2. Open your browser and go to **`http://127.0.0.1:5000`**.
3. Upload walk-around videos for the 5 vehicle zones (**Front, Left, Right, Rear, Upper**) for either a **Checkout** (baseline) or **Return** inspection.
4. Review the detected damage table, annotated zone previews, estimated repair cost range (MYR), and export the **PDF Inspection Certificate**.

---

## Optional: Environment Variables

You can override default inference settings without editing code:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `MODEL_PATH` | `backend/weights/best_640m.pt` | Path to segmentation weights |
| `CLS_MODEL_PATH` | `backend/weights/cls_gatekeeper.pt` | Path to gatekeeper weights |
| `HEALTHY_CONF_THRESHOLD` | `0.85` | Gatekeeper confidence required to skip segmentation |
| `MAX_CPU_FRAMES_PER_ZONE` | `4` | Max sampled frames per zone when running on CPU |

---

## Limitations & Future Work

- **Static area thresholds & camera distance:** Fixed `CLASS_MIN_AREA_PCT` cutoffs depend on consistent walk-around capture distance.
- **Chrome/specular glare false positives:** Bright reflections on chrome door handles can occasionally be misclassified as `scratch`. Future work includes fine-tuning `best_640m.pt` with **hard-negative** images (undamaged chrome handles, pillars, and strong glare) labeled as empty backgrounds.
