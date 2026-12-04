"""V2 Assistant, Threat-Intel Bridge, and Investigator Feedback routes.

Uses thread-safe in-memory watchlist and disposition stores so tests and
deployments work with zero external Redis/Neo4j dependency.
"""
import os
import secrets
import threading
import time
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(tags=["v2-assistant-security"])

_STATE_LOCK = threading.Lock()
_WATCHLIST: dict[str, dict[str, Any]] = {}
_CLEARED: set[str] = set()
_DISPOSITIONS: list[dict[str, Any]] = []


def get_account_override(account_id: str) -> Optional[dict[str, Any]]:
    """Return live watchlist/feedback override for an account if present."""
    with _STATE_LOCK:
        if account_id in _CLEARED:
            return {"cleared": True}
        entry = _WATCHLIST.get(account_id)
        return dict(entry) if entry else None


def _expected_api_key() -> str:
    return os.environ.get("API_KEY") or os.environ.get("TRACENETX_API_KEY") or ""


def require_api_key(x_api_key: Optional[str] = Header(default=None, alias="X-API-Key")) -> str:
    """Fail-closed constant-time X-API-Key validation."""
    expected = _expected_api_key()
    if not expected or not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")
    return x_api_key


class AssistantAnalyzeRequest(BaseModel):
    user_role: str = Field(min_length=1)
    context_type: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)
    risk_tolerance: Literal["strict", "standard", "relaxed"] = "standard"


class InvestigateRequest(BaseModel):
    source: str = Field(min_length=1)
    threat_score: float = Field(ge=0, le=100)
    indicator_type: str = "payee"
    indicator_value: str = Field(min_length=1)
    domain: Optional[str] = None
    ip: Optional[str] = None


class FeedbackRequest(BaseModel):
    case_id: str = Field(min_length=1)
    account_id: str = Field(min_length=1)
    disposition: Literal["TRUE_FRAUD", "FALSE_POSITIVE", "ESCALATE"]


@router.post("/api/v1/assistant/analyze")
def assistant_analyze(req: AssistantAnalyzeRequest):
    """Context-aware dynamic fraud assistant with >=2 signal-family HOLD policy."""
    t0 = time.perf_counter()
    from scoring import _load_scores, decide

    scores = _load_scores()
    sender_id = str(req.payload.get("sender_id", "") or "")
    receiver_id = str(req.payload.get("receiver_id", "") or req.payload.get("account_id", "") or "")
    receiver_upi = str(req.payload.get("receiver_upi", "") or "")
    amount = float(req.payload.get("amount", 100.0) or 100.0)

    sender_rec = scores.get(sender_id)
    receiver_rec = scores.get(receiver_id)
    base = decide(sender_rec, receiver_rec, amount)

    risk_score = float(base["risk_score"])
    signal_families: list[str] = []

    if risk_score >= 40:
        signal_families.append("ml_behavioral_risk")
    if base.get("reasons") and (
        (sender_rec and sender_rec.get("flags")) or (receiver_rec and receiver_rec.get("flags"))
    ):
        signal_families.append("graph_behavioral_flags")
    if sender_rec and float(sender_rec.get("risk_score", 0)) >= 40 and receiver_rec and float(receiver_rec.get("risk_score", 0)) >= 40:
        signal_families.append("bilateral_account_risk")

    with _STATE_LOCK:
        wl_hit = (
            _WATCHLIST.get(receiver_id)
            or _WATCHLIST.get(receiver_upi)
            or _WATCHLIST.get(str(req.payload.get("domain", "") or ""))
            or _WATCHLIST.get(str(req.payload.get("ip", "") or ""))
        )
    if wl_hit:
        signal_families.append("shieldnetx_watchlist")
        risk_score = max(risk_score, float(wl_hit.get("threat_score", 75)))

    signal_families = list(dict.fromkeys(signal_families))
    hold_threshold = 65 if req.risk_tolerance == "strict" else (85 if req.risk_tolerance == "relaxed" else 75)
    verify_threshold = 30 if req.risk_tolerance == "strict" else (50 if req.risk_tolerance == "relaxed" else 40)

    if risk_score >= hold_threshold and len(signal_families) >= 2:
        decision = "HOLD"
        recommended_action = "Block payment and escalate to human fraud investigator (human approval required for freeze)."
    elif risk_score >= verify_threshold or len(signal_families) == 1:
        decision = "VERIFY"
        recommended_action = "Trigger step-up verification (OTP / biometric / payee confirmation) before proceeding."
    else:
        decision = "ALLOW"
        recommended_action = "Proceed with standard monitoring."

    rationale = list(base.get("reasons", []))
    if wl_hit:
        rationale.append(f"Matched active ShieldNetX watchlist indicator ({wl_hit.get('source', 'shieldnetx')}).")
    if not rationale:
        rationale.append("No elevated risk signals detected in active dataset or watchlist.")

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "decision": decision,
        "risk_score": round(risk_score, 2),
        "signal_families": signal_families,
        "rationale": rationale,
        "recommended_action": recommended_action,
        "latency_ms": latency_ms,
    }


@router.post("/api/investigate")
def investigate_seed(req: InvestigateRequest, _key: str = Depends(require_api_key)):
    """Seed Threat-Intel payee/indicator into in-memory watchlist."""
    entry = {
        "source": req.source,
        "threat_score": req.threat_score,
        "indicator_type": req.indicator_type,
        "indicator": req.indicator_value,
        "domain": req.domain,
        "ip": req.ip,
    }
    with _STATE_LOCK:
        _WATCHLIST[req.indicator_value] = entry
        if req.domain:
            _WATCHLIST[req.domain] = entry
        if req.ip:
            _WATCHLIST[req.ip] = entry
    return {
        "status": "seeded",
        "indicator": req.indicator_value,
        "watchlist_active": True,
    }


@router.post("/api/v1/feedback")
def record_feedback(req: FeedbackRequest, _key: str = Depends(require_api_key)):
    """Record investigator disposition and update in-memory watchlist."""
    record = req.model_dump()
    with _STATE_LOCK:
        _DISPOSITIONS.append(record)
        if req.disposition == "TRUE_FRAUD":
            _CLEARED.discard(req.account_id)
            _WATCHLIST[req.account_id] = {
                "source": "investigator_feedback",
                "threat_score": 95.0,
                "indicator_type": "account_id",
                "indicator": req.account_id,
                "confirmed_fraud": True,
            }
        elif req.disposition == "FALSE_POSITIVE":
            _WATCHLIST.pop(req.account_id, None)
            _CLEARED.add(req.account_id)
    return {
        "status": "recorded",
        "account_id": req.account_id,
        "disposition": req.disposition,
    }
