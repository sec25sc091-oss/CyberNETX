"""Scenario and regression tests for context- and role-aware /api/v1/assistant/analyze."""
import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def client():
    return TestClient(main.app)


def test_low_risk_two_signals_returns_verify_never_hold(client, monkeypatch):
    """Direct regression: risk_score ~22 with 2 signal families -> VERIFY (never HOLD, never ALLOW)."""
    import scoring

    monkeypatch.setenv("API_KEY", "scenario-key")
    client.post(
        "/api/investigate",
        headers={"X-API-Key": "scenario-key"},
        json={"source": "shieldnetx", "threat_score": 22, "indicator_type": "payee", "indicator_value": "low_sig@upi"},
    )
    monkeypatch.setattr(
        scoring,
        "_load_scores",
        lambda: {"S_LOW": {"risk_score": 22.0, "flags": ["minor_note"], "role": "NORMAL"}},
    )
    monkeypatch.setattr(
        scoring,
        "decide",
        lambda s, r, amt: {"risk_score": 22.0, "decision": "ALLOW", "reasons": ["Minor note"]},
    )

    resp = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer",
        "context_type": "standard_transfer",
        "risk_tolerance": "standard",
        "payload": {"sender_id": "S_LOW", "receiver_upi": "low_sig@upi", "amount": 300},
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["risk_score"] == 22.0
    assert len(body["signal_families"]) == 2
    assert body["decision"] == "VERIFY"
    assert "decision_delta_explanation" in body


def test_first_time_account_large_transfer_cold_start_safeguard(client, monkeypatch):
    """First-time account making a large transfer with 1 anomaly routes to VERIFY (cold-start safeguard)."""
    import scoring

    monkeypatch.setattr(
        scoring,
        "_load_scores",
        lambda: {"NEW_USER_1": {"risk_score": 68.0, "flags": [], "role": "NORMAL"}},
    )
    monkeypatch.setattr(
        scoring,
        "decide",
        lambda s, r, amt: {"risk_score": 68.0, "decision": "VERIFY", "reasons": ["Isolated amount spike"]},
    )
    resp = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer",
        "context_type": "first_time_account",
        "payload": {"sender_id": "NEW_USER_1", "receiver_id": "NEW_RECIP_2", "amount": 35000},
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"] == "VERIFY"
    assert "cold_start_safeguard" in body["context_applied"]
    assert body["risk_score"] < 68.0


def test_trusted_recipient_dampens_risk_vs_unknown_recipient(client, monkeypatch):
    """Trusted recipient receiving an unusual amount has dampened risk vs. standard/unknown."""
    import scoring

    monkeypatch.setattr(
        scoring,
        "_load_ledger_stats",
        lambda: {"baselines": {}, "known_pairs": {("SENDER_A", "TRUSTED_RECIP")}, "merchant_hubs": set()},
    )
    monkeypatch.setattr(
        scoring,
        "_load_scores",
        lambda: {"TRUSTED_RECIP": {"risk_score": 48.0, "flags": [], "role": "NORMAL"}},
    )
    monkeypatch.setattr(
        scoring,
        "decide",
        lambda s, r, amt: {"risk_score": 48.0, "decision": "VERIFY", "reasons": ["Amount deviation"]},
    )
    payload = {"sender_id": "SENDER_A", "receiver_id": "TRUSTED_RECIP", "amount": 18000}
    r_trusted = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer",
        "context_type": "known_trusted_recipient",
        "payload": payload,
    }).json()
    r_std = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer",
        "context_type": "standard_transfer",
        "payload": payload,
    }).json()
    assert r_trusted["risk_score"] < r_std["risk_score"]
    assert r_trusted["decision"] == "ALLOW"


def test_suspicious_recipient_structuring_escalates_to_hold(client, monkeypatch):
    """Suspicious recipient with structuring/ML risk (>= 2 families) escalates to HOLD."""
    import scoring

    monkeypatch.setattr(
        scoring,
        "_load_scores",
        lambda: {"SUSP_1": {"risk_score": 65.0, "flags": ["structuring"], "role": "MULE"}},
    )
    monkeypatch.setattr(
        scoring,
        "decide",
        lambda s, r, amt: {"risk_score": 65.0, "decision": "VERIFY", "reasons": ["Repeated transfers below cap"]},
    )
    resp = client.post("/api/v1/assistant/analyze", json={
        "user_role": "investigator",
        "context_type": "suspicious_recipient",
        "payload": {"sender_id": "ACC_1", "receiver_id": "SUSP_1", "amount": 49000},
    })
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["signal_families"]) >= 2
    assert body["decision"] == "HOLD"
    # Unauthenticated caller must NOT receive privileged evidence_refs
    assert "evidence_refs" not in body


def test_legitimate_merchant_hub_does_not_false_hold(client, monkeypatch):
    """Legitimate high-volume merchant receiving from unrelated buyers must NOT trigger HOLD."""
    import scoring

    monkeypatch.setattr(
        scoring,
        "_load_scores",
        lambda: {"MERCH_HUB": {"risk_score": 78.0, "flags": ["high_in_degree"], "role": "LEGIT_MERCHANT"}},
    )
    monkeypatch.setattr(
        scoring,
        "decide",
        lambda s, r, amt: {"risk_score": 78.0, "decision": "HOLD", "reasons": ["High buyer fan-in"]},
    )
    resp = client.post("/api/v1/assistant/analyze", json={
        "user_role": "merchant",
        "context_type": "merchant_transaction",
        "payload": {"sender_id": "BUYER_9", "receiver_id": "MERCH_HUB", "amount": 1200},
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"] != "HOLD"
    assert "merchant_hub_false_positive_guard" in body["context_applied"]


def test_unknown_role_and_context_rejected_422_and_privilege_separation(client, monkeypatch):
    """Unknown user_role/context_type return 422; privileged forensic refs require X-API-Key."""
    monkeypatch.setenv("API_KEY", "priv-key")
    r_bad_role = client.post("/api/v1/assistant/analyze", json={
        "user_role": "superuser_admin",
        "context_type": "standard_transfer",
        "payload": {"sender_id": "A", "receiver_id": "B", "amount": 100},
    })
    assert r_bad_role.status_code == 422

    r_bad_ctx = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer",
        "context_type": "made_up_context",
        "payload": {"sender_id": "A", "receiver_id": "B", "amount": 100},
    })
    assert r_bad_ctx.status_code == 422

    r_unauth = client.post("/api/v1/assistant/analyze", json={
        "user_role": "investigator",
        "context_type": "standard_transfer",
        "payload": {"sender_id": "ACC_4521", "receiver_id": "DEALER1", "amount": 50000},
    })
    assert r_unauth.status_code == 200
    assert "evidence_refs" not in r_unauth.json()

    r_auth = client.post(
        "/api/v1/assistant/analyze",
        headers={"X-API-Key": "priv-key"},
        json={
            "user_role": "investigator",
            "context_type": "standard_transfer",
            "payload": {"sender_id": "ACC_4521", "receiver_id": "DEALER1", "amount": 50000},
        },
    )
    assert r_auth.status_code == 200
    assert "evidence_refs" in r_auth.json()
