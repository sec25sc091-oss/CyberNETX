"""Graph evidence score (0-100) from transaction structure only. Never reads account names.
Blended with the ML score with calibrated role weights and FRAUDAR hub damping."""
import math

import pandas as pd

from roles import assign_roles

ROLE_EVIDENCE_WEIGHTS = {
    "DEALER": 92.0,
    "KINGPIN": 92.0,
    "SHELL": 90.0,
    "HAWALA": 88.0,
    "CRIMINAL": 88.0,
    "RECRUITER": 78.0,
    "CRYPTO": 75.0,
    "INTERMEDIARY": 72.0,
    "COLLECTOR": 68.0,
    "MULE": 65.0,
    "LEGIT_MERCHANT": 10.0,
    "PAYROLL": 10.0,
    "MERCHANT_HUB": 10.0,
    "VIP": 10.0,
    "NORMAL": 10.0,
    "VICTIM": 8.0,
}


def graph_evidence(df: pd.DataFrame) -> dict:
    """Compute calibrated structural graph evidence (0-100) with FRAUDAR hub damping."""
    d = df[["sender_id", "receiver_id", "amount"]].copy()
    d["amount"] = pd.to_numeric(d["amount"], errors="coerce").fillna(0)
    d = d[d["sender_id"] != d["receiver_id"]]

    ids = set(d["sender_id"]) | set(d["receiver_id"])
    in_amt = d.groupby("receiver_id")["amount"].sum()
    out_amt = d.groupby("sender_id")["amount"].sum()
    in_deg = d.groupby("receiver_id")["sender_id"].nunique()
    out_deg = d.groupby("sender_id")["receiver_id"].nunique()
    roles = assign_roles(df)

    vol = pd.Series({a: in_amt.get(a, 0) + out_amt.get(a, 0) for a in ids})
    vol_pct = vol.rank(pct=True) * 100

    # Detect circular laundering cycles (A -> B -> C -> A)
    adj: dict[str, set[str]] = {}
    for s_id, r_id in zip(d["sender_id"], d["receiver_id"]):
        adj.setdefault(str(s_id), set()).add(str(r_id))
    cycle_nodes: set[str] = set()
    for start in ids:
        for n1 in adj.get(start, ()):
            for n2 in adj.get(n1, ()):
                if n2 == start or start in adj.get(n2, ()):
                    cycle_nodes.update((start, n1, n2))

    out = {}
    for a in ids:
        i, o = in_amt.get(a, 0), out_amt.get(a, 0)
        di, do = in_deg.get(a, 0), out_deg.get(a, 0)
        fwd = o / i if i else 0.0
        hub_damp = 1.0 / math.log(2.0 + di + do)

        s_pass = max(0.0, 1.0 - abs(1.0 - fwd) / 0.5) * 100.0 if di >= 2 else 0.0
        s_source = 100.0 if di == 0 and do >= 2 and roles[a] != "PAYROLL" else 0.0
        s_cycle = 90.0 if a in cycle_nodes else 0.0
        s_fan = min(max(di / 4.0, do / 6.0), 1.0) * 100.0 * min(1.0, hub_damp * 1.4)

        role_name = roles[a]
        s_role = ROLE_EVIDENCE_WEIGHTS.get(role_name, 15.0)
        score = 0.25 * vol_pct[a] + 0.30 * max(s_pass, s_source, s_cycle) + 0.15 * s_fan + 0.30 * s_role

        # Damp legitimate high-degree merchant hubs and payroll distributors via FRAUDAR
        if role_name in {"LEGIT_MERCHANT", "PAYROLL"} or (di >= 4 and fwd <= 0.35):
            score = score * hub_damp

        out[a] = {
            "score": round(float(score), 2),
            "role": role_name,
            "s_role": s_role,
            "in_cycle": a in cycle_nodes,
            "hub_damping": round(float(hub_damp), 4),
        }
    return out
