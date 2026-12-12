"""Case 8 theft scenario script against the mock bank + UPI switch sandbox."""

from __future__ import annotations

import sys
import time

import requests

DEFAULT_BANK = "http://localhost:9000"
DEFAULT_STEP = 4.0  # seconds between hops

ACCOUNTS = [
    ("priya@kavdemo", "Kaveri Bank", 300000),
    ("l1.mule@kavdemo", "Godavari Bank", 0),
    ("l2a@kavdemo", "Krishna Bank", 0),
    ("l2b@kavdemo", "Kaveri Bank", 0),
    ("l2c@kavdemo", "Godavari Bank", 0),
    ("l3.wallet@kavdemo", "Krishna Bank", 0),
    ("atm.cashout@kavdemo", "Krishna Bank", 0),
]

HOPS = [
    ("priya@kavdemo", "l1.mule@kavdemo", 200000),
    ("l1.mule@kavdemo", "l2a@kavdemo", 90000),
    ("l1.mule@kavdemo", "l2b@kavdemo", 70000),
    ("l1.mule@kavdemo", "l2c@kavdemo", 40000),
    ("l2b@kavdemo", "l3.wallet@kavdemo", 25000),
    ("l2c@kavdemo", "l3.wallet@kavdemo", 40000),
    ("l3.wallet@kavdemo", "atm.cashout@kavdemo", 25000),
]


def main() -> None:
    bank_url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BANK
    step = float(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_STEP

    requests.post(f"{bank_url}/reset", timeout=5).raise_for_status()
    for vpa, bank, bal in ACCOUNTS:
        requests.post(
            f"{bank_url}/accounts",
            json={"vpa": vpa, "bank": bank, "balance": bal},
            timeout=5,
        ).raise_for_status()

    for i, (src, dst, amt) in enumerate(HOPS):
        r = requests.post(
            f"{bank_url}/switch/pay",
            json={"src": src, "dst": dst, "amount": amt},
            timeout=5,
        ).json()
        print("theft UTR:" if i == 0 else "hop:", r["utr"], src, "->", dst, amt, flush=True)
        time.sleep(step)


if __name__ == "__main__":
    main()
