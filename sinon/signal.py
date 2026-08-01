"""Daily signal generator: what broke out, with a target and a stop.

Stateless by design — it reads the market and prints candidates. It does not know or care
what you hold, and position sizing is yours to decide.

Timing matters. A signal printed for date T is filled at the CLOSE of the next trading day,
because IDX publishes opening prices only for LQ45 members, so the backtest never assumed an
open fill and neither should you. Run after the close, trade the following session.

Candidates are ranked by liquidity, which is how the validated portfolio picked among more
signals than it had capital for — see docs/portfolio.md.

    python -m sinon.signal
    python -m sinon.signal --top 5 --notify
"""

from __future__ import annotations

import argparse
import sys

import pandas as pd

from sinon import backtest as bt
from sinon import baselines as bl
from sinon import features as ft
from sinon import macro as mc
from sinon import notify
from sinon.data import PANEL

SIGNALS = PANEL.parent / "signals.csv"
STOP_ATR = 3.0
# Reference target only — DO NOT place this as a live order. Every take-profit level tested
# lowered expectancy (3 ATR: +2.22% -> +0.31% per trade) because capping winners discards the
# tail the strategy lives on: the top 10% of winners carry 38% of all winning profit.
# Calibrated to the measured mean winning outcome (4.07 ATR over 7,738 breakout trades),
# reached by ~15% of trades. The MEDIAN winner is 2.6 ATR, so most winners never get here —
# quoting the mean of a skew-3.2 distribution would overstate the typical trade.
TP_ATR = 4.0
MEDIAN_WINNER_ATR = 2.6
HOLD_DAYS = 20


def latest_signals(date=None) -> tuple[pd.DataFrame, pd.Timestamp]:
    """Breakout candidates for the most recent trading date in the archive."""
    df = bt.prepare(pd.read_parquet(PANEL)).reset_index(drop=True)
    mask = bt.universe(df)
    feats = ft.build(df, pd.read_parquet(mc.MACRO))
    sig = bl.rule_signals(df, feats)["breakout_52w_high"].fillna(False) & mask

    date = pd.Timestamp(date) if date is not None else df["Date"].max()
    todays = sig & (df["Date"] == date)
    out = df.loc[todays, ["StockCode", "Date", "Close", "atr", "value_med20"]].copy()
    out["rank_value"] = feats.loc[todays, "log_value20"]
    out = out.sort_values("rank_value", ascending=False)  # validated deterministic ordering
    out["stop"] = [bt.round_tick(c - STOP_ATR * a, "down") for c, a in zip(out["Close"], out["atr"])]
    out["tp"] = [bt.round_tick(c + TP_ATR * a, "up") for c, a in zip(out["Close"], out["atr"])]
    out["typical"] = [bt.round_tick(c + MEDIAN_WINNER_ATR * a, "up")
                      for c, a in zip(out["Close"], out["atr"])]
    return out.reset_index(drop=True), date


LOG_COLUMNS = ["Date", "StockCode", "Close", "typical", "tp", "stop", "atr"]


def _log_signals(shown: pd.DataFrame):
    """Append to one cumulative log, replacing any earlier rows for the same date so a
    re-run is idempotent. One file, not one per day: this is the record you will want to
    compare against real fills later."""
    rows = shown[LOG_COLUMNS]
    if SIGNALS.exists():
        old = pd.read_csv(SIGNALS, parse_dates=["Date"])
        rows = pd.concat([old, rows], ignore_index=True)
    rows = rows.drop_duplicates(["Date", "StockCode"], keep="last").sort_values(
        ["Date", "StockCode"]
    )
    rows.to_csv(SIGNALS, index=False)
    return SIGNALS


def _main(argv: list[str]) -> None:
    p = argparse.ArgumentParser(description="Daily IDX breakout signals")
    p.add_argument("--date", default=None, help="signal date (defaults to latest in archive)")
    p.add_argument("--top", type=int, default=10, help="how many candidates to show")
    p.add_argument("--notify", action="store_true", help="also send to Telegram")
    args = p.parse_args(argv[1:])

    sig, date = latest_signals(args.date)
    shown = sig.head(args.top)

    # ASCII only below: the Windows console mangles em dashes, and this text also goes to
    # Telegram, so keep it portable.
    lines = [f"sinon - {date:%Y-%m-%d} - {len(sig)} breakout(s), buy at the next close", ""]
    if shown.empty:
        lines.append("  nothing today")
    else:
        lines.append(f"  {'ticker':7s} {'price':>9s} {'typical':>9s} {'take profit':>12s} "
                     f"{'TP %':>7s} {'stop loss':>10s} {'SL %':>7s}")
        for r in shown.itertuples(index=False):
            lines.append(f"  {r.StockCode:7s} {r.Close:9,.0f} {r.typical:9,.0f} {r.tp:12,.0f} "
                         f"{(r.tp / r.Close - 1) * 100:+6.1f}% {r.stop:10,.0f} "
                         f"{(r.stop / r.Close - 1) * 100:+6.1f}%")
        lines += [
            "",
            f"  ranked by liquidity. Hold {HOLD_DAYS} trading days (~4 weeks), then exit.",
            f"  SL is a disaster stop ({STOP_ATR:.0f} ATR), not a trading stop.",
            f"  TP marks the average winning outcome ({TP_ATR:.0f} ATR), reached by ~15% of",
            f"  trades. 'typical' is the median winner ({MEDIAN_WINNER_ATR} ATR); most winners",
            "  stop short of TP. Do not place TP as an order: capping winners cut expectancy",
            "  from +2.22% to +0.31% in testing, and the top 10% carry 38% of all profit.",
        ]
    text = "\n".join(lines)
    print(text)

    if not shown.empty:
        print(f"\n  logged {len(shown)} to {_log_signals(shown)}")
    if args.notify:
        notify.send(text)


if __name__ == "__main__":
    _main(sys.argv)
