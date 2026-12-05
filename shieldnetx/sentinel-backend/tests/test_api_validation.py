"""Input validation and auth tests for the sentinel API."""
import sys
from pathlib import Path

import pytest

pytest.importorskip("playwright")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402

client = TestClient(app)


@pytest.mark.parametrize(
    "path,payload",
    [
        ("/scan", {"url": ""}),
        ("/scan", {"url": "https://a.example/" + "x" * 3000}),
        ("/scan", {"url": "https://a.example", "guardian_number": "abc"}),
        ("/vt-scan", {"url": "file:///etc/passwd"}),
        ("/scan-message", {"message": "x" * 6000}),
    ],
)
def test_rejects_invalid_input(path, payload):
    assert client.post(path, json=payload).status_code == 422


def test_recent_scans_fails_closed(monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("SENTINEL_API_KEY", raising=False)
    assert client.get("/recent-scans", headers={"X-API-Key": "anything"}).status_code == 401


def test_scam_message_is_flagged():
    body = client.post("/scan-message", json={"message": "URGENT: SBI KYC suspended, share OTP"}).json()
    assert body["scam_score"] >= 50
