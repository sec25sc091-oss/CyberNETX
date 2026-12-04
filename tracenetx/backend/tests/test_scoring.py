import os
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scoring  # noqa: E402

SCORES = {
    "GOOD1": {"account_id": "GOOD1", "risk_score": 5, "risk_level": "CLEAR", "flags": []},
    "GOOD2": {"account_id": "GOOD2", "risk_score": 8, "risk_level": "CLEAR", "flags": []},
    "MID": {"account_id": "MID", "risk_score": 55, "risk_level": "MEDIUM", "flags": []},
    "MULE": {"account_id": "MULE", "risk_score": 92, "risk_level": "CRITICAL",
             "flags": ["rapid pass-through"], "shap_explanation": "high pass-through ratio"},
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(scoring, "_load_scores", lambda: SCORES)
    app = FastAPI()
    app.include_router(scoring.router)
    return TestClient(app)


def _post(c, s, r, amt=1000):
    return c.post("/api/score", json={"sender_id": s, "receiver_id": r, "amount": amt})


def test_legitimate_payment_is_allowed(client):
    assert _post(client, "GOOD1", "GOOD2").json()["decision"] == "Allow"


def test_payment_to_flagged_mule_is_held(client):
    body = _post(client, "GOOD1", "MULE").json()
    assert body["decision"] == "Hold" and body["driver"] == "receiver"


def test_medium_risk_triggers_verify(client):
    assert _post(client, "GOOD1", "MID").json()["decision"] == "Verify"


def test_reasons_explain_the_decision(client):
    reasons = _post(client, "GOOD1", "MULE").json()["reasons"]
    assert any("rapid pass-through" in r for r in reasons)


def test_unknown_accounts_are_neutral_not_blocked(client):
    body = _post(client, "NEW1", "NEW2").json()
    assert body["decision"] == "Allow"
    assert any("no history" in r for r in body["reasons"])


@pytest.mark.parametrize("amt", [0, -5])
def test_invalid_amount_rejected(client, amt):
    assert _post(client, "GOOD1", "GOOD2", amt).status_code == 422


def test_missing_field_rejected(client):
    assert client.post("/api/score", json={"sender_id": "GOOD1"}).status_code == 422


def test_high_score_without_corroboration_only_verifies():
    d = scoring.decide({"risk_score": 80, "flags": []}, {"risk_score": 3, "flags": []}, 100)
    assert d["decision"] == "Verify"
