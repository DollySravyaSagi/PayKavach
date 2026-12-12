"""Train and evaluate PayKavach Module 1 risk models with a strict time-based split."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ml.features import BEH_COLS, CTX_COLS, TXN_COLS, build_feature_matrix


def beh_anomaly_score(beh_model: IsolationForest, x_beh: np.ndarray) -> np.ndarray:
    """Map IsolationForest decision_function (higher = more normal) to [0, 1] risk."""
    raw = -beh_model.decision_function(x_beh)
    return 1.0 / (1.0 + np.exp(-3.0 * raw))


def recall_at_max_fpr(y_true: np.ndarray, y_score: np.ndarray, max_fpr: float = 0.02) -> tuple[float, float]:
    """Return (recall, threshold) at the highest threshold with FPR <= max_fpr."""
    fpr, tpr, thresholds = roc_curve(y_true, y_score)
    valid = np.where(fpr <= max_fpr)[0]
    if len(valid) == 0:
        return 0.0, 1.0
    idx = valid[-1]
    return float(tpr[idx]), float(thresholds[idx])


def train_all(data_dir: Path = Path("data/processed"), out_dir: Path = Path("ml/models")) -> dict:
    users = pd.read_csv(data_dir / "users.csv")
    payments = pd.read_csv(data_dir / "payments.csv")
    context = pd.read_csv(data_dir / "context.csv")

    df = build_feature_matrix(users, payments, context)

    # Strict chronological split: 60% train, 20% fusion/calibration, 20% test
    n = len(df)
    i_train = int(n * 0.60)
    i_cal = int(n * 0.80)

    train_df = df.iloc[:i_train]
    cal_df = df.iloc[i_train:i_cal]
    test_df = df.iloc[i_cal:]

    y_train = train_df["scam_label"].to_numpy()
    y_cal = cal_df["scam_label"].to_numpy()
    y_test = test_df["scam_label"].to_numpy()

    # 1. S_txn + S_graph: LightGBM with imbalance weighting
    pos_count = max(1, int(y_train.sum()))
    neg_count = max(1, int((y_train == 0).sum()))
    txn_model = LGBMClassifier(
        n_estimators=200,
        learning_rate=0.05,
        num_leaves=31,
        scale_pos_weight=neg_count / pos_count,
        random_state=42,
        n_jobs=-1,
        verbose=-1,
    )
    txn_model.fit(train_df[TXN_COLS], y_train)

    # 2. S_ctx: 2-layer MLP on on-device call & screen-share context
    ctx_model = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("mlp", MLPClassifier(hidden_layer_sizes=(16, 8), max_iter=200, early_stopping=True, random_state=42)),
        ]
    )
    ctx_model.fit(train_df[CTX_COLS], y_train)

    # 3. S_beh: Isolation Forest fitted only on normal payments
    normal_train = train_df[train_df["scam_label"] == 0]
    beh_model = IsolationForest(n_estimators=100, contamination=0.02, random_state=42, n_jobs=-1)
    beh_model.fit(normal_train[BEH_COLS].to_numpy())

    # 4. Logistic stacking fuser on the held-out calibration fold
    def _stack_features(sub: pd.DataFrame) -> np.ndarray:
        s_txn = txn_model.predict_proba(sub[TXN_COLS])[:, 1]
        s_ctx = ctx_model.predict_proba(sub[CTX_COLS])[:, 1]
        s_beh = beh_anomaly_score(beh_model, sub[BEH_COLS].to_numpy())
        return np.column_stack([s_ctx, s_txn, s_beh])

    x_cal_stack = _stack_features(cal_df)
    fuser = LogisticRegression(class_weight="balanced", random_state=42)
    fuser.fit(x_cal_stack, y_cal)

    # 5. Evaluate on the chronological test fold
    x_test_stack = _stack_features(test_df)
    raw_scores = fuser.predict_proba(x_test_stack)[:, 1]
    # Apply rule override for known reported payees
    final_scores = np.where(test_df["payee_is_reported"].to_numpy() == 1, np.maximum(raw_scores, 0.85), raw_scores)

    pr_auc = float(average_precision_score(y_test, final_scores))
    roc_auc = float(roc_auc_score(y_test, final_scores))
    rec_2pct, thr_2pct = recall_at_max_fpr(y_test, final_scores, max_fpr=0.02)

    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(txn_model, out_dir / "txn.pkl")
    joblib.dump(ctx_model, out_dir / "ctx.pkl")
    joblib.dump(beh_model, out_dir / "beh.pkl")
    joblib.dump(fuser, out_dir / "fuse.pkl")

    metrics = {
        "train_rows": int(len(train_df)),
        "cal_rows": int(len(cal_df)),
        "test_rows": int(len(test_df)),
        "test_scam_rate": round(float(y_test.mean()), 4),
        "pr_auc": round(pr_auc, 4),
        "roc_auc": round(roc_auc, 4),
        "recall_at_2pct_fpr": round(rec_2pct, 4),
        "threshold_at_2pct_fpr": round(thr_2pct, 4),
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Train PayKavach risk scoring models")
    parser.add_argument("--data-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--out-dir", type=Path, default=Path("ml/models"))
    args = parser.parse_args()

    metrics = train_all(data_dir=args.data_dir, out_dir=args.out_dir)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
