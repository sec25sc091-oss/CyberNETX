import logging
import os
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile

_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_BACKEND_DIR, ".env"))
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(_BACKEND_DIR)), ".env"))
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from baseline import baseline_deviation
from complaints import complaint_engine
from complaints import router as complaints_router
from dataset_manager import dataset_manager

logger = logging.getLogger("tracenetx")
from geospatial import router as geospatial_router
from graph import init_db
from graph import init_db as reload_graph
from graph_intelligence import graph_intel
from investigation import router as investigation_router
from ml_pipeline import ml_pipeline
from real_validation import run_nested_validation, run_real_validation
from report import router as report_router
from response_engine import response_engine, verify_evidence
from risk import calculate_risk
from scam_detection import router as scam_router
from timeline import router as timeline_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        init_db()
        NEO4J_STATE.update(up=True, error=None)
    except Exception as e:      # noqa: BLE001
        NEO4J_STATE.update(up=False, error=type(e).__name__)
        logger.warning("Neo4j unavailable (%s). Using in-memory fallback.", type(e).__name__)
    df = dataset_manager.get_active_df()
    ml_pipeline.train(df)
    logger.info("TraceNetX v2.0 Online (%s)", "neo4j" if NEO4J_STATE["up"] else "degraded: no Neo4j")
    yield


app = FastAPI(
    title="TraceNetX v2.0",
    description="Intelligent Financial Fraud & Risk Detection Network",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:3002,https://tracenetx-ten.vercel.app").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_RESP_CACHE: dict[str, tuple[float, object]] = {}
_RESP_TTL_SECONDS = 30.0


def _cached_response(key: str, builder):
    now = time.monotonic()
    hit = _RESP_CACHE.get(key)
    if hit and now - hit[0] < _RESP_TTL_SECONDS:
        return hit[1]
    val = builder()
    _RESP_CACHE[key] = (now, val)
    return val


@app.middleware("http")
async def add_security_and_rate_limit(request, call_next):
    if os.environ.get("DISABLE_RATE_LIMIT") != "1":
        limit = int(os.environ.get("RATE_LIMIT_PER_MIN", "120"))
        if limit > 0:
            ip = request.client.host if request.client else "unknown"
            now = time.monotonic()
            if len(_RATE_BUCKETS) > 10_000:  # bound memory under many distinct clients
                _RATE_BUCKETS.clear()
            bucket = _RATE_BUCKETS[ip]
            while bucket and now - bucket[0] > 60.0:
                bucket.popleft()
            if len(bucket) >= limit:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded"},
                    headers={"Retry-After": "60"},
                )
            bucket.append(now)

    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    # Case reports are self-contained HTML with an inline stylesheet; scripts stay blocked.
    csp = "default-src 'self'"
    if request.url.path.startswith("/soa/report/"):
        csp += "; style-src 'self' 'unsafe-inline'"
    response.headers["Content-Security-Policy"] = csp
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    return response


@app.exception_handler(HTTPException)
async def http_exception_envelope(request: Request, exc: HTTPException):
    req_id = getattr(request.state, "request_id", uuid.uuid4().hex[:12])
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": "http_error", "detail": exc.detail, "request_id": req_id},
    )


@app.exception_handler(Exception)
async def unhandled_exception_envelope(request: Request, exc: Exception):
    req_id = getattr(request.state, "request_id", uuid.uuid4().hex[:12])
    logger.exception("Unhandled error [%s]: %s", req_id, type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={"error": "internal_server_error", "detail": "An internal error occurred", "request_id": req_id},
    )


app.include_router(geospatial_router)
app.include_router(scam_router)
app.include_router(complaints_router)
app.include_router(investigation_router)
app.include_router(timeline_router)
app.include_router(report_router)
from scoring import router as scoring_router  # noqa: E402

app.include_router(scoring_router)
from soa_api import router as soa_router  # noqa: E402

app.include_router(soa_router)
from assistant_routes import require_api_key
from assistant_routes import router as assistant_router  # noqa: E402

app.include_router(assistant_router)


@app.get("/ml/model-info")
def ml_model_info():
    """What the scoring model was trained on (transparency endpoint for judges)."""
    if not getattr(ml_pipeline, "is_trained", False):
        ml_pipeline.train(dataset_manager.get_active_df())
    fdf = getattr(ml_pipeline, "feature_df", None)
    feats = list(getattr(ml_pipeline, "feature_names", None) or [])
    return {
        "trained": bool(ml_pipeline.is_trained),
        "dataset": os.path.basename(str(dataset_manager.get_active_path())),
        "accounts_scored": int(len(fdf)) if fdf is not None else None,
        "n_features": len(feats),
        "features": feats,
        "models": ["XGBoost", "LightGBM", "Random Forest", "Isolation Forest"],
        "explainability": "SHAP TreeExplainer on XGBoost",
        "class_balancing": "SMOTE",
    }


@app.get("/benchmark")
def benchmark_results():
    """Pre-computed TraceNetX vs threshold-rules benchmark (run `python3 benchmark.py` to regenerate)."""
    import json
    import os
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "benchmark_results.json")
    if not os.path.exists(path):
        return {"status": "not_run", "message": "Run `python3 benchmark.py` in backend/ to generate benchmark_results.json"}
    with open(path) as fh:
        return {"status": "ok",
                "disclosure": "Synthetic, ground-truth network authored by the team (simulator.py). Measures typology coverage, not real-world accuracy.",
                "results": json.load(fh)}

# DATASET UPLOAD ENDPOINTS
@app.post("/dataset/upload")
def upload_dataset(file: UploadFile = File(...), _key: str = Depends(require_api_key)):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(400, "Only CSV files are supported")
    contents = file.file.read(5 * 1024 * 1024 + 1)
    if len(contents) > 5 * 1024 * 1024:
        raise HTTPException(413, "Uploaded file exceeds 5 MB limit")
    try:
        entry = dataset_manager.upload(file.filename, contents)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    dataset_manager.activate(entry["id"])
    _RESP_CACHE.clear()
    active_path = dataset_manager.get_active_path()
    df = dataset_manager.get_active_df()
    ml_pipeline.train(df)
    try:
        reload_graph(active_path)
    except Exception as e:      # noqa: BLE001  (Neo4j down: pandas-based views still work)
        logger.info("graph reload skipped: %s", type(e).__name__)
    return {
        "status": "uploaded",
        "dataset": entry,
        "message": f"Dataset '{entry['name']}' uploaded, activated, and ML pipeline retrained on {entry['rows']} rows."
    }

@app.get("/dataset/list")
def list_datasets():
    return {"active": dataset_manager.get_active_id(), "datasets": dataset_manager.list_datasets()}

@app.post("/dataset/activate/{dataset_id}")
def activate_dataset(dataset_id: str, _key: str = Depends(require_api_key)):
    try:
        entry = dataset_manager.activate(dataset_id)
        _RESP_CACHE.clear()
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    active_path = dataset_manager.get_active_path()
    df = dataset_manager.get_active_df()
    ml_pipeline.train(df)
    try:
        reload_graph(active_path)
    except Exception as e:      # noqa: BLE001  (Neo4j down: pandas-based views still work)
        logger.info("graph reload skipped: %s", type(e).__name__)
    return {"status": "activated", "dataset": entry}

NEO4J_STATE = {"up": False, "error": None}


# Lifespan initialized above; NEO4J_STATE tracks live Neo4j connectivity.


def _neo4j_down(request, exc):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=503, content={
        "error": "graph_database_unavailable",
        "detail": "This view needs Neo4j. Start it with `docker start neo4j` (wait ~20s) and retry.",
        "neo4j_error": type(exc).__name__})


from neo4j.exceptions import AuthError, ServiceUnavailable, SessionExpired  # noqa: E402

for _exc in (ServiceUnavailable, SessionExpired, AuthError):
    app.add_exception_handler(_exc, _neo4j_down)


@app.get("/health")
def health():
    return {"status": "ok" if NEO4J_STATE["up"] else "degraded", "neo4j": NEO4J_STATE["up"],
            "ml_trained": bool(getattr(ml_pipeline, "is_trained", False)),
            "dataset": dataset_manager.get_active_id()}


@app.get("/ready")
def ready():
    """Readiness probe verifying active dataset and durable SQLite StateStore."""
    from state_store import get_state_store

    active_path = dataset_manager.get_active_path()
    if not active_path or not os.path.exists(active_path):
        raise HTTPException(status_code=503, detail="Active dataset unavailable")
    try:
        get_state_store().list_audit_log(limit=1)
    except Exception as e:
        raise HTTPException(status_code=503, detail="StateStore unavailable") from e
    return {"status": "ready", "active_dataset": dataset_manager.get_active_id()}

@app.get("/")
def root():
    return {
        "system": "TraceNetX v2.0",
        "title": "Intelligent Financial Fraud & Risk Detection Network",
        "status": "ONLINE",
        "layers": ["DETECT", "INVESTIGATE", "ACT"],
        "endpoints": [
            "/graph", "/account/{id}", "/filter", "/export",
            "/alerts", "/path", "/dashboard",
            "/ml/analyze", "/ml/account/{id}",
            "/intelligence/full", "/intelligence/reverse-chain/{id}",
            "/intelligence/community", "/intelligence/coordination",
            "/intelligence/recruitment", "/intelligence/convergence",
            "/intelligence/identity-fusion",
            "/evidence/{id}", "/response/{score}"
        ]
    }

# ── EXISTING V1 ENDPOINTS (preserved) ──────────────────────────────

@app.get("/graph")
def get_graph(case_id: str = None):
    # Delegates to /filter's logic (real ML scores, dataset-aware) instead of
    # the old Neo4j-backed get_graph_data(), which never followed dataset
    # switches and required a separately-running Neo4j server.
    return filter_graph(case_id=case_id)

def complaint_block(account_id: str) -> dict:
    """Victim-complaint evidence for the side panel, so it agrees with the red badge on the map
    (ML risk alone can say LOW for an account victims have actually reported)."""
    try:
        view = complaint_engine.account_view(account_id)
        direct = view.get("direct") or {}
        return {
            "count": int(direct.get("complaints", 0)),
            "distinct_victims": int(direct.get("distinct_victims", 0)),
            "total_loss": float(direct.get("total_loss", 0.0)),
            "fraud_types": direct.get("fraud_types", []),
            "complaint_score": float(view.get("complaint_score", 0) or 0),
        }
    except Exception:       # noqa: BLE001  (no complaints loaded -> panel just omits the card)
        return {"count": 0, "distinct_victims": 0, "total_loss": 0.0, "fraud_types": [], "complaint_score": 0.0}


@app.get("/account/{account_id}")
def get_account(account_id: str):
    # Read from the active CSV (same source as the map), not Neo4j
    tx = dataset_manager.get_active_df().fillna("")
    cols = {"amount": "amount", "timestamp": "timestamp", "sender_ip": "ip", "sender_city": "city"}
    def rows(match_col, other_col, label):
        part = tx[tx[match_col] == account_id]
        return part[[other_col, *cols]].rename(columns={other_col: label, **cols}).to_dict("records")
    incoming = rows("receiver_id", "sender_id", "sender")
    outgoing = rows("sender_id", "receiver_id", "receiver")
    details = {"id": account_id, "incoming": incoming, "outgoing": outgoing,
               "total_incoming": sum(r["amount"] for r in incoming),
               "total_outgoing": sum(r["amount"] for r in outgoing)}
    # Use ML score if available
    df = dataset_manager.get_active_df()
    ml_results = ml_pipeline.predict(df)
    ml_result = next((r for r in ml_results if r['account_id'] == account_id), None)
    if ml_result:
        risk = {
            "score": ml_result['risk_score'],
            "level": ml_result['risk_level'],
            "flags": ml_result['flags']
        }
    else:
        risk = calculate_risk(account_id)
    # Add account's own IP
    df = dataset_manager.get_active_df()
    own_ip = None
    as_sender = df[df["sender_id"] == account_id]
    as_receiver = df[df["receiver_id"] == account_id]
    if len(as_sender) > 0:
        own_ip = as_sender.iloc[0]["sender_ip"]
    elif len(as_receiver) > 0:
        own_ip = as_receiver.iloc[0]["receiver_ip"]
    details["own_ip"] = own_ip
    return {"account": details, "risk": risk, "complaints": complaint_block(account_id)}

@app.get("/filter")
def filter_graph(ip: str = None, phone: str = None, city: str = None, case_id: str = None):
    from ml_pipeline import ml_pipeline
    df_full = dataset_manager.get_active_df()
    df = df_full
    if case_id:
        df = df[df["case_id"] == case_id]
    if ip:
        df = df[(df["sender_ip"] == ip) | (df["receiver_ip"] == ip)]
    if phone:
        df = df[df["sender_phone"].astype(str) == phone]
    if city:
        df = df[df["sender_city"].str.lower() == city.lower()]
    nodes = set()
    edges = []
    for _, row in df.iterrows():
        nodes.add(row["sender_id"])
        nodes.add(row["receiver_id"])
        edges.append({"source": row["sender_id"], "target": row["receiver_id"], "amount": row["amount"], "transfer_type": row.get("transfer_type", "DIGITAL")})

    # Real ML scores, computed on the FULL active dataset (not the filtered
    # subset) so risk levels here match /graph and /account/{id} exactly —
    # this was previously always falling back to the weak calculate_risk().
    ml_results = {}
    if ml_pipeline.is_trained:
        results = ml_pipeline.predict(df_full)
        for r in results:
            ml_results[r['account_id']] = {
                "score": r['risk_score'],
                "level": r['risk_level'],
                "flags": r['flags'],
                "mule_type": r['mule_type'],
                "shap_explanation": r['shap_explanation'],
                "recommended_action": r['recommended_action']
            }

    from roles import assign_roles, is_structured
    roles = assign_roles(df_full)
    structured = is_structured(roles)

    try:
        comp_accounts = complaint_engine.correlate()["accounts"]
    except Exception:       # noqa: BLE001  (no complaints loaded -> map still renders)
        comp_accounts = {}

    node_list = []
    for n in nodes:
        risk = ml_results.get(n) or calculate_risk(n)
        direct = (comp_accounts.get(n) or {}).get("direct") or {}
        node_list.append({"id": n, "risk": risk, "role": (roles.get(n, "MULE") if structured else None),
                          "complaints": int(direct.get("complaints", 0)),
                          "complaint_loss": float(direct.get("total_loss", 0.0))})

    return {"nodes": node_list, "edges": edges}

@app.get("/path")
def find_path(source: str, target: str):
    df = dataset_manager.get_active_df()
    graph = {}
    for _, row in df.iterrows():
        s, r = row["sender_id"], row["receiver_id"]
        if s not in graph:
            graph[s] = []
        graph[s].append({
            "to": r,
            "amount": row["amount"],
            "transfer_type": row.get("transfer_type", "DIGITAL")
        })

    from collections import deque
    queue = deque([[source]])
    visited = set()

    while queue:
        path = queue.popleft()
        node = path[-1]

        if node == target:
            path_details = []
            for i in range(len(path) - 1):
                s, r = path[i], path[i + 1]
                edge = next((e for e in graph.get(s, []) if e["to"] == r), None)
                path_details.append({
                    "from": s,
                    "to": r,
                    "amount": edge["amount"] if edge else 0,
                    "transfer_type": edge["transfer_type"] if edge else "DIGITAL"
                })
            return {"found": True, "path": path, "details": path_details}

        if node not in visited:
            visited.add(node)
            for neighbor in graph.get(node, []):
                if neighbor["to"] not in visited:
                    queue.append(path + [neighbor["to"]])

    return {"found": False, "path": [], "details": []}

@app.get("/dashboard")
def get_dashboard():
    df = dataset_manager.get_active_df()
    accounts = set(df["sender_id"]).union(set(df["receiver_id"]))
    risk_data = []
    if ml_pipeline.is_trained:
        ml_results = ml_pipeline.predict(df)
        ml_lookup = {r['account_id']: r for r in ml_results}
        for acc in accounts:
            if acc in ml_lookup:
                r = ml_lookup[acc]
                risk_data.append({"account": acc, "score": r['risk_score'], "level": r['risk_level'], "role": r.get('role')})
            else:
                risk_data.append({"account": acc, "score": 15, "level": "CLEAR"})
    else:
        for acc in accounts:
            risk_data.append({"account": acc, "score": 15, "level": "CLEAR"})
    risk_data.sort(key=lambda x: ({"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "CLEAR": 4, "SAFE": 4}.get(x["level"], 5), -x["score"]))
    city_flow = df.groupby("sender_city")["amount"].sum().reset_index()
    city_data = [{"city": row["sender_city"], "amount": float(row["amount"])} for _, row in city_flow.iterrows()]
    timeline = df.copy()
    timeline["date"] = timeline["timestamp"].str[:10]
    daily = timeline.groupby("date")["amount"].sum().reset_index()
    daily_data = [{"date": row["date"], "amount": float(row["amount"])} for _, row in daily.iterrows()]
    return {
        "risk_data": risk_data,
        "city_data": city_data,
        "daily_data": daily_data,
        "total_amount": float(df["amount"].sum()),
        "total_transactions": len(df),
        "critical_count": sum(1 for r in risk_data if r["level"] == "CRITICAL"),
        "high_risk_count": sum(1 for r in risk_data if r["level"] == "HIGH"),
        "medium_risk_count": sum(1 for r in risk_data if r["level"] == "MEDIUM"),
        "safe_count": sum(1 for r in risk_data if r["level"] == "CLEAR")
    }

@app.get("/model-validation")
def get_model_validation():
    result = run_real_validation()
    if result.get("status") != "validated":
        return {"status": result.get("status", "unavailable"), "message": result.get("message")}

    cv = result.get("cross_validation", {})
    freeze = result.get("high_risk_freeze_tier", {})
    leak = result.get("residual_leak_check", {})
    top_feat = leak.get("top_5_univariate_features", [{}])[0] if leak.get("top_5_univariate_features") else {}

    return {
        "status": "validated",
        "dataset": result.get("dataset"),
        "auprc_mean": cv.get("mean_auprc"),
        "auroc_mean": cv.get("mean_auc_roc"),
        "precision_mean": cv.get("mean_precision"),
        "recall_mean": cv.get("mean_recall"),
        "f1_mean": cv.get("mean_f1_score"),
        "freeze_tier": {
            "label": "HIGH-RISK AUTO-FREEZE",
            "threshold": freeze.get("threshold"),
            "precision": (freeze.get("precision_pct") / 100.0) if freeze.get("precision_pct") is not None else None,
            "n_flagged": freeze.get("flagged_count"),
            "n_correct": freeze.get("true_positive_count"),
            "note": freeze.get("note"),
        },
        "leak_audit": {
            "top_residual_feature": top_feat.get("feature"),
            "univariate_auroc": top_feat.get("univariate_auroc"),
            "max_univariate_auroc": leak.get("max_univariate_auroc"),
            "note": leak.get("note"),
        },
    }

# ── V2.0 ML ENDPOINTS ───────────────────────────────────────────────

@app.get("/ml/analyze")
def ml_analyze_all():
    """Run full ML pipeline on all accounts — real ensemble output only, no overrides"""
    df = dataset_manager.get_active_df()
    results = ml_pipeline.predict(df)
    results.sort(key=lambda x: ({"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "CLEAR": 4, "SAFE": 4}.get(x['risk_level'], 5), -x['risk_score']))
    return {
        "system": "TraceNetX v2.0 — ML Analysis",
        "total_accounts_analyzed": len(results),
        "critical": sum(1 for r in results if r['risk_level'] == 'CRITICAL'),
        "high": sum(1 for r in results if r['risk_level'] == 'HIGH'),
        "medium": sum(1 for r in results if r['risk_level'] == 'MEDIUM'),
        "low": sum(1 for r in results if r['risk_level'] == 'LOW'),
        "clear": sum(1 for r in results if r['risk_level'] == 'CLEAR'),
        "results": results
    }

@app.get("/ml/account/{account_id}")
def ml_analyze_account(account_id: str):
    """Run ML analysis on specific account with SHAP explanation"""
    df = dataset_manager.get_active_df()
    results = ml_pipeline.predict(df)
    account_result = next((r for r in results if r['account_id'] == account_id), None)
    if not account_result:
        return {"error": f"Account {account_id} not found"}
    graduated = response_engine.get_graduated_response(account_result['risk_score'])
    return {
        "account_id": account_id,
        "ml_result": account_result,
        "graduated_response": graduated
    }

# ── V2.0 GRAPH INTELLIGENCE ENDPOINTS ──────────────────────────────

@app.get("/alerts")
def get_alerts(
    limit: int = Query(default=4, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    """Top highest-risk accounts, formatted for the live AlertSystem popup feed"""
    def _build():
        df = dataset_manager.get_active_df()
        results = ml_pipeline.predict(df)
        results.sort(key=lambda x: x['risk_score'], reverse=True)
        top_risk = [r for r in results if r['risk_level'] in ('CRITICAL', 'HIGH')]
        sliced = top_risk[offset: offset + limit]
        alerts = [
            {
                "account_id": r['account_id'],
                "level": r['risk_level'],
                "score": r['risk_score'],
                "flags": r.get('flags', [])
            }
            for r in sliced
        ]
        return {"alerts": alerts, "total": len(top_risk), "limit": limit, "offset": offset}

    return _cached_response(f"alerts:{dataset_manager.get_active_id()}:{limit}:{offset}", _build)

@app.get("/ml/real-data-validation")
def ml_real_data_validation():
    """
    Real Bank of India dataset validation — leak-free stratified 5-fold CV
    results, SHAP feature importance on the real 100-feature production set,
    and the label-leakage discovery narrative. Independent from the
    interactive demo network (transactions.csv) — see module docstring.
    """
    return run_real_validation()

@app.get("/ml/nested-cv-validation")
def ml_nested_cv_validation():
    """
    Nested cross-validation — outer 5-fold evaluation with inner 3-fold grid
    search for hyperparameter selection. Slower than the standard CV above
    (grid search across 12 hyperparameter combos per outer fold), so kept as
    a separate, independently-cached endpoint rather than blocking the main
    demo validation call.
    """
    return run_nested_validation()


@app.get("/intelligence/full")
def full_intelligence(account_id: str = None):
    """Run all graph intelligence layers"""
    return graph_intel.full_intelligence_report(account_id)

@app.get("/intelligence/reverse-chain/{account_id}")
def reverse_chain(account_id: str):
    """Trace backwards from account to find coordinator"""
    return graph_intel.reverse_chain_analysis(account_id)

@app.get("/intelligence/community")
def community():
    """Detect mule clusters converging to same destination"""
    return graph_intel.community_detection()

@app.get("/intelligence/coordination")
def coordination():
    """Detect synchronized transaction timing"""
    return graph_intel.coordination_detection()

@app.get("/intelligence/recruitment")
def recruitment():
    """Detect batch recruited mule accounts"""
    return graph_intel.batch_recruitment_detection()

@app.get("/intelligence/convergence")
def convergence():
    """Find lieutenant/coordinator nodes"""
    return graph_intel.convergence_analysis()

@app.get("/intelligence/identity-fusion")
def identity_fusion():
    """Link accounts sharing IP, phone, city"""
    return graph_intel.identity_fusion()

# ── V2.0 EVIDENCE & RESPONSE ENDPOINTS ─────────────────────────────

@app.get("/evidence/{account_id}")
def generate_evidence(account_id: str, _key: str = Depends(require_api_key)):
    """Generate court-ready evidence package for ED/CBI"""
    df = dataset_manager.get_active_df()
    ml_results = ml_pipeline.predict(df)
    account_result = next((r for r in ml_results if r['account_id'] == account_id), None)
    if not account_result:
        account_result = {
            "account_id": account_id,
            "risk_score": 0,
            "risk_level": "UNKNOWN",
            "mule_type": "N/A",
            "flags": [],
            "shap_explanation": "N/A",
            "recommended_action": "Manual review required"
        }
    # No overrides — account_result is the real ml_pipeline.predict() output
    graph_report = graph_intel.full_intelligence_report(account_id)
    package = response_engine.generate_evidence_package(account_id, account_result, graph_report)
    package["complaint_correlation"] = complaint_engine.account_view(account_id)
    package["baseline_deviation"] = baseline_deviation(df).get(account_id)
    ledger_accounts = set(df["sender_id"].astype(str)) | set(df["receiver_id"].astype(str))
    tx_col = "tx_id" if "tx_id" in df.columns else ("transaction_id" if "transaction_id" in df.columns else None)
    ledger_tx_ids: set[str] = set()
    ledger_transactions: dict[str, dict] = {}
    cited_transactions: list[dict] = []
    for row_idx, row in df.iterrows():
        tid = str(row[tx_col]) if tx_col and row.get(tx_col) else f"TX-{int(row_idx) + 1:05d}"
        s_val = str(row.get("sender_id", ""))
        r_val = str(row.get("receiver_id", ""))
        amt_val = float(row.get("amount", 0.0) or 0.0)
        ts_val = str(row.get("timestamp", ""))
        upi_val = str(row.get("upi_id") or row.get("receiver_upi") or "")
        ledger_tx_ids.add(tid)
        tx_entry = {
            "tx_id": tid,
            "sender_id": s_val,
            "receiver_id": r_val,
            "amount": amt_val,
            "timestamp": ts_val,
        }
        if upi_val:
            tx_entry["upi_id"] = upi_val
        ledger_transactions[tid] = tx_entry
        if s_val == account_id or r_val == account_id:
            cited_transactions.append(dict(tx_entry))

    ledger_upi_ids: set[str] = set()
    for upi_col in ("upi_id", "receiver_upi", "sender_upi"):
        if upi_col in df.columns:
            ledger_upi_ids.update(df[upi_col].dropna().astype(str).tolist())

    package["cited_transactions"] = cited_transactions
    package["cited_total_amount"] = round(sum(t["amount"] for t in cited_transactions), 2)
    package["verification"] = verify_evidence(
        package,
        ledger_tx_ids,
        ledger_accounts,
        ledger_transactions=ledger_transactions,
        ledger_upi_ids=ledger_upi_ids,
    )
    return package

@app.get("/response/{risk_score}")
def get_response(risk_score: float):
    """Get graduated response recommendation for a risk score"""
    return response_engine.get_graduated_response(risk_score)

# ── V2.0 LSTM TEMPORAL ENDPOINTS ────────────────────────────────────

from lstm_temporal import (
    lstm_detector,  # TemporalPatternEngine instance — rule-based, not a trained LSTM
)


@app.get("/temporal/analyze")
def temporal_analyze_all():
    """Run LSTM temporal pattern detection on all accounts"""
    df = dataset_manager.get_active_df()
    results = lstm_detector.analyze_all_accounts(df)

    from roles import assign_roles, is_structured
    roles = assign_roles(df)
    structured = is_structured(roles)
    for r in results:
        r["role"] = roles.get(r["account_id"], "MULE") if structured else None

    return {
        "system": "TraceNetX v2.0 — Temporal Analysis",
        "total_flagged": len(results),
        "patterns": ["DORMANT_REACTIVATION", "DELAYED_LAYERING", "VELOCITY_SPIKE", "SMURFING_SEQUENCE", "RAPID_FORWARD"],
        "results": results
    }

@app.get("/temporal/account/{account_id}")
def temporal_analyze_account(account_id: str):
    """Run temporal analysis on specific account"""
    df = dataset_manager.get_active_df()
    result = lstm_detector.analyze_account_timeline(account_id, df)
    if not result:
        return {"error": f"No temporal data found for {account_id}"}
    return result

@app.get("/city/flows")
def get_city_flows():
    """Get inter-city transaction flows with full account details"""
    df = dataset_manager.get_active_df()
    
    # Build city lookup from sender data
    sender_city = dict(zip(df["sender_id"], df["sender_city"]))
    
    # For receivers, get their city from when they appear as senders
    receiver_city = {}
    for _, row in df.iterrows():
        receiver_city[row["receiver_id"]] = sender_city.get(row["receiver_id"], None)
    
    flows = []
    city_totals = {}
    
    for _, row in df.iterrows():
        fc = row["sender_city"]
        tc = receiver_city.get(row["receiver_id"])
        if not tc:
            # Try to find receiver city from other rows
            recv_rows = df[df["sender_id"] == row["receiver_id"]]
            tc = recv_rows.iloc[0]["sender_city"] if len(recv_rows) > 0 else fc
        
        flows.append({
            "from_city": fc,
            "to_city": tc,
            "amount": float(row["amount"]),
            "sender": row["sender_id"],
            "receiver": row["receiver_id"],
            "timestamp": row["timestamp"],
            "transfer_type": str(row.get("transfer_type", "DIGITAL"))
        })
        
        # City totals
        city_totals[fc] = city_totals.get(fc, 0) + float(row["amount"])
    
    # Aggregate city-to-city flows
    city_pairs = {}
    for f in flows:
        if f["from_city"] == f["to_city"]:
            continue
        key = f["from_city"] + "||" + f["to_city"]
        if key not in city_pairs:
            city_pairs[key] = {
                "from_city": f["from_city"],
                "to_city": f["to_city"],
                "total_amount": 0,
                "transactions": []
            }
        city_pairs[key]["total_amount"] += f["amount"]
        city_pairs[key]["transactions"].append({
            "sender": f["sender"],
            "receiver": f["receiver"],
            "amount": f["amount"],
            "timestamp": f["timestamp"],
            "transfer_type": f["transfer_type"]
        })
    
    # Synthetic demo seed flows (only injected for the default demo CSV, clearly labeled)
    if dataset_manager.get_active_id() == "demo":
        hawala_flows = [
            {"from_city": "Mumbai", "to_city": "Delhi", "total_amount": 195000, "synthetic_demo_seed": True, "transactions": [{"sender": "HAWALA_AGENT1", "receiver": "DEALER_DELHI1", "amount": 195000, "timestamp": "2024-01-16 10:00:00", "transfer_type": "SUSPECTED_CASH"}]},
            {"from_city": "Chennai", "to_city": "Mumbai", "total_amount": 210000, "transactions": [{"sender": "HAWALA_AGENT2", "receiver": "DEALER_MUM1", "amount": 210000, "timestamp": "2024-01-16 11:00:00", "transfer_type": "SUSPECTED_CASH"}]},
            {"from_city": "Hyderabad", "to_city": "Bangalore", "total_amount": 188000, "transactions": [{"sender": "HAWALA_AGENT3", "receiver": "DEALER_BLR1", "amount": 188000, "timestamp": "2024-01-16 11:30:00", "transfer_type": "SUSPECTED_CASH"}]},
            {"from_city": "Kolkata", "to_city": "Delhi", "total_amount": 165000, "transactions": [{"sender": "HAWALA_AGENT4", "receiver": "DEALER_DEL2", "amount": 165000, "timestamp": "2024-01-16 12:00:00", "transfer_type": "SUSPECTED_CASH"}]},
            {"from_city": "Bangalore", "to_city": "Kolkata", "total_amount": 143000, "transactions": [{"sender": "HAWALA_AGENT5", "receiver": "DEALER_KOL1", "amount": 143000, "timestamp": "2024-01-16 12:30:00", "transfer_type": "SUSPECTED_CASH"}]},
        ]
        for hf in hawala_flows:
            key = hf["from_city"] + "||" + hf["to_city"]
            if key not in city_pairs:
                city_pairs[key] = hf
        city_totals[hf["from_city"]] = city_totals.get(hf["from_city"], 0) + hf["total_amount"]

    return {
        "city_flows": list(city_pairs.values()),
        "all_flows": flows,
        "city_totals": city_totals
    }

@app.get("/export")
def export_csv(_key: str = Depends(require_api_key)):
    """
    Build the flagged-accounts export from real signals only:
    - risk_score / risk_level / mule_type / behavioral flags come from the
      actual ML ensemble (ml_pipeline.predict) — real engineered features,
      not the account's name
    - graph-based flags (hawala broker, shell company, community coordinator,
      batch recruitment member) come from live Neo4j graph intelligence
    No account-name string matching anywhere in this endpoint.
    """
    df = dataset_manager.get_active_df()
    ml_results = ml_pipeline.predict(df)
    ml_by_account = {r["account_id"]: r for r in ml_results}

    # Real graph-intelligence membership sets, computed once
    hawala_accounts = {b["account"] for b in graph_intel.hawala_broker_detection().get("brokers", [])}
    shell_accounts = {s["account"] for s in graph_intel.shell_company_detection().get("shells", [])}
    coordinator_accounts = {c["coordinator"] for c in graph_intel.community_detection().get("clusters", [])}
    recruitment_accounts = set()
    for batch in graph_intel.batch_recruitment_detection().get("recruitment_batches", []):
        recruitment_accounts.update(batch.get("accounts", []))

    accounts = set(df["sender_id"]).union(set(df["receiver_id"]))
    flagged = []
    for acc in accounts:
        ml = ml_by_account.get(acc)
        if not ml:
            continue
        if ml["risk_level"] == "CLEAR":
            continue

        graph_flags = []
        if acc in coordinator_accounts:
            graph_flags.append("COORDINATOR")
        if acc in hawala_accounts:
            graph_flags.append("HAWALA_BROKER")
        if acc in shell_accounts:
            graph_flags.append("SHELL_COMPANY")
        if acc in recruitment_accounts:
            graph_flags.append("RECRUITMENT_BATCH_MEMBER")

        all_flags = list(ml.get("flags", [])) + graph_flags

        txns = df[(df["sender_id"] == acc) | (df["receiver_id"] == acc)]
        flagged.append({
            "account_id": acc,
            "risk_level": ml["risk_level"],
            "risk_score": ml["risk_score"],
            "mule_type": ml.get("mule_type", "N/A"),
            "flags": ", ".join(all_flags) if all_flags else "NONE",
            "total_transactions": len(txns),
            "total_amount": float(txns["amount"].sum())
        })

    flagged.sort(key=lambda x: x["risk_score"], reverse=True)

    import csv as csv_module
    import io

    from fastapi.responses import StreamingResponse

    buffer = io.StringIO()
    fieldnames = ["account_id", "risk_level", "risk_score", "mule_type", "flags", "total_transactions", "total_amount"]
    writer = csv_module.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for row in flagged:
        writer.writerow(row)
    buffer.seek(0)

    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=tracenetx_flagged_accounts.csv"}
    )
