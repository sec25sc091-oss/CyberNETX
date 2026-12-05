"""POST /api/score: per-transaction Allow / Verify / Hold decision with reasons.

Scores the sender and receiver from the trained pipeline's per-account results
(account-level, not a transaction-level model).
"""
import os
import threading

from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api", tags=["scoring"])

HOLD_AT, VERIFY_AT = 70, 40
_cache = {"key": None, "scores": {}}
_lock = threading.Lock()


class Txn(BaseModel):
    sender_id: str = Field(min_length=1)
    receiver_id: str = Field(min_length=1)
    amount: float = Field(gt=0)


def _load_scores():
    import pandas as pd

    from dataset_manager import dataset_manager
    from ml_pipeline import ml_pipeline

    path = str(dataset_manager.get_active_path())
    key = (path, os.path.getmtime(path))
    with _lock:
        if _cache["key"] != key:
            results = ml_pipeline.predict(pd.read_csv(path))
            _cache["scores"] = {r["account_id"]: r for r in results}
            _cache["key"] = key
        return _cache["scores"]


def decide(sender, receiver, amount):
    s = float((sender or {}).get("risk_score", 0))
    r = float((receiver or {}).get("risk_score", 0))
    account_risk = max(s, r)
    flags = list((sender or {}).get("flags", [])) + list((receiver or {}).get("flags", []))
    both_elevated = s >= VERIFY_AT and r >= VERIFY_AT
    confirmed_fraud = bool((sender or {}).get("confirmed_fraud") or (receiver or {}).get("confirmed_fraud"))

    # Separate transaction-level risk from static account-level risk for benign micro-transfers
    tx_risk = account_risk
    if amount <= 50 and not confirmed_fraud and not both_elevated and account_risk >= HOLD_AT:
        tx_risk = 55.0

    if tx_risk >= HOLD_AT and (both_elevated or flags):
        decision = "Hold"
    elif tx_risk >= VERIFY_AT:
        decision = "Verify"
    else:
        decision = "Allow"

    driver, drv = ("receiver", receiver) if r >= s else ("sender", sender)
    reasons = []
    if drv:
        reasons.append(f"{driver} {drv.get('account_id')} scored {drv.get('risk_score')} ({drv.get('risk_level')})")
        if drv.get("shap_explanation"):
            reasons.append(str(drv["shap_explanation"]))
    reasons += [str(f) for f in flags]
    if tx_risk < account_risk:
        reasons.append("Transaction-level micro-amount safeguard: downgraded auto-Hold to Verify.")
    if not sender or not receiver:
        reasons.append("account with no history treated as neutral")
    signal_families = []
    if tx_risk >= VERIFY_AT:
        signal_families.append("ml_behavioral_risk")
    if flags:
        signal_families.append("graph_behavioral_flags")
    if both_elevated:
        signal_families.append("bilateral_account_risk")

    return {
        "decision": decision,
        "risk_score": round(tx_risk, 2),
        "account_risk_score": round(account_risk, 2),
        "tx_risk_score": round(tx_risk, 2),
        "behavioral_score": float((drv or {}).get("ml_score", tx_risk)),
        "anomaly_score": round(min(1.0, tx_risk / 100.0), 3),
        "ring_score": float((drv or {}).get("graph_score") or 0.0),
        "signal_families": signal_families,
        "driver": driver,
        "reasons": reasons,
    }


def _apply_override(account_id: str, rec):
    try:
        from assistant_routes import get_account_override
        ov = get_account_override(account_id)
    except Exception:
        ov = None
    if not ov:
        return rec
    if ov.get("cleared"):
        return {
            "account_id": account_id,
            "risk_score": 5.0,
            "risk_level": "CLEAR",
            "flags": [],
            "shap_explanation": "Cleared by investigator disposition (FALSE_POSITIVE)",
        }
    base = dict(rec) if rec else {"account_id": account_id, "risk_score": 0.0, "risk_level": "CLEAR", "flags": []}
    base["risk_score"] = max(float(base.get("risk_score", 0.0)), float(ov.get("threat_score", 95.0)))
    base["risk_level"] = "CRITICAL" if base["risk_score"] >= 85 else "HIGH"
    flags = list(base.get("flags", []))
    flags.append(f"Live override ({ov.get('source', 'feedback')})")
    base["flags"] = flags
    return base


@router.post("/score")
def score(txn: Txn):
    scores = _load_scores()
    sender_rec = _apply_override(txn.sender_id, scores.get(txn.sender_id))
    receiver_rec = _apply_override(txn.receiver_id, scores.get(txn.receiver_id))
    out = decide(sender_rec, receiver_rec, txn.amount)
    try:
        from response_engine import response_engine
        out["graduated_response"] = response_engine.get_graduated_response(out["risk_score"])
    except Exception:
        out["graduated_response"] = None
    out["transaction"] = txn.model_dump()
    return out
