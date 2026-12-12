from pathlib import Path
import pandas as pd

from data.generator import generate_dataset


def test_generate_dataset_smoke(tmp_path: Path):
    summary = generate_dataset(total_payments=5000, scam_rate=0.03, seed=7, out_dir=tmp_path)

    assert summary["total_payments"] == 5000
    assert 0.015 <= summary["scam_rate"] <= 0.05

    users = pd.read_csv(tmp_path / "users.csv")
    payments = pd.read_csv(tmp_path / "payments.csv")
    context = pd.read_csv(tmp_path / "context.csv")
    identifiers = pd.read_csv(tmp_path / "identifiers.csv")

    assert len(payments) == len(context) == 5000
    assert (payments["utr"] == context["utr"]).all()
    assert payments["ts"].is_monotonic_increasing
    assert set(users["bank"]).issubset({"Kaveri Bank", "Godavari Bank", "Krishna Bank"})
    assert (payments["payee_vpa"].str.endswith("@kavdemo")).all()
    assert (payments["hop_num"] >= 1).any(), "Expected multi-hop mule chains"
    assert (identifiers["ring_id"] != "NONE").sum() > 0
