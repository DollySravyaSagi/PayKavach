"""Synthetic UPI scam and mule-chain dataset generator for PayKavach.

Mirrors the transaction and laundering patterns of:
- IBM Transactions for AML (fan-out, fan-in, scatter-gather, 2-4 hop chains)
- PaySim (mobile-money transfers, rapid cash-outs, amount-to-median spikes)
- IEEE-CIS / SAML-D (shared device/IMEI/IP identifiers across scam rings)

Calibrated to FY24 Indian UPI fraud figures (13.42 lakh incidents, Rs 1,087 Cr).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker

BANKS = ["Kaveri Bank", "Godavari Bank", "Krishna Bank"]
AGE_BANDS = ["18-25", "26-40", "41-60", "60+"]
LANGUAGES = ["te", "en", "hi"]
SCAM_TYPES = ["qr_trap", "fake_kyc", "screen_share", "digital_arrest", "known_mule"]


def _hash_token(rng: np.random.Generator, prefix: str, raw: str) -> str:
    salt = f"{prefix}:{raw}:{int(rng.integers(0, 1_000_000_000))}"
    return hashlib.sha256(salt.encode()).hexdigest()[:16]


def _make_vpa(name: str, idx: int) -> str:
    clean = "".join(ch for ch in name.lower() if ch.isalnum())[:12] or "user"
    return f"{clean}.{idx}@kavdemo"


def build_users(
    rng: np.random.Generator,
    fake: Faker,
    n_normal: int = 2000,
    n_mules: int = 360,
    n_merchants: int = 120,
    n_cashout: int = 40,
) -> pd.DataFrame:
    rows = []
    idx = 0

    # Normal users
    for _ in range(n_normal):
        idx += 1
        age = rng.choice(AGE_BANDS, p=[0.28, 0.42, 0.20, 0.10])
        lang = rng.choice(LANGUAGES, p=[0.45, 0.40, 0.15])
        h_start = int(rng.integers(7, 11))
        h_end = int(rng.integers(20, 24))
        med_amt = float(np.round(rng.lognormal(mean=6.5, sigma=0.75), 2))  # ~Rs 665 median
        bal = float(np.round(med_amt * rng.uniform(8, 60), 2))
        rows.append(
            {
                "user_id": f"U{idx:05d}",
                "vpa": _make_vpa(fake.first_name(), idx),
                "bank": rng.choice(BANKS),
                "age_band": age,
                "language": lang,
                "usual_hour_start": h_start,
                "usual_hour_end": h_end,
                "median_amount": med_amt,
                "opening_balance": bal,
                "trusted_contact_vpa": "",
                "account_age_days": int(rng.integers(90, 1800)),
                "is_mule": False,
                "is_merchant": False,
                "is_cashout": False,
                "is_reported": False,
            }
        )

    # Assign trusted contacts among normal users
    normal_vpas = [r["vpa"] for r in rows]
    for i, r in enumerate(rows):
        partner = normal_vpas[(i + int(rng.integers(1, n_normal))) % n_normal]
        r["trusted_contact_vpa"] = partner

    # Merchants (genuine shops)
    for _ in range(n_merchants):
        idx += 1
        rows.append(
            {
                "user_id": f"M{idx:05d}",
                "vpa": f"shop.{idx}@kavdemo",
                "bank": rng.choice(BANKS),
                "age_band": "26-40",
                "language": rng.choice(LANGUAGES),
                "usual_hour_start": 8,
                "usual_hour_end": 22,
                "median_amount": float(np.round(rng.uniform(250, 2500), 2)),
                "opening_balance": float(np.round(rng.uniform(15000, 250000), 2)),
                "trusted_contact_vpa": "",
                "account_age_days": int(rng.integers(180, 2000)),
                "is_mule": False,
                "is_merchant": True,
                "is_cashout": False,
                "is_reported": False,
            }
        )

    # Mule accounts (younger accounts, often low opening balance)
    for m in range(n_mules):
        idx += 1
        rows.append(
            {
                "user_id": f"X{idx:05d}",
                "vpa": f"mule.{idx}@kavdemo",
                "bank": rng.choice(BANKS),
                "age_band": rng.choice(["18-25", "26-40"]),
                "language": rng.choice(LANGUAGES),
                "usual_hour_start": 0,
                "usual_hour_end": 23,
                "median_amount": float(np.round(rng.uniform(1000, 8000), 2)),
                "opening_balance": float(np.round(rng.choice([0.0, 500.0, 2500.0, 10000.0]), 2)),
                "trusted_contact_vpa": "",
                "account_age_days": int(rng.integers(1, 25)),
                "is_mule": True,
                "is_merchant": False,
                "is_cashout": False,
                "is_reported": bool(m < int(n_mules * 0.15)),
            }
        )

    # Cash-out endpoints (ATM / crypto / wallet off-ramps)
    for _ in range(n_cashout):
        idx += 1
        rows.append(
            {
                "user_id": f"C{idx:05d}",
                "vpa": f"atm.cashout.{idx}@kavdemo",
                "bank": rng.choice(BANKS),
                "age_band": "26-40",
                "language": "en",
                "usual_hour_start": 0,
                "usual_hour_end": 23,
                "median_amount": 25000.0,
                "opening_balance": 0.0,
                "trusted_contact_vpa": "",
                "account_age_days": int(rng.integers(30, 600)),
                "is_mule": False,
                "is_merchant": False,
                "is_cashout": True,
                "is_reported": False,
            }
        )

    return pd.DataFrame(rows)


def build_identifiers(
    rng: np.random.Generator,
    fake: Faker,
    users_df: pd.DataFrame,
    n_rings: int = 12,
) -> pd.DataFrame:
    """Create device/IMEI/IP/KYC identifiers with deliberate sharing inside scam rings."""
    mules = users_df[users_df["is_mule"]]["vpa"].tolist()
    ring_assignments = np.array_split(mules, n_rings)

    rows = []
    for ring_idx, ring_mules in enumerate(ring_assignments, start=1):
        ring_id = f"RING-{ring_idx:03d}"
        # Shared operator infrastructure inside each ring
        shared_imeis = [f"35{rng.integers(10**12, 9*10**12)}" for _ in range(2)]
        shared_ips = [fake.ipv4_public() for _ in range(2)]
        shared_devices = [f"DEV-{ring_idx:03d}-{j}" for j in range(2)]
        shared_kyc = _hash_token(rng, "kyc", ring_id)

        for k, vpa in enumerate(ring_mules):
            # Operators (first 2 nodes) bridge both shared clusters
            imei = shared_imeis[0] if k == 0 else shared_imeis[k % len(shared_imeis)]
            ip_addr = shared_ips[0] if k in (0, 1) else shared_ips[k % len(shared_ips)]
            dev_id = shared_devices[k % len(shared_devices)]
            kyc = shared_kyc if k % 3 == 0 else _hash_token(rng, "kyc", vpa)
            rows.append(
                {
                    "entity_id": vpa,
                    "phone_hash": _hash_token(rng, "phone", vpa),
                    "imei": imei,
                    "device_id": dev_id,
                    "ip_addr": ip_addr,
                    "kyc_hash": kyc,
                    "ring_id": ring_id,
                }
            )

    # Sample of normal users with unique identifiers (no ring)
    normal_sample = users_df[~users_df["is_mule"] & ~users_df["is_cashout"]].sample(
        n=min(400, len(users_df)), random_state=42
    )
    for vpa in normal_sample["vpa"]:
        rows.append(
            {
                "entity_id": vpa,
                "phone_hash": _hash_token(rng, "phone", vpa),
                "imei": f"35{rng.integers(10**12, 9*10**12)}",
                "device_id": f"DEV-N-{_hash_token(rng, 'dev', vpa)[:8]}",
                "ip_addr": fake.ipv4_public(),
                "kyc_hash": _hash_token(rng, "kyc", vpa),
                "ring_id": "NONE",
            }
        )

    return pd.DataFrame(rows)


def generate_dataset(
    total_payments: int = 200_000,
    scam_rate: float = 0.025,
    seed: int = 42,
    out_dir: Path = Path("data/processed"),
) -> dict:
    rng = np.random.default_rng(seed)
    fake = Faker("en_IN")
    Faker.seed(seed)

    users_df = build_users(rng, fake)
    identifiers_df = build_identifiers(rng, fake, users_df)

    normal_users = users_df[~users_df["is_mule"] & ~users_df["is_merchant"] & ~users_df["is_cashout"]]
    merchants = users_df[users_df["is_merchant"]]
    mules = users_df[users_df["is_mule"]]
    reported_mules = mules[mules["is_reported"]]
    cashouts = users_df[users_df["is_cashout"]]

    normal_vpas = normal_users["vpa"].to_numpy()
    normal_meds = normal_users["median_amount"].to_numpy()
    merchant_vpas = merchants["vpa"].to_numpy()
    mule_vpas = mules["vpa"].to_numpy()
    reported_vpas = reported_mules["vpa"].to_numpy()
    cashout_vpas = cashouts["vpa"].to_numpy()

    # Map ring_id -> list of mule VPAs so mule chains stay within realistic rings
    ring_map = (
        identifiers_df[identifiers_df["ring_id"] != "NONE"]
        .groupby("ring_id")["entity_id"]
        .apply(list)
        .to_dict()
    )
    ring_keys = list(ring_map.keys())

    start_dt = datetime(2026, 11, 1, 0, 0, 0)
    span_seconds = 30 * 24 * 3600  # 30 days for clean time-based train/test splits

    # Estimate scam chains needed (~3.6 txns per chain: 1 theft + ~2.6 mule hops)
    target_scam_txns = int(total_payments * scam_rate)
    n_chains = max(1, target_scam_txns // 4)

    # 1. Generate scam thefts + IBM-AML-style 2-4 hop mule chains
    scam_pay_rows = []
    scam_ctx_rows = []

    for c_idx in range(1, n_chains + 1):
        chain_id = f"CH-{c_idx:05d}"
        scam_type = str(rng.choice(SCAM_TYPES, p=[0.25, 0.25, 0.20, 0.15, 0.15]))
        ring_id = str(rng.choice(ring_keys))
        ring_mules = ring_map[ring_id]
        if len(ring_mules) < 4:
            continue

        # Pick victim (elderly skewed for digital_arrest)
        if scam_type == "digital_arrest":
            elder = normal_users[normal_users["age_band"].isin(["41-60", "60+"])]
            victim_row = elder.iloc[int(rng.integers(0, len(elder)))]
        else:
            victim_row = normal_users.iloc[int(rng.integers(0, len(normal_users)))]

        victim_vpa = victim_row["vpa"]
        l1_mule = str(rng.choice(reported_vpas)) if scam_type == "known_mule" else ring_mules[0]

        # Base theft timestamp (first 28 days so chains finish inside 30 days)
        t0 = start_dt + timedelta(seconds=int(rng.integers(0, 28 * 24 * 3600)))

        # Amount & context per scam type
        if scam_type == "qr_trap":
            amt = float(np.round(rng.uniform(1500, 15000), -1))
            ptype = "qr"
            ctx = (False, False, False, False, False, False, int(rng.integers(600, 2200)), 0, 1)
        elif scam_type == "fake_kyc":
            amt = float(np.round(rng.uniform(5000, 49999), -2))
            ptype = "collect"
            ctx = (True, False, bool(rng.random() < 0.35), False, False, False, int(rng.integers(1200, 4000)), int(rng.integers(0, 2)), 2)
        elif scam_type == "screen_share":
            amt = float(np.round(rng.uniform(10000, 60000), -2))
            ptype = "pay"
            ctx = (bool(rng.random() < 0.7), False, False, True, bool(rng.random() < 0.6), False, int(rng.integers(2000, 6500)), int(rng.integers(1, 3)), int(rng.integers(2, 5)))
        elif scam_type == "digital_arrest":
            amt = float(np.round(rng.uniform(40000, 200000), -3))
            ptype = "pay"
            ctx = (True, False, bool(rng.random() < 0.4), bool(rng.random() < 0.3), False, False, int(rng.integers(2500, 8000)), int(rng.integers(0, 3)), int(rng.integers(1, 4)))
        else:  # known_mule
            amt = float(np.round(rng.uniform(2000, 35000), -1))
            ptype = str(rng.choice(["pay", "collect"]))
            ctx = (bool(rng.random() < 0.4), False, False, False, False, False, int(rng.integers(800, 3000)), 0, 1)

        # Hop 0: Victim -> L1 Mule
        scam_pay_rows.append(
            {
                "ts": t0,
                "payer_vpa": victim_vpa,
                "payee_vpa": l1_mule,
                "amount": amt,
                "ptype": ptype,
                "new_payee": True,
                "scam_label": 1,
                "scam_type": scam_type,
                "chain_id": chain_id,
                "hop_num": 0,
            }
        )
        scam_ctx_rows.append(ctx)

        # Hops 1..k: Fan-out L1 -> L2a, L2b -> (L3) -> Cashout
        n_splits = int(rng.choice([2, 3]))
        weights = rng.dirichlet(np.ones(n_splits))
        l2_targets = rng.choice(ring_mules[1:], size=min(n_splits, len(ring_mules) - 1), replace=False)
        t_hop = t0

        for j, l2_vpa in enumerate(l2_targets):
            t_hop = t_hop + timedelta(seconds=int(rng.integers(20, 300)))
            split_amt = float(np.round(amt * weights[j], 2))
            if split_amt < 100:
                continue
            scam_pay_rows.append(
                {
                    "ts": t_hop,
                    "payer_vpa": l1_mule,
                    "payee_vpa": str(l2_vpa),
                    "amount": split_amt,
                    "ptype": "pay",
                    "new_payee": True,
                    "scam_label": 1,
                    "scam_type": "mule_hop",
                    "chain_id": chain_id,
                    "hop_num": 1,
                }
            )
            scam_ctx_rows.append((False, False, False, False, False, bool(rng.random() < 0.2), int(rng.integers(150, 450)), 0, 0))

            # Optional L3 + Cashout on one branch
            if j == 0:
                t_l3 = t_hop + timedelta(seconds=int(rng.integers(30, 400)))
                co_vpa = str(rng.choice(cashout_vpas))
                co_amt = float(np.round(split_amt * rng.uniform(0.5, 0.9), 2))
                scam_pay_rows.append(
                    {
                        "ts": t_l3,
                        "payer_vpa": str(l2_vpa),
                        "payee_vpa": co_vpa,
                        "amount": co_amt,
                        "ptype": "pay",
                        "new_payee": True,
                        "scam_label": 1,
                        "scam_type": "mule_hop",
                        "chain_id": chain_id,
                        "hop_num": 2,
                    }
                )
                scam_ctx_rows.append((False, False, False, False, False, False, int(rng.integers(150, 400)), 0, 0))

    n_scam_actual = len(scam_pay_rows)
    n_normal_txns = max(0, total_payments - n_scam_actual)

    # 2. Vectorized generation of normal background payments
    payer_idx = rng.integers(0, len(normal_vpas), size=n_normal_txns)
    payers = normal_vpas[payer_idx]

    # 65% to merchants, 35% to peer normal users
    to_merchant = rng.random(n_normal_txns) < 0.65
    peer_idx = (payer_idx + rng.integers(1, len(normal_vpas), size=n_normal_txns)) % len(normal_vpas)
    merch_idx = rng.integers(0, len(merchant_vpas), size=n_normal_txns)
    payees = np.where(to_merchant, merchant_vpas[merch_idx], normal_vpas[peer_idx])

    amounts = np.round(normal_meds[payer_idx] * rng.lognormal(mean=0.0, sigma=0.55, size=n_normal_txns), 2)
    amounts = np.clip(amounts, 10.0, 100000.0)

    offsets = rng.integers(0, span_seconds, size=n_normal_txns)
    ts_normal = pd.to_datetime(start_dt) + pd.to_timedelta(offsets, unit="s")

    ptypes = rng.choice(["pay", "qr", "collect"], size=n_normal_txns, p=[0.63, 0.32, 0.05])
    new_payee = rng.random(n_normal_txns) < 0.14

    normal_pay_df = pd.DataFrame(
        {
            "ts": ts_normal,
            "payer_vpa": payers,
            "payee_vpa": payees,
            "amount": amounts,
            "ptype": ptypes,
            "new_payee": new_payee,
            "scam_label": np.zeros(n_normal_txns, dtype=np.int8),
            "scam_type": "none",
            "chain_id": "NONE",
            "hop_num": np.int8(-1),
        }
    )

    on_call_norm = rng.random(n_normal_txns) < 0.04
    caller_saved_norm = np.where(on_call_norm, rng.random(n_normal_txns) < 0.90, True)
    normal_ctx_df = pd.DataFrame(
        {
            "on_call": on_call_norm,
            "caller_saved": caller_saved_norm,
            "caller_reported": np.zeros(n_normal_txns, dtype=bool),
            "screen_share_app": np.zeros(n_normal_txns, dtype=bool),
            "accessibility_overlay": np.zeros(n_normal_txns, dtype=bool),
            "rooted": rng.random(n_normal_txns) < 0.005,
            "typing_hesitation_ms": rng.integers(250, 1400, size=n_normal_txns),
            "pin_retries": rng.choice([0, 1], size=n_normal_txns, p=[0.96, 0.04]),
            "app_switches": rng.choice([0, 1], size=n_normal_txns, p=[0.92, 0.08]),
        }
    )

    scam_pay_df = pd.DataFrame(scam_pay_rows)
    scam_ctx_df = pd.DataFrame(
        scam_ctx_rows,
        columns=[
            "on_call",
            "caller_saved",
            "caller_reported",
            "screen_share_app",
            "accessibility_overlay",
            "rooted",
            "typing_hesitation_ms",
            "pin_retries",
            "app_switches",
        ],
    )

    # Combine, sort by timestamp, and assign deterministic UTRs
    payments_df = pd.concat([normal_pay_df, scam_pay_df], ignore_index=True)
    context_df = pd.concat([normal_ctx_df, scam_ctx_df], ignore_index=True)
    payments_df["_ctx_idx"] = np.arange(len(payments_df))
    payments_df = payments_df.sort_values("ts").reset_index(drop=True)
    context_df = context_df.iloc[payments_df["_ctx_idx"].to_numpy()].reset_index(drop=True)
    payments_df = payments_df.drop(columns=["_ctx_idx"])

    utrs = [f"KAV{seed:02d}{i:010d}" for i in range(1, len(payments_df) + 1)]
    payments_df.insert(0, "utr", utrs)
    context_df.insert(0, "utr", utrs)

    out_dir.mkdir(parents=True, exist_ok=True)
    users_df.to_csv(out_dir / "users.csv", index=False)
    payments_df.to_csv(out_dir / "payments.csv", index=False)
    context_df.to_csv(out_dir / "context.csv", index=False)
    identifiers_df.to_csv(out_dir / "identifiers.csv", index=False)

    summary = {
        "total_users": int(len(users_df)),
        "total_payments": int(len(payments_df)),
        "scam_payments": int(payments_df["scam_label"].sum()),
        "scam_rate": round(float(payments_df["scam_label"].mean()), 4),
        "scam_type_counts": {k: int(v) for k, v in payments_df["scam_type"].value_counts().items()},
        "rings_count": int(len(ring_keys)),
        "time_range": [str(payments_df["ts"].min()), str(payments_df["ts"].max())],
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate PayKavach synthetic UPI dataset")
    parser.add_argument("--payments", type=int, default=200_000, help="Total payments to generate")
    parser.add_argument("--scam-rate", type=float, default=0.025, help="Target fraction of scam/mule payments")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--out-dir", type=Path, default=Path("data/processed"), help="Output directory")
    args = parser.parse_args()

    summary = generate_dataset(
        total_payments=args.payments,
        scam_rate=args.scam_rate,
        seed=args.seed,
        out_dir=args.out_dir,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
