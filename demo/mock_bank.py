"""Mock banks + UPI switch sandbox for PayKavach (Cases 8 & 9)."""

from __future__ import annotations

import hashlib
import time
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Mock banks + UPI switch (demo sandbox)")

ACCOUNTS: dict[str, dict] = {}   # vpa -> {"bank", "balance", "liens": {case_id: amount}}
LEDGER: list[dict] = []          # every payment, in order
AUDIT: list[dict] = []           # hash-chained log of liens and refunds


def audit(event: dict) -> None:
    prev = AUDIT[-1]["hash"] if AUDIT else "0" * 64
    body = f"{prev}|{sorted(event.items())}"
    AUDIT.append(
        {
            **event,
            "ts": time.time(),
            "prev": prev,
            "hash": hashlib.sha256(body.encode()).hexdigest(),
        }
    )


class Account(BaseModel):
    vpa: str
    bank: str
    balance: float


class Pay(BaseModel):
    src: str
    dst: str
    amount: float
    kind: str = "pay"  # pay | collect | qr


class Lien(BaseModel):
    vpa: str
    amount: float
    case_id: str


@app.post("/reset")
def reset() -> dict:
    ACCOUNTS.clear()
    LEDGER.clear()
    AUDIT.clear()
    return {"ok": True}


@app.post("/accounts")
def open_account(a: Account) -> dict:
    ACCOUNTS[a.vpa] = {"bank": a.bank, "balance": a.balance, "liens": {}}
    return ACCOUNTS[a.vpa]


def available(vpa: str) -> float:
    acc = ACCOUNTS[vpa]
    return acc["balance"] - sum(acc["liens"].values())


@app.post("/switch/pay")
def pay(p: Pay) -> dict:
    if p.src not in ACCOUNTS or p.dst not in ACCOUNTS:
        raise HTTPException(404, "unknown VPA")
    if available(p.src) < p.amount:
        raise HTTPException(409, "insufficient free balance (lien or low funds)")
    ACCOUNTS[p.src]["balance"] -= p.amount
    ACCOUNTS[p.dst]["balance"] += p.amount
    utr = "KAV" + uuid.uuid4().hex[:12].upper()
    LEDGER.append(
        {
            "utr": utr,
            "ts": time.time(),
            "src": p.src,
            "dst": p.dst,
            "amount": p.amount,
            "kind": p.kind,
        }
    )
    return {"utr": utr, "status": "SUCCESS"}


@app.get("/switch/ledger")
def ledger(since: float = 0) -> list[dict]:
    return [t for t in LEDGER if t["ts"] >= since]


@app.post("/bank/lien")
def place_lien(l: Lien) -> dict:
    if l.vpa not in ACCOUNTS:
        raise HTTPException(404, "unknown VPA")
    held = min(l.amount, available(l.vpa))  # never hold more than is there
    ACCOUNTS[l.vpa]["liens"][l.case_id] = held
    audit({"event": "lien", "vpa": l.vpa, "amount": held, "case": l.case_id})
    return {"vpa": l.vpa, "held": held}


@app.post("/bank/refund")
def refund(case_id: str, victim: str, investigator: str, approver: str) -> dict:
    if investigator == approver:
        raise HTTPException(403, "maker-checker: two different people must approve")
    if victim not in ACCOUNTS:
        raise HTTPException(404, "unknown victim VPA")
    total = 0.0
    for vpa, acc in ACCOUNTS.items():
        amt = acc["liens"].pop(case_id, 0.0)
        if amt:
            acc["balance"] -= amt
            ACCOUNTS[victim]["balance"] += amt
            total += amt
            audit(
                {
                    "event": "refund",
                    "from": vpa,
                    "to": victim,
                    "amount": amt,
                    "case": case_id,
                    "maker": investigator,
                    "checker": approver,
                }
            )
    return {"refunded": total}


@app.get("/bank/accounts/{vpa}")
def account(vpa: str) -> dict:
    if vpa not in ACCOUNTS:
        raise HTTPException(404, "unknown VPA")
    return ACCOUNTS[vpa]


@app.get("/audit/verify")
def verify() -> dict:
    prev = "0" * 64
    for row in AUDIT:
        event = {k: v for k, v in row.items() if k not in ("ts", "prev", "hash")}
        expected = hashlib.sha256(f"{prev}|{sorted(event.items())}".encode()).hexdigest()
        if row["prev"] != prev or expected != row["hash"]:
            return {"valid": False, "broken_at": row}
        prev = row["hash"]
    return {"valid": True, "entries": len(AUDIT)}
