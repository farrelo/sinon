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
from sinon import data
from sinon.data import PANEL

SIGNALS = PANEL.parent / "signals.csv"
STOP_ATR = 3.0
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


def _stale_note(date) -> str | None:
    """Say so when the archive has fallen behind. Without this the output looks identical
    whether the data is today's or last week's — only the small date line differs, and that
    is easy to miss on a phone."""
    import datetime as _dt

    today = _dt.date.today()
    behind = len(pd.bdate_range(pd.Timestamp(date) + pd.Timedelta(days=1), pd.Timestamp(today)))
    if behind < 1:
        return None
    return (f"** STALE: data is {behind} trading day(s) behind. **\n"
            "Run: python -m sinon.data daily")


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
    p.add_argument("--no-update", action="store_true",
                   help="skip the data catch-up and read the panel as-is")
    args = p.parse_args(argv[1:])

    # Fetch anything missing first, so one command is enough. Skipped for an explicit
    # --date, which is a question about history and should not touch the network.
    if not args.no_update and args.date is None:
        try:
            print(f"[data] {data.catch_up()}\n")
        except Exception as e:  # never let a network problem block the signals we do have
            print(f"[data] update failed ({type(e).__name__}: {e})\n"
                  f"[data] continuing with the existing panel\n")

    sig, date = latest_signals(args.date)
    shown = sig.head(args.top)

    # One block per stock, every line under ~34 characters. A wide table is unreadable in
    # Telegram on a phone: rows wrap mid-line and the columns stop lining up.
    # ASCII only — the Windows console mangles em dashes and this text also goes to Telegram.
    lines = [f"sinon - {date:%Y-%m-%d}",
             f"{len(sig)} breakout(s), consider on the next market open", ""]
    # Only meaningful for a live run: an explicit --date is a deliberate look at history.
    stale = _stale_note(date) if args.date is None else None
    if stale:
        lines = [stale, ""] + lines
    if shown.empty:
        lines.append("nothing today")
    else:
        for r in shown.itertuples(index=False):
            lines += [
                f"{r.StockCode:<6s} {r.Close:>10,.0f}",
                f"  typ  {r.typical:>10,.0f}  {(r.typical / r.Close - 1) * 100:+6.1f}%",
                f"  tp   {r.tp:>10,.0f}  {(r.tp / r.Close - 1) * 100:+6.1f}%",
                f"  sl   {r.stop:>10,.0f}  {(r.stop / r.Close - 1) * 100:+6.1f}%",
                "",
            ]
        lines += [
            f"Ranked by liquidity. Hold {HOLD_DAYS} trading days,",
            "then exit.",
        ]
    text = "\n".join(lines)
    print(text)

    if not shown.empty:
        print(f"\n  logged {len(shown)} to {_log_signals(shown)}")
    if args.notify:
        notify.send(text)


if __name__ == "__main__":
    _main(sys.argv)
