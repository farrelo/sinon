"""Portfolio simulation: turn per-trade expectancy into an account equity curve.

Every result up to this point is the average outcome of one trade. An account is not that.
Capital is finite, positions overlap, and on the days a trend strategy fires hardest there
are more signals than slots. This layer schedules the trades against real capital and marks
open positions to market daily, so drawdown is measured on account value rather than
inferred from trade statistics.

Exit logic is not re-implemented here — trades come from `backtest.simulate`, which already
handles stops, limit-down locks, corporate actions and costs. This module only decides which
signals get taken and how much money each gets.

    python -m sinon.portfolio
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from sinon import backtest as bt
from sinon import baselines as bl
from sinon import features as ft
from sinon import macro as mc
from sinon.data import PANEL

INITIAL = 100_000_000.0  # Rp 100 million


def build_trades(
    df: pd.DataFrame, mask: pd.Series, feats: pd.DataFrame,
    rule: str = "breakout_52w_high", sl_atr: float | None = 3.0, horizon: int = 20,
    rank_col: str | None = None,
) -> pd.DataFrame:
    """Resolve every signal into a trade, optionally carrying a ranking column."""
    sig = bl.rule_signals(df, feats)[rule].fillna(False) & mask
    trades = bt.simulate(df.loc[sig, ["Date", "StockCode"]], df,
                         tp_atr=None, sl_atr=sl_atr, horizon=horizon)
    if rank_col is not None:
        key = df.loc[sig, ["Date", "StockCode"]].assign(rank=feats.loc[sig, rank_col].to_numpy())
        trades = trades.merge(key, left_on=["signal_date", "StockCode"],
                              right_on=["Date", "StockCode"], how="left").drop(columns="Date")
    else:
        trades["rank"] = 0.0
    return trades


def run(
    trades: pd.DataFrame, df: pd.DataFrame, max_positions: int = 8,
    initial: float = INITIAL, seed: int = 0, max_exposure: float = 1.0,
    vol_target: float | None = None, derisk: tuple[float, float] | None = None,
    market_vol: pd.Series | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Schedule trades against finite capital; return the daily equity curve and stats.

    Exposure controls, all acting on new entries only — nothing is force-liquidated, which
    matters less than it sounds because a 20-day holding period drains the book within a
    month of entries stopping:

    max_exposure: hard ceiling on the fraction of equity ever deployed (a cash floor).
    vol_target:   target annualised market volatility; size scales by target/realised, so
                  a market running at twice the target gets half the exposure.
    derisk:       (drawdown_trigger, reduced_exposure) — cut exposure *after* the account
                  falls this far from its peak. Deliberately reactive: the predictive
                  filters in baselines.md all failed.
    """
    rng = np.random.default_rng(seed)
    close = df.set_index(["StockCode", "Date"])["Close"]
    dates = pd.DatetimeIndex(sorted(df["Date"].unique()))

    by_entry = {d: g for d, g in trades.groupby("entry_date")}
    cash = initial
    peak = initial
    open_pos: list[dict] = []
    rows, taken, seen = [], 0, 0

    def value(p, d):
        px = close.get((p["code"], d))
        return p["alloc"] * (px / p["entry"]) if px and px > 0 else p["alloc"]

    for d in dates:
        # 1. close whatever matures today
        still_open = []
        for p in open_pos:
            if p["exit_date"] == d:
                cash += p["alloc"] * (1 + p["net_ret"])
            else:
                still_open.append(p)
        open_pos = still_open

        # 2. mark open positions to market before sizing anything new
        held = sum(value(p, d) for p in open_pos)
        equity = cash + held
        peak = max(peak, equity)

        frac = max_exposure
        if vol_target is not None and market_vol is not None:
            mv = market_vol.get(d, np.nan)
            if np.isfinite(mv) and mv > 0:
                frac = min(frac, vol_target / mv)
        if derisk is not None and equity / peak - 1 <= -abs(derisk[0]):
            frac = min(frac, derisk[1])

        # 3. take new signals, best-ranked first, while slots, budget and cash allow
        todays = by_entry.get(d)
        if todays is not None and len(todays):
            seen += len(todays)
            order = (
                todays.sample(frac=1, random_state=int(rng.integers(1e6)))
                if todays["rank"].nunique() <= 1
                else todays.sort_values("rank", ascending=False)
            )
            target = equity * frac / max_positions
            budget = equity * frac
            for t in order.itertuples(index=False):
                if len(open_pos) >= max_positions or held >= budget or cash < target * 0.5:
                    break
                alloc = min(target, cash)
                cash -= alloc
                held += alloc
                open_pos.append({"code": t.StockCode, "entry": t.entry, "alloc": alloc,
                                 "exit_date": t.exit_date, "net_ret": t.net_ret})
                taken += 1

        rows.append({"Date": d, "equity": cash + sum(value(p, d) for p in open_pos),
                     "cash": cash, "n_open": len(open_pos), "exposure_frac": frac})

    curve = pd.DataFrame(rows).set_index("Date")
    stats = metrics(curve, initial)
    stats.update({"trades_taken": taken, "signals_seen": seen,
                  "fill_rate": taken / seen if seen else np.nan,
                  "avg_positions": float(curve["n_open"].mean()),
                  "slot_usage": float((curve["n_open"] / max_positions).mean()),
                  # Fraction of equity actually at risk. Slot usage stays high when exposure
                  # controls shrink position sizes, so it is not a risk measure.
                  "exposure": float((1 - curve["cash"] / curve["equity"]).mean())})
    return curve, stats


def metrics(curve: pd.DataFrame, initial: float = INITIAL) -> dict:
    eq = curve["equity"]
    years = max((eq.index[-1] - eq.index[0]).days / 365.25, 1e-9)
    ret = eq.pct_change().dropna()
    dd = eq / eq.cummax() - 1
    return {
        "total_return": float(eq.iloc[-1] / initial - 1),
        "cagr": float((eq.iloc[-1] / initial) ** (1 / years) - 1),
        "max_drawdown": float(dd.min()),
        "sharpe": float(ret.mean() / ret.std() * np.sqrt(252)) if ret.std() > 0 else np.nan,
        "final_equity": float(eq.iloc[-1]),
    }


def buy_hold_ihsg(dates) -> dict:
    """Index buy-and-hold over the same window, for reference."""
    ihsg = pd.read_parquet(mc.RAW_MACRO)["ihsg"].dropna()
    ihsg = ihsg.reindex(pd.DatetimeIndex(dates), method="ffill").dropna()
    return metrics(pd.DataFrame({"equity": INITIAL * ihsg / ihsg.iloc[0]}))


def _main(argv: list[str]) -> None:
    df = bt.prepare(pd.read_parquet(PANEL)).reset_index(drop=True)
    mask = bt.universe(df)
    feats = ft.build(df, pd.read_parquet(mc.MACRO))
    trades = build_trades(df, mask, feats)
    per_year = trades["entry_date"].dt.year.value_counts().sort_index().to_dict()
    print(f"{len(trades):,} breakout trades resolved; per year: {per_year}\n")

    print(f"{'slots':>6s} {'CAGR':>8s} {'maxDD':>8s} {'Sharpe':>7s} {'exposure':>9s} "
          f"{'fill':>6s} {'trades':>7s} {'final Rp':>15s}")
    for slots in (5, 8, 10, 15, 20, 30):
        curve, s = run(trades, df, max_positions=slots)
        print(f"{slots:6d} {s['cagr']*100:+7.1f}% {s['max_drawdown']*100:+7.1f}% "
              f"{s['sharpe']:7.2f} {s['exposure']:8.0%} {s['fill_rate']:6.0%} "
              f"{s['trades_taken']:7d} {s['final_equity']:15,.0f}")
        if slots == 10:
            curve.to_csv(PANEL.parent / "portfolio_equity.csv")

    bh = buy_hold_ihsg(sorted(df["Date"].unique()))
    print(f"\nIHSG buy & hold: CAGR {bh['cagr']*100:+.1f}%  maxDD {bh['max_drawdown']*100:+.1f}%  "
          f"Sharpe {bh['sharpe']:.2f}")


if __name__ == "__main__":
    _main(sys.argv)
