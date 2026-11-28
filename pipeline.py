"""Validate the five Olist CSV files and build an order-grain Parquet file."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

SOURCE_KEYS = {
    "orders": ("order_id",),
    "order_items": ("order_id", "order_item_id"),
    "customers": ("customer_id",),
    "sellers": ("seller_id",),
    "products": ("product_id",),
}
SOURCE_FILES = {table: f"olist_{table}_dataset.csv" for table in SOURCE_KEYS}


def key_report(connection):
    report = []
    for table, keys in SOURCE_KEYS.items():
        missing = " OR ".join(f"NULLIF(TRIM({key}), '') IS NULL" for key in keys)
        group_keys = ", ".join(keys)
        total, missing_keys, duplicate_keys = connection.execute(
            f"""
            SELECT SUM(n), SUM(n) FILTER (WHERE missing_key),
                   SUM(n - 1) FILTER (WHERE NOT missing_key)
            FROM (
                SELECT ({missing}) AS missing_key, COUNT(*) AS n
                FROM {table}
                GROUP BY {group_keys}
            )
            """
        ).fetchall()[0]
        report.extend(
            (table, metric, int(value or 0))
            for metric, value in (
                ("rows", total),
                ("missing_key_rows", missing_keys),
                ("surplus_duplicate_key_rows", duplicate_keys),
            )
        )
    return pd.DataFrame(report, columns=["table", "check", "count"])


def build_order_mart(raw_dir=RAW, output_dir=PROCESSED):
    paths = {table: raw_dir / file for table, file in SOURCE_FILES.items()}
    missing = [path.name for path in paths.values() if not path.is_file()]
    if missing:
        raise ValueError(f"Missing CSVs in {raw_dir}: {', '.join(missing)}. See README.md.")

    output_dir.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as connection, TemporaryDirectory(dir=output_dir) as staging:
        staging = Path(staging)
        for table, path in paths.items():
            connection.read_csv(str(path), all_varchar=True, header=True).create(table)

        quality = key_report(connection)
        failures = quality[(quality["check"] != "rows") & (quality["count"] > 0)]
        if not failures.empty:
            raise ValueError("Source key checks failed:\n" + failures.to_string(index=False))

        connection.execute((ROOT / "sql" / "build_orders.sql").read_text())
        counts = connection.execute(
            """
            SELECT COUNT(*) AS rows,
                   COUNT(DISTINCT order_id) AS unique_orders,
                   COUNT(*) FILTER (WHERE purchased_at IS NULL) AS missing_or_invalid_purchase,
                   COUNT(*) FILTER (WHERE approved_at IS NULL) AS missing_or_invalid_approval,
                   COUNT(*) FILTER (WHERE promised_date IS NULL) AS missing_or_invalid_promise,
                   COUNT(*) FILTER (WHERE carrier_at IS NULL) AS missing_or_invalid_carrier,
                   COUNT(*) FILTER (WHERE delivered_at IS NULL) AS missing_or_invalid_delivery,
                   COUNT(*) FILTER (WHERE invalid_delivery) AS invalid_delivery,
                   COUNT(*) FILTER (WHERE approved_at < purchased_at) AS approval_before_purchase,
                   COUNT(*) FILTER (
                       WHERE purchased_at IS NULL OR approved_at IS NULL OR deadline_at IS NULL
                           OR approved_at < purchased_at OR approved_at >= deadline_at
                   ) AS unusable_for_queue,
                   COUNT(*) FILTER (WHERE item_count = 0) AS orders_without_items,
                   COALESCE(SUM(item_count), 0)::BIGINT AS item_rows_in_mart
            FROM order_mart
            """
        ).df().iloc[0]
        source_count, matched_items = connection.execute(
            """
            SELECT (SELECT COUNT(*) FROM orders),
                   (SELECT COUNT(*) FROM order_items INNER JOIN orders USING (order_id))
            """
        ).fetchall()[0]
        if not (counts["rows"] == counts["unique_orders"] == source_count):
            raise ValueError("Order-grain check failed.")
        if counts["item_rows_in_mart"] != matched_items:
            raise ValueError("Item counts changed during the join.")

        mart_checks = pd.DataFrame(
            [("order_mart", metric, int(value)) for metric, value in counts.items()],
            columns=quality.columns,
        )
        quality = pd.concat([quality, mart_checks], ignore_index=True)
        connection.sql("SELECT * FROM order_mart ORDER BY order_id").write_parquet(
            str(staging / "orders.parquet"), compression="zstd"
        )
        quality.to_csv(staging / "quality_report.csv", index=False)
        for filename in ("quality_report.csv", "orders.parquet"):
            (staging / filename).replace(output_dir / filename)

    print(quality.to_string(index=False))
    print(f"Wrote {output_dir / 'orders.parquet'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW)
    parser.add_argument("--output-dir", type=Path, default=PROCESSED)
    args = parser.parse_args()
    try:
        build_order_mart(args.raw_dir, args.output_dir)
    except (ValueError, duckdb.Error) as error:
        parser.exit(1, f"{error}\n")
