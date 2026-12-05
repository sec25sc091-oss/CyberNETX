# CyberNetX — API Contracts & Error Envelopes

**Base URLs (Local Development):**
* **TraceNetX Core & Scoring API:** `http://localhost:8001`
* **ShieldNetX Sentinel API:** `http://localhost:8000`
* **APK Analyzer API:** `http://localhost:8010`

---

## 1. Authentication, Idempotency & Security Headers

### Authentication (`X-API-Key`)
Protected write and bridge endpoints (`POST /api/investigate`, `POST /api/v1/feedback`) require a valid API key passed in the request header, validated server-side via constant-time comparison (`secrets.compare_digest`):
```http
X-API-Key: <TRACENETX_API_KEY>
```

### Idempotency (`Idempotency-Key`)
Payment scoring (`POST /api/score`) and threat-intel seeding (`POST /api/investigate`) support optional idempotency keys (`Idempotency-Key: <uuid>`) to prevent duplicate graph edge insertions or double-counting during network retries.

### Standard Security Headers (All Responses)
* `X-Content-Type-Options: nosniff`
* `X-Frame-Options: DENY`
* `Referrer-Policy: strict-origin-when-cross-origin`
* Strict env-driven `Access-Control-Allow-Origin` (no wildcard `*`)

---

## 2. Core Endpoints (TraceNetX `:8001`)

### 2.1 Synchronous Hot-Path Transaction Scoring
`POST /api/score`

Evaluates a live payment event in `<50 ms` p99 using a pipelined Redis lookup (with automatic in-memory fallback), YAML rules, Isolation Forest, calibrated XGBoost/LightGBM, and exact TreeSHAP attributions. Enforces $\ge 2$ independent signal families before returning `HOLD`.

**Request Body (`application/json`):**
```json
{
  "tx_id": "TXN-2026-009841",
  "timestamp": "2026-12-05T02:15:30Z",
  "sender_id": "ACC_VICTIM_04",
  "receiver_id": "ACC_MULE_02",
  "receiver_upi": "scam.pay@okaxis",
  "amount": 48500.00,
  "currency": "INR",
  "channel": "UPI",
  "device_id": "dev_9f8a12c",
  "ip_subnet": "103.21.58.0/24"
}
```

**Response (`200 OK`):**
```json
{
  "tx_id": "TXN-2026-009841",
  "decision": "HOLD",
  "risk_score": 0.91,
  "iso_anomaly_score": 0.84,
  "signal_families_triggered": [
    "shieldnetx_watchlist",
    "cold_path_ring_risk",
    "behavioral_velocity"
  ],
  "triggered_rules": [
    "RULE_WATCHLIST_PAYEE_HIT",
    "RULE_HIGH_PASS_THROUGH_1H"
  ],
  "shap_top_reasons": [
    { "feature": "shieldnetx_watchlist_hit", "impact": 0.41 },
    { "feature": "ring_risk_score", "impact": 0.28 },
    { "feature": "pass_through_ratio_1h", "impact": 0.14 },
    { "feature": "amount_zscore", "impact": 0.08 },
    { "feature": "is_new_beneficiary", "impact": 0.05 }
  ],
  "is_cold_start": false,
  "model_version": "cybernetx-v2-xgb-lgbm-iso",
  "latency_ms": 14.2
}
```

---

### 2.2 Context-Aware Dynamic Security Assistant
`POST /api/v1/assistant/analyze`

Evaluates user, transaction, or URL context and returns a structured risk decision (`ALLOW` / `VERIFY` / `HOLD`), human-readable rationale grounded in TreeSHAP/rules, and context-specific next steps.

**Request Body (`application/json`):**
```json
{
  "user_role": "retail_customer",
  "context_type": "standard_transfer",
  "risk_tolerance": "standard",
  "payload": {
    "sender_id": "ACC_102",
    "receiver_id": "ACC_MULE_02",
    "receiver_upi": "scam.pay@okaxis",
    "amount": 25000.0,
    "channel": "UPI",
    "note": "KYC update verification fee"
  }
}
```

**Response (`200 OK`):**
```json
{
  "decision": "HOLD",
  "confidence": 0.91,
  "summary": "Transfer held for investigator review: payee matches an active ShieldNetX phishing watchlist and a corroborated 3-hop mule ring.",
  "signal_families": ["shieldnetx_watchlist", "cold_path_ring_risk"],
  "top_drivers": [
    "Payee UPI flagged by pre-click phishing sensor (ShieldNetX)",
    "Receiver belongs to active high-risk temporal cluster (ring_risk_score=0.88)"
  ],
  "recommended_action": "Do not retry payment. Escalated to human fraud investigator for review.",
  "requires_human_approval_for_freeze": true
}
```

---

### 2.3 Threat-Intel Bridge (ShieldNetX -> TraceNetX)
`POST /api/investigate` *(Requires `X-API-Key`)*

Called asynchronously by `ShieldNetX` (`:8000`) when a phishing URL or malicious APK scores `threat_score >= 70`. Immediately flags the payee in Redis (herd immunity) and seeds the Cold-Path temporal graph.

**Request Body (`application/json`):**
```json
{
  "source": "shieldnetx_sentinel",
  "threat_score": 88,
  "url": "https://kyc-verify-demo.example/pay",
  "payee_upi": "scam.pay@okaxis",
  "account_id": "ACC_MULE_02",
  "phone": "+91-9000000001",
  "domain": "kyc-verify-demo.example",
  "ip_address": "198.51.100.42",
  "signal_families": ["regex_phish", "new_domain_rdap", "ghost_sandbox_form"]
}
```

**Response (`202 Accepted`):**
```json
{
  "status": "seeded",
  "watchlist_updated": true,
  "graph_trace_queued": true,
  "seeded_entities": ["scam.pay@okaxis", "ACC_MULE_02"],
  "note": "Payee flagged as investigative lead; human approval required for account freeze."
}
```

---

### 2.4 Bounded 1–4 Hop Temporal Reverse-Chain Tracer
`GET /intelligence/reverse-chain/{account_id}?max_hops=4&window_minutes=60&amount_tolerance=0.15`

Traces stolen funds forward/backward through the directed graph (`Neo4j` or automatic `NetworkX` fallback) while enforcing monotonic timestamps ($\Delta t \le 60\text{ min}$), amount conservation ($\pm 15\%$ skim band), and intermediate degree caps ($\le 30$).

**Response (`200 OK`):**
```json
{
  "seed_account": "ACC_MULE_02",
  "graph_backend": "networkx_fallback",
  "bounds": {
    "max_hops": 4,
    "window_minutes": 60,
    "amount_tolerance": 0.15,
    "max_intermediate_degree": 30
  },
  "suspected_dealer": "ACC_DEALER_01",
  "chains": [
    {
      "hops": 3,
      "path": ["ACC_VICTIM_04", "ACC_MULE_02", "ACC_MULE_07", "ACC_DEALER_01"],
      "tx_ids": ["TXN-101", "TXN-102", "TXN-103"],
      "elapsed_minutes": 18.5,
      "amount_retained_ratio": 0.91
    }
  ]
}
```

---

### 2.5 Deterministically Verified Evidence Package (STR / FIR)
`GET /evidence/{account_id}`

Generates an STR (FIU-IND) / FIR evidence package and runs `verify_evidence(case, ledger)` to assert **100%** of cited `tx_id`, `account_id`, `upi_id`, `timestamp`, and `amount` fields match the active ledger.

**Response (`200 OK`):**
```json
{
  "case_id": "CASE-ACC_DEALER_01",
  "subject_account": "ACC_DEALER_01",
  "verified": true,
  "verification_summary": {
    "total_citations_checked": 12,
    "verified_citations": 12,
    "mismatches": []
  },
  "report_type": "STR_FIU_IND_DRAFT",
  "cited_transactions": [
    {
      "tx_id": "TXN-103",
      "sender_id": "ACC_MULE_07",
      "receiver_id": "ACC_DEALER_01",
      "amount": 44200.0,
      "timestamp": "2026-12-05T02:34:00Z"
    }
  ]
}
```

---

### 2.6 Investigator Disposition Feedback Loop
`POST /api/v1/feedback` *(Requires `X-API-Key`)*

Captures human analyst decisions (`TRUE_FRAUD`, `FALSE_POSITIVE`, `ESCALATE`), appends an immutable audit record, and updates Redis immediately (`confirmed_fraud=1` / `hops_to_fraud=1` on `TRUE_FRAUD`).

**Request Body (`application/json`):**
```json
{
  "case_id": "CASE-ACC_DEALER_01",
  "account_id": "ACC_DEALER_01",
  "disposition": "TRUE_FRAUD",
  "analyst_id": "analyst_04",
  "notes": "Confirmed 3-hop mule convergence matching victim NCRP report."
}
```

**Response (`200 OK`):**
```json
{
  "status": "recorded",
  "case_id": "CASE-ACC_DEALER_01",
  "disposition": "TRUE_FRAUD",
  "redis_herd_immunity_updated": true,
  "audit_timestamp": "2026-12-05T02:40:12Z"
}
```

---

### 2.7 Health & Resilience Telemetry
`GET /health`

```json
{
  "status": "ok",
  "service": "tracenetx-backend",
  "redis_mode": "connected | memory_fallback",
  "graph_mode": "neo4j | networkx_fallback",
  "models_loaded": true
}
```

---

## 3. Standard Error Envelopes

All validation, authentication, and runtime errors return a consistent JSON structure:

| HTTP Status | Error Code | When Returned |
| :--- | :--- | :--- |
| `400 Bad Request` | `INVALID_REQUEST` | Malformed request semantics or unsupported disposition value |
| `401 Unauthorized` | `MISSING_OR_INVALID_API_KEY` | Missing or invalid `X-API-Key` on protected endpoints |
| `404 Not Found` | `ENTITY_NOT_FOUND` | Account or case ID does not exist in active ledger/graph |
| `422 Unprocessable Entity` | `VALIDATION_ERROR` | Pydantic v2 schema validation failure (negative amount, missing required field) |
| `500 Internal Server Error` | `INTERNAL_ERROR` | Unexpected runtime failure (safe error message; zero stack-trace leakage) |

**Example Error Response (`401 Unauthorized`):**
```json
{
  "error": {
    "code": "MISSING_OR_INVALID_API_KEY",
    "message": "Valid X-API-Key header is required for this endpoint.",
    "request_id": "req_7c19ab34"
  }
}
```