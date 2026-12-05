import hashlib
import logging
import os
import secrets
import shutil
import uuid
from datetime import datetime

from dotenv import load_dotenv
load_dotenv()

from fastapi import BackgroundTasks, Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from static_analysis import analyze_apk
from dynamic_analysis import run_dynamic_analysis
from genai_provider import get_genai_verdict
from scoring import compute_risk_score
from report import generate_report

app = FastAPI(title="ShieldNetX-APK Analysis API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://localhost:3002").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# in-memory job store — fine for a hackathon demo, swap for Redis/Postgres later
JOBS = {}
MAX_JOBS = 100
logger = logging.getLogger("shieldnetx.apk")


def run_pipeline(job_id: str, filepath: str):
    try:
        JOBS[job_id]["stage"] = "static_analysis"
        static_findings = analyze_apk(filepath)
        JOBS[job_id]["static_findings"] = static_findings

        JOBS[job_id]["stage"] = "dynamic_analysis"
        dynamic_findings = run_dynamic_analysis(filepath)
        JOBS[job_id]["dynamic_findings"] = dynamic_findings

        JOBS[job_id]["stage"] = "genai_analysis"
        findings_text = (
            f"Package: {static_findings['package_name']}\n"
            f"Permissions: {', '.join(static_findings['permissions'])}\n"
            f"Dangerous combos: {static_findings['dangerous_combos']}\n"
            f"Banking keywords found: {static_findings['banking_keyword_hits']}\n"
        )
        genai_verdict = get_genai_verdict(findings_text)
        JOBS[job_id]["genai_verdict"] = genai_verdict

        JOBS[job_id]["stage"] = "risk_scoring"
        risk = compute_risk_score(static_findings, genai_verdict, dynamic_findings)
        JOBS[job_id]["risk"] = risk

        JOBS[job_id]["stage"] = "report_generation"
        report = generate_report(static_findings, genai_verdict, risk, JOBS[job_id]["sha256"])
        JOBS[job_id]["report"] = report

        JOBS[job_id]["stage"] = "complete"
        JOBS[job_id]["completed_at"] = datetime.utcnow().isoformat()
    except Exception:
        logger.exception("APK analysis failed for job %s", job_id)
        JOBS[job_id]["stage"] = "error"
        JOBS[job_id]["error"] = "Analysis failed"
    finally:
        if os.path.exists(filepath):
            os.remove(filepath)


MAX_APK_BYTES = 25 * 1024 * 1024


def require_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> str:
    expected = os.environ.get("API_KEY") or os.environ.get("APK_API_KEY") or ""
    if not expected or not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")
    return x_api_key


@app.post("/api/analyze")
async def analyze(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    _key: str = Depends(require_api_key),
):
    if not (file.filename or "").lower().endswith(".apk"):
        raise HTTPException(400, "File must be a .apk")

    raw = await file.read(MAX_APK_BYTES + 1)
    if len(raw) > MAX_APK_BYTES:
        raise HTTPException(413, "APK file exceeds 25 MB limit")

    job_id = str(uuid.uuid4())
    filepath = os.path.join(UPLOAD_DIR, f"{job_id}.apk")

    sha256 = hashlib.sha256(raw).hexdigest()

    # dedup check (before anything is written to disk)
    for jid, job in JOBS.items():
        if job.get("sha256") == sha256 and job.get("stage") == "complete":
            return {"job_id": jid, "deduped": True}

    with open(filepath, "wb") as f:
        f.write(raw)

    while len(JOBS) >= MAX_JOBS:
        JOBS.pop(next(iter(JOBS)))

    JOBS[job_id] = {
        "job_id": job_id,
        "filename": file.filename,
        "sha256": sha256,
        "stage": "queued",
        "submitted_at": datetime.utcnow().isoformat(),
    }

    background_tasks.add_task(run_pipeline, job_id, filepath)
    return {"job_id": job_id, "deduped": False}


@app.get("/api/status/{job_id}")
async def status(job_id: str, _key: str = Depends(require_api_key)):
    if job_id not in JOBS:
        raise HTTPException(404, "Job not found")
    job = JOBS[job_id]
    return {"job_id": job_id, "stage": job["stage"], "error": job.get("error")}


@app.get("/api/report/{job_id}")
async def report(job_id: str, _key: str = Depends(require_api_key)):
    if job_id not in JOBS:
        raise HTTPException(404, "Job not found")
    job = JOBS[job_id]
    if job["stage"] != "complete":
        raise HTTPException(409, f"Analysis not complete, current stage: {job['stage']}")
    return job


@app.get("/api/jobs")
async def list_jobs(_key: str = Depends(require_api_key)):
    return list(JOBS.values())


@app.get("/health")
async def health():
    return {"status": "ok"}
