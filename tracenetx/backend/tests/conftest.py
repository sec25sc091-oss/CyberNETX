import os
import sys

import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


@pytest.fixture(autouse=True)
def _reset_rate_buckets(monkeypatch, tmp_path):
    import main
    main._RATE_BUCKETS.clear()
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "10000")
    monkeypatch.setenv("STATE_DB_PATH", str(tmp_path / "test_state.db"))
    yield
    main._RATE_BUCKETS.clear()
