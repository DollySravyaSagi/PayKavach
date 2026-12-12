import pytest
from fastapi import HTTPException

from demo import mock_bank as mb
from demo.run_theft import ACCOUNTS, HOPS


def test_case8_and_case9_bank_lien_maker_checker_and_audit():
    mb.reset()
    for vpa, bank, bal in ACCOUNTS:
        mb.open_account(mb.Account(vpa=vpa, bank=bank, balance=bal))

    for src, dst, amt in HOPS:
        res = mb.pay(mb.Pay(src=src, dst=dst, amount=amt))
        assert res["status"] == "SUCCESS"

    # Place exact Case 8 liens
    mb.place_lien(mb.Lien(vpa="l2a@kavdemo", amount=90000, case_id="CASE8"))
    mb.place_lien(mb.Lien(vpa="l2b@kavdemo", amount=45000, case_id="CASE8"))
    mb.place_lien(mb.Lien(vpa="l3.wallet@kavdemo", amount=40000, case_id="CASE8"))

    # Maker-checker must reject same investigator & approver
    with pytest.raises(HTTPException) as exc:
        mb.refund(case_id="CASE8", victim="priya@kavdemo", investigator="officer1", approver="officer1")
    assert exc.value.status_code == 403

    # Different approver succeeds and restores Rs 1,75,000
    res = mb.refund(case_id="CASE8", victim="priya@kavdemo", investigator="officer1", approver="approver2")
    assert res["refunded"] == 175000.0
    assert mb.account("priya@kavdemo")["balance"] == 275000.0  # 100k remaining + 175k recovered

    # Audit hash chain verifies green
    assert mb.verify()["valid"] is True

    # Tamper one audit row -> verification turns red
    mb.AUDIT[0]["amount"] = 1.0
    assert mb.verify()["valid"] is False
