# AutoScan AI — Intelligent Vehicle Exterior Damage Inspection & Cost Estimation System

**BAXU3923 Workshop II (Group 5) — Universiti Teknikal Malaysia Melaka (UTeM)**  
Supervised by **Dr. Akhtar** | Developed by **Eugene How** & **Mohamad Syukri**

AutoScan AI is an automated rental-vehicle inspection system that combines **YOLOv11 instance segmentation (`YOLO11m-seg`)**, **SQLite baseline comparison**, and a **Mamdani Fuzzy Inference System (FIS)** to detect exterior damage across 5 vehicle zones, separate newly incurred damage from pre-existing wear, estimate repair costs in Malaysian Ringgit (RM), and generate downloadable PDF inspection certificates.

---

## System Architecture

```text
[5-Zone Walkaround Video / Image]
       │
       ▼
Module 1: Flask Web Dashboard (Video-to-Frame Extraction & Mobile UI)
       │
       ▼
Module 2: YOLOv11m-seg (6-Class Exterior Damage Segmentation)
       │
       ▼
Module 3: SQLite Baseline Comparison (Checkout vs. Return)
       │  ├── 'pre-existing' (IoU >= 0.30 match -> Exempted)
       │  ├── 'dirt'         (Confidence < 0.40  -> Filtered)
       │  └── 'new'          (Unmatched damage   -> Billable)
       ▼
Module 4: Mamdani Fuzzy Inference System + ReportLab PDF Certificate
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
AutoScan-AI/
├── backend/
│   ├── main.py                      # FastAPI entry point (Modules 2, 3 & 4 API)
│   ├── weights/
│   │   └── best_640m.pt             # Fine-tuned 6-class YOLOv11m-seg weights (43.1 MB)
│   ├── database/                    # Module 3: SQLite3 schema, queries & comparison logic
│   │   ├── __init__.py
│   │   ├── schema.sql
│   │   ├── db.py
│   │   ├── queries.py
│   │   ├── compare.py
│   │   ├── demo.py
│   │   └── test_compare.py
│   ├── fuzzy/                       # Module 4: Mamdani FIS cost estimator & PDF generator
│   │   ├── __init__.py
│   │   ├── fuzzy_engine.py
│   │   └── pdf_generator.py
│   └── reports/                     # Auto-generated PDF inspection certificates
├── frontend/
│   └── module1/                     # Module 1: Mobile-first Flask Web Application
│       ├── app.py                   # Flask server & inspection routes
│       ├── inference.py             # Frame-level YOLOv11m-seg inference pipeline
│       ├── models.py                # SQLAlchemy database models
│       ├── preprocessing.py         # 5-zone video frame extraction
│       ├── requirements.txt         # Frontend / Module 1 dependencies
│       ├── templates/
│       │   └── index.html           # Tabbed dashboard UI
│       └── static/
│           ├── script.js
│           └── style.css
├── training/                        # Dataset preparation & YOLO training scripts
│   ├── prepare_cardd_6_classes.py
│   ├── train_6_class.py
│   └── yolo_baseline_training.ipynb
├── shared_outputs/
│   └── sample_inspection_report.pdf
├── test.jpg
├── test_inference.py
├── .gitignore
├── requirements.txt                 # Root / Backend dependencies
└── README.md
```

---

## Prerequisites

- **OS:** Windows 10/11, macOS, or Linux
- **Python:** **Python 3.11** via Anaconda / Miniconda *(PyTorch/Ultralytics wheels do not support Python 3.14)*
- **Hardware:** NVIDIA GPU with CUDA recommended for fast video inference (automatically falls back to CPU if no GPU is available)

---

## Step-by-Step Setup & Installation

### Step 1: Clone the Repository
```bash
git clone [https://github.com/Eugene550/AutoScan-AI.git](https://github.com/Eugene550/AutoScan-AI.git)
cd AutoScan-AI
```

### Step 2: Accept Anaconda Terms of Service (First-Time Conda Setup Only)
If Conda prompts for Terms of Service acceptance when creating an environment, run:
```bash
conda tos accept --override-channels --channel [https://repo.anaconda.com/pkgs/main](https://repo.anaconda.com/pkgs/main)
conda tos accept --override-channels --channel [https://repo.anaconda.com/pkgs/r](https://repo.anaconda.com/pkgs/r)
conda tos accept --override-channels --channel [https://repo.anaconda.com/pkgs/msys2](https://repo.anaconda.com/pkgs/msys2)
```

### Step 3: Create & Activate the Python 3.11 Conda Environment
```bash
conda create -n yolo11 python=3.11 -y
conda activate yolo11
```

### Step 4: Install Required Python Packages
Install both the root/backend dependencies and the Module 1 Flask dependencies:
```bash
pip install -r requirements.txt
pip install -r frontend/module1/requirements.txt
```

> **NVIDIA GPU Note:** If `torch` installs as CPU-only on your machine, install the CUDA-enabled PyTorch build matching your GPU driver from https://pytorch.org/get-started/locally/ before running the servers.

### Step 5: Verify Model Weights & Run Module Unit Tests
Confirm `backend/weights/best_640m.pt` is present, then run the verification tests from the root `AutoScan-AI/` folder:
```bash
python test_inference.py
python backend/database/db.py
python backend/database/test_compare.py
python -m backend.fuzzy.fuzzy_engine
python -m backend.fuzzy.pdf_generator
```

---

## Running the Application

### Option A: Run the Full Web Application (Module 1 — Flask)
From the root `AutoScan-AI/` directory (with the `yolo11` environment active):
```bash
cd frontend/module1
python app.py
```
- **Local Browser:** Open `http://127.0.0.1:5000`
- **Mobile Phone (same Wi-Fi / hotspot):** Open `http://<YOUR_LAPTOP_LOCAL_IP>:5000`
- **Public HTTPS Access (Optional):** Run `cloudflared tunnel --url http://127.0.0.1:5000` in a second terminal to generate a shareable `https://...trycloudflare.com` URL.

### Option B: Run the Backend REST API & Swagger UI (Modules 2–4 — FastAPI)
From the root `AutoScan-AI/` directory:
```bash
uvicorn backend.main:app --reload
```
Open **`http://127.0.0.1:8000/docs`** in your browser to test the REST endpoints directly.

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Verify server status, database path, and loaded 6 YOLO classes |
| `POST` | `/predict` | Run YOLOv11-seg inference and return structured JSON bounding boxes |
| `POST` | `/predict/image` | Run YOLOv11-seg inference and return an annotated PNG with segmentation masks |
| `POST` | `/inspect/checkout` | **Before Rental:** Upload a vehicle panel image to record baseline defects |
| `POST` | `/inspect/return` | **After Rental:** Compare against checkout baseline, compute RM fuzzy cost, and generate PDF |
| `GET` | `/reports/{filename}` | Download the generated **AutoScan AI Vehicle Inspection Certificate** (`.pdf`) |
