from flask import Flask, render_template, request, jsonify
from pathlib import Path
from uuid import uuid4
from werkzeug.utils import secure_filename
from preprocessing import process_video

app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_FOLDER = BASE_DIR / "uploads"
FRAME_FOLDER = BASE_DIR / "frames"

UPLOAD_FOLDER.mkdir(exist_ok=True)
FRAME_FOLDER.mkdir(exist_ok=True)

app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024

ZONES = ["front", "left", "right", "rear", "upper"]

ALLOWED_EXTENSIONS = {
    ".mp4", ".mov", ".avi", ".webm", ".mkv"
}


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/inspect", methods=["POST"])
def inspect():

    plate = request.form.get("plate", "").strip()
    model = request.form.get("model", "").strip()
    inspection_type = request.form.get("inspection_type", "")

    if not plate or not model:
        return jsonify({
            "message": "Please complete the vehicle information."
        }), 400

    if inspection_type not in ["checkout", "return"]:
        return jsonify({
            "message": "Invalid inspection type."
        }), 400

    videos = {}

    for zone in ZONES:

        video = request.files.get(zone)

        if not video or not video.filename:
            return jsonify({
                "message": f"Missing video for {zone} zone."
            }), 400

        filename = secure_filename(video.filename)
        extension = Path(filename).suffix.lower()

        if extension not in ALLOWED_EXTENSIONS:
            return jsonify({
                "message": f"Unsupported video format for {zone}."
            }), 400

        videos[zone] = (video, extension)

    inspection_id = uuid4().hex

    inspection_folder = UPLOAD_FOLDER / inspection_id
    inspection_folder.mkdir(exist_ok=True)

    output_folder = FRAME_FOLDER / inspection_id
    output_folder.mkdir(exist_ok=True)

    results = []
    total_frames = 0
    total_rejected = 0

    try:

        for zone, (video, extension) in videos.items():

            video_path = inspection_folder / f"{zone}{extension}"
            video.save(str(video_path))

            zone_folder = output_folder / zone

            result = process_video(
                video_path,
                zone_folder,
                zone
            )

            results.append(result)

            total_frames += result["accepted"]
            total_rejected += result["rejected"]

            print(f"{zone}: {result}")

    except Exception as error:

        app.logger.exception("Video processing failed")

        return jsonify({
            "message": f"Video processing failed: {error}"
        }), 400

    failed_zones = [
        result["zone"]
        for result in results
        if result["accepted"] == 0
    ]

    if failed_zones:
        return jsonify({
            "message": "Please record clearer videos for: "
                       + ", ".join(failed_zones),
            "results": results,
            "total_frames": total_frames
        }), 422

    return jsonify({
        "message": "Video preprocessing completed successfully!",
        "inspection_id": inspection_id,
        "plate": plate,
        "model": model,
        "inspection_type": inspection_type,
        "total_frames": total_frames,
        "total_rejected": total_rejected,
        "results": results
    })


@app.errorhandler(413)
def file_too_large(error):
    return jsonify({
        "message": "Total upload size exceeds 500 MB."
    }), 413


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
        
    