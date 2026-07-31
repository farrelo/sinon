"""Stock-level features and the information-coefficient screen.

The screen runs before any model is built. If no feature ranks stocks better than chance,
a model stacked on top of them cannot either, and the honest move is to stop rather than
to add capacity until something fits.

Everything is split-safe: momentum and moving-average distances are computed from a
cumulative log-return index built off `prev_ref` (the exchange reference price) with
corporate-action days dropped, never from raw closes.

    python -m sinon.features screen
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from sinon import backtest as bt
from sinon import macro as mc
from sinon.data import PANEL


def build(df: pd.DataFrame, macro: pd.DataFrame | None = None) -> pd.DataFrame:
    """Feature frame aligned row-for-row with `df` (output of backtest.prepare)."""
    codes = df["StockCode"]
    f = pd.DataFrame(index=df.index)

    r = mc.daily_returns(df)
    # Split-safe price index: cumulative clean log returns. Untraded days contribute zero
    # so the index stays continuous.
    logidx = np.log1p(r.fillna(0.0)).groupby(codes, sort=False).cumsum()

    def roll(series, window, how="mean"):
        grouped = series.groupby(codes, sort=False).rolling(window, min_periods=max(window // 2, 2))
        return getattr(grouped, how)().reset_index(level=0, drop=True)

    def lag(series, n):
        return series.groupby(codes, sort=False).shift(n)

    # --- momentum and reversal
    for n in (5, 20, 60, 120):
        f[f"mom{n}"] = logidx - lag(logidx, n)
    f["rev1"] = -r
    f["rev5"] = -(logidx - lag(logidx, 5))

    # --- position within range
    f["dist_ma20"] = logidx - roll(logidx, 20)
    f["dist_ma200"] = logidx - roll(logidx, 200)
    f["from_52w_high"] = logidx - roll(logidx, 250, "max")

    # --- foreign flow (share counts, so ratios stay scale-free across splits)
    fnet = df["ForeignBuy"] - df["ForeignSell"]
    vol = df["Volume"].where(df["Volume"] > 0)
    f["fnet1"] = (fnet / vol).clip(-1, 1)
    for n in (5, 20):
        f[f"fnet{n}"] = roll(fnet, n).div(roll(vol, n)).clip(-1, 1)
    f["fpart20"] = roll((df["ForeignBuy"] + df["ForeignSell"]) / vol, 20).clip(0, 2)

    # --- activity
    logvol = np.log1p(df["Volume"])
    f["vol_z20"] = (logvol - roll(logvol, 20)) / roll(logvol, 20, "std").replace(0, np.nan)
    f["turnover20"] = roll(df["Value"] / (df["Close"] * df["ListedShares"]), 20)
    logfreq = np.log1p(df["Frequency"])
    f["freq_z20"] = (logfreq - roll(logfreq, 20)) / roll(logfreq, 20, "std").replace(0, np.nan)

    # --- risk and liquidity
    f["atr_pct"] = df["atr"] / df["Close"]
    f["vol20"] = roll(r, 20, "std")
    f["amihud20"] = roll(r.abs() / (df["Value"] / 1e9).replace(0, np.nan), 20)
    f["log_value20"] = np.log1p(df["value_med20"])
    f["log_price"] = np.log(df["Close"])

    if macro is not None:
        betas = mc.rolling_betas(df, macro, factors=("usdidr_ret1",), window=60)
        f["beta_usdidr"] = betas["beta_usdidr_ret1"].values

    return f.replace([np.inf, -np.inf], np.nan)


def screen(
    df: pd.DataFrame, feats: pd.DataFrame, mask: pd.Series, horizons=(5, 10, 20)
) -> pd.DataFrame:
    """Cross-sectional IC of every feature at every horizon, non-overlapping samples."""
    rows = []
    for h in horizons:
        for col in feats.columns:
            res = mc.cross_sectional_ic(df, feats[col], mask, horizon=h)
            if "mean_ic" in res:
                rows.append({"feature": col, "horizon": h, **res})
    out = pd.DataFrame(rows)
    return out.sort_values("t_stat", key=abs, ascending=False).reset_index(drop=True)


def _main(argv: list[str]) -> None:
    if (argv[1] if len(argv) > 1 else "screen") != "screen":
        sys.exit(__doc__)
    df = bt.prepare(pd.read_parquet(PANEL)).reset_index(drop=True)
    mask = bt.universe(df)
    macro = pd.read_parquet(mc.MACRO)
    feats = build(df, macro)
    ic = screen(df, feats, mask)
    ic.to_csv(PANEL.parent / "features_ic.csv", index=False)
    print(f"{feats.shape[1]} features x 3 horizons = {feats.shape[1] * 3} tests\n")
    print(ic.head(25).to_string(index=False))


if __name__ == "__main__":
    _main(sys.argv)
