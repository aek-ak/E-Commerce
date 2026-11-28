"""Shared quota and backtest metrics for the CLI and Streamlit."""

import pandas as pd

TRAIN_START = "2018-01-01"
TRAIN_END = "2018-04-30"
TEST_START = "2018-06-01"
TEST_END = "2018-08-31"
OBSERVATION_CUTOFF = "2018-11-01"
DEFAULT_QUOTA = 20

METHODS = {
    "Nearest deadline": "rule_rank",
    "Logistic regression": "model_rank",
}
TEST_DATES = pd.date_range(TEST_START, TEST_END, name="queue_date")


def metrics_for_quota(scored, quota):
    """Return one summary row per method and one daily row per method and date."""
    if quota < 1:
        raise ValueError("Daily quota must be positive.")

    eligible_late = scored.loc[scored["outcome"] == "late"].groupby("queue_date").size()
    candidates = scored.groupby("queue_date").size().reindex(TEST_DATES, fill_value=0)
    reports = []
    summary = []
    for method, rank in METHODS.items():
        reviewed = scored.loc[scored[rank] <= quota]
        outcomes = (
            reviewed.groupby(["queue_date", "outcome"])
            .size()
            .unstack(fill_value=0)
            .reindex(
                index=TEST_DATES,
                columns=["late", "on_time", "unknown", "invalid"],
                fill_value=0,
            )
        )
        daily = outcomes.rename(columns={"late": "late_found"})
        daily["reviewed"] = daily.sum(axis=1)
        daily["eligible_late"] = eligible_late.reindex(TEST_DATES, fill_value=0)
        daily["late_missed"] = daily["eligible_late"] - daily["late_found"]
        daily["candidates"] = candidates
        daily["method"] = method
        reports.append(daily.reset_index())

        late = reviewed.loc[reviewed["outcome"] == "late"]
        first_hits = late.sort_values("queue_at").drop_duplicates("order_id")
        summary.append(
            {
                "method": method,
                "reviewed": int(daily["reviewed"].sum()),
                "late_selections": len(late),
                "late_per_day": round(len(late) / len(TEST_DATES), 2),
                "unique_late_orders": len(first_hits),
                "median_first_notice_hours": round(first_hits["hours_to_deadline"].median(), 1),
                "unknown_selections": int(daily["unknown"].sum()),
                "invalid_selections": int(daily["invalid"].sum()),
            }
        )
    return pd.DataFrame(summary), pd.concat(reports, ignore_index=True)
