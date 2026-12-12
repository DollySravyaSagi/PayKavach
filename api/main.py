"""PayKavach FastAPI Risk, Trace, Ring Attribution, and Scenario Control API."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from api.schemas import CollectPushRequest, PaymentRequest, ScoreResponse, TraceRequest
from graph.rings import find_rings, generate_dossier_pdf, links_from_identifiers
from graph.trace import haircut_trace, trace_summary
from ml.explain import top_reasons
from ml.features import BEH_COLS, CTX_COLS, TXN_COLS
from ml.train import beh_anomaly_score

ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT / "ml" / "models"
DATA_DIR = ROOT / "data" / "processed"
CONTROL_HTML = ROOT / "demo" / "control" / "index.html"
DASHBOARD_HTML = ROOT / "dashboard" / "index.html"
MOCK_BANK_URL = os.getenv("MOCK_BANK_URL", "http://localhost:9000")

@asynccontextmanager
async def lifespan(_app: FastAPI):
    _load_artifacts()
    yield


app = FastAPI(title="PayKavach Risk & Orchestration API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Loaded ML artifacts & metadata ---
MODELS: dict[str, object] = {}
USER_META: dict[str, dict] = {}
BASE_REPORTED: set[str] = {"refund.help@kavdemo", "kyc-verify@kavdemo"}

# --- Live Demo Sandbox State ---
STATE: dict = {
    "active_profile": "Priya (demo)",
    "active_case": None,
    "caller_unknown_flag": False,
    "reported_payees": set(BASE_REPORTED),
    "pending_collects": [],
    "scored_log": [],
    "seeded_ring_links": [],
    "ncrp_1930_cases": [],
}


def _load_artifacts() -> None:
    if not MODELS and (MODEL_DIR / "fuse.pkl").exists():
        for name in ("txn", "ctx", "beh", "fuse"):
            MODELS[name] = joblib.load(MODEL_DIR / f"{name}.pkl")
    if not USER_META and (DATA_DIR / "users.csv").exists():
        users = pd.read_csv(DATA_DIR / "users.csv")
        for row in users.itertuples(index=False):
            USER_META[row.vpa] = {
                "median_amount": float(row.median_amount),
                "usual_hour_start": int(row.usual_hour_start),
                "usual_hour_end": int(row.usual_hour_end),
                "account_age_days": int(row.account_age_days),
                "is_reported": bool(row.is_reported),
            }
            if row.is_reported:
                STATE["reported_payees"].add(row.vpa)


def action_for_risk(r: float) -> str:
    if r < 0.30:
        return "allow"
    if r < 0.60:
        return "warn"
    if r < 0.85:
        return "pause"
    return "block"


@app.get("/health")
def health() -> dict:
    _load_artifacts()
    return {
        "status": "ok",
        "models_loaded": sorted(MODELS.keys()),
        "users_indexed": len(USER_META),
        "active_profile": STATE["active_profile"],
    }


@app.post("/score", response_model=ScoreResponse)
def score_payment(p: PaymentRequest) -> ScoreResponse:
    _load_artifacts()

    on_call = p.on_call or STATE["caller_unknown_flag"]
    caller_saved = False if STATE["caller_unknown_flag"] else p.caller_saved
    caller_unsaved = bool(on_call and not caller_saved)

    payer_info = USER_META.get(p.payer, {"median_amount": 800.0, "usual_hour_start": 7, "usual_hour_end": 22})
    payee_info = USER_META.get(p.payee, {"account_age_days": 3 if p.new_payee else 180, "is_reported": False})
    payee_reported = (p.payee in STATE["reported_payees"]) or bool(payee_info.get("is_reported"))

    now_hour = datetime.now().hour
    outside_hours = int(now_hour < payer_info["usual_hour_start"] or now_hour > payer_info["usual_hour_end"])

    row = {
        "on_call": int(on_call),
        "caller_saved": int(caller_saved),
        "caller_unsaved": int(caller_unsaved),
        "caller_reported": int(p.caller_reported),
        "screen_share_app": int(p.screen_share),
        "accessibility_overlay": int(p.accessibility_overlay),
        "rooted": int(p.rooted),
        "amount": float(p.amount),
        "amount_to_median": float(p.amount) / max(1.0, float(payer_info["median_amount"])),
        "new_payee": int(p.new_payee),
        "is_collect": int(p.ptype == "collect"),
        "is_qr": int(p.ptype == "qr"),
        "hour_of_day": now_hour,
        "outside_usual_hours": outside_hours,
        "is_round_amount": int(p.amount >= 1000 and p.amount % 500 == 0),
        "txns_last_10m": 0,
        "payee_account_age_days": int(payee_info["account_age_days"]),
        "payee_in_degree_24h": 0,
        "typing_hesitation_ms": float(p.typing_hesitation_ms),
        "pin_retries": int(p.pin_retries),
        "app_switches": int(p.app_switches),
        "payee_is_reported": int(payee_reported),
    }

    if {"txn", "ctx", "beh", "fuse"}.issubset(MODELS.keys()):
        x_txn = pd.DataFrame([[row[c] for c in TXN_COLS]], columns=TXN_COLS)
        x_ctx = pd.DataFrame([[row[c] for c in CTX_COLS]], columns=CTX_COLS)
        x_beh = np.array([[row[c] for c in BEH_COLS]])

        s_txn = float(MODELS["txn"].predict_proba(x_txn)[0, 1])
        s_ctx = float(MODELS["ctx"].predict_proba(x_ctx)[0, 1])
        s_beh = float(beh_anomaly_score(MODELS["beh"], x_beh)[0])
        r = float(MODELS["fuse"].predict_proba([[s_ctx, s_txn, s_beh]])[0, 1])
    else:
        # Fallback if models are not yet trained
        s_ctx = 0.85 if (caller_unsaved or p.screen_share) else 0.05
        s_txn = 0.70 if (p.ptype == "collect" and p.new_payee) else 0.08
        s_beh = min(1.0, p.typing_hesitation_ms / 5000.0)
        r = min(0.99, 0.45 * s_ctx + 0.40 * s_txn + 0.15 * s_beh)

    if payee_reported:
        r = max(r, 0.88)

    act = action_for_risk(r)
    reasons = top_reasons(row, txn_model=MODELS.get("txn"), lang=p.lang, k=2)

    entry = {
        "ts": time.time(),
        "payer": p.payer,
        "payee": p.payee,
        "amount": p.amount,
        "ptype": p.ptype,
        "risk": round(r, 3),
        "action": act,
        "reasons": reasons,
    }
    STATE["scored_log"].append(entry)
    STATE["scored_log"] = STATE["scored_log"][-50:]

    return ScoreResponse(
        risk=round(r, 3),
        action=act,
        reasons=reasons,
        s_ctx=round(s_ctx, 3),
        s_txn=round(s_txn, 3),
        s_beh=round(s_beh, 3),
        reported_override=payee_reported,
    )


@app.post("/trace")
def trace_theft(req: TraceRequest) -> dict:
    try:
        ledger = requests.get(f"{MOCK_BANK_URL}/switch/ledger", timeout=5).json()
    except Exception as exc:
        raise HTTPException(502, f"Mock bank unreachable at {MOCK_BANK_URL}: {exc}") from exc

    if not ledger:
        raise HTTPException(404, "Ledger is empty; run Case 8 theft first")

    df = pd.DataFrame(ledger)
    opening = {"priya@kavdemo": 300000.0}
    try:
        flows, freeze = haircut_trace(df, opening=opening, theft_utr=req.theft_utr)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc

    liens_placed = []
    if req.apply_liens:
        for vpa, amt in freeze.items():
            r = requests.post(
                f"{MOCK_BANK_URL}/bank/lien",
                json={"vpa": vpa, "amount": amt, "case_id": req.case_id},
                timeout=5,
            )
            if r.ok:
                liens_placed.append(r.json())

    return {
        "theft_utr": req.theft_utr,
        "flows": flows,
        "freeze": freeze,
        "summary": trace_summary(flows, freeze),
        "liens_placed": liens_placed,
    }


@app.get("/rings")
def get_rings() -> dict:
    links: list[tuple[str, str]] = list(STATE["seeded_ring_links"])
    if not links and (DATA_DIR / "identifiers.csv").exists():
        ids_df = pd.read_csv(DATA_DIR / "identifiers.csv")
        mule_ids = ids_df[ids_df["ring_id"] != "NONE"].head(80)
        links = links_from_identifiers(mule_ids)

    if not links:
        return {"rings": [], "count": 0}

    rings, ranked = find_rings(links)
    formatted = []
    for idx, (ring_nodes, top_ops) in enumerate(zip(rings, ranked), start=1):
        accounts = sorted([n for n in ring_nodes if not any(n.startswith(p) for p in ("IMEI:", "IP:", "DEV:", "KYC:"))])
        idents = sorted([n for n in ring_nodes if any(n.startswith(p) for p in ("IMEI:", "IP:", "DEV:", "KYC:"))])
        formatted.append(
            {
                "ring_id": f"RING-{idx:03d}",
                "accounts": accounts,
                "identifiers": idents,
                "top_operators": [{"node": n, "centrality": s} for n, s in top_ops],
            }
        )
    return {"rings": formatted, "count": len(formatted)}


@app.post("/dossier/{ring_id}")
def create_dossier(ring_id: str) -> dict:
    rings_data = get_rings()["rings"]
    target = next((r for r in rings_data if r["ring_id"] == ring_id), None)
    if target is None:
        if not rings_data:
            raise HTTPException(404, f"Ring {ring_id} not found")
        target = rings_data[0]

    out_path = DATA_DIR / "dossiers" / f"{ring_id}.pdf"
    return generate_dossier_pdf(
        ring_id=ring_id,
        accounts=target["accounts"],
        identifiers=target["identifiers"],
        linked_complaints=["CASE-101 (Kaveri Bank)", "CASE-102 (Godavari Bank)", "CASE-103 (Krishna Bank)"],
        total_traced=175000.0,
        timeline=["10:00:00 Victim theft Rs 2,00,000", "10:00:12 Split to L2 mules", "10:00:24 ATM cash-out Rs 25,000"],
        out_path=out_path,
    )


# --- Scenario Control Panel Endpoints ---


@app.get("/")
def dashboard_ui():
    if not DASHBOARD_HTML.exists():
        raise HTTPException(404, "Dashboard HTML not found")
    return FileResponse(DASHBOARD_HTML)


@app.get("/control")
def control_panel_ui():
    if not CONTROL_HTML.exists():
        raise HTTPException(404, "Control panel HTML not found")
    return FileResponse(CONTROL_HTML)


@app.get("/control/status")
def control_status() -> dict:
    return {
        "active_profile": STATE["active_profile"],
        "active_case": STATE["active_case"],
        "caller_unknown_flag": STATE["caller_unknown_flag"],
        "pending_collects": STATE["pending_collects"],
        "recent_scores": STATE["scored_log"][-10:],
    }


@app.post("/control/reset")
def control_reset() -> dict:
    STATE["active_profile"] = "Priya (demo)"
    STATE["active_case"] = None
    STATE["caller_unknown_flag"] = False
    STATE["reported_payees"] = set(BASE_REPORTED)
    STATE["pending_collects"].clear()
    STATE["scored_log"].clear()
    STATE["seeded_ring_links"].clear()

    mock_reset = False
    try:
        r = requests.post(f"{MOCK_BANK_URL}/reset", timeout=2)
        mock_reset = r.ok
    except Exception:
        pass
    return {"ok": True, "mock_bank_reset": mock_reset}


@app.post("/control/case/{case_num}")
def control_seed_case(case_num: int) -> dict:
    if case_num < 1 or case_num > 10:
        raise HTTPException(400, "case_num must be between 1 and 10")
    STATE["active_case"] = case_num
    STATE["caller_unknown_flag"] = False

    if case_num == 6:
        STATE["active_profile"] = "Amma (elderly, Kavach Circle)"
    else:
        STATE["active_profile"] = "Priya (demo)"

    if case_num == 7:
        STATE["reported_payees"].add("refund.help@kavdemo")

    descriptions = {
        1: "Genuine payment: Priya pays saved contact Shop - Ravi Rs 500 -> Allow",
        2: "QR Trap: Scan to receive Rs 5,000 -> Warn (debit)",
        3: "Fake KYC call + collect Rs 24,999 -> Pause (Telugu + English reasons)",
        4: "Screen-share scam: remote-access active + Rs 15,000 -> 30s Pause + Trusted contact",
        5: "Digital arrest: video call + Rs 49,000 to new payee -> Block + 1930 pre-fill",
        6: "Elderly Kavach Circle: Amma pays Rs 40,000 to 3-day-old account -> Trusted contact decides",
        7: "Known mule payee: refund.help@kavdemo -> Instant rule-override Block",
        8: "Theft already happened: run_theft.py -> Haircut trace + Rs 1,75,000 liens",
        9: "Safe refund: maker-checker release -> Rs 1,75,000 refunded + audit hash verified",
        10: "Identifying attackers: 3 complaints linked via IMEI + IP -> Ring dossier",
    }
    return {"ok": True, "case": case_num, "profile": STATE["active_profile"], "description": descriptions[case_num]}


@app.post("/control/flag")
def control_toggle_flag() -> dict:
    STATE["caller_unknown_flag"] = not STATE["caller_unknown_flag"]
    return {"caller_unknown_flag": STATE["caller_unknown_flag"]}


@app.post("/control/collect")
def control_push_collect(req: CollectPushRequest) -> dict:
    item = req.model_dump()
    item["ts"] = time.time()
    STATE["pending_collects"].append(item)
    return {"queued": item}


@app.get("/control/collect/pending")
def control_get_collects() -> list[dict]:
    return STATE["pending_collects"]


@app.post("/control/rings")
def control_seed_rings() -> dict:
    STATE["seeded_ring_links"] = [
        ("priya_case8@kavdemo", "IMEI:359911223344556"),
        ("priya_case8@kavdemo", "IP:103.21.44.10"),
        ("l1.mule@kavdemo", "IMEI:359911223344556"),
        ("l1.mule@kavdemo", "IP:103.21.44.10"),
        ("l2a@kavdemo", "IMEI:359911223344556"),
        ("l2b@kavdemo", "IP:103.21.44.10"),
        ("case101_victim@kavdemo", "IMEI:359911223344556"),
        ("case102_victim@kavdemo", "IP:103.21.44.10"),
        ("l3.wallet@kavdemo", "IMEI:359911223344556"),
    ]
    return {"ok": True, "links_seeded": len(STATE["seeded_ring_links"])}


@app.post("/control/run-theft")
def control_run_theft() -> dict:
    script = ROOT / "demo" / "run_theft.py"
    subprocess.Popen([sys.executable, str(script), MOCK_BANK_URL, "2.0"])
    return {"ok": True, "started": str(script)}


@app.get("/bank/ledger")
def proxy_ledger() -> list[dict]:
    try:
        return requests.get(f"{MOCK_BANK_URL}/switch/ledger", timeout=5).json()
    except Exception as exc:
        raise HTTPException(502, f"Mock bank unreachable: {exc}") from exc


@app.post("/bank/refund")
def proxy_refund(case_id: str, victim: str, investigator: str, approver: str) -> dict:
    r = requests.post(
        f"{MOCK_BANK_URL}/bank/refund",
        params={"case_id": case_id, "victim": victim, "investigator": investigator, "approver": approver},
        timeout=5,
    )
    if not r.ok:
        raise HTTPException(r.status_code, r.json().get("detail", r.text))
    return r.json()


@app.get("/bank/audit/verify")
def proxy_audit_verify() -> dict:
    try:
        return requests.get(f"{MOCK_BANK_URL}/audit/verify", timeout=5).json()
    except Exception as exc:
        raise HTTPException(502, f"Mock bank unreachable: {exc}") from exc


@app.post("/1930/submit")
def submit_1930(payload: dict) -> dict:
    entry = {
        "ncrp_id": f"NCRP-2026-{len(STATE['ncrp_1930_cases']) + 1:04d}",
        "ts": time.time(),
        **payload,
    }
    STATE["ncrp_1930_cases"].append(entry)
    return {"status": "RECEIVED_BY_MOCK_1930", "case": entry}


@app.get("/1930/cases")
def list_1930() -> list[dict]:
    return STATE["ncrp_1930_cases"]
