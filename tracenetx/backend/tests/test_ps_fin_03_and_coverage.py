"""Comprehensive PS-FIN-03 typology, module coverage, and error-envelope tests."""
import os
import sys

import pandas as pd
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


@pytest.fixture(scope="module")
def client():
    import main
    return TestClient(main.app)


def test_ps_fin_03_all_five_typologies(client):
    # 1. Identity theft (shared IP/device fusion)
    r_id = client.get("/intelligence/identity-fusion")
    assert r_id.status_code == 200 and "identity_links" in r_id.json()

    # 2. Account Takeover (ATO) / behavioral baseline deviation
    r_ato = client.get("/baseline/deviation")
    assert r_ato.status_code == 200 and r_ato.json()["accounts"] > 0

    # 3. Coordinated transactions & batch recruitment
    assert client.get("/intelligence/community").status_code == 200
    assert client.get("/intelligence/coordination").status_code == 200
    assert client.get("/intelligence/recruitment").status_code == 200

    # 4. Fake merchants / shell / hawala / crypto via full intelligence
    r_full = client.get("/intelligence/full?account_id=DEALER1")
    assert r_full.status_code == 200
    body = r_full.json()
    assert "shell_company_detection" in body and "hawala_detection" in body

    # 5. Money laundering 1-4 hop reverse-chain
    r_rev = client.get("/intelligence/reverse-chain/DEALER1")
    assert r_rev.status_code == 200
    assert r_rev.json()["bounds"]["max_hops"] == 4


def test_core_endpoints_and_error_envelope(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "cov-key")
    for path in (
        "/", "/graph", "/filter", "/export", "/dashboard", "/city/flows",
        "/benchmark", "/dataset/list", "/ml/account/DEALER1",
        "/ml/real-data-validation", "/ml/nested-cv-validation",
        "/path?source=CRIMINAL1&target=DEALER1", "/account/DEALER1",
    ):
        r = client.get(path, headers={"X-API-Key": "cov-key"})
        assert r.status_code in (200, 503), path
        assert r.headers.get("x-request-id")

    r_404 = client.get("/timeline/DOES_NOT_EXIST_999")
    assert r_404.status_code == 404
    err = r_404.json()
    assert err["error"] == "http_error" and "detail" in err and "request_id" in err


def test_features_and_temporal_modules(client):
    from dataset_manager import dataset_manager
    from features import build_features
    from lstm_temporal import lstm_detector

    df = dataset_manager.get_active_df()
    fdf = build_features(df)
    assert len(fdf) > 0 and "account_id" in fdf.columns

    t_all = lstm_detector.analyze_all_accounts(df)
    assert isinstance(t_all, list) and len(t_all) > 0
    assert client.get("/temporal/analyze").status_code == 200
    assert client.get("/temporal/account/DEALER1").status_code == 200


def test_geospatial_and_soa_loader_helpers(monkeypatch, tmp_path):
    import geospatial
    import soa_loader

    assert geospatial.classify_account("CRIMINAL1") == "critical"
    assert geospatial.classify_account("ACC_123") == "low"
    assert geospatial.classify_type(["CRIMINAL1"]) == "fraud_ring"
    assert geospatial.classify_type(["CRYPTO1"]) == "cybercrime"
    assert geospatial.classify_type(["HAWALA1"]) == "digital_arrest"

    monkeypatch.setattr(geospatial, "fetch_transactions", lambda: [
        {"sender": "CRIMINAL1", "receiver": "DEALER1", "amount": 50000, "city": "Delhi", "timestamp": "2024-01-10T09:00:00"},
        {"sender": "ACC_4521", "receiver": "DEALER1", "amount": 40000, "city": "Mumbai", "timestamp": "2024-01-10T09:30:00"},
    ])
    hs = geospatial.get_hotspots()
    assert "hotspots" in hs and len(hs["hotspots"]) > 0

    from ml_pipeline import ml_pipeline
    assert len(ml_pipeline.load_production_features()) > 0

    assert soa_loader.holder_id("Test Holder").startswith("H_")
    assert soa_loader.channel_of("UPI/12345/PAY") == "UPI"
    assert soa_loader.channel_of("NEFT-XYZ") == "DIGITAL"
    nums = soa_loader.num(pd.Series(["1250.50", ""]))
    assert list(nums) == [1250.5, 0.0]

    stmt_dir = tmp_path / "stmts"
    stmt_dir.mkdir()
    pd.DataFrame([
        {"Date": "01/01/2024", "Narration": "UPI/12345/ALICE", "Debit": 5000, "Credit": 0},
        {"Date": "02/01/2024", "Narration": "NEFT-BOB", "Debit": 0, "Credit": 5000},
    ]).to_csv(stmt_dir / "1_TestHolder.csv", index=False)
    out_dir = tmp_path / "out"
    soa_loader.main(str(stmt_dir), str(out_dir))
    assert (out_dir / "soa_edges.csv").exists()


def test_dataset_manager_and_complaints_lifecycle(client, monkeypatch):
    from dataset_manager import DatasetManager
    monkeypatch.setenv("API_KEY", "cov-key")

    dm = DatasetManager()
    with pytest.raises(ValueError):
        dm.upload("../bad.txt", b"a,b\n1,2\n")
    with pytest.raises(ValueError):
        dm.upload("bad.csv", b"col1,col2\n1,2\n")

    csv_bytes = (
        b"sender_id,receiver_id,amount,timestamp\n"
        b"A1,B1,5000,2024-01-01 10:00:00\n"
        b"B1,C1,4800,2024-01-01 10:15:00\n"
    )
    entry = dm.upload("mini.csv", csv_bytes)
    assert entry["rows"] == 2
    assert dm.activate(entry["id"])["id"] == entry["id"]

    assert client.get("/complaints/summary").status_code == 200
    assert client.get("/complaints/account/ACC_4521").status_code == 200
    assert client.get("/complaints/trail/DEALER1").status_code == 200
    r_reset = client.post("/complaints/reset", headers={"X-API-Key": "cov-key"})
    assert r_reset.status_code == 200
