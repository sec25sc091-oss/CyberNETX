"""Unit tests for ShieldNetX sentinel-backend SSRF guard and GuardianAlert."""
import os
import sys
import types

SENTINEL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SENTINEL_DIR not in sys.path:
    sys.path.insert(0, SENTINEL_DIR)


def test_guardian_alert_keyword_and_positional():
    from guardian import GuardianAlert

    g = GuardianAlert()
    assert g.send_alert("Direct message") is True
    assert g.send_alert(
        guardian_number="+919999999999",
        threat_score=92,
        url="https://phish.example",
        threat_type="phishing",
    ) is True


def test_sandbox_ssrf_blocks_private_ipv4_ipv6_and_schemes(monkeypatch):
    pw_mod = types.ModuleType("playwright")
    pw_async = types.ModuleType("playwright.async_api")
    pw_async.async_playwright = None
    pw_async.TimeoutError = TimeoutError
    monkeypatch.setitem(sys.modules, "playwright", pw_mod)
    monkeypatch.setitem(sys.modules, "playwright.async_api", pw_async)

    import sandbox

    for unsafe in (
        "http://127.0.0.1:8000/",
        "http://localhost:8001/health",
        "http://10.0.0.1/",
        "http://172.16.0.1/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://0.0.0.0:8001/",
        "http://[::1]:8000/",
        "http://[fe80::1]/",
        "http://[fc00::1]/",
        "file:///etc/passwd",
        "javascript:alert(1)",
    ):
        assert sandbox.is_safe_public_url(unsafe) is False, unsafe

    monkeypatch.setattr(sandbox.socket, "getaddrinfo", lambda h, p: [(2, 1, 6, "", ("93.184.216.34", 0))])
    assert sandbox.is_safe_public_url("https://example.com/verify") is True
