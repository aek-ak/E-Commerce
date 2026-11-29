# Olist Order Risk Queue

**[Open the live Streamlit demo](https://olist-order-risk-queue-aek-ak.streamlit.app/)** · No sign-in required.

Each morning, an order operations team can review 20 shipments. This project replays their **09:00 queue** and compares two ways to decide which orders to inspect first. It is a historical simulation using the [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce).

## Run locally

You can also run `streamlit run app.py` after installing the requirements to explore
the bundled portfolio snapshot. It contains historical queue scores and outcomes
with replacement order IDs. The app prefers the locally regenerated backtest when available.

Use Python 3.12. Download and unzip the Olist dataset from Kaggle, then put these five files in `data/raw/`.

```text
olist_orders_dataset.csv
olist_order_items_dataset.csv
olist_customers_dataset.csv
olist_sellers_dataset.csv
olist_products_dataset.csv
```

From the project directory, run the following commands on macOS or Linux.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python pipeline.py
python evaluate.py
streamlit run app.py
```

On Windows, create the environment with `py -3.12 -m venv .venv` and activate it with `.venv\Scripts\Activate.ps1` in PowerShell. Use the same remaining commands. The app shows setup instructions when the backtest is pending. Raw CSVs and generated files are kept out of Git.

In **Order queue**, pick a date and a ranking method, then adjust **Daily review quota**. The queue shows what the team could see at 09:00. Turn on **Show retrospective outcomes** to see what happened later. In **Backtest results**, the same quota applies to both methods. Sort test dates by most late orders found or missed, then select a day to inspect both methods.

## Results on Olist

These results are from the full June–August 2018 test period with a quota of 20 reviews per day. Both methods evaluated the same 170,640 daily candidate rows from 21,173 orders. Each method used 1,823 review slots over 92 days, with fewer than 20 reviews on days with too few eligible orders.

| Method | Confirmed late selections | Late selections/day | Unique late orders found | Median first notice | Unknown selections | Invalid selections |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Nearest deadline | 857 | 9.32 | 440 | 15 h | 617 | 0 |
| Logistic regression | 763 | 8.29 | 189 | 87 h | 599 | 0 |

Nearest deadline found **251 more distinct late orders**. Logistic regression gave **72 hours more median first notice among the late orders it found**. The lead times describe each method's own set of detected orders. The replay measures prioritization and does not measure the effect of an intervention on delivery.

- A **confirmed late selection** counts each review of a late order. An order can occupy a slot on multiple days while it remains eligible. **Unique late orders** counts that order once per method over the full test period.
- **First notice** is the time from the first selection to midnight at the end of the promised date. **Late missed** is the number of confirmed late candidates outside that day's quota.
- **Unknown** means delivery was unavailable by the observation cutoff. **Invalid** means the delivery time could not be parsed or preceded purchase or approval. Both counts are shown separately from confirmed outcomes.

## Data and evaluation

- **Data engineering.** DuckDB checks the source keys, including `(order_id, order_item_id)`, and stops on duplicate or missing keys. SQL aggregates the item rows before joining to orders. The run produced 99,441 unique order rows and reconciled all 112,650 item rows. The quality report lists missing or invalid dates and the count of 170 orders with unusable queue dates.
- **Point in time.** Queue dates use the timestamps as stored in Olist. At 09:00 an order must have been approved, still be open, and be due that day or later. A delivery recorded by 09:00 closes the order. A recorded carrier handoff contributes a feature only when it falls between approval and 09:00. The promised date includes the entire calendar day. The outcome is late if actual delivery occurs on a later calendar day.
- **Time split.** Training snapshots cover 2018-01-01 through 2018-04-30. Only valid deliveries known before 2018-06-01 enter training. Each order receives equal total training weight across its snapshots. Test snapshots cover 2018-06-01 through 2018-08-31. Test outcomes use valid deliveries before 2018-11-01. Feature preprocessing is fitted on training rows. Origin and destination, item counts, order age, time left, and observed carrier handoff feed the model.
- **Data assumptions.** The export provides a single version of the promised date and item and address details. The replay assumes those values were available by approval. Cancellation and unavailability have no event timestamps in these files. Such orders can remain eligible through their promised date, and deliveries without a usable outcome are reported separately.

## Project files

| File | Purpose |
| --- | --- |
| `pipeline.py` and `sql/build_orders.sql` | Validate CSV keys and dates, aggregate items, write the order-level data and quality checks |
| `evaluate.py` and `sql/snapshots.sql` | Rebuild the 09:00 candidates, fit the model, rank the test queues and write the backtest |
| `metrics.py` | Calculate per-day and full-period results at the same quota for both the CLI and the app |
| `app.py` | Explore the queues and backtest results in Streamlit |

Both scripts can be rerun with the same commands. They write `orders.parquet`, `quality_report.csv`, `backtest.parquet`, `summary_q20.csv` and `daily_q20.csv` to `data/processed/`. Use the summary CSV to check the table above and the daily CSV to check a selected date at quota 20. Streamlit reads `backtest.parquet` and recomputes metrics for the selected quota.

## Hosted demo

Deploy `app.py` from `main` on [Streamlit Community Cloud](https://share.streamlit.io/)
using Python 3.12. The server reads `demo/backtest.parquet` directly.
Regenerate that file with `python export_demo.py` after running the pipeline and
evaluation. The snapshot is adapted from the
[Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
and is shared under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
