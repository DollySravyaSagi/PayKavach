from pathlib import Path

import pandas as pd
from sklearn.metrics import adjusted_rand_score

from data.generator import generate_dataset
from graph.rings import find_rings, generate_dossier_pdf, links_from_identifiers
from graph.trace import haircut_trace, trace_summary


def test_case8_haircut_trace_exact_amounts():
    txns = pd.DataFrame(
        [
            {"utr": "U0", "ts": "2026-12-01 10:00:00", "src": "priya@kavdemo", "dst": "l1.mule@kavdemo", "amount": 200000},
            {"utr": "U1", "ts": "2026-12-01 10:00:04", "src": "l1.mule@kavdemo", "dst": "l2a@kavdemo", "amount": 90000},
            {"utr": "U2", "ts": "2026-12-01 10:00:08", "src": "l1.mule@kavdemo", "dst": "l2b@kavdemo", "amount": 70000},
            {"utr": "U3", "ts": "2026-12-01 10:00:12", "src": "l1.mule@kavdemo", "dst": "l2c@kavdemo", "amount": 40000},
            {"utr": "U4", "ts": "2026-12-01 10:00:16", "src": "l2b@kavdemo", "dst": "l3.wallet@kavdemo", "amount": 25000},
            {"utr": "U5", "ts": "2026-12-01 10:00:20", "src": "l2c@kavdemo", "dst": "l3.wallet@kavdemo", "amount": 40000},
            {"utr": "U6", "ts": "2026-12-01 10:00:24", "src": "l3.wallet@kavdemo", "dst": "atm.cashout@kavdemo", "amount": 25000},
        ]
    )
    opening = {"priya@kavdemo": 300000.0}

    flows, freeze = haircut_trace(txns, opening, theft_utr="U0")
    summary = trace_summary(flows, freeze)

    assert freeze == {"l2a@kavdemo": 90000.0, "l2b@kavdemo": 45000.0, "l3.wallet@kavdemo": 40000.0}
    assert summary["recoverable"] == 175000.0
    assert summary["cashed_out"] == 25000.0


def test_haircut_trace_mixed_clean_money():
    # Mule starts with Rs 50,000 clean money, receives Rs 2,00,000 stolen -> 80% taint share
    txns = pd.DataFrame(
        [
            {"utr": "T0", "ts": "2026-12-01 10:00:00", "src": "victim@kavdemo", "dst": "mule@kavdemo", "amount": 200000},
            {"utr": "T1", "ts": "2026-12-01 10:05:00", "src": "mule@kavdemo", "dst": "next@kavdemo", "amount": 100000},
        ]
    )
    opening = {"victim@kavdemo": 250000.0, "mule@kavdemo": 50000.0}

    flows, freeze = haircut_trace(txns, opening, theft_utr="T0")
    assert flows[0]["stolen"] == 80000.0
    assert freeze["mule@kavdemo"] == 120000.0
    assert freeze["next@kavdemo"] == 80000.0


def test_case10_rings_and_dossier(tmp_path: Path):
    data_dir = tmp_path / "data"
    generate_dataset(total_payments=3000, scam_rate=0.04, seed=42, out_dir=data_dir)
    ids_df = pd.read_csv(data_dir / "identifiers.csv")
    mule_ids = ids_df[ids_df["ring_id"] != "NONE"]

    links = links_from_identifiers(mule_ids)
    rings, ranked = find_rings(links)

    # Map each entity to its discovered community index
    pred_map = {}
    for comm_idx, ring in enumerate(rings):
        for node in ring:
            pred_map[node] = comm_idx

    y_true = mule_ids["ring_id"].tolist()
    y_pred = [pred_map[ent] for ent in mule_ids["entity_id"]]
    ari = adjusted_rand_score(y_true, y_pred)
    assert ari >= 0.8

    dossier_meta = generate_dossier_pdf(
        ring_id="RING-001",
        accounts=[n for n, _ in ranked[0]],
        identifiers=["IMEI:351234567890123", "IP:103.21.44.10"],
        linked_complaints=["CASE-101", "CASE-102", "CASE-103"],
        total_traced=175000.0,
        timeline=["10:00:00 Theft U0 Rs 2,00,000", "10:00:24 ATM Cashout Rs 25,000"],
        out_path=tmp_path / "dossier_ring_001.pdf",
    )
    assert Path(dossier_meta["path"]).exists()
    assert len(dossier_meta["sha256"]) == 64
