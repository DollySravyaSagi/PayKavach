"""Module 3 — Money-trail tracing with the proportional (haircut) rule."""

from __future__ import annotations

from collections import defaultdict

import pandas as pd


def is_cashout_account(vpa: str, cashout_accounts: set[str] | None = None) -> bool:
    if cashout_accounts and vpa in cashout_accounts:
        return True
    low = vpa.lower()
    return low.startswith("atm.") or "cashout" in low or low.startswith("crypto.")


def haircut_trace(
    txns: pd.DataFrame,
    opening: dict[str, float],
    theft_utr: str,
    window_h: int = 72,
    max_hops: int = 6,
    cashout_accounts: set[str] | None = None,
) -> tuple[list[dict], dict[str, float]]:
    """Trace stolen funds forward using the proportional (haircut) taint rule.

    Args:
        txns: DataFrame with columns (utr, ts, src, dst, amount), sorted by ts.
        opening: Opening balance per account right before `theft_utr`.
        theft_utr: UTR of the initial reported theft.
        window_h: Maximum lookahead window in hours (default 72h).
        max_hops: Maximum hop depth from the victim (default 6).
        cashout_accounts: Optional explicit set of ATM/cash-out VPAs.

    Returns:
        (flows, freeze) where `flows` is the hop-by-hop trail and `freeze` maps
        each recoverable non-cashout account VPA to its exact lien amount.
    """
    txns = txns.copy()
    txns["ts"] = pd.to_datetime(txns["ts"])
    txns = txns.sort_values("ts").reset_index(drop=True)

    theft_matches = txns.loc[txns["utr"] == theft_utr]
    if theft_matches.empty:
        raise ValueError(f"Unknown theft UTR: {theft_utr}")

    theft = theft_matches.iloc[0]
    end = theft["ts"] + pd.Timedelta(hours=window_h)

    bal: dict[str, float] = defaultdict(float, opening)
    taint: dict[str, float] = defaultdict(float)
    hop_depth: dict[str, int] = {theft["dst"]: 1}
    flows: list[dict] = []

    bal[theft["src"]] -= float(theft["amount"])
    bal[theft["dst"]] += float(theft["amount"])
    taint[theft["dst"]] = float(theft["amount"])  # first mule holds all stolen money

    later = txns[(txns["ts"] > theft["ts"]) & (txns["ts"] <= end)]
    for t in later.itertuples(index=False):
        src_hop = hop_depth.get(t.src)
        share = (taint[t.src] / bal[t.src]) if bal[t.src] > 0 else 0.0
        moved = float(t.amount) * share  # proportional (haircut) share

        bal[t.src] -= float(t.amount)
        bal[t.dst] += float(t.amount)

        if moved > 1.0 and src_hop is not None and src_hop < max_hops and not is_cashout_account(t.src, cashout_accounts):
            taint[t.src] -= moved
            taint[t.dst] += moved
            next_hop = src_hop + 1
            if t.dst not in hop_depth or next_hop < hop_depth[t.dst]:
                hop_depth[t.dst] = next_hop
            cashed_out = is_cashout_account(t.dst, cashout_accounts)
            flows.append(
                {
                    "utr": t.utr,
                    "from": t.src,
                    "to": t.dst,
                    "hop": next_hop,
                    "stolen": round(moved, 2),
                    "cashed_out": cashed_out,
                }
            )

    freeze = {
        a: round(min(v, max(0.0, bal[a])), 2)
        for a, v in taint.items()
        if v > 1.0 and not is_cashout_account(a, cashout_accounts)
    }
    return flows, freeze


def trace_summary(flows: list[dict], freeze: dict[str, float]) -> dict:
    """Compute recoverable vs cashed-out totals for the dashboard."""
    recoverable = round(sum(freeze.values()), 2)
    cashed_out = round(sum(f["stolen"] for f in flows if f.get("cashed_out")), 2)
    return {
        "recoverable": recoverable,
        "cashed_out": cashed_out,
        "frozen_accounts": len(freeze),
        "hops_traced": len(flows),
    }
