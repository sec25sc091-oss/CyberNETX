"""Restart-persistence tests for SQLite-backed StateStore and live scoring integration."""
from fastapi.testclient import TestClient

import main
from state_store import StateStore


def test_sqlite_state_store_survives_restart_and_affects_score(tmp_path, monkeypatch):
    """Watchlist indicator and TRUE_FRAUD disposition survive a fresh StateStore restart and alter /api/score."""
    db_file = str(tmp_path / "restart_persist.db")
    monkeypatch.setenv("STATE_DB_PATH", db_file)
    monkeypatch.setenv("API_KEY", "persist-key")

    # 1. Write via first StateStore instance (simulating pre-restart backend process)
    s1 = StateStore(db_path=db_file)
    s1.upsert_watchlist(
        indicator="PERSIST_PAYEE",
        source="shieldnetx_sentinel",
        threat_score=88.0,
        indicator_type="payee",
    )
    s1.record_disposition(
        case_id="CASE-PERSIST-1",
        account_id="PERSIST_FRAUD_ACCT",
        disposition="TRUE_FRAUD",
        actor="investigator",
    )

    # 2. Instantiate brand-new StateStore pointing to same SQLite file (simulating full restart)
    s2 = StateStore(db_path=db_file)
    wl = s2.get_watchlist("PERSIST_PAYEE")
    assert wl is not None
    assert wl["threat_score"] == 88.0

    ov = s2.get_account_override("PERSIST_FRAUD_ACCT")
    assert ov is not None
    assert ov["confirmed_fraud"] is True
    assert ov["threat_score"] == 95.0

    audit = s2.list_audit_log(limit=10)
    assert len(audit) >= 2

    # 3. Verify live POST /api/score reads the persisted override after restart
    client = TestClient(main.app)
    r_score = client.post("/api/score", json={
        "sender_id": "NEW_CLEAN_1",
        "receiver_id": "PERSIST_FRAUD_ACCT",
        "amount": 5000,
    })
    assert r_score.status_code == 200
    body = r_score.json()
    assert body["risk_score"] >= 95.0
    assert body["decision"] == "Hold"
