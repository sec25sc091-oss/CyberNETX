import os
import uuid
from datetime import UTC, datetime

import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploaded_datasets")
os.makedirs(UPLOAD_DIR, exist_ok=True)

DEFAULT_DATASET = os.path.join(BASE_DIR, "transactions.csv")

REQUIRED_COLUMNS = {"sender_id", "receiver_id", "amount", "timestamp"}
OPTIONAL_COLUMNS_DEFAULTS = {
    "sender_ip": "UNKNOWN",
    "sender_city": "UNKNOWN",
    "sender_phone": "UNKNOWN",
    "receiver_ip": "UNKNOWN",
    "transfer_type": "DIGITAL",
    "case_id": "DEFAULT",
}


class DatasetManager:
    def __init__(self):
        self._active_id = "demo"
        self._active_path = DEFAULT_DATASET
        self._registry = {
            "demo": {
                "id": "demo",
                "name": "Demo Network (transactions.csv)",
                "path": DEFAULT_DATASET,
                "uploaded_at": None,
                "rows": None,
            }
        }
        # re-register uploads that survived a restart
        import datetime as _dt
        import glob as _glob
        import os as _os
        _up = _os.path.join(_os.path.dirname(DEFAULT_DATASET), "uploaded_datasets")
        for _fp in sorted(_glob.glob(_os.path.join(_up, "*.csv")), key=_os.path.getmtime):
            _id, _sep, _nm = _os.path.basename(_fp).partition("_")
            with open(_fp, "rb") as _f:
                _rows = max(sum(1 for _l in _f) - 1, 0)
            self._registry[_id] = {
                "id": _id,
                "name": _nm or _os.path.basename(_fp),
                "path": _fp,
                "uploaded_at": _dt.datetime.fromtimestamp(_os.path.getmtime(_fp)).isoformat(),
                "rows": _rows,
            }

    def validate_schema(self, df: pd.DataFrame):
        if df.empty:
            raise ValueError("Uploaded CSV contains zero transaction rows")
        missing = REQUIRED_COLUMNS - set(df.columns)
        if missing:
            raise ValueError(
                f"Missing required columns: {sorted(missing)}. "
                f"Required: {sorted(REQUIRED_COLUMNS)}"
            )
        for col in ("sender_id", "receiver_id"):
            if df[col].isna().any() or (df[col].astype(str).str.strip() == "").any():
                raise ValueError(f"Malformed rows: '{col}' contains null or empty values")
        amounts = pd.to_numeric(df["amount"], errors="coerce")
        if amounts.isna().any() or (amounts < 0).any():
            raise ValueError("Malformed rows: 'amount' must be non-negative numeric values")
        try:
            pd.to_datetime(df["timestamp"], errors="raise")
        except Exception as e:
            raise ValueError(f"Malformed rows: 'timestamp' must be valid datetimes ({e})") from e

    def normalize(self, df: pd.DataFrame) -> pd.DataFrame:
        for col, default in OPTIONAL_COLUMNS_DEFAULTS.items():
            if col not in df.columns:
                df[col] = default
        return df

    def upload(self, filename: str, file_bytes: bytes) -> dict:
        max_bytes = 5 * 1024 * 1024
        if len(file_bytes) > max_bytes:
            raise ValueError("Uploaded file exceeds 5 MB limit")
        safe_name = os.path.basename(filename or "")
        if not safe_name or not safe_name.lower().endswith(".csv") or ".." in safe_name:
            raise ValueError("Invalid CSV filename")
        dataset_id = uuid.uuid4().hex[:8]
        save_path = os.path.join(UPLOAD_DIR, f"{dataset_id}_{safe_name}")
        with open(save_path, "wb") as f:
            f.write(file_bytes)

        try:
            df = pd.read_csv(save_path)
        except Exception as e:
            os.remove(save_path)
            raise ValueError(f"Could not parse CSV: {e}") from e

        try:
            self.validate_schema(df)
        except ValueError:
            os.remove(save_path)
            raise

        df = self.normalize(df)
        df.to_csv(save_path, index=False)

        entry = {
            "id": dataset_id,
            "name": safe_name,
            "path": save_path,
            "uploaded_at": datetime.now(UTC).isoformat(),
            "rows": len(df),
        }
        self._registry[dataset_id] = entry
        return entry

    def activate(self, dataset_id: str) -> dict:
        if dataset_id not in self._registry:
            raise KeyError(f"Unknown dataset_id: {dataset_id}")
        self._active_id = dataset_id
        self._active_path = self._registry[dataset_id]["path"]
        return self._registry[dataset_id]

    def get_active_path(self) -> str:
        return self._active_path

    def get_active_df(self) -> pd.DataFrame:
        path = self._active_path
        mtime = os.path.getmtime(path)
        cache = getattr(self, "_df_cache", None)
        if cache is None or cache[0] != path or cache[1] != mtime:
            self._df_cache = (path, mtime, pd.read_csv(path))
        return self._df_cache[2]

    def get_active_id(self) -> str:
        return self._active_id

    def list_datasets(self) -> list:
        return list(self._registry.values())


dataset_manager = DatasetManager()
