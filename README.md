# TraceNetX: Intelligent Financial Fraud & Risk Detection Network

[![CI](https://github.com/learnfast12/CyberNetX_Commit/actions/workflows/ci.yml/badge.svg)](https://github.com/learnfast12/CyberNetX_Commit/actions/workflows/ci.yml)

> A behavioral anomaly engine that analyzes connected transaction graphs to expose and stop coordinated financial fraud.

**Live demo:** https://tracenetx-ten.vercel.app/
**Solution doc:** [docs/SOLUTION.md](docs/SOLUTION.md)
**Submission code:** [`tracenetx/`](tracenetx/) (FastAPI + Neo4j + React/D3). [`shieldnetx/`](shieldnetx/) is a separate companion module (phishing/APK defence) and is not part of this problem statement.

## Problem Statement
Fraud (identity theft, coordinated transactions, account takeover, fake merchants, laundering) stays hidden when transactions are analyzed individually. The platform must build behavioral profiles, detect anomalies and coordinated activity, flag suspicious chains, score risk, visualize connections, explain flags, prioritize alerts, support investigators, adapt to new patterns, and minimize false positives.

## Requirement → Solution Mapping
| PS Requirement | TraceNetX Feature | Where |
|---|---|---|
| Analyze connected transaction graphs | Neo4j account/transfer graph, path and filter queries | `tracenetx/backend/graph.py`, `GET /graph`, `GET /path` |
| Behavioral profiles per account | Per-account baselines and deviation scoring | `baseline.py`, `features.py`, `GET /baseline/deviation` |
| Unusual transaction patterns | Isolation Forest + LSTM temporal anomaly detection | `ml_pipeline.py`, `lstm_temporal.py`, `GET /temporal/analyze` |
| Coordinated activity across accounts | Community, coordination, recruitment, convergence, identity-fusion analysis | `graph_intelligence.py`, `GET /intelligence/*` |
| Suspicious transaction chains | Reverse-chain tracing victim → criminal → dealer | `trail.py`, `GET /intelligence/reverse-chain/{id}` |
| Fake merchants / laundering | Shell company, hawala broker, crypto gateway, scam detection | `roles.py`, `scam_detection.py`, `POST /scam/analyze` |
| Risk-scoring engine | XGBoost + LightGBM stacked ensemble + RF + Isolation Forest + LSTM; tiers CRITICAL / HIGH / MEDIUM / CLEAR | `risk.py`, `ml_pipeline.py`, `GET /ml/account/{id}` |
| Visualize suspicious connections | D3 force-directed Spider Map, city flow map | `tracenetx/frontend/tracenetx-ui/`, `GET /city/flows` |
| Explain why a flag was raised | SHAP attributions + evidence chains | `graph_evidence.py`, `GET /evidence/{id}` |
| Prioritize high-risk alerts | Ranked alert queue and investigation priority | `GET /alerts`, `GET /investigation/priority` |
| Investigator support | Account timeline, incident reports, response actions | `timeline.py`, `report.py`, `response_engine.py` |
| Adapt to changing patterns | Upload/activate a new dataset; graph, models and dashboard re-derive | `dataset_manager.py`, `POST /dataset/upload` |
| Minimize false positives | Leak-free stratified 5-fold CV, AUPRC, freeze-tier precision | `real_validation.py`, `GET /ml/real-data-validation` |
| Low-latency per-transaction scoring | On-demand account scoring and response tiering via API | `GET /ml/account/{id}`, `GET /response/{risk_score}` |

## Validation (real data)
Bank of India CyberShield dataset: 9,082 accounts, 81 confirmed mules. Leak-free AUC 0.996, AUPRC 0.930, precision 0.971, recall 0.814 (stratified 5-fold; scaler/SMOTE fit on train folds only; post-investigation label-leak fields excluded).

## Run
```bash
cp .env.example .env   # set NEO4J_PASSWORD
cd tracenetx && ./start-tracenetx-v2.sh   # Neo4j + FastAPI :8001 + React :3002
```

## Tests
```bash
cd tracenetx/backend && pip install -r requirements.txt pytest && pytest -q
```
