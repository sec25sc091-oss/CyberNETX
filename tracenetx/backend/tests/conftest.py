import pytest


@pytest.fixture(autouse=True)
def _reset_rate_buckets(monkeypatch):
    import main
    main._RATE_BUCKETS.clear()
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "10000")
    yield
    main._RATE_BUCKETS.clear()
