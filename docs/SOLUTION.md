# CyberNetX: Intelligent Financial Fraud and Risk Detection Network

**Detect. Trace. Act.**

**Track:** PS-FIN-03 | **Team OMEGA 404:** Shravan Khanal C, Kishore V, Dharnish

> Fraud hides when transactions are checked one by one. CyberNetX returns an Allow / Verify / Hold decision per payment through an API, connects the accounts behind it, and shows investigators why.

## 1. The problem

- Indians reported losing **₹22,495 crore** to cyber fraud in 2025 across **24 lakh+ complaints** (MHA figures from I4C/NCRP).
- Stolen money moves through layers of mule accounts, so a single transaction can look normal while the chain does not.
- Freezing one mule does not stop the coordinator.
- Blocking too aggressively hurts genuine customers.

## 2. Our solution

| Layer | What it does |
|---|---|
| **TraceNetX (core)** | Scores transactions, builds the account graph, traces fund chains, ranks cases, explains each alert |
| **ShieldNetX (early warning)** | Checks tapped links before the page opens and passes scam payee details to TraceNetX |
| **Investigator Workbench** | Spider Map, alert queue, evidence package, human decision |

**What sets us apart**
1. **Two entry points:** live transactions, plus early warning from scam links.
2. **Backward tracing:** from the exit of funds towards the likely coordinator.
3. **Checked evidence:** cited IDs and amounts are matched against the ledger.
4. **Proportionate action:** Allow, Verify or Hold, not just block.

## 3. Architecture

```mermaid
flowchart LR
    TX[Payments: bank, wallet, gateway, merchant] --> HOT
    LINK[ShieldNetX link check] -->|payee seed| BRIDGE[/api/investigate/]
    EVT[Login, device, SIM events] --> HOT
    HOT[Hot path /api/score<br/>rules + anomaly + ML] <--> REDIS[(Redis profiles<br/>and watchlist)]
    BRIDGE --> REDIS
    BRIDGE --> COLD
    HOT -->|async edges| COLD[Cold path graph<br/>tracing + communities]
    COLD -->|ring risk| REDIS
    HOT --> DEC{Allow / Verify / Hold}
    COLD --> VER[Evidence verifier] --> UI[Investigator workbench]
    DEC --> UI
    UI -->|labels| LEARN[Retrain, compare, approve]
    LEARN --> HOT
```

## 4. Detection engine

### 4.1 Behavioural profiles
Each account has a rolling baseline: usual amount, frequency, hours, payees, pass-through ratio (money out vs money in) and, where the bank supplies them, usual devices and locations.

### 4.2 Hot path (target under 50 ms)
- YAML rules for known patterns
- Isolation Forest for unusual behaviour
- Calibrated XGBoost and LightGBM for known fraud
- 1 to 2 hop counters, watchlist flags and precomputed ring risk from Redis
- TreeSHAP reasons for the model's score

### 4.3 Cold path (asynchronous graph)
- Time-ordered tracing over 1 to 4 hops, within 60 minutes per hop and ±15% of the amount
- Gated Louvain community risk, with decay by hops and time
- Hub damping so large merchants do not pollute clusters
- NetworkX fallback if Neo4j is unavailable

**Slow and split transfers:** a second, scheduled pass over longer windows (24 hours to 30 days) sums split amounts across paths, catching what the 60-minute tracer misses.

**Busy accounts:** accounts above the 30-connection cap are not ignored. They go to a separate aggregated analysis, because a dealer or fake merchant can be a hub.

### 4.4 Threat-specific detectors

| Threat | Signals | Response |
|---|---|---|
| **Account takeover** | New device or location, password or SIM change, then a large transfer to a new payee | Verify or Hold |
| **Identity theft / synthetic identity** | Shared phone, device or document reference across unrelated accounts; new account with high activity | Review |
| **Fake merchant** | New merchant, sudden payments from unrelated users, fast cash-out, complaint or refund spikes | Review settlement |
| **Mule chain** | Fast pass-through, many-in and few-out, chain continuity | Verify or Hold, trace |
| **Coordinated ring** | Dense community, shared infrastructure, synchronised timing | Open a ring case |
| **Phishing-led fraud** | Payee seeded by ShieldNetX or complaints | Raise risk on future transfers |

## 5. Risk scoring and decisions

Evidence is grouped into four families: **behaviour, model, graph and threat intelligence.**

| Decision | When | Customer experience |
|---|---|---|
| **Allow** | Low risk | No friction |
| **Verify** | Medium risk, or one strong signal | Step-up authentication |
| **Hold** | High risk, with at least 2 independent families agreeing | Temporary hold and human review |

**Alert priority** considers risk score, amount at risk, number of linked victims and how quickly funds are moving.

## 6. Adapting to new fraud

1. Investigator marks each case Confirm Fraud or False Positive.
2. Confirmed flags update the watchlist immediately.
3. Labels are collected for scheduled retraining.
4. A new model runs in **shadow mode** beside the current one.
5. It is deployed only if it catches more without raising false positives, with rollback available.
6. Drift in inputs and scores is monitored.

## 7. Investigator workbench

- Ranked alert and case queue
- Spider Map showing roles: dealer, recruiter, mule, merchant, exit point
- Plain-language reasons with SHAP bars
- Timeline of the money trail
- STR and FIR draft export
- Audit log of every score, model version and human decision

**What "verified" means:** the cited transaction IDs, accounts, amounts and times exist in the ledger. It does **not** mean a person is guilty. A human investigator decides.

## 8. ShieldNetX: early warning

- Chrome extension and Android default link handler
- Link signals: domain age, certificate logs, DNS and hosting reputation, lookalike names, sandbox inspection of the page, APK analysis
- Extracts payee details when the scam page exposes them
- Optional guardian alert

**Limit:** Android passes ShieldNetX only the links that apps send to the default handler. Links opened inside an app's own browser may not reach it.

## 9. Privacy, security and governance

- ShieldNetX reads no message bodies, contacts, OTPs or PINs.
- The link is sent to the server for analysis, since the sandbox needs it to open the page. Links can carry personal tokens, so they should be stripped or deleted after analysis.
- Planned controls: role-based access, encryption, account ID tokenisation, retention limits.
- DPDP Act review before any pilot.
- Flags are investigative leads, not automatic account freezes.
- Customers need a way to appeal a hold.

## 10. Validation

**Offline, BOI CyberShield 2026 dataset** (9,082 accounts, 81 confirmed mules; stratified 5-fold CV, scaler and SMOTE fitted on training folds only):

| AUPRC | ROC-AUC | Precision | Recall |
|---|---|---|---|
| 0.93 | 0.996 | 0.97 | 0.81 |

We found and removed a leakage field that had inflated AUC to 0.9999.

**Scope:** these results cover mule-account classification only. They do not measure graph tracing, ShieldNetX or latency.

**Synthetic demo:** 21 accounts and 42 transactions, used only to show the workflow.

**Pilot metrics:** precision and recall, false-positive rate on genuine payments, p99 latency, time to trace, and value held before cash-out.

## 11. Build status

| Component | Status |
|---|---|
| ShieldNetX link checking | Working (`shieldnetx/sentinel-backend`, `malware-sandbox`, Chrome extension) |
| ShieldNetX to TraceNetX payee seeding | Planned |
| `POST /api/score` (Allow / Verify / Hold) | Working, account-level scoring from the trained pipeline; Redis profile store is Planned |
| Isolation Forest in scoring | Working (part of the ensemble, see `/ml/model-info`) |
| Graph tracing and communities | Working (`trail.py`, `graph_intelligence.py`, `/intelligence/*`) |
| Evidence package and SHAP reasons | Working (`/evidence/{id}`, `/ml/account/{id}`) |
| Spider Map workbench | Working (`tracenetx/frontend/tracenetx-ui`) |
| Takeover, identity and merchant detectors | Planned |
| Long-window and hub analysis | Planned |
| Retraining, shadow mode, drift monitoring | Planned |

## 12. Demo (90 seconds)

1. Open a simulated phishing link; ShieldNetX blocks it and extracts the payee.
2. TraceNetX receives the seed and highlights the chain to the top-ranked dealer lead.
3. A different user sends money into that ring; the decision is Hold, with reasons.
4. A genuine payment goes through as Allow.
5. The investigator opens the verified evidence and records a decision.

## 13. Impact and business model

| Who | Benefit |
|---|---|
| People | Free early warning |
| Banks, fintechs, gateways | Paid risk API and TraceNetX licence |
| Investigators | Faster, explained case files |

## 14. Roadmap

1. **Next:** the three threat detectors, long-window tracing, feedback retraining.
2. **Pilot:** one partner, shadow mode, no customer-facing blocks.
3. **Scale:** streaming pipeline, high-availability graph database, load testing.
4. **Network:** consented multi-institution threat sharing.

## 15. Known limitations

- Needs bank or partner transaction data for real use.
- Protecting non-users requires the bank to call our API.
- Visibility ends where money leaves the participating institutions.
- Patient or well-disguised fraud can still get through.
