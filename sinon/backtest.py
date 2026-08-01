"""Backtest primitives for IDX swing signals.

Exchange mechanics (ticks, auto-rejection), transaction costs, triple-barrier trade
simulation, walk-forward splits, and metrics. No alpha here — this is the scoreboard
that any Phase 3 model has to beat.

Execution model: a signal dated T is filled at the CLOSE of the next tradable day.
IDX publishes OpenPrice only for LQ45 members (~5% of rows), so open fills are not
available for the broad universe. Barriers are then monitored from the day after entry.
"""

from __future__ import annotations

import os

import numpy as np
import pandas as pd

# --- exchange mechanics -------------------------------------------------------

# (upper price bound exclusive, tick size). IDX price fraction table.
TICK_BANDS = [(200, 1), (500, 2), (2000, 5), (5000, 10), (float("inf"), 25)]

# (upper bound of previous close, auto-rejection percentage). Symmetric ARA/ARB
# per IDX rule effective 2025-04-08 (see docs/research-report.md).
# ponytail: pre-2025-04-08 the ARB side was capped tighter (7% during COVID, relaxed
# in stages afterwards). Exact transition dates unverified, so backtests spanning
# 2020-2025 understate lock frequency — pass arb_pct to override per regime.
AR_BANDS = [(200, 0.35), (5000, 0.25), (float("inf"), 0.20)]

# Transaction costs, overridable per broker without editing code:
#   set SINON_BUY_FEE=0.0015 SINON_SELL_FEE=0.0025 SINON_SALES_TAX=0
# Defaults are the common Indonesian retail schedule: 0.15% buy, 0.25% sell, both including
# the IDX levy, VAT, and — on the sell side — the 0.1% final sales tax on disposals, which is
# how brokers here normally quote it. SALES_TAX is therefore 0 by default; set it to 0.001
# only if your broker quotes a sell fee EXCLUDING the tax, or it gets charged twice.
BUY_FEE = float(os.environ.get("SINON_BUY_FEE", 0.0015))
SELL_FEE = float(os.environ.get("SINON_SELL_FEE", 0.0025))
SALES_TAX = float(os.environ.get("SINON_SALES_TAX", 0.0))
BUY_COST = BUY_FEE
SELL_COST = SELL_FEE + SALES_TAX
# Per side. Not a fee — the gap between the reference close and a realistic fill.
SLIPPAGE = float(os.environ.get("SINON_SLIPPAGE", 0.001))
# ponytail: no minimum-fee model. Brokers charging a flat minimum make small positions
# far more expensive than these percentages imply; size above that threshold instead.


def tick_size(price: float) -> int:
    for bound, tick in TICK_BANDS:
        if price < bound:
            return tick
    raise AssertionError("unreachable")


def round_tick(price: float, mode: str = "nearest") -> float:
    """Snap a price to a valid IDX tick. mode: nearest | up | down."""
    tick = tick_size(price)
    q = price / tick
    n = {"nearest": round, "up": np.ceil, "down": np.floor}[mode](q)
    return float(n * tick)


def ar_limits(prev_close: float, arb_pct: float | None = None) -> tuple[float, float]:
    """(ARB floor, ARA cap) reachable in one session given the previous close."""
    pct = next(p for bound, p in AR_BANDS if prev_close < bound)
    down = arb_pct if arb_pct is not None else pct
    return round_tick(prev_close * (1 - down), "up"), round_tick(prev_close * (1 + pct), "down")


def net_return(entry: float, exit_: float) -> float:
    """Return after costs and slippage on both sides."""
    paid = entry * (1 + BUY_COST + SLIPPAGE)
    got = exit_ * (1 - SELL_COST - SLIPPAGE)
    return got / paid - 1


# --- panel prep ---------------------------------------------------------------


def prepare(panel: pd.DataFrame, atr_n: int = 14) -> pd.DataFrame:
    """Add tradability, FCA flag, ATR and rolling liquidity to the stock-day panel."""
    df = panel.sort_values(["StockCode", "Date"]).copy()
    # Trailing 'X' in the IDX notation string marks the special monitoring board
    # (full call auction) — verified against price/liquidity profile, docs/data-sources.md.
    df["fca"] = df["Remarks"].fillna("").str.endswith("X")
    df["tradable"] = (df["Volume"] > 0) & (df["Close"] > 0)

    g = df.groupby("StockCode", sort=False)
    shifted = g["Close"].shift(1)
    # Prices are unadjusted, but `Previous` is the exchange's own reference price and is
    # rebased on splits/rights issues — it is also what auto-rejection is computed from.
    # Where the two disagree, a corporate action happened and raw price changes are fiction.
    df["prev_ref"] = df["Previous"].where(df["Previous"] > 0, shifted)
    df["corp_action"] = (
        shifted.gt(0) & df["prev_ref"].gt(0) & ((df["prev_ref"] / shifted).sub(1).abs() > 0.05)
    )
    prev = df["prev_ref"]
    tr = pd.concat(
        [df["High"] - df["Low"], (df["High"] - prev).abs(), (df["Low"] - prev).abs()], axis=1
    ).max(axis=1)
    df["atr"] = tr.groupby(df["StockCode"], sort=False).transform(
        lambda s: s.rolling(atr_n, min_periods=atr_n).mean()
    )
    df["value_med20"] = g["Value"].transform(lambda s: s.rolling(20, min_periods=15).median())
    return df


def universe(
    df: pd.DataFrame,
    min_value: float = 5e9,
    min_price: float = 100.0,
    exclude_fca: bool = True,
) -> pd.Series:
    """Boolean mask of stock-days eligible to trade."""
    ok = df["tradable"] & (df["Close"] >= min_price) & (df["value_med20"] >= min_value)
    ok &= df["atr"].notna() & (df["atr"] > 0)
    if exclude_fca:
        ok &= ~df["fca"]
    return ok


# --- trade simulation ---------------------------------------------------------


def simulate(
    signals: pd.DataFrame,
    df: pd.DataFrame,
    tp_atr: float | None = 2.0,
    sl_atr: float | None = 1.0,
    horizon: int | None = 10,
    arb_pct: float | None = None,
    trail_atr: float | None = None,
    laggard_day: int | None = None,
    donchian_n: int | None = None,
) -> pd.DataFrame:
    """Run every signal through the triple barrier.

    signals: DataFrame with Date (signal date T) and StockCode.
    tp_atr / sl_atr: barrier distance in ATR units, or None to disable that barrier.
    horizon: trading days to the time barrier, or None to hold until another exit fires.
    trail_atr: Chandelier trailing stop at (highest high since entry - k ATR).
    laggard_day: exit at this day if the position is not above its entry price.
    donchian_n: exit when the close breaks below the lowest close of the prior N bars.
    df: output of prepare(). Returns one row per resolved trade.

    Pessimistic conventions: fill at next tradable close; if a day touches both
    barriers, assume the stop went first; a locked limit-down day cannot be sold into.
    """
    bars = {code: g.reset_index(drop=True) for code, g in df.groupby("StockCode", sort=False)}
    trades = []

    for sig in signals.itertuples(index=False):
        g = bars.get(sig.StockCode)
        if g is None:
            continue
        idx = g.index[g["Date"] == pd.Timestamp(sig.Date)]
        if len(idx) == 0:
            continue
        t = int(idx[0])
        atr = g.at[t, "atr"]
        if not np.isfinite(atr) or atr <= 0:
            continue

        entry_i = _next_tradable(g, t + 1)
        if entry_i is None:
            continue
        entry = float(g.at[entry_i, "Close"])
        # None disables a barrier: unreachable price, so only the others can trigger.
        tp = round_tick(entry + tp_atr * atr, "up") if tp_atr is not None else float("inf")
        sl = round_tick(entry - sl_atr * atr, "down") if sl_atr is not None else 0.0
        if sl_atr is not None and sl <= 0:
            continue

        exit_i, exit_price, reason = _resolve(g, entry_i, tp, sl, horizon, arb_pct,
                                              trail_atr, laggard_day, donchian_n)
        trades.append(
            {
                "StockCode": sig.StockCode,
                "signal_date": g.at[t, "Date"],
                "entry_date": g.at[entry_i, "Date"],
                "exit_date": g.at[exit_i, "Date"],
                "entry": entry,
                "exit": exit_price,
                "tp": tp,
                "sl": sl,
                "atr": float(atr),
                "reason": reason,
                "days_held": int(exit_i - entry_i),
                "gross_ret": exit_price / entry - 1,
                "net_ret": net_return(entry, exit_price),
            }
        )
    return pd.DataFrame(trades)


def _next_tradable(g: pd.DataFrame, start: int, limit: int = 5) -> int | None:
    for i in range(start, min(start + limit, len(g))):
        if g.at[i, "tradable"]:
            return i
    return None


def _resolve(g, entry_i, tp, sl, horizon, arb_pct,
             trail_atr=None, laggard_day=None, donchian_n=None):
    """Walk forward from entry until an exit resolves. Returns (index, price, reason).

    Path-dependent exits track the highest high *before* the current bar, so the stop that
    applies today can never be set by today's own peak.
    """
    last = len(g) - 1 if horizon is None else min(entry_i + horizon, len(g) - 1)
    entry_px = float(g.at[entry_i, "Close"])
    peak = float(g.at[entry_i, "High"])

    for i in range(entry_i + 1, last + 1):
        if g.at[i, "corp_action"]:
            # Split/rights issue rebases the price: barriers set pre-action are meaningless.
            # Close the trade on the last clean bar rather than book a fictional stop-out.
            exit_i = _last_tradable(g, i - 1, entry_i)
            return exit_i, float(g.at[exit_i, "Close"]), "corp_action"
        if not g.at[i, "tradable"]:
            continue
        high, low, close = (float(g.at[i, c]) for c in ("High", "Low", "Close"))
        floor, _cap = ar_limits(float(g.at[i, "prev_ref"]), arb_pct)
        if high <= floor:  # locked at limit down all session: no bid to sell into
            continue

        stop, reason = sl, "sl"
        if trail_atr is not None:  # Chandelier: peak so far, less k ATR
            atr_i = float(g.at[i - 1, "atr"])
            if np.isfinite(atr_i) and atr_i > 0:
                level = round_tick(peak - trail_atr * atr_i, "down")
                if level > stop:
                    stop, reason = level, "trail"

        if low <= stop:  # checked before TP: assume the stop filled first
            return i, (stop if high >= stop else close), reason
        if high >= tp:
            return i, tp, "tp"
        if laggard_day is not None and i - entry_i >= laggard_day and close <= entry_px:
            return i, close, "laggard"
        if donchian_n is not None and i - entry_i > donchian_n:
            if close < float(g["Close"].iloc[i - donchian_n:i].min()):
                return i, close, "donchian"
        peak = max(peak, high)

    exit_i = _last_tradable(g, last, entry_i)
    return exit_i, float(g.at[exit_i, "Close"]), "time" if exit_i > entry_i else "stuck"


def _last_tradable(g: pd.DataFrame, end: int, floor_i: int) -> int:
    for i in range(end, floor_i, -1):
        if g.at[i, "tradable"]:
            return i
    return floor_i


# --- evaluation ---------------------------------------------------------------


def walk_forward(
    dates: pd.Series, train_years: int = 3, test_months: int = 6, embargo_days: int = 10
):
    """Yield (train_dates, test_dates) DatetimeIndex pairs. The embargo keeps
    triple-barrier trades that straddle the split out of the training set."""
    d = pd.DatetimeIndex(sorted(pd.unique(pd.DatetimeIndex(dates))))
    start = d[0] + pd.DateOffset(years=train_years)
    while start < d[-1]:
        stop = start + pd.DateOffset(months=test_months)
        train = d[d < start - pd.Timedelta(days=embargo_days * 2)]
        test = d[(d >= start) & (d < stop)]
        if len(test) == 0:
            break
        yield train, test
        start = stop


def stats(trades: pd.DataFrame) -> dict:
    """Trade-level scoreboard. All returns are net of costs."""
    if trades.empty:
        return {"n": 0}
    r = trades["net_ret"]
    wins, losses = r[r > 0], r[r <= 0]
    gross_win, gross_loss = wins.sum(), -losses.sum()
    return {
        "n": len(r),
        "hit_rate": float((r > 0).mean()),
        "avg_win": float(wins.mean()) if len(wins) else 0.0,
        "avg_loss": float(losses.mean()) if len(losses) else 0.0,
        "expectancy": float(r.mean()),
        "profit_factor": float(gross_win / gross_loss) if gross_loss > 0 else float("inf"),
        "median_days": float(trades["days_held"].median()),
        "exits": trades["reason"].value_counts().to_dict(),
    }


def baseline_hold(
    df: pd.DataFrame, mask: pd.Series, horizon: int = 10, sample: int | None = 20000, seed: int = 0
) -> dict:
    """No-skill bar: net return of buying an eligible stock-day and holding `horizon`
    days. Any model must beat this expectancy, not zero."""
    elig = df.index[mask]
    if sample and len(elig) > sample:
        elig = pd.Index(np.random.default_rng(seed).choice(elig, sample, replace=False))
    sig = df.loc[elig, ["Date", "StockCode"]]
    trades = simulate(sig, df, tp_atr=None, sl_atr=None, horizon=horizon)
    return stats(trades)
