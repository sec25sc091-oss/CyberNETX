"""Graph calibration tests verifying FRAUDAR merchant hub damping and calibrated role weights."""
import pandas as pd

from graph_evidence import graph_evidence
from roles import assign_roles


def test_legitimate_merchant_hub_stays_low_risk():
    """High fan-in merchant with low pass-through must be classified LEGIT_MERCHANT and damped."""
    rows = [
        {"sender_id": f"BUYER_{i}", "receiver_id": "SHOP_HUB", "amount": 250 + i * 75}
        for i in range(1, 10)
    ]
    # Small refund/expense outflow (~10% pass-through)
    rows.append({"sender_id": "SHOP_HUB", "receiver_id": "SUPPLIER_1", "amount": 400})
    df = pd.DataFrame(rows)

    roles = assign_roles(df)
    ev = graph_evidence(df)

    assert roles["SHOP_HUB"] == "LEGIT_MERCHANT"
    assert ev["SHOP_HUB"]["s_role"] <= 15.0
    assert ev["SHOP_HUB"]["score"] < 30.0


def test_normal_account_never_gets_s_role_100():
    """Non-MULE normal account must receive low role weight (<= 15), never s_role = 100."""
    df = pd.DataFrame([
        {"sender_id": "FAMILY_A", "receiver_id": "FAMILY_B", "amount": 1500},
        {"sender_id": "FAMILY_B", "receiver_id": "FAMILY_C", "amount": 300},
    ])
    roles = assign_roles(df)
    ev = graph_evidence(df)

    assert roles["FAMILY_A"] == "NORMAL"
    assert roles["FAMILY_B"] == "NORMAL"
    assert ev["FAMILY_A"]["s_role"] < 20.0
    assert ev["FAMILY_B"]["s_role"] < 20.0


def test_coordinated_laundering_chain_scores_higher_than_legitimate_transfers():
    """Fan-in -> intermediary -> dealer rapid pass-through scores much higher than family transfers."""
    rows = [
        # Legitimate family pair
        {"sender_id": "FAM_1", "receiver_id": "FAM_2", "amount": 1200},
        # Coordinated ring: 3 intermediaries (each 3 senders) -> DEALER_X -> EXIT_CRYPTO
        {"sender_id": "SRC_1", "receiver_id": "INTERM_1", "amount": 10000},
        {"sender_id": "SRC_2", "receiver_id": "INTERM_1", "amount": 10000},
        {"sender_id": "SRC_3", "receiver_id": "INTERM_1", "amount": 10000},
        {"sender_id": "INTERM_1", "receiver_id": "DEALER_X", "amount": 29500},
        {"sender_id": "SRC_4", "receiver_id": "INTERM_2", "amount": 10000},
        {"sender_id": "SRC_5", "receiver_id": "INTERM_2", "amount": 10000},
        {"sender_id": "SRC_6", "receiver_id": "INTERM_2", "amount": 10000},
        {"sender_id": "INTERM_2", "receiver_id": "DEALER_X", "amount": 29500},
        {"sender_id": "SRC_7", "receiver_id": "INTERM_3", "amount": 10000},
        {"sender_id": "SRC_8", "receiver_id": "INTERM_3", "amount": 10000},
        {"sender_id": "SRC_9", "receiver_id": "INTERM_3", "amount": 10000},
        {"sender_id": "INTERM_3", "receiver_id": "DEALER_X", "amount": 29500},
        {"sender_id": "DEALER_X", "receiver_id": "EXIT_CRYPTO", "amount": 87500},
    ]
    df = pd.DataFrame(rows)
    ev = graph_evidence(df)

    assert ev["DEALER_X"]["role"] == "DEALER"
    assert ev["DEALER_X"]["score"] > ev["FAM_1"]["score"] + 40.0
    assert ev["INTERM_1"]["score"] > ev["FAM_2"]["score"] + 30.0
