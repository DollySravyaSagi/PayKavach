"""SHAP + rule-based top-2 reason generator in English and Telugu."""

from __future__ import annotations

import numpy as np
import shap

from ml.features import TXN_COLS

REASON_TEMPLATES = {
    "caller_unsaved": {
        "en": "Active call with an unsaved phone number",
        "te": "సేవ్ చేయని నంబర్‌తో మీరు కాల్‌లో ఉన్నారు",
    },
    "screen_share_app": {
        "en": "Screen-sharing or remote-access app is active",
        "te": "స్క్రీన్ షేరింగ్ లేదా రిమోట్-యాక్సెస్ యాప్ యాక్టివ్‌గా ఉంది",
    },
    "accessibility_overlay": {
        "en": "Suspicious screen overlay permission detected",
        "te": "అనుమానాస్పద స్క్రీన్ ఓవర్‌లే అనుమతి గుర్తించబడింది",
    },
    "payee_is_reported": {
        "en": "Payee VPA is already reported for fraud",
        "te": "గ్రహీత VPA పై ఇప్పటికే మోసం ఫిర్యాదు నమోదైంది",
    },
    "is_collect": {
        "en": "Collect request: entering PIN will SEND money",
        "te": "కలెక్ట్ అభ్యర్థన: PIN నమోదు చేస్తే మీ ఖాతా నుండి డబ్బు వెళ్తుంది",
    },
    "is_qr": {
        "en": "QR scan will DEBIT your account, not credit it",
        "te": "QR స్కాన్ చేస్తే డబ్బు రాదు, మీ ఖాతా నుండి కట్ అవుతుంది",
    },
    "amount_to_median": {
        "en": "Amount is unusually high compared to your normal payments",
        "te": "మీ సాధారణ చెల్లింపులతో పోలిస్తే ఈ మొత్తం చాలా ఎక్కువగా ఉంది",
    },
    "payee_account_age_days": {
        "en": "Payee account was created very recently",
        "te": "గ్రహీత ఖాతా ఇటీవలే సృష్టించబడింది",
    },
    "new_payee": {
        "en": "First-time payment to a new payee",
        "te": "కొత్త వ్యక్తికి మొదటిసారి చెల్లింపు చేస్తున్నారు",
    },
    "payee_in_degree_24h": {
        "en": "Payee received funds from many unrelated senders in 24h",
        "te": "24 గంటల్లో చాలా మంది నుండి గ్రహీతకు డబ్బు అందింది",
    },
    "typing_hesitation_ms": {
        "en": "Unusual hesitation or coercion pattern during payment",
        "te": "చెల్లింపు సమయంలో అసాధారణ తటపటాయింపు గుర్తించబడింది",
    },
}


def top_reasons(
    row: dict,
    txn_model=None,
    lang: str = "en",
    k: int = 2,
) -> list[str]:
    """Return the top `k` human-readable risk reasons for a single payment row."""
    lang = lang if lang in ("en", "te") else "en"
    candidates: list[tuple[float, str]] = []

    # High-priority deterministic context & rule signals
    if row.get("payee_is_reported"):
        candidates.append((10.0, "payee_is_reported"))
    if row.get("screen_share_app"):
        candidates.append((9.0, "screen_share_app"))
    if row.get("accessibility_overlay"):
        candidates.append((8.5, "accessibility_overlay"))
    if row.get("caller_unsaved") or (row.get("on_call") and not row.get("caller_saved")):
        candidates.append((8.0, "caller_unsaved"))
    if row.get("is_collect"):
        candidates.append((6.5, "is_collect"))

    # Add SHAP contributions from LightGBM txn_model when available
    if txn_model is not None:
        try:
            explainer = shap.TreeExplainer(txn_model)
            x = np.array([[float(row.get(c, 0.0)) for c in TXN_COLS]])
            sv = explainer.shap_values(x)
            if isinstance(sv, list):
                sv = sv[1]
            vals = sv[0]
            for col, val in zip(TXN_COLS, vals):
                if val > 0.05 and col in REASON_TEMPLATES:
                    candidates.append((float(val), col))
        except Exception:
            pass

    # Fallback heuristic contributions
    if row.get("amount_to_median", 1.0) >= 5.0:
        candidates.append((4.0, "amount_to_median"))
    if row.get("payee_account_age_days", 999) <= 15:
        candidates.append((3.5, "payee_account_age_days"))
    if row.get("is_qr") and row.get("new_payee"):
        candidates.append((3.0, "is_qr"))
    if row.get("new_payee"):
        candidates.append((1.5, "new_payee"))

    # Deduplicate by reason key, keeping highest score
    best: dict[str, float] = {}
    for score, key in candidates:
        if score > best.get(key, -1.0):
            best[key] = score

    ranked_keys = [key for key, _ in sorted(best.items(), key=lambda kv: -kv[1])[:k]]
    return [REASON_TEMPLATES[key][lang] for key in ranked_keys]
