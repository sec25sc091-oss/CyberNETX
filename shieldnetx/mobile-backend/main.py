"""
ShieldNetX Backend — fresh rebuild (rule-based, 11 signals, no ML model).

Run locally:
    uvicorn main:app --host 0.0.0.0 --port 8006 --env-file .env

Deploy on Render:
    Start command -> uvicorn main:app --host 0.0.0.0 --port $PORT
"""

import os
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from signals import SIGNAL_FUNCTIONS, SIGNAL_WEIGHTS
from apk_router import router as apk_router
from db import init_db

app = FastAPI(
    title="ShieldNetX Backend",
    version="2.3.0",
    description="Rule-based phishing URL scanner + GenAI APK risk analysis with scan history.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://localhost:3002").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(apk_router)


@app.on_event("startup")
def on_startup():
    init_db()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class ScanRequest(BaseModel):
    url: str = Field(..., description="The URL to scan, e.g. https://example.com/login")


class SignalResult(BaseModel):
    name: str
    score: float | None  # null means this signal couldn't be evaluated
    triggered: bool
    reason: str
    weight: float


class ScanResponse(BaseModel):
    url: str
    threat_score: float
    verdict: str
    signals: list[SignalResult]
    scanned_at: str


# ---------------------------------------------------------------------------
# Verdict thresholds
# ---------------------------------------------------------------------------

def verdict_for(score: float) -> str:
    if score >= 65:
        return "DANGEROUS"
    if score >= 30:
        return "SUSPICIOUS"
    return "SAFE"


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/")
def root():
    return {"status": "ok", "service": "ShieldNetX Backend", "version": "2.3.0"}


@app.get("/health")
def health():
    return {"status": "healthy", "time": datetime.now(timezone.utc).isoformat()}


@app.post("/scan", response_model=ScanResponse)
def scan_url(payload: ScanRequest):
    url = payload.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL must not be empty")
    if not url.startswith(("http://", "https://")):
        url = "http://" + url

    results: list[SignalResult] = []
    weighted_sum = 0.0
    active_weight = 0.0  # sum of weights for signals that actually produced a score

    for name, weight in SIGNAL_WEIGHTS.items():
        func = SIGNAL_FUNCTIONS[name]
        try:
            score, triggered, reason = func(url)
        except Exception as e:
            score, triggered, reason = None, False, f"Signal error: {e}"

        results.append(SignalResult(
            name=name, score=score, triggered=triggered, reason=reason, weight=weight,
        ))

        if score is not None:
            weighted_sum += score * weight
            active_weight += weight

    # Renormalize over only the signals that returned real data, so an
    # unreachable site (timeouts abstaining) doesn't dilute the score
    # toward "safe" just because several signals couldn't run — and so
    # repeat scans of the same URL give the same result regardless of
    # which network calls happen to succeed that time.
    if active_weight > 0:
        total_score = round(min((weighted_sum / active_weight), 100.0), 2)
    else:
        total_score = 0.0

    # Brand impersonation + any other phishing signal = escalate
    _hit = {r.name for r in results if r.triggered}
    if "typosquat_homograph" in _hit and _hit & {"suspicious_keywords", "ssl_validity", "server_infrastructure"}:
        total_score = max(total_score, 70.0)

    return ScanResponse(
        url=url,
        threat_score=total_score,
        verdict=verdict_for(total_score),
        signals=results,
        scanned_at=datetime.now(timezone.utc).isoformat(),
    )


# ---------------------------------------------------------------------------
# Guardian SMS (Twilio) — used by the Android app's Weekly Guardian Digest
# and instant guardian alerts.
#
# Env vars (put them in .env, never in code):
#   TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER
# Twilio trial accounts can only text numbers verified in the Twilio console.
# ---------------------------------------------------------------------------

class GuardianDigestRequest(BaseModel):
    guardian_phone: str
    guardian_name: str = ""
    total_scanned: int = 0
    total_blocked: int = 0
    total_safe: int = 0
    top_blocked_domain: str = ""
    period_days: int = 7


class GuardianAlertRequest(BaseModel):
    blocked_url: str
    threat_score: float = 0
    guardian_phone: str


def _normalize_phone(raw: str) -> str:
    """Accepts '+919876543210', '919876543210' or a bare 10-digit Indian number."""
    digits = re.sub(r"[^\d+]", "", raw or "")
    if digits.startswith("+"):
        num = digits
    elif len(digits) == 10:
        num = "+91" + digits
    elif len(digits) == 12 and digits.startswith("91"):
        num = "+" + digits
    else:
        num = "+" + digits
    if not re.fullmatch(r"\+\d{8,15}", num):
        raise HTTPException(status_code=400, detail="Invalid guardian phone number")
    return num


def _send_sms(to: str, body: str) -> None:
    sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    sender = os.environ.get("TWILIO_FROM_NUMBER", "").strip()
    if not (sid and token and sender):
        raise HTTPException(status_code=503, detail="SMS is not configured on this server")
    try:
        resp = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            auth=(sid, token),
            data={"To": to, "From": sender, "Body": body},
            timeout=15,
        )
    except requests.exceptions.RequestException:
        raise HTTPException(status_code=502, detail="Could not reach the SMS provider")
    if resp.status_code >= 400:
        try:
            detail = resp.json().get("message", "SMS provider error")
        except ValueError:
            detail = "SMS provider error"
        raise HTTPException(status_code=502, detail=f"SMS failed: {detail}"[:200])


def _domain_of(url: str) -> str:
    host = urlparse(url if "://" in url else "http://" + url).hostname or url
    return host[:60]


@app.post("/guardian-digest")
def guardian_digest(payload: GuardianDigestRequest):
    to = _normalize_phone(payload.guardian_phone)
    name = payload.guardian_name.strip()
    greeting = f"Hi {name}, " if name else ""
    top = f" Most blocked: {payload.top_blocked_domain[:60]}." if payload.top_blocked_domain else ""
    body = (
        f"{greeting}ShieldNetX weekly digest ({payload.period_days} days): "
        f"{payload.total_scanned} links scanned, {payload.total_blocked} blocked, "
        f"{payload.total_safe} safe.{top}"
    )
    _send_sms(to, body)
    return {"status": "sent"}


@app.post("/guardian-alert")
def guardian_alert(payload: GuardianAlertRequest):
    to = _normalize_phone(payload.guardian_phone)
    body = (
        f"ShieldNetX alert: a dangerous link was blocked "
        f"(domain: {_domain_of(payload.blocked_url)}, threat score {round(payload.threat_score)}/100)."
    )
    _send_sms(to, body)
    return {"status": "sent"}