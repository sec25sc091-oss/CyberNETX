"""Tests for v2 Assistant, Threat-Intel Bridge, Feedback, Security Headers, Verifier, SSRF, and Latency."""
import importlib.util
import os
import sys
import time
import types

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(os.path.dirname(BACKEND_DIR))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


@pytest.fixture(scope="module")
def client():
    import main
    return TestClient(main.app)


def test_security_headers_present(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"


def test_assistant_analyze_tiers_and_validation(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "test-secret-key")

    # 1. ALLOW (no elevated signals)
    r_allow = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer",
        "context_type": "payment_transfer",
        "risk_tolerance": "standard",
        "payload": {"sender_id": "NEW_CLEAN_1", "receiver_id": "NEW_CLEAN_2", "amount": 250},
    })
    assert r_allow.status_code == 200
    assert r_allow.json()["decision"] == "ALLOW"

    # 2. VERIFY (single signal family via watchlist seed on unknown payee)
    r_seed = client.post(
        "/api/investigate",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "source": "shieldnetx_sentinel",
            "threat_score": 60,
            "indicator_type": "payee",
            "indicator_value": "single_signal@upi",
        },
    )
    assert r_seed.status_code == 200
    r_verify = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer",
        "context_type": "payment_transfer",
        "risk_tolerance": "standard",
        "payload": {"sender_id": "NEW_CLEAN_1", "receiver_upi": "single_signal@upi", "amount": 500},
    })
    assert r_verify.status_code == 200
    body_v = r_verify.json()
    assert body_v["decision"] == "VERIFY"
    assert len(body_v["signal_families"]) == 1

    # 3. HOLD (>= 2 signal families: DEALER1 has ML behavioral risk + graph flags)
    r_hold = client.post("/api/v1/assistant/analyze", json={
        "user_role": "investigator",
        "context_type": "payment_transfer",
        "risk_tolerance": "standard",
        "payload": {"sender_id": "ACC_4521", "receiver_id": "DEALER1", "amount": 50000},
    })
    assert r_hold.status_code == 200
    body_h = r_hold.json()
    assert body_h["decision"] == "HOLD"
    assert len(body_h["signal_families"]) >= 2

    # 4. 422 validation error
    r_bad = client.post("/api/v1/assistant/analyze", json={
        "user_role": "",
        "context_type": "payment_transfer",
        "risk_tolerance": "invalid_mode",
    })
    assert r_bad.status_code == 422


def test_protected_routes_require_valid_api_key(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "ci-super-secret")

    # Missing or wrong key -> 401
    assert client.post("/api/investigate", json={
        "source": "shieldnetx", "threat_score": 85, "indicator_value": "bad@upi",
    }).status_code == 401
    assert client.post(
        "/api/investigate",
        headers={"X-API-Key": "wrong-key"},
        json={"source": "shieldnetx", "threat_score": 85, "indicator_value": "bad@upi"},
    ).status_code == 401
    assert client.post(
        "/api/v1/feedback",
        headers={"X-API-Key": "wrong-key"},
        json={"case_id": "C1", "account_id": "DEALER1", "disposition": "TRUE_FRAUD"},
    ).status_code == 401

    # Valid key -> 200
    inv = client.post(
        "/api/investigate",
        headers={"X-API-Key": "ci-super-secret"},
        json={"source": "shieldnetx", "threat_score": 88, "indicator_value": "phish@upi", "domain": "phish.example"},
    )
    assert inv.status_code == 200
    assert inv.json() == {"status": "seeded", "indicator": "phish@upi", "watchlist_active": True}

    fb = client.post(
        "/api/v1/feedback",
        headers={"X-API-Key": "ci-super-secret"},
        json={"case_id": "CASE-1", "account_id": "ACC_TEST_99", "disposition": "TRUE_FRAUD"},
    )
    assert fb.status_code == 200
    assert fb.json() == {"status": "recorded", "account_id": "ACC_TEST_99", "disposition": "TRUE_FRAUD"}


def test_deterministic_evidence_verifier():
    from response_engine import verify_evidence

    ledger_txs = {"TXN-101", "TXN-102"}
    ledger_accounts = {"ACC_A", "ACC_B", "DEALER1"}

    valid_pkg = {
        "account_summary": {"account_id": "DEALER1"},
        "str_report": {"subject_account": "DEALER1"},
        "chain_of_custody": {
            "subject_account": "DEALER1",
            "fund_flow_chains": [
                {"entry_point": "ACC_A", "exit_point": "DEALER1", "chain": "ACC_A → ACC_B → DEALER1"}
            ],
        },
        "cited_transactions": [
            {"tx_id": "TXN-101", "sender_id": "ACC_A", "receiver_id": "ACC_B"},
            {"tx_id": "TXN-102", "sender_id": "ACC_B", "receiver_id": "DEALER1"},
        ],
    }
    res_ok = verify_evidence(valid_pkg, ledger_txs, ledger_accounts)
    assert res_ok["verified"] is True
    assert res_ok["checked_citations"] > 0
    assert res_ok["mismatches"] == []

    # Tamper tx_id and account_id -> 100% caught
    tampered_pkg = {
        "account_summary": {"account_id": "FAKE_ACCT_999"},
        "cited_transactions": [{"tx_id": "TXN-FAKE-000", "sender_id": "ACC_A", "receiver_id": "DEALER1"}],
    }
    res_bad = verify_evidence(tampered_pkg, ledger_txs, ledger_accounts)
    assert res_bad["verified"] is False
    bad_vals = {m["value"] for m in res_bad["mismatches"]}
    assert bad_vals == {"FAKE_ACCT_999", "TXN-FAKE-000"}


def test_ssrf_guard_blocks_private_and_allows_public(monkeypatch):
    # Stub playwright so sandbox.py can be imported in backend-only CI
    pw_mod = types.ModuleType("playwright")
    pw_async = types.ModuleType("playwright.async_api")
    pw_async.async_playwright = None
    pw_async.TimeoutError = TimeoutError
    monkeypatch.setitem(sys.modules, "playwright", pw_mod)
    monkeypatch.setitem(sys.modules, "playwright.async_api", pw_async)

    sandbox_path = os.path.join(REPO_ROOT, "shieldnetx", "sentinel-backend", "sandbox.py")
    spec = importlib.util.spec_from_file_location("sentinel_sandbox", sandbox_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    for unsafe in (
        "http://127.0.0.1:8080/admin",
        "http://localhost/health",
        "http://10.0.0.1/",
        "http://172.16.0.5/",
        "http://192.168.1.10/",
        "http://169.254.169.254/latest/meta-data/",
        "file:///etc/passwd",
        "ftp://example.com/a",
    ):
        assert mod.is_safe_public_url(unsafe) is False, unsafe

    assert mod.is_safe_public_url("https://example.com/login") is True


def test_score_latency_under_50ms(client):
    payload = {"sender_id": "ACC_4521", "receiver_id": "DEALER1", "amount": 15000}
    # Warmup cache
    assert client.post("/api/score", json=payload).status_code == 200

    t0 = time.perf_counter()
    for _ in range(50):
        r = client.post("/api/score", json=payload)
        assert r.status_code == 200
    avg_ms = ((time.perf_counter() - t0) / 50.0) * 1000.0
    assert avg_ms < 50.0, f"Average /api/score latency {avg_ms:.2f} ms >= 50 ms"


def test_live_evidence_endpoint_includes_verification(client):
    r = client.get("/evidence/DEALER1")
    assert r.status_code == 200
    body = r.json()
    assert body["verification"]["verified"] is True
    assert body["verification"]["checked_citations"] > 0


def test_shieldnetx_guardian_accepts_keyword_args():
    guardian_path = os.path.join(REPO_ROOT, "shieldnetx", "sentinel-backend", "guardian.py")
    spec = importlib.util.spec_from_file_location("sentinel_guardian", guardian_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.GuardianAlert().send_alert(
        guardian_number="+919999999999",
        threat_score=88,
        url="https://example.com",
        threat_type="phishing",
    ) is True
