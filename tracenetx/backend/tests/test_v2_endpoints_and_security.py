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
        "context_type": "standard_transfer",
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
        "context_type": "standard_transfer",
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
        "context_type": "standard_transfer",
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
        "context_type": "standard_transfer",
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

    monkeypatch.setattr(mod.socket, "getaddrinfo", lambda h, p: [(2, 1, 6, "", ("93.184.216.34", 0))])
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


def test_live_evidence_endpoint_includes_verification(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "ev-key")
    r = client.get("/evidence/DEALER1", headers={"X-API-Key": "ev-key"})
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


def test_csp_header_present(client):
    r = client.get("/health")
    assert r.headers.get("content-security-policy") == "default-src 'self'"


def test_feedback_updates_live_score_decision(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "ci-secret")
    acct = "FEEDBACK_LIVE_ACCT"
    assert client.post("/api/score", json={"sender_id": "NEW_X", "receiver_id": acct, "amount": 500}).json()["decision"] == "Allow"

    r_fraud = client.post(
        "/api/v1/feedback",
        headers={"X-API-Key": "ci-secret"},
        json={"case_id": "CASE-LIVE", "account_id": acct, "disposition": "TRUE_FRAUD"},
    )
    assert r_fraud.status_code == 200
    assert client.post("/api/score", json={"sender_id": "NEW_X", "receiver_id": acct, "amount": 500}).json()["decision"] == "Hold"

    r_fp = client.post(
        "/api/v1/feedback",
        headers={"X-API-Key": "ci-secret"},
        json={"case_id": "CASE-LIVE", "account_id": acct, "disposition": "FALSE_POSITIVE"},
    )
    assert r_fp.status_code == 200
    assert client.post("/api/score", json={"sender_id": "NEW_X", "receiver_id": acct, "amount": 500}).json()["decision"] == "Allow"


def test_upload_security_auth_and_extension(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "ci-secret")
    assert client.post("/dataset/upload", files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")}).status_code == 401
    r_bad_ext = client.post(
        "/dataset/upload",
        headers={"X-API-Key": "ci-secret"},
        files={"file": ("evil.txt", b"hello", "text/plain")},
    )
    assert r_bad_ext.status_code == 400
    assert client.post(
        "/complaints/upload",
        headers={"X-API-Key": "ci-secret"},
        files={"file": ("bad.txt", b"hello", "text/plain")},
    ).status_code == 400


def test_malware_sandbox_ssrf_guard(monkeypatch):
    ms_path = os.path.join(REPO_ROOT, "shieldnetx", "malware-sandbox", "backend", "main.py")
    spec = importlib.util.spec_from_file_location("malware_sandbox_main", ms_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.is_safe_public_url("http://127.0.0.1:8001/health") is False
    assert mod.is_safe_public_url("http://169.254.169.254/latest/meta-data/") is False
    monkeypatch.setattr(mod.socket, "getaddrinfo", lambda h, p: [(2, 1, 6, "", ("93.184.216.34", 0))])
    assert mod.is_safe_public_url("https://example.com/") is True


def test_scam_detection_and_risk_modules(client):
    r_scam = client.post("/scam/analyze", json={
        "transcript": "This is CBI cyber crime. Your Aadhaar is linked to money laundering. Transfer money to safe account immediately for digital arrest clearance.",
        "caller_number": "+919999999999",
        "duration_minutes": 15,
        "claimed_authority": "CBI",
    })
    assert r_scam.status_code == 200
    assert r_scam.json()["risk_score"] > 0

    import risk
    res = risk.calculate_risk("DEALER1")
    assert res["score"] >= 0


def test_fail_closed_auth_and_permissions_policy(client, monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("TRACENETX_API_KEY", raising=False)
    assert client.post(
        "/api/investigate",
        headers={"X-API-Key": "dev-tracenetx-key"},
        json={"source": "shieldnetx", "threat_score": 85, "indicator_value": "bad@upi"},
    ).status_code == 401
    assert client.post("/complaints/upload", files={"file": ("c.csv", b"a,b\n1,2\n", "text/csv")}).status_code == 401
    assert client.post("/complaints/reset").status_code == 401

    r = client.get("/health")
    assert r.headers.get("permissions-policy") == "geolocation=(), microphone=(), camera=()"


def test_rate_limit_returns_429(client, monkeypatch):
    import main
    main._RATE_BUCKETS.clear()
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "3")
    monkeypatch.delenv("DISABLE_RATE_LIMIT", raising=False)
    try:
        for _ in range(3):
            assert client.get("/health").status_code == 200
        r429 = client.get("/health")
        assert r429.status_code == 429
        assert r429.headers.get("retry-after") == "60"
    finally:
        main._RATE_BUCKETS.clear()


def test_ipv6_and_zero_ssrf_blocked(monkeypatch):
    pw_mod = types.ModuleType("playwright")
    pw_async = types.ModuleType("playwright.async_api")
    pw_async.async_playwright = None
    pw_async.TimeoutError = TimeoutError
    monkeypatch.setitem(sys.modules, "playwright", pw_mod)
    monkeypatch.setitem(sys.modules, "playwright.async_api", pw_async)

    sandbox_path = os.path.join(REPO_ROOT, "shieldnetx", "sentinel-backend", "sandbox.py")
    spec = importlib.util.spec_from_file_location("sentinel_sandbox_v6", sandbox_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    for bad in ("http://[::1]:8000/", "http://[fe80::1]/", "http://[fc00::1]/", "http://0.0.0.0:8001/"):
        assert mod.is_safe_public_url(bad) is False, bad


def test_oversized_upload_returns_413(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "ci-secret")
    big = b"a,b\n" + (b"1,2\n" * (1_400_000))  # > 5 MB
    r = client.post(
        "/dataset/upload",
        headers={"X-API-Key": "ci-secret"},
        files={"file": ("big.csv", big, "text/csv")},
    )
    assert r.status_code == 413


def test_networkx_fallback_and_bounded_fraudar(client):
    import graph
    from graph_intelligence import graph_intel

    g_data = graph.get_graph_data()
    assert g_data["nodes"] and g_data["edges"]
    acc = graph.get_account_details("DEALER1")
    assert acc["total_incoming"] > 0

    comm = graph_intel.community_detection()
    assert comm["clusters"] and "fraudar_score" in comm["clusters"][0]

    rev = graph_intel.reverse_chain_analysis("DEALER1")
    assert rev["bounds"]["max_hops"] == 4
    assert rev["bounds"]["window_minutes"] == 60
    assert rev["bounds"]["amount_tolerance"] == 0.15
    assert rev["bounds"]["max_intermediate_degree"] == 30

    sc = client.post("/api/score", json={"sender_id": "ACC_4521", "receiver_id": "DEALER1", "amount": 5000}).json()
    for key in ("behavioral_score", "anomaly_score", "ring_score", "signal_families"):
        assert key in sc


def test_assistant_context_and_role_awareness(client, monkeypatch):
    """Exact same payload must produce distinct risk/decisions across contexts and roles."""
    import scoring

    orig_stats = scoring._load_ledger_stats()
    monkeypatch.setattr(
        scoring,
        "_load_ledger_stats",
        lambda: {
            "baselines": orig_stats.get("baselines", {}),
            "known_pairs": set(orig_stats.get("known_pairs", set())) | {("NEW_CLEAN_1", "ACC_1001")},
            "merchant_hubs": set(orig_stats.get("merchant_hubs", set())) | {"ACC_1001"},
        },
    )
    shared_payload = {"sender_id": "NEW_CLEAN_1", "receiver_id": "ACC_1001", "amount": 35000}
    results = {}
    for ctx in (
        "known_trusted_recipient",
        "high_value_transfer",
        "suspicious_recipient",
        "first_time_account",
        "merchant_transaction",
    ):
        resp = client.post("/api/v1/assistant/analyze", json={
            "user_role": "retail_customer",
            "context_type": ctx,
            "risk_tolerance": "standard",
            "payload": shared_payload,
        })
        assert resp.status_code == 200
        body = resp.json()
        assert isinstance(body["context_applied"], list) and len(body["context_applied"]) >= 1
        results[ctx] = body

    assert results["known_trusted_recipient"]["risk_score"] < results["high_value_transfer"]["risk_score"]
    assert results["suspicious_recipient"]["risk_score"] > results["known_trusted_recipient"]["risk_score"]
    assert "suspicious_recipient" in results["suspicious_recipient"]["signal_families"]
    assert results["known_trusted_recipient"]["decision"] == "ALLOW"
    assert results["high_value_transfer"]["decision"] in {"VERIFY", "HOLD"}
    assert results["suspicious_recipient"]["decision"] in {"VERIFY", "HOLD"}
    assert "cold_start_safeguard" in results["first_time_account"]["context_applied"]
    assert "merchant_hub_evaluation" in results["merchant_transaction"]["context_applied"]

    # Role-specific tailoring on identical HOLD payload
    hold_payload = {"sender_id": "ACC_4521", "receiver_id": "DEALER1", "amount": 50000}
    r_retail = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer", "context_type": "standard_transfer", "payload": hold_payload,
    }).json()
    r_inv = client.post("/api/v1/assistant/analyze", json={
        "user_role": "investigator", "context_type": "standard_transfer", "payload": hold_payload,
    }).json()
    r_merch = client.post("/api/v1/assistant/analyze", json={
        "user_role": "merchant", "context_type": "merchant_transaction", "payload": hold_payload,
    }).json()
    assert r_retail["recommended_action"] != r_inv["recommended_action"]
    assert r_inv["recommended_action"] != r_merch["recommended_action"]
    assert "OTP" in r_retail["recommended_action"]
    assert "STR/FIR" in r_inv["recommended_action"]


def test_real_validation_oof_offline_bundled_benchmark(monkeypatch):
    """OOF CV runs deterministically offline without ~/Downloads/DataSet.csv."""
    import real_validation

    monkeypatch.setattr(real_validation, "_resolve_dataset_path", lambda csv_path=None: None)
    monkeypatch.setattr(real_validation, "_cached_result", None)
    res = real_validation.run_real_validation(force_refresh=True)
    assert res["status"] == "validated"
    assert res["dataset_provenance"] == "reproducible_synthetic_simulator_benchmark"
    assert set(res["confusion_matrix"].keys()) == {"tn", "fp", "fn", "tp"}
    assert set(res["pr_curve"].keys()) == {"precision", "recall", "thresholds"}
    assert len(res["pr_curve"]["precision"]) > 1
    assert 0.0 <= res["auprc"] <= 1.0
    assert 0.0 <= res["roc_auc"] <= 1.0
    assert "out-of-fold" in res["methodology_notes"].lower()


def test_hold_policy_monotonicity_low_risk_two_signals(client, monkeypatch):
    """Low-risk (~22/100) with 2 signal families must return VERIFY (never HOLD, never ALLOW)."""
    import scoring

    monkeypatch.setenv("API_KEY", "test-secret-key")
    r_seed = client.post(
        "/api/investigate",
        headers={"X-API-Key": "test-secret-key"},
        json={
            "source": "shieldnetx_sentinel",
            "threat_score": 22,
            "indicator_type": "payee",
            "indicator_value": "low22@upi",
        },
    )
    assert r_seed.status_code == 200

    # Mock base score=22 with a graph flag so 2 signal families exist (graph_behavioral_flags + shieldnetx_watchlist)
    monkeypatch.setattr(
        scoring,
        "_load_scores",
        lambda: {"LOW_SENDER": {"risk_score": 22.0, "flags": ["minor_velocity_note"], "role": "NORMAL"}},
    )
    monkeypatch.setattr(
        scoring,
        "decide",
        lambda s, r, amt: {"risk_score": 22.0, "decision": "ALLOW", "reasons": ["Minor velocity note"]},
    )

    r_low = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer",
        "context_type": "standard_transfer",
        "risk_tolerance": "standard",
        "payload": {"sender_id": "LOW_SENDER", "receiver_upi": "low22@upi", "amount": 200},
    })
    assert r_low.status_code == 200
    body = r_low.json()
    assert body["risk_score"] == 22.0
    assert len(body["signal_families"]) == 2
    assert body["decision"] == "VERIFY"

    # High-risk (>= hold_threshold) with >= 2 signal families returns HOLD
    monkeypatch.setattr(
        scoring,
        "decide",
        lambda s, r, amt: {"risk_score": 88.0, "decision": "HOLD", "reasons": ["High ML + graph flag"]},
    )
    r_high = client.post("/api/v1/assistant/analyze", json={
        "user_role": "investigator",
        "context_type": "standard_transfer",
        "risk_tolerance": "standard",
        "payload": {"sender_id": "LOW_SENDER", "receiver_upi": "low22@upi", "amount": 50000},
    })
    assert r_high.status_code == 200
    assert r_high.json()["decision"] == "HOLD"


def test_evidence_verifier_all_five_edge_cases():
    """Verify missing tx_id, missing account_id, upi_id mismatch, amount mismatch, timestamp mismatch, unknown account, and duplicate tx_id."""
    from response_engine import verify_evidence

    ledger_txs = {"TXN-101", "TXN-102"}
    ledger_accounts = {"ACC_A", "ACC_B", "DEALER1"}
    ledger_upis = {"dealer1@okaxis", "acc_b@upi"}
    ledger_details = {
        "TXN-101": {"amount": 5000.0, "timestamp": "2024-01-10T09:00:00", "upi_id": "acc_b@upi"},
        "TXN-102": {"amount": 4800.0, "timestamp": "2024-01-10T09:15:00", "upi_id": "dealer1@okaxis"},
    }

    clean_pkg = {
        "subject_account": "DEALER1",
        "upi_id": "dealer1@okaxis",
        "cited_transactions": [
            {
                "tx_id": "TXN-101",
                "sender_id": "ACC_A",
                "receiver_id": "ACC_B",
                "upi_id": "acc_b@upi",
                "amount": 5000.005,
                "timestamp": "2024-01-10T09:00:00",
            },
            {
                "tx_id": "TXN-102",
                "sender_id": "ACC_B",
                "receiver_id": "DEALER1",
                "upi_id": "dealer1@okaxis",
                "amount": 4800.0,
                "timestamp": "2024-01-10T09:15:00",
            },
        ],
    }
    ok = verify_evidence(
        clean_pkg,
        ledger_txs,
        ledger_accounts,
        ledger_transactions=ledger_details,
        ledger_upi_ids=ledger_upis,
    )
    assert ok["verified"] is True
    assert ok["mismatches"] == []

    bad_pkg = {
        "subject_account": "",
        "upi_id": "tampered@evil",
        "cited_transactions": [
            {"tx_id": "", "sender_id": "", "receiver_id": "ACC_B"},
            {
                "tx_id": "TXN-101",
                "sender_id": "ACC_A",
                "receiver_id": "UNKNOWN_RECIP",
                "upi_id": "wrong@upi",
                "amount": 9999.0,
                "timestamp": "2099-01-01T00:00:00",
            },
            {
                "tx_id": "TXN-101",
                "sender_id": "ACC_A",
                "receiver_id": "ACC_B",
                "amount": 5000.0,
                "timestamp": "2024-01-10T09:00:00",
            },
        ],
    }
    bad = verify_evidence(
        bad_pkg,
        ledger_txs,
        ledger_accounts,
        ledger_transactions=ledger_details,
        ledger_upi_ids=ledger_upis,
    )
    assert bad["verified"] is False
    mismatch_types = {m["type"] for m in bad["mismatches"]}
    assert {
        "missing_tx_id",
        "missing_account_id",
        "upi_id",
        "upi_id_mismatch",
        "amount_mismatch",
        "timestamp_mismatch",
        "account_id",
        "duplicate_tx_id",
    } <= mismatch_types
