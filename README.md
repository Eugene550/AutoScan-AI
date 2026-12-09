# AutoScan AI — Intelligent Vehicle Exterior Damage Inspection & Cost Estimation System

**BAXU3923 Workshop II (Group 5) — Universiti Teknikal Malaysia Melaka (UTeM)**  
Supervised by **Dr. Akhtar** | Developed by **Eugene How** & **Mohamad Syukri**

AutoScan AI is an automated rental-vehicle inspection backend that combines **YOLOv11 instance segmentation**, **SQLite3 baseline comparison**, and a **Mamdani Fuzzy Inference System (FIS)** to detect exterior damage, separate newly incurred damage from pre-existing wear, estimate repair costs in Malaysian Ringgit (RM), and generate downloadable PDF inspection certificates.

---

## System Architecture

```text
[Vehicle Image] ──► Module 2: YOLOv11-seg (6-Class Damage Segmentation)
                          │
                          ▼
                    Module 3: SQLite3 Baseline Comparison (Checkout vs. Return)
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
car_damage_project/
├── backend/
│   ├── main.py                  # FastAPI entry point (Modules 2, 3 & 4 integrated)
│   ├── weights/
│   │   └── best.pt              # Fine-tuned 6-class YOLOv11-seg model weights (~20.5 MB)
│   ├── database/                # Module 3: SQLite3 schema, queries & comparison logic
│   │   ├── __init__.py
│   │   ├── schema.sql
│   │   ├── db.py
│   │   ├── queries.py
│   │   ├── compare.py
│   │   ├── demo.py
│   │   └── test_compare.py
│   ├── fuzzy/                   # Module 4: Mamdani FIS cost estimator & PDF generator
│   │   ├── __init__.py
│   │   ├── fuzzy_engine.py
│   │   └── pdf_generator.py
│   └── reports/                 # Auto-generated PDF inspection certificates
├── frontend/                    # Web UI (to be added)
├── training/                    # Dataset preparation & YOLO training scripts/notebooks
│   ├── prepare_cardd_6_classes.py
│   ├── train_6_class.py
│   └── yolo_baseline_training.ipynb
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Prerequisites

* **OS:** Windows 10/11, macOS, or Linux
* **Python:** **Python 3.11** via Anaconda / Miniconda *(PyTorch/Ultralytics wheels do not support Python 3.14)*
* **Model Weights:** `best.pt` (~20.5 MB) stored inside `backend/weights/best.pt`

---

## Step-by-Step Setup & Installation

### Step 1: Clone the Repository & Create Directory Tree
If cloning from GitHub:
```bash
git clone [https://github.com/](https://github.com/)<your-username>/<your-repo-name>.git
cd car_damage_project
```

If setting up the folders from scratch on Windows PowerShell:
```powershell
mkdir car_damage_project\backend\weights, car_damage_project\backend\database, car_damage_project\backend\fuzzy, car_damage_project\frontend, car_damage_project\training
New-Item -ItemType File -Force car_damage_project\backend\database\__init__.py, car_damage_project\backend\fuzzy\__init__.py
cd car_damage_project
```

### Step 2: Arrange Project Files & Model Weights
1. Place `main.py` inside `backend/`.
2. Place `best.pt` inside `backend/weights/best.pt` (**do not extract it**).
   > **Windows Note:** If File Explorer hid file extensions and named it `best.pt.zip`, rename it in PowerShell:
   > ```powershell
   > ren backend\weights\best.pt.zip best.pt
   > ```
3. Place `schema.sql`, `db.py`, `queries.py`, `compare.py`, `demo.py`, and `test_compare.py` inside `backend/database/`.
4. Place `fuzzy_engine.py` and `pdf_generator.py` directly inside `backend/fuzzy/`.
5. Place `prepare_cardd_6_classes.py`, `train_6_class.py`, and `yolo_baseline_training.ipynb` inside `training/`.

### Step 3: Verify Path & Package Import Configurations
Ensure these three path/import settings are configured so the modules communicate cleanly:
1. **`backend/main.py`:** `MODEL_PATH = Path(__file__).resolve().parent / "weights" / "best.pt"`
2. **`backend/fuzzy/pdf_generator.py`:** `from .fuzzy_engine import AutoScanFuzzyEngine`
3. **`backend/database/db.py`:** `DB_PATH = Path(__file__).resolve().parent / "autoscan.db"` and `SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"`

### Step 4: Accept Anaconda Terms of Service (First-Time Conda Setup)
If Conda prompts for Terms of Service acceptance when creating an environment, run:
```bash
conda tos accept --override-channels --channel [https://repo.anaconda.com/pkgs/main](https://repo.anaconda.com/pkgs/main)
conda tos accept --override-channels --channel [https://repo.anaconda.com/pkgs/r](https://repo.anaconda.com/pkgs/r)
conda tos accept --override-channels --channel [https://repo.anaconda.com/pkgs/msys2](https://repo.anaconda.com/pkgs/msys2)
```

### Step 5: Create & Activate the Python 3.11 Conda Environment
```bash
conda create -n autoscan python=3.11 -y
conda activate autoscan
```

### Step 6: Install Required Python Packages
Install from `requirements.txt`:
```bash
pip install -r requirements.txt
```
Or install the packages directly and freeze `requirements.txt`:
```bash
pip install fastapi "uvicorn[standard]" python-multipart pillow ultralytics scikit-fuzzy scipy reportlab
pip freeze > requirements.txt
```

### Step 7: Initialize the SQLite Database & Run Module Tests
Run these commands from the root `car_damage_project/` folder to create `backend/database/autoscan.db` (seeded with 5 vehicle zones, 24 Malaysian body-panel replacement values, and sample fleet vehicles) and verify Modules 3 and 4:
```bash
python backend/database/db.py
python backend/database/test_compare.py
python -m backend.fuzzy.fuzzy_engine
python -m backend.fuzzy.pdf_generator
```
Expected results:
* `[SUCCESS] Initialized ...\backend\database\autoscan.db ...`
* `All comparison tests passed.`
* 6 fuzzy severity & RM cost lines (`Minor` / `Moderate` / `Severe`)
* `Sample PDF successfully generated ...`

### Step 8: Start the FastAPI Server
From the root `car_damage_project/` folder, start Uvicorn:
```bash
uvicorn backend.main:app --reload
```
Wait for `INFO: Application startup complete.` in the terminal.

---

## Testing the API via Swagger UI

Open **`http://127.0.0.1:8000/docs`** in your browser *(note: opening `http://127.0.0.1:8000/` directly returns `{"detail":"Not Found"}` because routes live under `/docs`, `/health`, `/predict`, and `/inspect`)*.

### API Endpoints
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Verify server status, database path, and loaded 6 YOLO classes |
| `POST` | `/predict` | Run YOLOv11-seg inference and return structured JSON bounding boxes |
| `POST` | `/predict/image` | Run YOLOv11-seg inference and return an annotated PNG with segmentation masks |
| `POST` | `/inspect/checkout` | **Before Rental:** Upload a vehicle panel image to record baseline defects |
| `POST` | `/inspect/return` | **After Rental:** Compare against checkout baseline, compute RM fuzzy cost, and generate PDF |
| `GET` | `/reports/{filename}` | Download the generated **AutoScan AI Vehicle Inspection Certificate** (`.pdf`) |

### Step-by-Step End-to-End Inspection Test
1. **Check Model Health (`GET /health`):** Click **Try it out** → **Execute** to confirm `"status": "ok"` and all 6 classes (`scratch`, `dent`, `crack`, `glass shatter`, `lamp broken`, `tire flat`).
2. **Test Image Segmentation (`POST /predict/image`):** Upload a test car damage photo and click **Execute** to view the predicted segmentation mask and confidence score.
3. **Record Checkout Baseline (`POST /inspect/checkout`):**
   * Enter `plate_number="MCB 4821"`, `panel_name="front_bumper"`, upload a baseline vehicle photo, and click **Execute**.
   * Note the returned `checkout_inspection_id` (e.g., `2`).
4. **Evaluate Return Inspection (`POST /inspect/return`):**
   * Enter `plate_number="MCB 4821"`, `panel_name="front_bumper"`, the `checkout_inspection_id`, and upload a post-rental damaged photo.
   * The API classifies defects (`pre-existing`, `dirt`, or `new`), computes the Mamdani Fuzzy repair cost range in RM, and returns `pdf_download_url`.
5. **Download Inspection Certificate (`GET /reports/{filename}`):** Open `http://127.0.0.1:8000/reports/<filename>.pdf` in your browser to view or save the generated PDF report.

---
