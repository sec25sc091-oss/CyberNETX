"""Anti-leakage ML training tests and realistic-prevalence OOF validation tests."""
import math

import numpy as np
import pandas as pd

import real_validation
from ml_pipeline import TraceNetXMLPipeline


def test_ml_pipeline_train_has_zero_test_leakage():
    """Mutating X_test with extreme outliers (1e9) must cause 0.0 drift in scaler or X_train predictions."""
    tx_path = real_validation.DEFAULT_TRANSACTIONS_PATH
    df = pd.read_csv(tx_path)

    pipe_clean = TraceNetXMLPipeline()
    feat_df = pipe_clean.engineer_features(df)
    feature_cols = [c for c in feat_df.columns if c != "account_id"]

    # Deterministic 80/20 split on raw accounts
    n = len(feat_df)
    cut = int(0.8 * n)
    split_indices = (list(range(cut)), list(range(cut, n)))

    pipe_clean.train(df, split_indices=split_indices)
    X_train_raw = feat_df[feature_cols].fillna(0).iloc[:cut]
    X_train_scaled_clean = pipe_clean.scaler.transform(X_train_raw)
    preds_clean = pipe_clean.xgb_model.predict_proba(X_train_scaled_clean)[:, 1]

    pipe_mutated = TraceNetXMLPipeline()
    pipe_mutated.train(
        df,
        split_indices=split_indices,
        _test_mutator=lambda x_te: x_te + 1e9,
    )
    X_train_scaled_mut = pipe_mutated.scaler.transform(X_train_raw)
    preds_mut = pipe_mutated.xgb_model.predict_proba(X_train_scaled_mut)[:, 1]

    assert np.allclose(pipe_clean.scaler.mean_, pipe_mutated.scaler.mean_, atol=0.0, rtol=0.0)
    assert np.allclose(pipe_clean.scaler.scale_, pipe_mutated.scaler.scale_, atol=0.0, rtol=0.0)
    assert np.allclose(preds_clean, preds_mut, atol=0.0, rtol=0.0)
    assert pipe_clean.last_train_metadata["leakage_free"] is True
    assert pipe_clean.last_train_metadata["label_provenance"] == "synthetic_heuristic_demo_labels"


def test_real_validation_bank_grade_metrics_and_reproducibility(monkeypatch):
    """Realistic-prevalence (~2.5%) OOF validation returns all finite bank-grade metrics reproducibly."""
    monkeypatch.setattr(real_validation, "_resolve_dataset_path", lambda csv_path=None: None)
    monkeypatch.setattr(real_validation, "_cached_result", None)

    r1 = real_validation.run_real_validation(force_refresh=True)
    monkeypatch.setattr(real_validation, "_cached_result", None)
    r2 = real_validation.run_real_validation(force_refresh=True)

    assert r1["dataset_provenance"] == "reproducible_synthetic_simulator_benchmark"
    assert set(r1["provenance_tiers"].keys()) == {
        "private_boi_dataset",
        "bundled_synthetic_workflow",
        "public_reproducible_benchmark",
    }
    # Realistic prevalence: ~2.5% positives (never 50/50 balanced)
    assert 0.5 <= r1["dataset"]["positive_rate_pct"] <= 5.0

    required_scalar_keys = (
        "precision",
        "recall",
        "f1_score",
        "pr_auc",
        "auprc",
        "roc_auc",
        "false_positive_rate",
        "brier_score",
        "calibration_error",
    )
    for k in required_scalar_keys:
        assert k in r1, f"Missing key: {k}"
        assert math.isfinite(r1[k]), f"Non-finite value for {k}: {r1[k]}"
        assert r1[k] == r2[k], f"Non-reproducible metric {k}: {r1[k]} != {r2[k]}"

    assert set(r1["confusion_matrix"].keys()) == {"tn", "fp", "fn", "tp"}
    assert r1["confusion_matrix"] == r2["confusion_matrix"]
    assert set(r1["pr_curve"].keys()) == {"precision", "recall", "thresholds"}
    assert len(r1["pr_curve"]["precision"]) > 1
