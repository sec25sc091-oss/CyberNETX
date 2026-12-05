"""Regression tests proving fixes for H2, H3, H4, H5, M3, M4, M6, and M7."""
from fastapi.testclient import TestClient

import main
import real_validation
from response_engine import verify_evidence


def test_amount_sensitivity_1_rupee_vs_1_crore_and_unknown_100_crore():
    """POST /api/score scores Rs 1 Cr >> Rs 1 and flags unknown-account Rs 100 Cr (never ALLOW)."""
    client = TestClient(main.app)

    r_small = client.post("/api/score", json={"sender_id": "ACC_4521", "receiver_id": "ACC_1001", "amount": 1})
    r_crore = client.post("/api/score", json={"sender_id": "ACC_4521", "receiver_id": "ACC_1001", "amount": 10_000_000})
    assert r_small.status_code == 200 and r_crore.status_code == 200
    assert r_crore.json()["risk_score"] > r_small.json()["risk_score"] + 20.0

    r_100cr = client.post("/api/score", json={
        "sender_id": "UNKNOWN_COLD_A",
        "receiver_id": "UNKNOWN_COLD_B",
        "amount": 1_000_000_000,
    })
    assert r_100cr.status_code == 200
    body_100 = r_100cr.json()
    assert body_100["decision"] != "Allow"
    assert "extreme_amount_anomaly" in body_100["signal_families"]
    assert "cold_start_high_value" in body_100["signal_families"]


def test_score_and_assistant_agree_on_watchlisted_payee_and_422_on_bad_amount(monkeypatch):
    """Watchlisted payee returns identical HOLD from /api/score and /api/v1/assistant/analyze; amount='abc' -> 422."""
    monkeypatch.setenv("API_KEY", "parity-key")
    client = TestClient(main.app)

    r_seed = client.post(
        "/api/investigate",
        headers={"X-API-Key": "parity-key"},
        json={
            "source": "shieldnetx_sentinel",
            "threat_score": 88,
            "indicator_type": "payee",
            "indicator_value": "WATCHLIST_PARITY_ACCT",
        },
    )
    assert r_seed.status_code == 200

    r_score = client.post("/api/score", json={
        "sender_id": "NEW_USER_X",
        "receiver_id": "WATCHLIST_PARITY_ACCT",
        "amount": 5000,
    })
    r_assist = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer",
        "context_type": "standard_transfer",
        "payload": {"sender_id": "NEW_USER_X", "receiver_id": "WATCHLIST_PARITY_ACCT", "amount": 5000},
    })
    assert r_score.status_code == 200 and r_assist.status_code == 200
    assert r_score.json()["decision"].upper() == "HOLD"
    assert r_assist.json()["decision"].upper() == "HOLD"

    r_bad = client.post("/api/v1/assistant/analyze", json={
        "user_role": "retail_customer",
        "context_type": "standard_transfer",
        "payload": {"sender_id": "NEW_USER_X", "receiver_id": "WATCHLIST_PARITY_ACCT", "amount": "abc"},
    })
    assert r_bad.status_code == 422


def test_evidence_tampering_caught_on_real_evidence_endpoint(monkeypatch):
    """Tampering amount, timestamp, or appending fake tx_id to GET /evidence/DEALER1 fails verification."""
    monkeypatch.setenv("API_KEY", "ev-tamper-key")
    client = TestClient(main.app)
    r_ev = client.get("/evidence/DEALER1", headers={"X-API-Key": "ev-tamper-key"})
    assert r_ev.status_code == 200
    pkg = r_ev.json()
    assert pkg["verification"]["verified"] is True
    assert len(pkg["cited_transactions"]) > 0

    import pandas as pd

    from dataset_manager import dataset_manager

    df = pd.read_csv(dataset_manager.get_active_path())
    ledger_accounts = set(df["sender_id"].astype(str)) | set(df["receiver_id"].astype(str))
    ledger_tx_ids = set()
    ledger_txs = {}
    for idx, row in df.iterrows():
        tid = f"TX-{int(idx) + 1:05d}"
        ledger_tx_ids.add(tid)
        ledger_txs[tid] = {
            "tx_id": tid,
            "sender_id": str(row["sender_id"]),
            "receiver_id": str(row["receiver_id"]),
            "amount": float(row["amount"]),
            "timestamp": str(row["timestamp"]),
        }

    # 1. Tamper amount
    tamper_amt = dict(pkg)
    tamper_amt["cited_transactions"] = [dict(pkg["cited_transactions"][0], amount=9999999.0)]
    res_amt = verify_evidence(tamper_amt, ledger_tx_ids, ledger_accounts, ledger_transactions=ledger_txs)
    assert res_amt["verified"] is False
    assert any(m["type"] == "amount_mismatch" for m in res_amt["mismatches"])

    # 2. Tamper timestamp
    tamper_ts = dict(pkg)
    tamper_ts["cited_transactions"] = [dict(pkg["cited_transactions"][0], timestamp="1999-01-01 00:00:00")]
    res_ts = verify_evidence(tamper_ts, ledger_tx_ids, ledger_accounts, ledger_transactions=ledger_txs)
    assert res_ts["verified"] is False
    assert any(m["type"] == "timestamp_mismatch" for m in res_ts["mismatches"])

    # 3. Append invented tx_id
    tamper_tx = dict(pkg)
    tamper_tx["cited_transactions"] = list(pkg["cited_transactions"]) + [
        {"tx_id": "TX-INVENTED-999", "sender_id": "ACC_4521", "receiver_id": "DEALER1", "amount": 100.0}
    ]
    res_tx = verify_evidence(tamper_tx, ledger_tx_ids, ledger_accounts, ledger_transactions=ledger_txs)
    assert res_tx["verified"] is False
    assert any(m["type"] == "tx_id" for m in res_tx["mismatches"])


def test_real_validation_simulator_benchmark_recall_and_honest_note(monkeypatch):
    """Public simulator benchmark achieves recall > 0, roc_auc > 0.70, and never claims BOI 9,082."""
    monkeypatch.setattr(real_validation, "_resolve_dataset_path", lambda csv_path=None: None)
    monkeypatch.setattr(real_validation, "_cached_result", None)
    res = real_validation.run_real_validation(force_refresh=True)

    assert res["dataset_provenance"] == "reproducible_synthetic_simulator_benchmark"
    assert res["recall"] > 0.0
    assert res["roc_auc"] > 0.70
    assert "9,082" not in res["note"]
    assert "reproducible_synthetic_simulator_benchmark" in res["note"]
