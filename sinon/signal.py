"""Daily signal generator: what broke out, with a target and a stop.

Stateless by design — it reads the market and prints candidates. It does not know or care
what you hold, and position sizing is yours to decide. (`sinon.brief` still does the full
book-keeping version if you ever want it back.)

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

MAX_POSITIONS = 10
STOP_ATR = 3.0
# Reference target only — DO NOT place this as a live order. Every take-profit level tested
# lowered expectancy (3 ATR: +2.22% -> +0.31% per trade) because the average winner runs to
# +21% and capping it discards the tail the strategy lives on. See docs/baselines.md.
TP_ATR = 3.0
HOLD_DAYS = 20
DERISK_TRIGGER = 0.20   # account drawdown from peak
DERISK_EXPOSURE = 0.40  # exposure allowed once triggered
LOT = 100


def exposure_state(equity: float, peak: float) -> tuple[float, float]:
    """(allowed exposure fraction, current drawdown). Reactive: responds to a drawdown that
    already happened rather than forecasting one — every predictive filter tested failed."""
    drawdown = equity / peak - 1 if peak > 0 else 0.0
    return (DERISK_EXPOSURE if drawdown <= -DERISK_TRIGGER else 1.0), drawdown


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
    return out.reset_index(drop=True), date


def size_positions(sig: pd.DataFrame, equity: float, frac: float,
                   open_positions: int = 0, max_positions: int = MAX_POSITIONS) -> pd.DataFrame:
    """Equal-weight sizing over free slots, rounded down to whole lots."""
    slots = max(max_positions - open_positions, 0)
    sig = sig.head(slots).copy()
    if sig.empty:
        return sig.assign(shares=pd.Series(dtype=int), rupiah=pd.Series(dtype=float))
    budget = equity * frac / max_positions
    sig["shares"] = (budget / sig["Close"] // LOT * LOT).astype(int)
    sig["rupiah"] = sig["shares"] * sig["Close"]
    return sig[sig["shares"] > 0]


def _main(argv: list[str]) -> None:
    p = argparse.ArgumentParser(description="Daily IDX breakout signals")
    p.add_argument("--date", default=None, help="signal date (defaults to latest in archive)")
    p.add_argument("--top", type=int, default=10, help="how many candidates to show")
    p.add_argument("--notify", action="store_true", help="also send to Telegram")
    args = p.parse_args(argv[1:])

    sig, date = latest_signals(args.date)
    shown = sig.head(args.top)

    lines = [f"sinon — {date:%Y-%m-%d} — {len(sig)} breakout(s), buy at the next close", ""]
    if shown.empty:
        lines.append("  nothing today")
    else:
        lines.append(f"  {'ticker':7s} {'price':>9s} {'take profit':>12s} {'TP %':>7s} "
                     f"{'stop loss':>10s} {'SL %':>7s}")
        for r in shown.itertuples(index=False):
            lines.append(f"  {r.StockCode:7s} {r.Close:9,.0f} {r.tp:12,.0f} "
                         f"{(r.tp / r.Close - 1) * 100:+6.1f}% {r.stop:10,.0f} "
                         f"{(r.stop / r.Close - 1) * 100:+6.1f}%")
        lines += [
            "",
            f"  ranked by liquidity. Hold {HOLD_DAYS} trading days (~4 weeks), then exit.",
            f"  SL is a disaster stop ({STOP_ATR:.0f} ATR), not a trading stop.",
            f"  TP is a reference level: taking it at {TP_ATR:.0f} ATR cut expectancy from",
            "  +2.22% to +0.31% in testing, because the average winner runs to +21%.",
        ]
    text = "\n".join(lines)
    print(text)

    if not shown.empty:
        path = PANEL.parent / f"signals_{date:%Y%m%d}.csv"
        shown[["StockCode", "Date", "Close", "tp", "stop", "atr"]].to_csv(path, index=False)
        print(f"\n  saved {path}")
    if args.notify:
        notify.send(text)


if __name__ == "__main__":
    _main(sys.argv)
