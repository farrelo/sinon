"""Phase 2: rule-based baselines.

Random entry is a weak bar. The real bar is what a competent retail trader already does
with a charting package, so these are the classic rules run through the same cost-aware
simulator: moving-average crossovers, MACD, RSI, breakouts, and 3-month momentum.

The comparison is date-matched. A rule fires on dates it chooses, and IDX years differ
enormously (+3.6% in 2025 versus -6.7% in 2026 for the average stock), so a rule that
happens to trade in good years looks skilful when it is merely lucky. Each rule is
therefore scored against random stocks drawn on *its own* signal dates, in the same
per-date counts. The gap between those two numbers is stock-selection skill; the gap
between the matched baseline and the all-sample baseline is timing.

    python -m sinon.baselines [horizon]
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from sinon import backtest as bt
from sinon import features as ft
from sinon import macro as mc
from sinon.data import PANEL


def _ema(series: pd.Series, codes: pd.Series, span: int) -> pd.Series:
    return series.groupby(codes, sort=False).transform(
        lambda s: s.ewm(span=span, adjust=False).mean()
    )


def rule_signals(df: pd.DataFrame, feats: pd.DataFrame) -> dict[str, pd.Series]:
    """Boolean entry masks, one per classic rule. All inputs use data up to date T only."""
    codes = df["StockCode"]
    r = mc.daily_returns(df)
    logidx = np.log1p(r.fillna(0.0)).groupby(codes, sort=False).cumsum()

    def roll(s, w, how="mean"):
        gr = s.groupby(codes, sort=False).rolling(w, min_periods=max(w // 2, 2))
        return getattr(gr, how)().reset_index(level=0, drop=True)

    def prev(s):
        return s.groupby(codes, sort=False).shift(1)

    ma20, ma50, ma200 = roll(logidx, 20), roll(logidx, 50), roll(logidx, 200)
    macd = _ema(logidx, codes, 12) - _ema(logidx, codes, 26)
    macd_sig = _ema(macd, codes, 9)

    # Wilder-style RSI on clean returns.
    up = r.clip(lower=0).fillna(0)
    down = (-r).clip(lower=0).fillna(0)
    rs = roll(up, 14) / roll(down, 14).replace(0, np.nan)
    rsi = 100 - 100 / (1 + rs)

    mom60_rank = feats["mom60"].groupby(df["Date"]).rank(pct=True)
    high_rank = feats["from_52w_high"].groupby(df["Date"]).rank(pct=True)

    return {
        "ma20_50_cross": (ma20 > ma50) & (prev(ma20) <= prev(ma50)),
        "golden_cross_50_200": (ma50 > ma200) & (prev(ma50) <= prev(ma200)),
        "macd_bull_cross": (macd > macd_sig) & (prev(macd) <= prev(macd_sig)),
        "rsi_oversold": (rsi < 30) & (prev(rsi) >= 30),
        "rsi_strong": (rsi > 55) & (prev(rsi) <= 55),
        "breakout_52w_high": feats["from_52w_high"] >= -1e-9,
        "momentum_3m_top10": mom60_rank >= 0.9,
        "near_52w_high_top10": high_rank >= 0.9,  # the Step 1 finding, for reference
    }


def date_matched_baseline(
    df: pd.DataFrame, mask: pd.Series, signal: pd.Series, horizon: int, rng
) -> tuple[float, int]:
    """Random eligible stocks on the rule's own signal dates, same count per date."""
    per_date = signal.groupby(df["Date"]).sum()
    per_date = per_date[per_date > 0]
    dates = df.loc[mask, "Date"]
    by_date = {d: g.index.to_numpy() for d, g in dates.groupby(dates)}
    picks = []
    for date, k in per_date.items():
        candidates = by_date.get(date)
        if candidates is None or len(candidates) == 0:
            continue
        picks.append(rng.choice(candidates, min(int(k), len(candidates)), replace=False))
    if not picks:
        return np.nan, 0
    idx = pd.Index(np.concatenate(picks))
    s = bt.stats(bt.simulate(df.loc[idx, ["Date", "StockCode"]], df,
                             tp_atr=None, sl_atr=None, horizon=horizon))
    return s.get("expectancy", np.nan), s.get("n", 0)


def evaluate(
    df: pd.DataFrame, mask: pd.Series, signal: pd.Series, horizon: int = 20,
    sample: int = 2500, seed: int = 0
) -> dict:
    rng = np.random.default_rng(seed)
    sig = signal.fillna(False) & mask
    idx = df.index[sig]
    if len(idx) == 0:
        return {"n": 0}
    if len(idx) > sample:
        idx = pd.Index(rng.choice(idx, sample, replace=False))
        sig = pd.Series(False, index=df.index)
        sig.loc[idx] = True
    s = bt.stats(bt.simulate(df.loc[idx, ["Date", "StockCode"]], df,
                             tp_atr=None, sl_atr=None, horizon=horizon))
    base, base_n = date_matched_baseline(df, mask, sig, horizon, rng)
    return {
        "n": s["n"], "expectancy": s["expectancy"], "hit_rate": s["hit_rate"],
        "profit_factor": s["profit_factor"], "matched_baseline": base,
        "edge": s["expectancy"] - base, "baseline_n": base_n,
    }


def _main(argv: list[str]) -> None:
    horizon = int(argv[1]) if len(argv) > 1 else 20
    df = bt.prepare(pd.read_parquet(PANEL)).reset_index(drop=True)
    mask = bt.universe(df)
    feats = ft.build(df, pd.read_parquet(mc.MACRO))
    rules = rule_signals(df, feats)

    all_base = bt.baseline_hold(df, mask, horizon=horizon, sample=2500)
    print(f"{horizon}-day hold, net of costs. All-sample baseline: "
          f"{all_base['expectancy']*100:+.2f}%\n")
    rows = []
    for name, sig in rules.items():
        res = evaluate(df, mask, sig, horizon=horizon)
        if res.get("n"):
            rows.append({"strategy": name, **res})
            print(f"  {name:22s} n={res['n']:5d} exp={res['expectancy']*100:+.2f}% "
                  f"matched_base={res['matched_baseline']*100:+.2f}% "
                  f"edge={res['edge']*100:+.2f}pp hit={res['hit_rate']:.1%} "
                  f"PF={res['profit_factor']:.2f}")
    pd.DataFrame(rows).to_csv(PANEL.parent / "baselines.csv", index=False)


if __name__ == "__main__":
    _main(sys.argv)
