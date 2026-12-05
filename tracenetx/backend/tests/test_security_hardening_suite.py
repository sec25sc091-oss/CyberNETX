"""Security hardening tests for H7, H8, M5, and M8 across TraceNetX and ShieldNetX."""
import importlib.util
import json
import os
import socket
import sys
import types

from fastapi.testclient import TestClient

import main

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def _load_module(name: str, rel_path: str):
    path = os.path.join(REPO_ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ssrf_blocks_cgnat_unresolvable_and_unsafe_redirects(monkeypatch):
    """CGNAT 100.64.0.1, unresolvable hostnames, and redirects to 127.0.0.1 / 169.254.169.254 are blocked."""
    pw_mod = types.ModuleType("playwright")
    pw_async = types.ModuleType("playwright.async_api")
    pw_async.async_playwright = None
    pw_async.TimeoutError = TimeoutError
    monkeypatch.setitem(sys.modules, "playwright", pw_mod)
    monkeypatch.setitem(sys.modules, "playwright.async_api", pw_async)

    sb = _load_module("sentinel_sb_sec", "shieldnetx/sentinel-backend/sandbox.py")
    ms = _load_module("malware_sb_sec", "shieldnetx/malware-sandbox/backend/main.py")

    for mod in (sb, ms):
        assert mod.is_safe_public_url("http://100.64.0.1/admin") is False
        assert mod.is_safe_public_url("http://100.127.255.254/") is False

        def _raise_gai(h, p):
            raise socket.gaierror("unresolvable")

        monkeypatch.setattr(mod.socket, "getaddrinfo", _raise_gai)
        assert mod.is_safe_public_url("https://nonexistent.invalid/login") is False

    # Test /fetch redirect to loopback and IMDS is blocked (400)
    monkeypatch.setattr(ms.socket, "getaddrinfo", lambda h, p: [(2, 1, 6, "", ("93.184.216.34", 0))])

    class _FakeResp:
        def __init__(self, status_code, location):
            self.status_code = status_code
            self.headers = {"location": location}
            self.content = b""
            self.text = ""

    class _FakeClient:
        def __init__(self, target):
            self.target = target

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            return _FakeResp(302, self.target)

    for bad_redir in ("http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/"):
        monkeypatch.setattr(ms.httpx, "AsyncClient", lambda target=bad_redir, **kw: _FakeClient(target))
        tc = TestClient(ms.app)
        r = tc.get("/fetch", params={"url": "https://example.com/start"})
        assert r.status_code == 400


def test_malware_sandbox_inspector_escapes_xss(monkeypatch):
    """Reflected XSS payloads in URL/filename/body are HTML-escaped by render_file_inspector."""
    ms = _load_module("malware_sb_xss", "shieldnetx/malware-sandbox/backend/main.py")
    out = ms.render_file_inspector(
        url="https://evil.example/<script>alert(1)</script>.bin",
        content_type="application/octet-stream",
        size=25,
        raw=b"<script>alert(1)</script>",
    )
    assert "<script>alert(1)</script>" not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out


def test_official_indian_banks_score_below_block_threshold(monkeypatch):
    """Official Indian bank URLs must score well below 30 (never blocked)."""
    vt_stub = types.ModuleType("virustotal")
    vt_stub.scan_url = lambda u: {"score": 0}
    monkeypatch.setitem(sys.modules, "virustotal", vt_stub)

    scanner = _load_module("sentinel_scanner_banks", "shieldnetx/sentinel-backend/scanner.py")
    for bank_url in (
        "https://www.onlinesbi.sbi",
        "https://netbanking.hdfcbank.com",
        "https://www.icicibank.com",
    ):
        res = scanner.analyze_url(bank_url, "")
        assert res["ai_score"] < 30, f"{bank_url} scored {res['ai_score']}"


def test_sensitive_financial_and_evidence_endpoints_require_auth(monkeypatch):
    """/evidence/{id}, /export, and /soa/verdict/{id} reject unauthenticated requests with 401."""
    monkeypatch.setenv("API_KEY", "strict-sec-key")
    client = TestClient(main.app)

    assert client.get("/evidence/DEALER1").status_code == 401
    assert client.get("/export").status_code == 401
    assert client.post("/soa/verdict/H_TEST", json={"disposition": "FRAUD", "note": "x"}).status_code == 401


def test_sentinel_scan_never_forwards_client_ip_to_tracenetx(monkeypatch):
    """sentinel-backend /scan must never send caller's client IP to TraceNetX /api/investigate."""
    sentinel_dir = os.path.join(REPO_ROOT, "shieldnetx", "sentinel-backend")
    if sentinel_dir not in sys.path:
        sys.path.insert(0, sentinel_dir)

    pw_mod = types.ModuleType("playwright")
    pw_async = types.ModuleType("playwright.async_api")
    pw_async.async_playwright = None
    pw_async.TimeoutError = TimeoutError
    monkeypatch.setitem(sys.modules, "playwright", pw_mod)
    monkeypatch.setitem(sys.modules, "playwright.async_api", pw_async)

    vt_stub = types.ModuleType("virustotal")
    async def _vt(u):
        return {"score": 0, "positives": 0, "total": 0}
    vt_stub.scan_url = _vt
    monkeypatch.setitem(sys.modules, "virustotal", vt_stub)
    monkeypatch.setitem(sys.modules, "aiosqlite", types.ModuleType("aiosqlite"))

    sent_main = _load_module("sentinel_main_sec", "shieldnetx/sentinel-backend/main.py")
    monkeypatch.setenv("TRACENETX_URL", "http://127.0.0.1:8001")
    monkeypatch.setenv("API_KEY", "bridge-key")

    async def _fake_analyze(u):
        return {"score": 25, "verdict": "HIGH", "screenshot_b64": None}

    async def _fake_full_scan(url, message, ip, sandbox_result):
        return {
            "threat_score": 85,
            "threat_level": "CRITICAL",
            "signals": {"ai_analysis": {"threat_type": "Impersonation Attack", "recommendation": "Block", "explanation": "x", "tamil_explanation": "x"}},
        }

    async def _fake_record(**kw):
        return None

    monkeypatch.setattr(sent_main.sandbox, "analyze", _fake_analyze)
    monkeypatch.setattr(sent_main.scanner, "full_scan", _fake_full_scan)
    monkeypatch.setattr(sent_main.db, "record_scan", _fake_record)

    captured_payloads = []

    def _fake_urlopen(req, timeout=2):
        captured_payloads.append(json.loads(req.data.decode("utf-8")))
        return None

    monkeypatch.setattr(sent_main.urllib.request, "urlopen", _fake_urlopen)

    tc = TestClient(sent_main.app)
    r = tc.post("/scan", json={
        "url": "https://fake-sbi-phish.example/pay?upi=scammer@okicici",
        "message": "Urgent pay",
        "user_ip": "203.0.113.77",
    })
    assert r.status_code == 200
    assert len(captured_payloads) == 1
    sent_payload = captured_payloads[0]
    assert "ip" not in sent_payload
    assert "203.0.113.77" not in json.dumps(sent_payload)
    assert sent_payload["indicator_value"] == "scammer@okicici"
