"""API-level tests through the real app (no Neo4j needed)."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    import main
    return TestClient(main.app)


@pytest.fixture(scope="module")
def analysis(client):
    return client.get("/ml/analyze").json()


def test_health(client):
    assert client.get("/health").status_code == 200


def test_analyze_counts_are_consistent(analysis):
    tiers = sum(analysis[k] for k in ("critical", "high", "medium", "low", "clear"))
    assert 0 < tiers <= analysis["total_accounts_analyzed"]
    assert len(analysis["results"]) == analysis["total_accounts_analyzed"]


def test_alerts_are_high_risk_and_ranked(client):
    alerts = client.get("/alerts").json()["alerts"]
    assert 0 < len(alerts) <= 4
    assert all(a["level"] in ("CRITICAL", "HIGH") for a in alerts)
    scores = [a["score"] for a in alerts]
    assert scores == sorted(scores, reverse=True)


def test_account_detail_has_explanation_and_response(client):
    body = client.get("/ml/account/DEALER1").json()
    assert body["ml_result"]["risk_score"] >= 50
    assert body["ml_result"]["shap_explanation"]
    assert body["graduated_response"]


def test_dealer_is_labelled_knowing_participant(client):
    """Regression: coordinators must never be labelled possible victims."""
    mt = client.get("/ml/account/DEALER1").json()["ml_result"]["mule_type"]
    assert mt.startswith("WILLING")


def test_unknown_account_returns_error(client):
    assert "error" in client.get("/ml/account/NO_SUCH_ACCOUNT").json()


def test_graduated_response_differs_by_risk(client):
    low = client.get("/response/10").json()
    high = client.get("/response/95").json()
    assert low != high


def test_intelligence_endpoints_respond(client):
    for path in ("/intelligence/community", "/intelligence/coordination", "/intelligence/convergence"):
        assert client.get(path).status_code == 200, path


# ── /api/score end to end ───────────────────────────────────────────
def test_score_blocks_payment_into_the_dealer(client, analysis):
    clear = next(r["account_id"] for r in analysis["results"] if r["risk_level"] == "CLEAR")
    body = client.post("/api/score", json={"sender_id": clear, "receiver_id": "DEALER1", "amount": 50000}).json()
    assert body["decision"] in ("Verify", "Hold")
    assert body["reasons"]


def test_score_allows_payment_between_clear_accounts(client, analysis):
    clear = [r["account_id"] for r in analysis["results"] if r["risk_level"] == "CLEAR"]
    if len(clear) < 2:
        pytest.skip("need two CLEAR accounts in the active dataset")
    body = client.post("/api/score", json={"sender_id": clear[0], "receiver_id": clear[1], "amount": 500}).json()
    assert body["decision"] == "Allow"


# ── security ────────────────────────────────────────────────────────
def test_cors_rejects_foreign_origin(client):
    r = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_cors_allows_the_frontend_origin(client):
    r = client.get("/health", headers={"Origin": "http://localhost:3002"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3002"
