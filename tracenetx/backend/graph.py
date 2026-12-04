import os
from neo4j import GraphDatabase
import pandas as pd

URI = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
AUTH = (os.environ.get("NEO4J_USER", "neo4j"), os.environ.get("NEO4J_PASSWORD", "password123"))
driver = GraphDatabase.driver(URI, auth=AUTH)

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
    from ml_pipeline import ml_pipeline
    from dataset_manager import dataset_manager
    import pandas as pd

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
                "transfer_type": record["transfer_type"]
            })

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
        return {
            "id": account_id,
            "incoming": incoming,
            "outgoing": outgoing,
            "total_incoming": sum(r["amount"] for r in incoming),
            "total_outgoing": sum(r["amount"] for r in outgoing)
        }
