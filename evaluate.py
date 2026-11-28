"""Rank historical Olist queues and evaluate both methods at the same daily quota."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from metrics import (
    DEFAULT_QUOTA,
    OBSERVATION_CUTOFF,
    TEST_END,
    TEST_START,
    TRAIN_END,
    TRAIN_START,
    metrics_for_quota,
)
from pipeline import PROCESSED, ROOT

NUMERIC = [
    "item_count",
    "seller_count",
    "category_count",
    "order_age_hours",
    "hours_to_deadline",
    "handed_to_carrier",
]
CATEGORICAL = ["origin_group", "destination_state"]
FEATURES = NUMERIC + CATEGORICAL


def snapshots(connection, start, end):
    query = (ROOT / "sql" / "snapshots.sql").read_text()
    rows = connection.execute(query, {"start": start, "end": end}).df()
    rows["queue_date"] = pd.to_datetime(rows["queue_date"])
    return rows


def delivery_outcomes(connection):
    outcomes = connection.sql(
        "SELECT order_id, delivered_at, deadline_at, invalid_delivery FROM order_mart"
    ).df()
    valid_delivery = ~outcomes["invalid_delivery"]
    observed = valid_delivery & outcomes["delivered_at"].lt(pd.Timestamp(OBSERVATION_CUTOFF))
    late = outcomes["delivered_at"].ge(outcomes["deadline_at"])
    outcomes["outcome"] = "unknown"
    outcomes.loc[~valid_delivery, "outcome"] = "invalid"
    outcomes.loc[observed & ~late, "outcome"] = "on_time"
    outcomes.loc[observed & late, "outcome"] = "late"
    outcomes["delivered_at"] = outcomes["delivered_at"].where(observed)
    return outcomes[["order_id", "outcome", "delivered_at"]]


def fit_model(train_rows, outcomes):
    # The first test date at midnight is the information cutoff for fitting.
    known = outcomes.loc[outcomes["delivered_at"].lt(pd.Timestamp(TEST_START))]
    train = train_rows.merge(known, on="order_id", how="inner", validate="many_to_one")
    target = train["outcome"].eq("late")
    if target.nunique() < 2:
        raise ValueError("Training needs observed late and on-time deliveries before the cutoff.")
    if not train["queue_at"].lt(train["delivered_at"]).all():
        raise ValueError("A training snapshot contains an order already delivered at 09:00.")

    preprocess = ColumnTransformer(
        [
            ("numbers", StandardScaler(), NUMERIC),
            ("states", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
        ]
    )
    model = Pipeline(
        [("features", preprocess), ("classifier", LogisticRegression(max_iter=500))]
    )
    # Every order has the same total training weight, even if it appears on several days.
    weights = 1 / train.groupby("order_id")["order_id"].transform("size")
    model.fit(train[FEATURES], target, classifier__sample_weight=weights / weights.mean())
    print(
        f"Trained on {len(train):,} daily rows from {train['order_id'].nunique():,} orders "
        f"with outcomes observed before {TEST_START}."
    )
    return model


def run_backtest(output_dir=PROCESSED):
    mart_path = output_dir / "orders.parquet"
    if not mart_path.is_file():
        raise ValueError("Run python pipeline.py first to build orders.parquet.")

    with duckdb.connect() as connection:
        connection.read_parquet(str(mart_path)).create_view("order_mart")
        scored = snapshots(connection, TEST_START, TEST_END)
        if scored.empty:
            raise ValueError("No eligible 09:00 snapshots in the Olist test period.")
        outcomes = delivery_outcomes(connection)
        scored = scored.sort_values(
            ["queue_date", "deadline_at", "approved_at", "order_id"]
        ).reset_index(drop=True)
        scored["rule_rank"] = scored.groupby("queue_date").cumcount() + 1

        train_rows = snapshots(connection, TRAIN_START, TRAIN_END)
        model = fit_model(train_rows, outcomes)
        scored["risk_score"] = model.predict_proba(scored[FEATURES])[:, 1]

    model_order = scored.sort_values(
        ["queue_date", "risk_score", "rule_rank"], ascending=[True, False, True]
    )
    scored["model_rank"] = model_order.groupby("queue_date").cumcount() + 1
    # Join labels after both methods have ranked the identical candidate rows.
    scored = scored.merge(outcomes, on="order_id", how="left", validate="many_to_one")
    summary, daily = metrics_for_quota(scored, DEFAULT_QUOTA)
    with TemporaryDirectory(dir=output_dir) as staging:
        staging = Path(staging)
        scored.to_parquet(staging / "backtest.parquet", index=False, compression="zstd")
        summary.to_csv(staging / "summary_q20.csv", index=False)
        daily.to_csv(staging / "daily_q20.csv", index=False)
        for filename in ("summary_q20.csv", "daily_q20.csv", "backtest.parquet"):
            (staging / filename).replace(output_dir / filename)

    print(f"{len(scored):,} eligible daily rows, {scored['order_id'].nunique():,} orders.")
    print(f"Test period {TEST_START} through {TEST_END}, quota {DEFAULT_QUOTA} per day.")
    print(summary.to_string(index=False))
    print(f"Wrote {output_dir / 'backtest.parquet'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=PROCESSED)
    args = parser.parse_args()
    try:
        run_backtest(args.output_dir)
    except (ValueError, duckdb.Error) as error:
        parser.exit(1, f"{error}\n")
