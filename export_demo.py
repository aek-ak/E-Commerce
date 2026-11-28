"""Package the scored queue for hosted demos without the source order IDs."""

import pandas as pd

from pipeline import PROCESSED, ROOT


if __name__ == "__main__":
    source = PROCESSED / "backtest.parquet"
    demo = ROOT / "demo" / "backtest.parquet"
    scored = pd.read_parquet(source).drop(columns=["origin_group", "deadline_at"])
    codes, _ = pd.factorize(scored["order_id"], sort=False)
    scored["order_id"] = [f"DEMO-{code + 1:05d}" for code in codes]
    demo.parent.mkdir(exist_ok=True)
    scored.to_parquet(demo, index=False, compression="zstd")
    print(f"Wrote {demo} with {len(scored):,} queue rows.")
