"""Elite production-gate tests covering SMOTE ablation, graph parity/cycles/payroll,
transaction vs. account risk separation, /ready, CSV validation, concurrency, and E2E flow.
"""
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from fastapi.testclient import TestClient

import main
import real_validation
import scoring
from graph_evidence import graph_evidence
from graph_intelligence import (
    NEO4J_QUERY_TIMEOUT_MS,
    graph_intel,
    normalize_graph_payload,
)
from roles import assign_roles


def test_smote_vs_class_weight_ablation_present(monkeypatch):
    """Real validation includes class_weight_only vs smote_plus_class_weight ablation."""
    monkeypatch.setattr(real_validation, "_resolve_dataset_path", lambda csv_path=None: None)
    monkeypatch.setattr(real_validation, "_cached_result", None)
    res = real_validation.run_real_validation(force_refresh=True)
    ablation = res["ablation_class_weight_vs_smote"]
    assert "smote_plus_class_weight" in ablation
    assert "class_weight_only" in ablation
    assert 0.0 <= ablation["class_weight_only"]["pr_auc"] <= 1.0


def test_circular_chain_and_normal_payroll_calibration():
    """Circular laundering flows are flagged in_cycle; normal payroll stays low risk."""
    rows = [
        # Circular 3-hop cycle
        {"sender_id": "CYC_A", "receiver_id": "CYC_B", "amount": 25000},
        {"sender_id": "CYC_B", "receiver_id": "CYC_C", "amount": 24500},
        {"sender_id": "CYC_C", "receiver_id": "CYC_A", "amount": 24000},
        # Normal payroll distributor (1 -> 6 employees, 0 inflow)
        {"sender_id": "PAYROLL_CORP", "receiver_id": "EMP_1", "amount": 45000},
        {"sender_id": "PAYROLL_CORP", "receiver_id": "EMP_2", "amount": 42000},
        {"sender_id": "PAYROLL_CORP", "receiver_id": "EMP_3", "amount": 48000},
        {"sender_id": "PAYROLL_CORP", "receiver_id": "EMP_4", "amount": 41000},
        {"sender_id": "PAYROLL_CORP", "receiver_id": "EMP_5", "amount": 46000},
        {"sender_id": "PAYROLL_CORP", "receiver_id": "EMP_6", "amount": 44000},
    ]
    df = pd.DataFrame(rows)
    roles = assign_roles(df)
    ev = graph_evidence(df)

    assert roles["PAYROLL_CORP"] == "PAYROLL"
    assert ev["PAYROLL_CORP"]["s_role"] <= 15.0
    assert ev["PAYROLL_CORP"]["score"] < 30.0
    assert ev["CYC_A"]["in_cycle"] is True
    assert ev["CYC_B"]["in_cycle"] is True
    assert ev["CYC_A"]["score"] > ev["PAYROLL_CORP"]["score"]


def test_graph_parity_normalizer_and_timeout_config():
    """Neo4j/NetworkX payload normalizer and query timeout config are deterministic."""
    assert NEO4J_QUERY_TIMEOUT_MS > 0
    norm = normalize_graph_payload(
        [{"id": "A1", "role": "DEALER", "risk_score": 91.5, "risk_level": "CRITICAL"}],
        [{"source": "A1", "target": "B1", "amount": 1000}],
    )
    assert norm["nodes"][0]["id"] == "A1"
    assert norm["edges"][0]["amount"] == 1000.0


def test_tx_risk_micro_amount_separation():
    """High-risk account making a benign micro-transfer (<=50) avoids auto-Hold."""
    sender = {"account_id": "RISK_ACCT", "risk_score": 82.0, "risk_level": "HIGH", "flags": ["velocity"]}
    receiver = {"account_id": "CLEAN_CAFE", "risk_score": 5.0, "risk_level": "CLEAR", "flags": []}
    res = scoring.decide(sender, receiver, 25.0)
    assert res["account_risk_score"] == 82.0
    assert res["tx_risk_score"] == 55.0
    assert res["decision"] == "Verify"


def test_ready_pagination_and_malformed_csv_rejection(monkeypatch):
    """/ready returns 200, /alerts supports limit/offset, malformed CSVs are rejected."""
    monkeypatch.setenv("API_KEY", "prod-key")
    client = TestClient(main.app)

    r_ready = client.get("/ready")
    assert r_ready.status_code == 200
    assert r_ready.json()["status"] == "ready"

    r_alerts = client.get("/alerts?limit=2&offset=0")
    assert r_alerts.status_code == 200
    body_a = r_alerts.json()
    assert len(body_a["alerts"]) <= 2
    assert body_a["limit"] == 2

    # Negative amount rejected
    bad_csv = b"sender_id,receiver_id,amount,timestamp\nA1,B1,-500,2024-01-01 10:00:00\n"
    r_bad = client.post(
        "/dataset/upload",
        headers={"X-API-Key": "prod-key"},
        files={"file": ("neg.csv", bad_csv, "text/csv")},
    )
    assert r_bad.status_code == 400

    # Missing timestamp rejected
    bad_ts = b"sender_id,receiver_id,amount,timestamp\nA1,B1,500,not-a-timestamp\n"
    r_ts = client.post(
        "/dataset/upload",
        headers={"X-API-Key": "prod-key"},
        files={"file": ("badts.csv", bad_ts, "text/csv")},
    )
    assert r_ts.status_code == 400


def test_concurrent_score_requests_and_graph_latency():
    """Concurrent POST /api/score requests succeed cleanly and graph query stays < 50 ms."""
    client = TestClient(main.app)

    def _call(i: int):
        r = client.post("/api/score", json={"sender_id": "ACC_4521", "receiver_id": "DEALER1", "amount": 5000 + i})
        return r.status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(_call, range(24)))
    assert all(s == 200 for s in statuses)

    t0 = time.perf_counter()
    graph_intel.reverse_chain_analysis("DEALER1")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 50.0


def test_shieldnetx_to_tracenetx_e2e_flow(monkeypatch):
    """End-to-end ShieldNetX seed -> /api/score -> /assistant/analyze -> /feedback."""
    monkeypatch.setenv("API_KEY", "e2e-key")
    client = TestClient(main.app)

    r1 = client.post(
        "/api/investigate",
        headers={"X-API-Key": "e2e-key"},
        json={"source": "shieldnetx_sentinel", "threat_score": 89, "indicator_type": "payee", "indicator_value": "E2E_SCAMMER"},
    )
    assert r1.status_code == 200

    r2 = client.post("/api/score", json={"sender_id": "NEW_USER", "receiver_id": "E2E_SCAMMER", "amount": 15000})
    assert r2.status_code == 200
    assert r2.json()["risk_score"] >= 89.0

    r3 = client.post(
        "/api/v1/assistant/analyze",
        headers={"X-API-Key": "e2e-key"},
        json={
            "user_role": "investigator",
            "context_type": "suspicious_recipient",
            "payload": {"sender_id": "NEW_USER", "receiver_id": "E2E_SCAMMER", "amount": 15000},
        },
    )
    assert r3.status_code == 200
    b3 = r3.json()
    assert b3["decision"] == "HOLD"
    assert "evidence_refs" in b3


def test_phase1_evidence_disclaimer_dotenv_demo_and_validation_note(monkeypatch, capsys):
    """Verify non-FIR investigative-lead disclaimer, demo_flow reverse_chains, and real_validation note."""
    from fastapi.testclient import TestClient

    import demo_flow
    import real_validation
    from response_engine import response_engine

    # 1. ResponseEngine disclaimer: no 'certified AI system' or 'suitable for FIR filing'
    custody = response_engine.build_chain_of_custody("DEALER1", {"reverse_chain": {"reverse_chains": []}})
    notice = custody["legal_admissibility"].lower()
    assert "certified ai system" not in notice
    assert "suitable for fir filing" not in notice
    assert "investigative lead" in notice
    assert "human" in notice

    # 2. main.py loads dotenv
    assert hasattr(main, "load_dotenv")

    # 3. demo_flow reads 'reverse_chains' cleanly
    demo_flow.run_demo()
    out = capsys.readouterr().out
    assert "STEP 3" in out
    assert "chains_found" in out

    # 4. real_validation.py note reports actual dataset used (not hardcoded 9,082 BOI when offline)
    monkeypatch.setattr(real_validation, "_resolve_dataset_path", lambda csv_path=None: None)
    monkeypatch.setattr(real_validation, "_cached_result", None)
    res = real_validation.run_real_validation(force_refresh=True)
    assert "9,082" not in res["note"]
    assert "reproducible_synthetic_simulator_benchmark" in res["note"].lower()
    assert TestClient(main.app).get("/health").status_code == 200
