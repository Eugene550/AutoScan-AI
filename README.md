# AutoScan AI — Intelligent Vehicle Exterior Damage Inspection & Cost Estimation System

**BAXU3923 Workshop II (Group 5) — Universiti Teknikal Malaysia Melaka (UTeM)**  
Supervised by **Dr. Akhtar** | Developed by **BAXI Group 5**

AutoScan AI is an automated, mobile-friendly rental-vehicle inspection system (PWA) that combines a **two-stage YOLOv11 vision pipeline** (classification gatekeeper + instance segmentation), **temporal consensus filtering**, **Checkout vs. Return baseline comparison**, and a **Mamdani Fuzzy Inference System (FIS)** to detect exterior damage, estimate repair costs in Malaysian Ringgit (RM), and generate downloadable PDF inspection certificates.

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
│   └── module1/                 # Flask web application, PWA & video inference pipeline
│       ├── app.py               # Main Flask server & inspection routes
│       ├── inference.py         # Two-stage YOLO inference & temporal consensus
│       ├── models.py            # SQLAlchemy database models for inspection history
│       ├── preprocessing.py     # Video frame extraction, quality check & glare suppression
│       ├── requirements.txt
│       ├── static/
│       │   ├── icons/           # PWA app icons (192x192, 512x512)
│       │   ├── manifest.json    # PWA web app manifest
│       │   ├── script.js
│       │   ├── style.css
│       │   └── sw.js            # PWA service worker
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
- **Git**
- **GPU (Optional):** NVIDIA CUDA-compatible GPU (automatically detected; falls back to CPU if unavailable)
- **Model Weights:** `backend/weights/best_640m.pt` and `backend/weights/cls_gatekeeper.pt`
- **ngrok (Optional):** Required only to open and install the mobile PWA over HTTPS

---

## Setup & Installation

### 1. Clone the Repository
```bash
git clone [https://github.com/Eugene550/AutoScan-AI.git](https://github.com/Eugene550/AutoScan-AI.git)
cd AutoScan-AI
```

### 2. Create & Activate a Python 3.11 Environment
```bash
conda create -n yolo11 python=3.11 -y
conda activate yolo11
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```
---

## Running the Web Application

1. Navigate to the Flask app directory and start the server:
   ```bash
   cd frontend/module1
   python app.py
   ```
2. Open your browser and go to **`http://127.0.0.1:5000`**.
3. Upload or record walk-around videos for the 5 vehicle zones (**Front, Left, Right, Rear, Upper**) for either a **Checkout** (baseline) or **Return** inspection.
4. Review the detected damage table, annotated zone previews, estimated repair cost range (MYR), and export the **PDF Inspection Certificate**.

---

## Optional: Mobile PWA Access via ngrok

Mobile browsers require **HTTPS** to install the app to your home screen and use live camera capture.

1. **Install ngrok** (one-time setup on Windows):
   ```powershell
   winget install Ngrok.Ngrok
   ```
   Close and reopen PowerShell so Windows reloads your `PATH`.

2. **Add your ngrok authtoken** (get a free token from https://dashboard.ngrok.com/get-started/your-authtoken):
   ```powershell
   ngrok config add-authtoken YOUR_REAL_AUTHTOKEN
   ```
   *(If you get `ERR_NGROK_121`, run `ngrok update` to upgrade your ngrok agent.)*

3. **Start the tunnel** in a second terminal (keep `python app.py` running in the first terminal):
   ```powershell
   ngrok http 5000
   ```

4. **Open & install on your phone:**
   Open the `https://...ngrok-free.dev` link shown on the `Forwarding` line in **Chrome** (Android) or **Safari** (iPhone), and tap **Visit Site**.
   - **Android (Chrome):** Tap **⋮** → **Install app** (or **Add to Home screen**).
   - **iPhone (Safari):** Tap **Share** → **Add to Home Screen** → **Add**.

> **Important:** Both the Flask terminal (`python app.py`) and the `ngrok` window must remain open while using the mobile app. Closing either window takes the app offline immediately.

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

## Troubleshooting

- **`ngrok` is not recognized after installing:** Close and reopen PowerShell so Windows reloads your `PATH`.
- **Phone cannot open the ngrok link:** Switch your phone between Wi-Fi and Mobile Data (campus Wi-Fi often blocks tunnel domains), or set DNS to `one.one.1.1` (Android Private DNS) / `1.1.1.1` (iPhone).
- **`ModuleNotFoundError` when running `app.py`:** Confirm your Conda environment is active (`conda activate yolo11`), then re-run `pip install -r requirements.txt`.
- **Inspect live requests / errors:** Open `http://127.0.0.1:4040` on your laptop while `ngrok` is running to check HTTP status codes.
- **Git push rejected (`fetch first`):** Run `git pull --rebase origin main` before running `git push origin main`.

---

## Limitations & Future Work

- **Static area thresholds & camera distance:** Fixed `CLASS_MIN_AREA_PCT` cutoffs depend on consistent walk-around capture distance.
- **Chrome/specular glare false positives:** Bright reflections on chrome door handles can occasionally be misclassified as `scratch`. Future work includes fine-tuning `best_640m.pt` with **hard-negative** images (undamaged chrome handles, pillars, and strong glare) labeled as empty backgrounds.