"""Feature engineering for PayKavach Module 1 (Prevent / Scam Risk Scoring).

Computes four causal feature families with zero future-label leakage:
- S_ctx:   on-device call and screen-share context
- S_txn:   transaction amount, type, timing, and 10-min velocity
- S_graph: payee account age and causal 24h distinct-sender in-degree
- S_beh:   typing hesitation, PIN retries, app switches
"""

from __future__ import annotations

from collections import defaultdict, deque

import numpy as np
import pandas as pd

CTX_COLS = [
    "on_call",
    "caller_saved",
    "caller_unsaved",
    "caller_reported",
    "screen_share_app",
    "accessibility_overlay",
    "rooted",
]

TXN_COLS = [
    "amount",
    "amount_to_median",
    "new_payee",
    "is_collect",
    "is_qr",
    "hour_of_day",
    "outside_usual_hours",
    "is_round_amount",
    "txns_last_10m",
    "payee_account_age_days",
    "payee_in_degree_24h",
]

BEH_COLS = [
    "typing_hesitation_ms",
    "pin_retries",
    "app_switches",
]


def _causal_velocities(payments: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Compute causal 10-minute payer velocity and 24-hour payee distinct-sender degree."""
    ts_sec = pd.to_datetime(payments["ts"]).astype("int64").to_numpy() // 10**9
    payers = payments["payer_vpa"].to_numpy()
    payees = payments["payee_vpa"].to_numpy()

    n = len(payments)
    txns_10m = np.zeros(n, dtype=np.int32)
    payee_deg_24h = np.zeros(n, dtype=np.int32)

    payer_win: dict[str, deque[int]] = defaultdict(deque)
    payee_win: dict[str, deque[tuple[int, str]]] = defaultdict(deque)
    payee_sender_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for i in range(n):
        t = int(ts_sec[i])
        p = payers[i]
        q = payees[i]

        # Payer 10-minute rolling count (strictly prior transactions)
        pq = payer_win[p]
        cutoff_10m = t - 600
        while pq and pq[0] < cutoff_10m:
            pq.popleft()
        txns_10m[i] = len(pq)
        pq.append(t)

        # Payee 24-hour distinct senders (strictly prior transactions)
        qq = payee_win[q]
        sc = payee_sender_counts[q]
        cutoff_24h = t - 86400
        while qq and qq[0][0] < cutoff_24h:
            _, old_sender = qq.popleft()
            sc[old_sender] -= 1
            if sc[old_sender] <= 0:
                del sc[old_sender]
        payee_deg_24h[i] = len(sc)
        qq.append((t, p))
        sc[p] += 1

    return txns_10m, payee_deg_24h


def build_feature_matrix(
    users: pd.DataFrame,
    payments: pd.DataFrame,
    context: pd.DataFrame,
) -> pd.DataFrame:
    """Merge tables and return a feature DataFrame aligned with `payments`."""
    df = payments[["utr", "ts", "payer_vpa", "payee_vpa", "amount", "ptype", "new_payee", "scam_label", "scam_type"]].copy()
    df = df.merge(context, on="utr", how="left")

    payer_meta = users[["vpa", "median_amount", "usual_hour_start", "usual_hour_end"]].rename(
        columns={"vpa": "payer_vpa"}
    )
    payee_meta = users[["vpa", "account_age_days", "is_reported"]].rename(
        columns={
            "vpa": "payee_vpa",
            "account_age_days": "payee_account_age_days",
            "is_reported": "payee_is_reported",
        }
    )

    df = df.merge(payer_meta, on="payer_vpa", how="left")
    df = df.merge(payee_meta, on="payee_vpa", how="left")

    # Fill defaults for any unseen VPAs
    df["median_amount"] = df["median_amount"].fillna(500.0).clip(lower=1.0)
    df["usual_hour_start"] = df["usual_hour_start"].fillna(7)
    df["usual_hour_end"] = df["usual_hour_end"].fillna(22)
    df["payee_account_age_days"] = df["payee_account_age_days"].fillna(30)
    df["payee_is_reported"] = df["payee_is_reported"].fillna(False).astype(int)

    ts_dt = pd.to_datetime(df["ts"])
    df["hour_of_day"] = ts_dt.dt.hour.astype(np.int32)
    df["outside_usual_hours"] = (
        (df["hour_of_day"] < df["usual_hour_start"]) | (df["hour_of_day"] > df["usual_hour_end"])
    ).astype(np.int8)

    df["amount_to_median"] = (df["amount"] / df["median_amount"]).astype(np.float32)
    df["new_payee"] = df["new_payee"].astype(np.int8)
    df["is_collect"] = (df["ptype"] == "collect").astype(np.int8)
    df["is_qr"] = (df["ptype"] == "qr").astype(np.int8)
    df["is_round_amount"] = ((df["amount"] >= 1000) & (df["amount"] % 500 == 0)).astype(np.int8)

    txns_10m, payee_deg_24h = _causal_velocities(df)
    df["txns_last_10m"] = txns_10m
    df["payee_in_degree_24h"] = payee_deg_24h

    # Context booleans
    for col in ["on_call", "caller_saved", "caller_reported", "screen_share_app", "accessibility_overlay", "rooted"]:
        df[col] = df[col].fillna(False).astype(np.int8)
    df["caller_unsaved"] = ((df["on_call"] == 1) & (df["caller_saved"] == 0)).astype(np.int8)

    # Behaviour numeric
    df["typing_hesitation_ms"] = df["typing_hesitation_ms"].fillna(500).astype(np.float32)
    df["pin_retries"] = df["pin_retries"].fillna(0).astype(np.int32)
    df["app_switches"] = df["app_switches"].fillna(0).astype(np.int32)

    return df
