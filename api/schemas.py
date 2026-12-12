"""Pydantic schemas for PayKavach Risk & Orchestration API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class PaymentRequest(BaseModel):
    payer: str
    payee: str
    amount: float = Field(gt=0)
    ptype: Literal["pay", "collect", "qr"] = "pay"
    on_call: bool = False
    caller_saved: bool = True
    caller_reported: bool = False
    screen_share: bool = False
    accessibility_overlay: bool = False
    rooted: bool = False
    typing_hesitation_ms: int = 450
    pin_retries: int = 0
    app_switches: int = 0
    new_payee: bool = False
    lang: Literal["en", "te"] = "en"


class ScoreResponse(BaseModel):
    risk: float
    action: Literal["allow", "warn", "pause", "block"]
    reasons: list[str]
    s_ctx: float
    s_txn: float
    s_beh: float
    reported_override: bool = False


class TraceRequest(BaseModel):
    theft_utr: str
    case_id: str = "CASE-LIVE"
    apply_liens: bool = True


class CollectPushRequest(BaseModel):
    payer: str = "priya@kavdemo"
    payee: str = "kyc-verify@kavdemo"
    amount: float = 24999.0
    note: str = "Bank KYC verification"
