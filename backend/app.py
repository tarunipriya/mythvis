import os, sys, threading
from pathlib import Path
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS

sys.path.insert(0, str(Path(__file__).parent))
from pipeline import run_pipeline, generate_scenes, OUTPUT_DIR

app = Flask(__name__)
CORS(app)

# Track job status
jobs = {}

def run_job(job_id, incident, language):
    try:
        jobs[job_id]["status"] = "running"
        result = run_pipeline(incident, language)
        jobs[job_id].update({"status": "done", **result})
    except Exception as e:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["error"] = str(e)

@app.route("/api/generate", methods=["POST"])
def generate():
    data = request.json
    incident = data.get("incident", "").strip()
    language = data.get("language", "english")
    if not incident:
        return jsonify({"error": "incident is required"}), 400

    import uuid, time
    job_id = str(uuid.uuid4())[:8]
    jobs[job_id] = {"status": "queued", "incident": incident, "language": language, "started": time.time()}

    t = threading.Thread(target=run_job, args=(job_id, incident, language))
    t.daemon = True
    t.start()

    return jsonify({"job_id": job_id, "status": "queued"})

@app.route("/api/status/<job_id>")
def status(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "job not found"}), 404
    return jsonify(job)

@app.route("/api/preview/<job_id>")
def preview(job_id):
    """Return script/scenes before video is done."""
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "not found"}), 404
    return jsonify({"script": job.get("script"), "status": job.get("status")})

@app.route("/api/download/<job_id>")
def download(job_id):
    job = jobs.get(job_id, {})
    if job.get("status") != "done":
        return jsonify({"error": "not ready"}), 400
    return send_file(job["video_path"], as_attachment=True)

@app.route("/api/image/<int:scene_num>")
def get_image(scene_num):
    path = OUTPUT_DIR / f"scene_{scene_num:02d}.jpg"
    if path.exists():
        return send_file(str(path), mimetype="image/jpeg")
    return jsonify({"error": "not found"}), 404

@app.route("/api/quick-script", methods=["POST"])
def quick_script():
    """Return just the script (fast, no images/video)."""
    data = request.json
    incident = data.get("incident", "").strip()
    language = data.get("language", "english")
    try:
        script = generate_scenes(incident, language)
        return jsonify({"success": True, "script": script})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/incidents")
def incidents():
    """Sample incidents for quick-start."""
    return jsonify({"incidents": [
        {"name": "Abhimanyu Chakravyuha", "text": "Abhimanyu enters the deadly Chakravyuha formation and fights alone against the Kaurava army"},
        {"name": "Hanuman Lanka Dahan", "text": "Hanuman sets Lanka on fire after finding Sita in Ashoka Vatika"},
        {"name": "Karna Kavach Kundal", "text": "Karna gives away his divine armor Kavach and Kundal to Indra disguised as a brahmin"},
        {"name": "Ram Setu Construction", "text": "Vanaras build the Ram Setu bridge across the ocean to reach Lanka"},
        {"name": "Draupadi Vastraharan", "text": "Draupadi is humiliated in the Kaurava court and Krishna saves her honor"},
        {"name": "Bhishma Pratigya", "text": "Devavrata takes the terrible oath of celibacy and becomes Bhishma"},
    ]})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    print(f"🚀 MythVis API running at http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)