"""Streamlit demo for the scored historical Olist queues."""

import pandas as pd
import streamlit as st

from metrics import (
    DEFAULT_QUOTA,
    METHODS,
    OBSERVATION_CUTOFF,
    TEST_DATES,
    TEST_END,
    TEST_START,
    TRAIN_END,
    TRAIN_START,
    metrics_for_quota,
)
from pipeline import PROCESSED, RAW, ROOT, SOURCE_FILES

st.set_page_config(page_title="Olist Order Risk Queue", layout="wide")

QUEUE_COLUMNS = {
    "order_id": "Order ID",
    "promised_date": "Promised date",
    "hours_to_deadline": "Hours left",
    "order_age_hours": "Order age (h)",
    "destination_state": "Destination",
    "origin_states": "Origin states",
    "item_count": "Items",
    "handed_to_carrier": "With carrier at 09:00",
}
RESULT_COLUMNS = {"outcome": "Outcome", "delivered_at": "Delivered at"}
OUTCOME_LABELS = {
    "late": "Late",
    "on_time": "On time",
    "unknown": "Unknown at cutoff",
    "invalid": "Invalid delivery timestamp",
}
DAY_COLUMNS = {
    "method": "Method",
    "reviewed": "Reviewed",
    "late_found": "Late found",
    "late_missed": "Late missed",
    "on_time": "On time",
    "unknown": "Unknown",
    "invalid": "Invalid",
}


@st.cache_data(show_spinner="Loading scored Olist queues…", max_entries=2)
def load_scored(path, version):
    return pd.read_parquet(path)


@st.cache_data(show_spinner=False, max_entries=12)
def quota_report(version, quota, _scored):
    return metrics_for_quota(_scored, quota)


def queue_view(scored, daily, quota):
    day_column, method_column = st.columns([1, 2])
    day = day_column.selectbox("Queue date", TEST_DATES, format_func=lambda d: d.date().isoformat())
    method = method_column.radio("Ranking", METHODS, horizontal=True)
    rank = METHODS[method]
    candidates = scored.loc[scored["queue_date"] == day]
    queue = candidates.loc[candidates[rank] <= quota].sort_values(rank)
    st.caption(f"{len(queue):,} selected from {len(candidates):,} eligible orders at 09:00.")
    if method == "Nearest deadline":
        st.caption("Closest promised date first. Ties go to earlier approvals, then order ID.")
    else:
        st.caption("Higher model scores rank first. The model uses time left, order age, items, states and handoff status.")

    if queue.empty:
        st.info("There are no eligible orders at 09:00 on this date.")
        return

    show_results = st.toggle("Show retrospective outcomes")
    columns = {rank: "Rank", **QUEUE_COLUMNS}
    if method == "Logistic regression":
        columns["risk_score"] = "Risk score"
    if show_results:
        columns.update(RESULT_COLUMNS)
        day_result = daily.loc[(daily["queue_date"] == day) & (daily["method"] == method)].iloc[0]
        st.caption(
            f"Late found {day_result['late_found']} · On time {day_result['on_time']} · "
            f"Unknown {day_result['unknown']} · Invalid {day_result['invalid']}."
        )

    display = queue[list(columns)].rename(columns=columns)
    display["With carrier at 09:00"] = display["With carrier at 09:00"].map({0: "No", 1: "Yes"})
    if show_results:
        display["Outcome"] = display["Outcome"].map(OUTCOME_LABELS)
    st.dataframe(
        display,
        hide_index=True,
        column_config={
            "Hours left": st.column_config.NumberColumn(format="%.1f"),
            "Order age (h)": st.column_config.NumberColumn(format="%.1f"),
            "Risk score": st.column_config.NumberColumn(format="%.3f"),
        },
    )

    order_id = st.selectbox("Inspect order", queue["order_id"])
    order = queue.loc[queue["order_id"] == order_id].iloc[0]
    st.write(
        f"Rank {order[rank]} · Approved {order['approved_at']:%Y-%m-%d %H:%M} · "
        f"{order['seller_count']} seller(s) · {order['category_count']} known product category(s)"
    )
    if show_results:
        outcome = OUTCOME_LABELS[order["outcome"]]
        if pd.notna(order["delivered_at"]):
            outcome += f" · Delivered {order['delivered_at']:%Y-%m-%d %H:%M}"
        st.write(outcome)


def backtest_view(summary, daily, quota):
    st.subheader(f"Backtest at {quota} reviews per day")
    st.caption(
        f"Training snapshots {TRAIN_START} to {TRAIN_END} · Test {TEST_START} to {TEST_END} · "
        f"Delivery outcomes observed before {OBSERVATION_CUTOFF}."
    )
    for column, result in zip(st.columns(2), summary.itertuples(index=False)):
        with column:
            st.markdown(f"**{result.method}**")
            found, lead = st.columns(2)
            found.metric("Unique late orders found", f"{result.unique_late_orders:,}")
            lead.metric(
                "Median first notice",
                "—" if pd.isna(result.median_first_notice_hours) else f"{result.median_first_notice_hours:g} h",
            )
            st.caption(
                f"{result.late_selections:,} confirmed late selections across {result.reviewed:,} reviews "
                f"({result.late_per_day:.2f} per day) · {result.unknown_selections:,} unknown · "
                f"{result.invalid_selections:,} invalid."
            )
    st.caption("Orders can recur across days. First notice runs from the first selection to the end of the promised date.")

    st.subheader("Confirmed late orders found by day")
    st.line_chart(daily, x="queue_date", y="late_found", color="method", x_label="Date", y_label="Late found")

    st.subheader("Inspect a test day")
    sort_column, method_column, date_column = st.columns([2, 2, 3])
    sort_label = sort_column.selectbox(
        "Sort dates by", ["Calendar", "Most late found", "Most late missed"]
    )
    method = method_column.selectbox("Sort dates for", METHODS, disabled=sort_label == "Calendar")
    day_choices = daily.loc[daily["method"] == method]
    if sort_label != "Calendar":
        metric = "late_found" if sort_label == "Most late found" else "late_missed"
        day_choices = day_choices.sort_values([metric, "queue_date"], ascending=[False, True])
    day = date_column.selectbox(
        "Test date",
        day_choices["queue_date"],
        format_func=lambda d: d.date().isoformat(),
    )
    results = daily.loc[daily["queue_date"] == day]
    st.caption(
        f"{results['candidates'].iloc[0]:,} eligible orders · "
        f"{results['eligible_late'].iloc[0]:,} confirmed late in the candidate pool."
    )
    st.dataframe(results[list(DAY_COLUMNS)].rename(columns=DAY_COLUMNS), hide_index=True)


st.title("Olist Order Risk Queue")
st.info("Historical simulation · Orders prioritized at 09:00 using the Olist dataset.")
backtest = PROCESSED / "backtest.parquet"
if not backtest.is_file():
    backtest = ROOT / "demo" / "backtest.parquet"
    if backtest.is_file():
        st.caption(
            "Portfolio snapshot with demo order IDs. "
            "Source: [Olist via Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) "
            "· [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)."
        )
if not backtest.is_file():
    missing = [filename for filename in SOURCE_FILES.values() if not (RAW / filename).is_file()]
    st.warning("Evaluation results are pending. Build the backtest to open the demo.")
    if missing:
        st.markdown("Download the [Olist dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) and place these files in `data/raw/`.")
        st.code("\n".join(missing), language="text")
    st.code("python pipeline.py\npython evaluate.py", language="bash")
    st.stop()

version = backtest.stat().st_mtime_ns
scored = load_scored(backtest, version)
quota = st.number_input("Daily review quota", min_value=1, value=DEFAULT_QUOTA, step=1)
summary, daily = quota_report(version, quota, scored)
queue_tab, results_tab = st.tabs(["Order queue", "Backtest results"])
with queue_tab:
    queue_view(scored, daily, quota)
with results_tab:
    backtest_view(summary, daily, quota)
