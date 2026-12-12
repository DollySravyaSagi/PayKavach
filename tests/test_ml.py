from pathlib import Path

from data.generator import generate_dataset
from ml.explain import top_reasons
from ml.train import train_all


def test_ml_pipeline_end_to_end(tmp_path: Path):
    data_dir = tmp_path / "data"
    model_dir = tmp_path / "models"

    generate_dataset(total_payments=4000, scam_rate=0.04, seed=11, out_dir=data_dir)
    metrics = train_all(data_dir=data_dir, out_dir=model_dir)

    assert (model_dir / "txn.pkl").exists()
    assert (model_dir / "ctx.pkl").exists()
    assert (model_dir / "beh.pkl").exists()
    assert (model_dir / "fuse.pkl").exists()
    assert (model_dir / "metrics.json").exists()

    assert metrics["pr_auc"] > 0.5
    assert metrics["recall_at_2pct_fpr"] >= 0.5

    sample_row = {
        "on_call": 1,
        "caller_saved": 0,
        "caller_unsaved": 1,
        "is_collect": 1,
        "screen_share_app": 0,
        "accessibility_overlay": 0,
        "payee_is_reported": 0,
        "amount_to_median": 12.0,
        "payee_account_age_days": 3,
        "new_payee": 1,
    }
    reasons_en = top_reasons(sample_row, lang="en", k=2)
    reasons_te = top_reasons(sample_row, lang="te", k=2)

    assert len(reasons_en) == 2
    assert len(reasons_te) == 2
    assert reasons_en[0] != reasons_te[0]
