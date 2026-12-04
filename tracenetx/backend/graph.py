import os

import networkx as nx
import pandas as pd
from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError

URI = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
AUTH = (os.environ.get("NEO4J_USER", "neo4j"), os.environ.get("NEO4J_PASSWORD", ""))
driver = GraphDatabase.driver(URI, auth=AUTH)


def _build_nx_graph(df: pd.DataFrame) -> nx.DiGraph:
    g = nx.DiGraph()
    for r in df.itertuples():
        g.add_edge(
            r.sender_id,
            r.receiver_id,
            amount=float(r.amount),
            ip=getattr(r, "sender_ip", None),
            city=getattr(r, "sender_city", None),
            timestamp=str(getattr(r, "timestamp", "")),
            case_id=getattr(r, "case_id", None),
            transfer_type=getattr(r, "transfer_type", "DIGITAL"),
        )
    return g

def init_db(csv_path="transactions.csv"):
    df = pd.read_csv(csv_path)
    if "transfer_type" not in df.columns:
        df["transfer_type"] = "DIGITAL"
    rows = [dict(sender=r["sender_id"], receiver=r["receiver_id"], amount=float(r["amount"]),
                 timestamp=r["timestamp"], ip=r["sender_ip"], phone=str(r["sender_phone"]),
                 city=r["sender_city"], case_id=r["case_id"], transfer_type=r["transfer_type"])
            for _, r in df.iterrows()]
    q = """
        UNWIND $rows AS row
        MERGE (s:Account {id: row.sender})
        MERGE (r:Account {id: row.receiver})
        CREATE (s)-[:TRANSFER {amount: row.amount, timestamp: row.timestamp,
                sender_ip: row.ip, sender_phone: row.phone, sender_city: row.city,
                case_id: row.case_id, transfer_type: row.transfer_type}]->(r)
    """
    with driver.session() as session:
        session.run("MATCH (n) DETACH DELETE n")
        for i in range(0, len(rows), 1000):
            session.run(q, rows=rows[i:i + 1000])

def get_graph_data(case_id=None):
    import pandas as pd

    from dataset_manager import dataset_manager
    from ml_pipeline import ml_pipeline

    df = pd.read_csv(dataset_manager.get_active_path())

    # Get ML scores if trained
    ml_results = {}
    if ml_pipeline.is_trained:
        results = ml_pipeline.predict(df)
        for r in results:
            ml_results[r['account_id']] = {
                "score": r['risk_score'],
                "level": r['risk_level'],
                "flags": r['flags'],
                "mule_type": r['mule_type'],
                "shap_explanation": r['shap_explanation'],
                "recommended_action": r['recommended_action']
            }

    try:
        with driver.session() as session:
            if case_id:
                result = session.run("""
                    MATCH (s:Account)-[t:TRANSFER {case_id: $case_id}]->(r:Account)
                    RETURN s.id as source, r.id as target,
                           t.amount as amount, t.sender_ip as ip, t.sender_city as city
                """, case_id=case_id)
            else:
                result = session.run("""
                    MATCH (s:Account)-[t:TRANSFER]->(r:Account)
                    RETURN s.id as source, r.id as target,
                           t.amount as amount, t.sender_ip as ip, t.sender_city as city,
                           t.transfer_type as transfer_type
                """)

            nodes = set()
            edges = []
            for record in result:
                nodes.add(record["source"])
                nodes.add(record["target"])
                edges.append({
                    "source": record["source"],
                    "target": record["target"],
                    "amount": record["amount"],
                    "ip": record["ip"],
                    "city": record["city"],
                    "transfer_type": record.get("transfer_type", "DIGITAL"),
                })
    except (DriverError, Neo4jError, OSError):
        sub = df[df["case_id"] == case_id] if (case_id and "case_id" in df.columns) else df
        g = _build_nx_graph(sub)
        nodes = set(g.nodes())
        edges = [
            {
                "source": u,
                "target": v,
                "amount": data.get("amount"),
                "ip": data.get("ip"),
                "city": data.get("city"),
                "transfer_type": data.get("transfer_type", "DIGITAL"),
            }
            for u, v, data in g.edges(data=True)
        ]

    from risk import calculate_risk
    node_list = []
    for n in nodes:
        if n in ml_results:
            risk = ml_results[n]
        else:
            risk = calculate_risk(n)
        node_list.append({"id": n, "risk": risk})

    EXCLUDE = {"ACC_DUMMY1", "ACC_DUMMY2", "ACC_DUMMY3"}
    node_list = [n for n in node_list if n["id"] not in EXCLUDE]
    edges = [e for e in edges if e["source"] not in EXCLUDE and e["target"] not in EXCLUDE]
    return {"nodes": node_list, "edges": edges}

def get_account_details(account_id: str):
    try:
        with driver.session() as session:
            incoming = session.run("""
                MATCH (s:Account)-[t:TRANSFER]->(r:Account {id: $id})
                RETURN s.id as sender, t.amount as amount,
                       t.sender_ip as ip, t.sender_city as city, t.timestamp as timestamp
            """, id=account_id).data()
            outgoing = session.run("""
                MATCH (s:Account {id: $id})-[t:TRANSFER]->(r:Account)
                RETURN r.id as receiver, t.amount as amount, t.timestamp as timestamp,
                       t.sender_ip as ip, t.sender_city as city
            """, id=account_id).data()
    except (DriverError, Neo4jError, OSError):
        from dataset_manager import dataset_manager
        g = _build_nx_graph(dataset_manager.get_active_df())
        incoming = [
            {"sender": u, "amount": d["amount"], "ip": d["ip"], "city": d["city"], "timestamp": d["timestamp"]}
            for u, v, d in g.in_edges(account_id, data=True)
        ] if account_id in g else []
        outgoing = [
            {"receiver": v, "amount": d["amount"], "ip": d["ip"], "city": d["city"], "timestamp": d["timestamp"]}
            for u, v, d in g.out_edges(account_id, data=True)
        ] if account_id in g else []
    return {
        "id": account_id,
        "incoming": incoming,
        "outgoing": outgoing,
        "total_incoming": sum(r["amount"] for r in incoming),
        "total_outgoing": sum(r["amount"] for r in outgoing),
    }
