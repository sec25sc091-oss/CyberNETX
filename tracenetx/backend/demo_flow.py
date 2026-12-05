"""Single-command reproducible 6-step end-to-end TraceNetX demo (zero external services required).

Run:
    cd tracenetx/backend
    python demo_flow.py
"""
import json
import os

from fastapi.testclient import TestClient

os.environ.setdefault("RATE_LIMIT_PER_MIN", "10000")
os.environ.setdefault("API_KEY", "demo-local-key")

import main  # noqa: E402


def run_demo() -> None:
    """Execute and print the 6-step TraceNetX fraud detection & forensic walkthrough."""
    client = TestClient(main.app)

    print("=== STEP 1: Suspicious Payment Enters POST /api/score ===")
    score_resp = client.post(
        "/api/score",
        json={"sender_id": "ACC_4521", "receiver_id": "DEALER1", "amount": 50000},
    )
    score_resp.raise_for_status()
    score_data = score_resp.json()
    print(json.dumps({
        "decision": score_data["decision"],
        "risk_score": score_data["risk_score"],
        "signal_families": score_data["signal_families"],
        "latency_ms": score_data.get("latency_ms"),
    }, indent=2))

    print("\n=== STEP 2: Behavioral Analysis & Anomaly Score Trigger ===")
    print(json.dumps({
        "behavioral_score": score_data["behavioral_score"],
        "anomaly_score": score_data["anomaly_score"],
        "ring_score": score_data["ring_score"],
    }, indent=2))

    print("\n=== STEP 3: Connected Graph Traces Multi-Hop Mule Chain (GET /intelligence/reverse-chain/DEALER1) ===")
    chain_resp = client.get("/intelligence/reverse-chain/DEALER1")
    chain_resp.raise_for_status()
    chain_data = chain_resp.json()
    reverse_chains = chain_data.get("reverse_chains", [])
    print(json.dumps({
        "target": chain_data.get("target", chain_data.get("target_account", "DEALER1")),
        "bounds": chain_data.get("bounds"),
        "chains_found": len(reverse_chains),
        "sample_chain": reverse_chains[0] if reverse_chains else None,
    }, indent=2))

    print("\n=== STEP 4: Explainable Reasons (TreeSHAP / Behavioral Drivers) ===")
    ml_resp = client.get("/ml/account/DEALER1")
    ml_resp.raise_for_status()
    ml_data = ml_resp.json().get("ml_result", {})
    print(json.dumps({
        "account_id": "DEALER1",
        "mule_type": ml_data.get("mule_type"),
        "reasons": score_data.get("reasons", []),
        "shap_explanation": ml_data.get("shap_explanation"),
    }, indent=2))

    print("\n=== STEP 5: Deterministic Evidence Verifier (GET /evidence/DEALER1) ===")
    ev_resp = client.get("/evidence/DEALER1", headers={"X-API-Key": os.environ["API_KEY"]})
    ev_resp.raise_for_status()
    ev_data = ev_resp.json()
    print(json.dumps({
        "subject_account": ev_data.get("account_summary", {}).get("account_id", "DEALER1"),
        "verification": ev_data.get("verification"),
    }, indent=2))

    print("\n=== STEP 6: Context-Aware Assistant (ALLOW vs. VERIFY vs. HOLD) ===")
    r_allow = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer",
        "context_type": "known_trusted_recipient",
        "payload": {"sender_id": "NEW_CLEAN_1", "receiver_id": "NEW_CLEAN_2", "amount": 250},
    }).json()
    r_verify = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer",
        "context_type": "suspicious_recipient",
        "payload": {"sender_id": "NEW_CLEAN_1", "receiver_id": "NEW_CLEAN_2", "amount": 500},
    }).json()
    r_hold = client.post("/api/v1/assistant/analyze", json={
        "user_role": "investigator",
        "context_type": "standard_transfer",
        "payload": {"sender_id": "ACC_4521", "receiver_id": "DEALER1", "amount": 50000},
    }).json()
    print(json.dumps({
        "ALLOW": {"decision": r_allow["decision"], "risk_score": r_allow["risk_score"], "action": r_allow["recommended_action"]},
        "VERIFY": {"decision": r_verify["decision"], "risk_score": r_verify["risk_score"], "signals": r_verify["signal_families"], "action": r_verify["recommended_action"]},
        "HOLD": {"decision": r_hold["decision"], "risk_score": r_hold["risk_score"], "signals": r_hold["signal_families"], "action": r_hold["recommended_action"]},
    }, indent=2))


if __name__ == "__main__":
    run_demo()
