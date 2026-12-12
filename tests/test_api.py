from pathlib import Path

from api import main as api_main
from api.schemas import CollectPushRequest, PaymentRequest


def test_api_score_cases_and_control():
    api_main.control_reset()
    health = api_main.health()
    assert health["status"] == "ok"

    # Case 1: Genuine payment -> low risk (allow)
    res1 = api_main.score_payment(
        PaymentRequest(
            payer="priya@kavdemo",
            payee="shop.ravi@kavdemo",
            amount=500,
            ptype="pay",
            on_call=False,
            caller_saved=True,
            new_payee=False,
        )
    )
    assert res1.action == "allow"
    assert res1.risk < 0.30

    # Case 3: Fake KYC collect + active call with unsaved number (Telugu reasons)
    res3 = api_main.score_payment(
        PaymentRequest(
            payer="priya@kavdemo",
            payee="unknown.kyc@kavdemo",
            amount=24999,
            ptype="collect",
            on_call=True,
            caller_saved=False,
            new_payee=True,
            typing_hesitation_ms=3200,
            lang="te",
        )
    )
    assert res3.risk >= 0.60
    assert res3.action in ("pause", "block")
    assert len(res3.reasons) == 2

    # Case 7: Known reported mule -> instant rule-override block
    api_main.control_seed_case(7)
    res7 = api_main.score_payment(
        PaymentRequest(
            payer="priya@kavdemo",
            payee="refund.help@kavdemo",
            amount=2000,
            ptype="pay",
            new_payee=True,
        )
    )
    assert res7.reported_override is True
    assert res7.action == "block"
    assert res7.risk >= 0.85


def test_api_control_rings_and_dossier():
    api_main.control_reset()
    api_main.control_seed_case(6)
    assert api_main.control_status()["active_profile"].startswith("Amma")

    api_main.control_push_collect(CollectPushRequest())
    assert len(api_main.control_get_collects()) == 1

    api_main.control_seed_rings()
    rings_res = api_main.get_rings()
    assert rings_res["count"] >= 1

    dossier = api_main.create_dossier("RING-001")
    assert Path(dossier["path"]).exists()
    assert len(dossier["sha256"]) == 64

    ncrp = api_main.submit_1930({"ring_id": "RING-001", "sha256": dossier["sha256"]})
    assert ncrp["status"] == "RECEIVED_BY_MOCK_1930"
    assert len(api_main.list_1930()) == 1
