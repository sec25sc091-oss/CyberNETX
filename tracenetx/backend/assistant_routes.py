"""V2 Assistant, Threat-Intel Bridge, and Investigator Feedback routes.

Uses thread-safe in-memory watchlist and disposition stores so tests and
deployments work with zero external Redis/Neo4j dependency.
"""
import os
import secrets
import threading
import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(tags=["v2-assistant-security"])

_STATE_LOCK = threading.Lock()
_WATCHLIST: dict[str, dict[str, Any]] = {}
_CLEARED: set[str] = set()
_DISPOSITIONS: list[dict[str, Any]] = []


def get_account_override(account_id: str) -> dict[str, Any] | None:
    """Return live watchlist/feedback override for an account if present."""
    with _STATE_LOCK:
        if account_id in _CLEARED:
            return {"cleared": True}
        entry = _WATCHLIST.get(account_id)
        return dict(entry) if entry else None


def _expected_api_key() -> str:
    return os.environ.get("API_KEY") or os.environ.get("TRACENETX_API_KEY") or ""


def require_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> str:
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
    domain: str | None = None
    ip: str | None = None


class FeedbackRequest(BaseModel):
    case_id: str = Field(min_length=1)
    account_id: str = Field(min_length=1)
    disposition: Literal["TRUE_FRAUD", "FALSE_POSITIVE", "ESCALATE"]


def _apply_context_policy(
    context_type: str,
    risk_score: float,
    amount: float,
    signal_families: list[str],
    hold_threshold: float,
    verify_threshold: float,
    sender_rec: dict[str, Any] | None,
    receiver_rec: dict[str, Any] | None,
    wl_hit: dict[str, Any] | None,
    rationale: list[str],
) -> tuple[float, float, float, list[str]]:
    """Apply context_type-specific risk adjustments, thresholds, and signal families."""
    ctx = context_type.strip().lower()
    applied: list[str] = []

    if ctx == "first_time_account":
        applied.append("cold_start_safeguard")
        if len(signal_families) <= 1 and not wl_hit:
            risk_score = max(0.0, risk_score * 0.72)
            rationale.append("Cold-start safeguard: isolated Z-score spike dampened; requires >=2 corroborated families for HOLD.")
    elif ctx == "high_value_transfer":
        applied.append("high_value_threshold_tightening")
        verify_threshold = max(15.0, verify_threshold - 15.0)
        hold_threshold = max(55.0, hold_threshold - 10.0)
        if amount >= 25000:
            applied.append("high_value_amount_escalation")
            risk_score = min(100.0, risk_score + 18.0)
            rationale.append(f"High-value transfer safeguard triggered for amount {amount:.2f}.")
    elif ctx == "known_trusted_recipient":
        if wl_hit or len(signal_families) >= 2:
            applied.append("trusted_relationship_overridden_by_risk_signals")
            rationale.append("Trusted-recipient dampening bypassed due to active watchlist or multi-family risk signals.")
        else:
            applied.append("trusted_relationship_dampening")
            risk_score = max(0.0, risk_score * 0.55 - 8.0)
            verify_threshold += 12.0
            hold_threshold += 10.0
            rationale.append("Established trusted-recipient relationship reduced baseline friction.")
    elif ctx == "suspicious_recipient":
        applied.append("suspicious_recipient_escalation")
        signal_families.append("suspicious_recipient")
        risk_score = min(100.0, max(risk_score, 45.0) + 25.0)
        rationale.append("Recipient flagged under suspicious_recipient context; elevated risk and added signal family.")
    elif ctx == "merchant_transaction":
        applied.append("merchant_hub_evaluation")
        rec_flags = set((receiver_rec or {}).get("flags") or [])
        rec_role = str((receiver_rec or {}).get("role", "") or "").lower()
        shell_indicators = {"shell", "fake_merchant", "mule", "structuring", "layering"}
        if rec_flags & shell_indicators or "shell" in rec_role or "mule" in rec_role:
            applied.append("merchant_shell_entity_alert")
            signal_families.append("merchant_shell_risk")
            risk_score = min(100.0, risk_score + 12.0)
            rationale.append("Merchant evaluation detected shell/mule structural flags.")
        else:
            risk_score = max(0.0, risk_score * 0.85)
            rationale.append("Merchant super-node hub awareness applied without shell-entity indicators.")

    return round(risk_score, 2), hold_threshold, verify_threshold, applied


def _tailor_recommended_action(decision: str, user_role: str) -> str:
    """Return role-tailored guidance for retail_customer, investigator/compliance_officer, or merchant."""
    role = user_role.strip().lower()
    if role == "retail_customer":
        if decision == "HOLD":
            return (
                "Warning: Stop this payment immediately — multiple fraud signals matched. "
                "Do not share OTPs or screen-sharing codes; verify the recipient through a trusted phone number."
            )
        if decision == "VERIFY":
            return (
                "Step-up MFA required: complete OTP or biometric verification and double-check "
                "the recipient name before approving this transfer."
            )
        return "Payment looks normal. Proceed with standard account notifications enabled."

    if role in {"investigator", "compliance_officer"}:
        if decision == "HOLD":
            return (
                "HOLD payment: trace full upstream/downstream fund chain, verify STR/FIR evidence "
                "against the transaction ledger, and record formal analyst disposition."
            )
        if decision == "VERIFY":
            return (
                "Escalate to step-up verification: inspect graph trail, STR/FIR matches, "
                "and counterparty history before clearing."
            )
        return "Low risk: allow under standard compliance monitoring and audit logging."

    if role == "merchant":
        if decision == "HOLD":
            return (
                "Pause merchant settlement and hold disbursement; review buyer/counterparty "
                "chargeback and shell-entity indicators."
            )
        if decision == "VERIFY":
            return "Require step-up buyer/OTP verification prior to order fulfillment or payout."
        return "Proceed with standard merchant settlement."

    if decision == "HOLD":
        return "Block payment and escalate to human fraud investigator (human approval required for freeze)."
    if decision == "VERIFY":
        return "Trigger step-up verification (OTP / biometric / payee confirmation) before proceeding."
    return "Proceed with standard monitoring."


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

    hold_threshold = 65.0 if req.risk_tolerance == "strict" else (85.0 if req.risk_tolerance == "relaxed" else 75.0)
    verify_threshold = 30.0 if req.risk_tolerance == "strict" else (50.0 if req.risk_tolerance == "relaxed" else 40.0)
    rationale = list(base.get("reasons", []))

    risk_score, hold_threshold, verify_threshold, context_applied = _apply_context_policy(
        req.context_type,
        risk_score,
        amount,
        signal_families,
        hold_threshold,
        verify_threshold,
        sender_rec,
        receiver_rec,
        wl_hit,
        rationale,
    )

    signal_families = list(dict.fromkeys(signal_families))

    if len(signal_families) >= 2 or risk_score >= hold_threshold and len(signal_families) >= 2:
        decision = "HOLD"
    elif risk_score >= verify_threshold or len(signal_families) == 1:
        decision = "VERIFY"
    else:
        decision = "ALLOW"

    recommended_action = _tailor_recommended_action(decision, req.user_role)

    if wl_hit:
        rationale.append(f"Matched active ShieldNetX watchlist indicator ({wl_hit.get('source', 'shieldnetx')}).")
    if not rationale:
        rationale.append("No elevated risk signals detected in active dataset or watchlist.")

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "decision": decision,
        "risk_score": round(risk_score, 2),
        "signal_families": signal_families,
        "context_applied": context_applied,
        "user_role": req.user_role,
        "context_type": req.context_type,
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
