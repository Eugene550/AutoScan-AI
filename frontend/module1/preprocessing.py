import cv2
import numpy as np
from pathlib import Path


TARGET_FPS = 2
IMAGE_SIZE = 640

BLUR_THRESHOLD = 15
MIN_BRIGHTNESS = 40
MAX_BRIGHTNESS = 220


def check_quality(frame):

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    blur_score = cv2.Laplacian(
        gray, cv2.CV_64F
    ).var()

    brightness = np.mean(gray)
    print(f"Blur score: {blur_score:.2f} | Brightness: {brightness:.2f}")

    if blur_score < BLUR_THRESHOLD:
        return False, "Blurry frame"

    if brightness < MIN_BRIGHTNESS:
        return False, "Too dark"

    if brightness > MAX_BRIGHTNESS:
        return False, "Overexposed"

    return True, "Accepted"


def preprocess_frame(frame):

    height, width = frame.shape[:2]

    scale = min(
        IMAGE_SIZE / width,
        IMAGE_SIZE / height
    )

    new_width = max(1, round(width * scale))
    new_height = max(1, round(height * scale))

    resized = cv2.resize(
        frame,
        (new_width, new_height)
    )

    canvas = np.full(
        (IMAGE_SIZE, IMAGE_SIZE, 3),
        114,
        dtype=np.uint8
    )

    x = (IMAGE_SIZE - new_width) // 2
    y = (IMAGE_SIZE - new_height) // 2

    canvas[
        y:y + new_height,
        x:x + new_width
    ] = resized

    return canvas


def process_video(video_path, output_folder, zone):

    output_folder = Path(output_folder)
    output_folder.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(video_path))

    if not cap.isOpened():
        cap.release()
        raise ValueError(f"Cannot open {zone} video.")

    fps = cap.get(cv2.CAP_PROP_FPS)

    if not np.isfinite(fps) or fps <= 0:
        cap.release()
        raise ValueError(f"Invalid FPS for {zone} video.")

    frame_count = 0
    accepted = 0
    rejected = 0
    next_sample_time = 0.0

    try:

        while True:

            success, frame = cap.read()

            if not success:
                break

            current_time = frame_count / fps

            if current_time >= next_sample_time:

                while next_sample_time <= current_time:
                    next_sample_time += 1 / TARGET_FPS

                valid, reason = check_quality(frame)

                if valid:

                    processed = preprocess_frame(frame)

                    filename = (
                        output_folder /
                        f"{zone}_{accepted + 1:04d}.jpg"
                    )

                    if not cv2.imwrite(
                        str(filename), processed
                    ):
                        raise IOError("Cannot save frame.")

                    accepted += 1

                else:
                    rejected += 1

            frame_count += 1

    finally:
        cap.release()

    if frame_count == 0:
        raise ValueError(f"No readable frames in {zone} video.")

    return {
        "zone": zone,
        "accepted": accepted,
        "rejected": rejected,
        "total_sampled": accepted + rejected
    }