# AutoScan AI - Member 4

## Module 1: Guided Video Capture and Preprocessing

### Project Description
AutoScan AI is an intelligent vehicle damage inspection
system developed for Workshop II, Group 5.

This module captures vehicle videos and preprocesses
them for AI-based damage detection.

### Implemented Features
- Vehicle information registration
- Checkout and return inspection selection
- Five-zone guided video capture
- Smartphone camera support
- Mobile responsive web interface
- Video frame extraction at 2 FPS
- Blur detection
- Brightness validation
- Image resizing to 640 x 640 pixels
- Aspect ratio preservation using letterbox padding
- Automatic frame storage by vehicle zone
- Preprocessing results summary

### Technologies Used
- Python
- Flask
- OpenCV
- NumPy
- HTML
- CSS
- JavaScript

### Installation

Create a virtual environment:

    python -m venv .venv

Activate the virtual environment on Windows:

    .venv\Scripts\activate

Install dependencies:

    python -m pip install -r requirements.txt

### Running the System

    python app.py

Open the browser:

    http://127.0.0.1:5000

For smartphone testing, connect both devices to the
same trusted Wi-Fi network and use the computer's
local IPv4 address with port 5000.

### Smartphone Test Results

Test date: 3 December 2026

| Vehicle Zone | Accepted | Rejected |
|--------------|----------|----------|
| Front        | 21       | 1        |
| Left         | 14       | 4        |
| Right        | 13       | 3        |
| Rear         | 9        | 6        |
| Upper        | 11       | 4        |
| Total        | 68       | 18       |

Total sampled frames: 86
Frame acceptance rate: 79.07%

### Current Status
The video capture and preprocessing pipeline has
been successfully tested using a smartphone and
a sample toy object.

Actual vehicle testing, quality threshold validation
and AI model integration are pending.

### Next Stage
Integrate the preprocessed images with Module 2,
the AI Visual Defect Detection and Segmentation
Module.
