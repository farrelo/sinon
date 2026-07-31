"""Daily brief: what to sell, what to buy, where the account stands.

This is the operating surface. Everything else in the project decides *what* the rules are;
this decides what you do this evening.

The exit side matters more than the entry side. A 20-day hold means every position has a
date computed weeks earlier, and the realistic way to break this strategy is not a bad
signal — it is forgetting to close a trade. So exits are recomputed from the archive on
every run rather than trusted to memory.

    python -m sinon.brief init  --cash 100000000
    python -m sinon.brief add   HATM 474 200 2026-07-28
    python -m sinon.brief close HATM 515
    python -m sinon.brief
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import json
import sys
from pathlib import Path

import pandas as pd

from sinon import backtest as bt
from sinon import notify
from sinon import signal as sg
from sinon.data import PANEL

ROOT = Path(__file__).resolve().parents[1]
POSITIONS = ROOT / "data" / "positions.csv"
ACCOUNT = ROOT / "data" / "account.json"

COLUMNS = ["StockCode", "entry_date", "entry_price", "shares", "stop",
           "status", "exit_date", "exit_price", "exit_reason"]


# --- state --------------------------------------------------------------------


def load_positions() -> pd.DataFrame:
    if not POSITIONS.exists():
        return pd.DataFrame(columns=COLUMNS)
    df = pd.read_csv(POSITIONS, parse_dates=["entry_date", "exit_date"])
    df = df.reindex(columns=COLUMNS)
    # An all-empty exit_reason reads back as float64, which rejects a string on write.
    df["exit_reason"] = df["exit_reason"].astype(object)
    return df


def save_positions(df: pd.DataFrame) -> None:
    df.to_csv(POSITIONS, index=False)


def load_account() -> dict:
    if not ACCOUNT.exists():
        sys.exit("no account yet — run: python -m sinon.brief init --cash 100000000")
    return json.loads(ACCOUNT.read_text())


def save_account(acc: dict) -> None:
    ACCOUNT.write_text(json.dumps(acc, indent=2))


# --- freshness ----------------------------------------------------------------


def check_staleness(last_date: pd.Timestamp) -> tuple[bool, str]:
    """A failed fetch leaves the panel at yesterday, and every price below then looks
    current without being current. Refuse rather than print stale numbers."""
    now = dt.datetime.now()
    today = now.date()
    age = (today - last_date.date()).days
    if age >= 5:
        return False, f"panel is {age} days old (last {last_date:%Y-%m-%d}) — run `sinon.data daily`"
    if today.weekday() < 5 and now.time() >= dt.time(16, 30) and last_date.date() < today:
        return False, (f"today's session ({today}) is not in the archive — "
                       "run `python -m sinon.data daily` first")
    return True, f"data current through {last_date:%Y-%m-%d}"


# --- book ---------------------------------------------------------------------


def evaluate_book(panel: pd.DataFrame, positions: pd.DataFrame, hold_days: int = sg.HOLD_DAYS):
    """Mark open positions, decide which must close today, and value the book."""
    dates = pd.DatetimeIndex(sorted(panel["Date"].unique()))
    last = dates[-1]
    latest = panel[panel["Date"] == last].set_index("StockCode")
    open_pos = positions[positions["status"] == "open"]

    rows = []
    for p in open_pos.itertuples(index=False):
        bar = latest.loc[p.StockCode] if p.StockCode in latest.index else None
        price = float(bar["Close"]) if bar is not None else float(p.entry_price)
        low = float(bar["Low"]) if bar is not None else price
        held = int((dates > p.entry_date).sum())  # trading days completed since entry
        stop_hit = low <= float(p.stop)
        rows.append({
            "StockCode": p.StockCode, "entry_date": p.entry_date, "entry": float(p.entry_price),
            "shares": int(p.shares), "stop": float(p.stop), "price": price,
            "pnl_pct": price / float(p.entry_price) - 1,
            "value": price * int(p.shares), "held": held,
            "remaining": max(hold_days - held, 0),
            "action": "STOP HIT" if stop_hit else ("TIME EXIT" if held >= hold_days else "hold"),
        })
    book = pd.DataFrame(rows)
    if book.empty:
        return book, book, book, last
    return book, book[book["action"] != "hold"], book[book["action"] == "hold"], last


# --- commands -----------------------------------------------------------------


def cmd_init(args) -> None:
    save_account({"cash": args.cash, "peak_equity": args.cash})
    if not POSITIONS.exists():
        save_positions(pd.DataFrame(columns=COLUMNS))
    print(f"account initialised with Rp {args.cash:,.0f}")


def cmd_add(args) -> None:
    df = bt.prepare(pd.read_parquet(PANEL))
    date = pd.Timestamp(args.date) if args.date else df["Date"].max()
    row = df[(df["StockCode"] == args.ticker) & (df["Date"] <= date)].tail(1)
    if row.empty:
        sys.exit(f"no data for {args.ticker}")
    stop = bt.round_tick(args.price - sg.STOP_ATR * float(row["atr"].iloc[0]), "down")

    acc = load_account()
    cost = args.price * args.shares * (1 + bt.BUY_COST)
    acc["cash"] -= cost
    save_account(acc)

    positions = load_positions()
    positions.loc[len(positions)] = [args.ticker, date, args.price, args.shares, stop,
                                     "open", pd.NaT, None, None]
    save_positions(positions)
    print(f"added {args.ticker}: {args.shares:,} shares at {args.price:,.0f} "
          f"(Rp {cost:,.0f} incl. fees), stop {stop:,.0f}")


def cmd_close(args) -> None:
    positions = load_positions()
    match = positions[(positions["StockCode"] == args.ticker) & (positions["status"] == "open")]
    if match.empty:
        sys.exit(f"no open position in {args.ticker}")
    i = match.index[-1]
    shares = int(positions.at[i, "shares"])
    entry = float(positions.at[i, "entry_price"])
    proceeds = args.price * shares * (1 - bt.SELL_COST)
    paid = entry * shares * (1 + bt.BUY_COST)

    acc = load_account()
    acc["cash"] += proceeds
    save_account(acc)

    positions.at[i, "status"] = "closed"
    positions.at[i, "exit_date"] = pd.Timestamp(args.date) if args.date else pd.Timestamp(dt.date.today())
    positions.at[i, "exit_price"] = args.price
    positions.at[i, "exit_reason"] = args.reason
    save_positions(positions)
    print(f"closed {args.ticker} at {args.price:,.0f} — net {proceeds / paid - 1:+.2%} "
          f"(Rp {proceeds - paid:+,.0f})")


def deviation_report(positions: pd.DataFrame, panel: pd.DataFrame,
                     hold_days: int = sg.HOLD_DAYS) -> pd.DataFrame:
    """What early exits cost, or saved.

    Taking profit manually is not a rule violation the code should block — it is your money.
    But the plan is a 20-day time exit, and the strategy's edge lives in a small number of
    large winners, so cutting them short is the one deviation most likely to quietly remove
    the edge. This measures each early exit against what holding to plan would have paid,
    once that date has passed.
    """
    closed = positions[positions["status"] == "closed"]
    if closed.empty:
        return pd.DataFrame()
    dates = pd.DatetimeIndex(sorted(panel["Date"].unique()))
    closes = panel.set_index(["StockCode", "Date"])["Close"]

    rows = []
    for p in closed.itertuples(index=False):
        held = int(((dates > p.entry_date) & (dates <= p.exit_date)).sum())
        if held >= hold_days:
            continue  # exited on plan
        after = dates[dates > p.entry_date]
        if len(after) < hold_days:
            continue  # the planned exit date has not arrived yet
        planned_date = after[hold_days - 1]
        planned_px = closes.get((p.StockCode, planned_date))
        if planned_px is None or planned_px <= 0:
            continue
        actual = (float(p.exit_price) * (1 - bt.SELL_COST)) / (float(p.entry_price) * (1 + bt.BUY_COST)) - 1
        planned = (float(planned_px) * (1 - bt.SELL_COST)) / (float(p.entry_price) * (1 + bt.BUY_COST)) - 1
        rows.append({"StockCode": p.StockCode, "reason": p.exit_reason, "held": held,
                     "actual": actual, "planned": planned, "cost": actual - planned,
                     "rupiah": (actual - planned) * float(p.entry_price) * int(p.shares)})
    return pd.DataFrame(rows)


def cmd_brief(args) -> None:
    """Print the brief, and optionally push it to Telegram. Output is captured so the
    notification carries the same text — including failures, since a notifier that only
    fires on success is silent exactly when something is wrong."""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            _brief_body(args)
    finally:
        text = buf.getvalue()
        print(text, end="")
        if getattr(args, "notify", False):
            notify.send(text)


def _brief_body(args) -> None:
    df = bt.prepare(pd.read_parquet(PANEL)).reset_index(drop=True)
    positions = load_positions()
    acc = load_account()

    book, exits, holds, last = evaluate_book(df, positions)
    ok, note = check_staleness(last)
    print(f"=== sinon brief — {last:%Y-%m-%d} ({note}) ===")
    if not ok:
        sys.exit(1)

    held_value = float(book["value"].sum()) if not book.empty else 0.0
    equity = acc["cash"] + held_value
    peak = max(acc.get("peak_equity", equity), equity)
    if peak != acc.get("peak_equity"):
        acc["peak_equity"] = peak
        save_account(acc)
    frac, dd = sg.exposure_state(equity, peak)

    print(f"equity Rp {equity:,.0f} | cash Rp {acc['cash']:,.0f} | positions {len(holds)} "
          f"| drawdown {dd:+.1%} | exposure {frac:.0%}")
    if frac < 1.0:
        print(f"  DE-RISKED: {abs(dd):.0%} below peak — trade at {frac:.0%} size until "
              f"recovery above -{sg.DERISK_TRIGGER:.0%}")

    print(f"\nSELL TODAY ({len(exits)})")
    if exits.empty:
        print("  nothing due")
    else:
        for r in exits.itertuples(index=False):
            print(f"  {r.StockCode:6s} entry {r.entry:>8,.0f} -> now {r.price:>8,.0f} "
                  f"{r.pnl_pct:+7.1%}  held {r.held}d  {r.action}")
            print(f"         python -m sinon.brief close {r.StockCode} {r.price:.0f}")

    print(f"\nHOLDING ({len(holds)})")
    if holds.empty:
        print("  none")
    else:
        for r in holds.itertuples(index=False):
            print(f"  {r.StockCode:6s} entry {r.entry:>8,.0f} -> now {r.price:>8,.0f} "
                  f"{r.pnl_pct:+7.1%}  held {r.held}d, exits in {r.remaining}d  "
                  f"stop {r.stop:,.0f}")

    sig, _ = sg.latest_signals(last)
    if not book.empty:  # never double up on a name already held
        sig = sig[~sig["StockCode"].isin(book["StockCode"])]
    sized = sg.size_positions(sig, equity, frac, len(holds), args.max_positions)
    slots = max(args.max_positions - len(holds), 0)
    print(f"\nBUY ({len(sized)} of {slots} free slots, {len(sig)} breakouts available)")
    if sized.empty:
        print("  nothing to buy")
    else:
        print(f"  {'ticker':7s} {'price':>9s} {'take profit':>12s} {'TP %':>7s} "
              f"{'stop loss':>10s} {'SL %':>7s} {'shares':>9s} {'rupiah':>13s}")
        for r in sized.itertuples(index=False):
            print(f"  {r.StockCode:7s} {r.Close:9,.0f} {r.tp:12,.0f} "
                  f"{(r.tp / r.Close - 1) * 100:+6.1f}% {r.stop:10,.0f} "
                  f"{(r.stop / r.Close - 1) * 100:+6.1f}% {r.shares:9,d} {r.rupiah:13,.0f}")
        print("  fill at the NEXT session's close, then record it:")
        for r in sized.itertuples(index=False):
            print(f"    python -m sinon.brief add {r.StockCode} <fill_price> {r.shares}")

    closed = positions[positions["status"] == "closed"]
    if len(closed):
        pnl = (closed["exit_price"] * closed["shares"] * (1 - bt.SELL_COST)) / \
              (closed["entry_price"] * closed["shares"] * (1 + bt.BUY_COST)) - 1
        print(f"\nclosed trades: {len(closed)} | average net {pnl.mean():+.2%} | "
              f"win rate {(pnl > 0).mean():.0%}  (backtest expectancy +2.2%)")

        dev = deviation_report(positions, df)
        if not dev.empty:
            total = dev["rupiah"].sum()
            print(f"\nearly exits: {len(dev)} — versus holding to the 20-day plan")
            for r in dev.itertuples(index=False):
                print(f"  {r.StockCode:6s} {r.reason:10s} closed day {r.held:2d} at "
                      f"{r.actual:+7.2%}, plan would have paid {r.planned:+7.2%} "
                      f"({r.cost:+.2%}, Rp {r.rupiah:+,.0f})")
            verdict = "cost you" if total < 0 else "saved you"
            print(f"  net: exiting early has {verdict} Rp {abs(total):,.0f} so far")


def _main(argv: list[str]) -> None:
    p = argparse.ArgumentParser(description="sinon daily brief")
    sub = p.add_subparsers(dest="cmd")

    b = sub.add_parser("brief", help="daily brief (default)")
    b.add_argument("--max-positions", type=int, default=sg.MAX_POSITIONS)
    b.add_argument("--notify", action="store_true", help="also send to Telegram")
    b.set_defaults(func=cmd_brief)

    i = sub.add_parser("init", help="create the account file")
    i.add_argument("--cash", type=float, required=True)
    i.set_defaults(func=cmd_init)

    a = sub.add_parser("add", help="record a fill")
    a.add_argument("ticker")
    a.add_argument("price", type=float)
    a.add_argument("shares", type=int)
    a.add_argument("date", nargs="?", default=None)
    a.set_defaults(func=cmd_add)

    c = sub.add_parser("close", help="record an exit")
    c.add_argument("ticker")
    c.add_argument("price", type=float)
    c.add_argument("date", nargs="?", default=None)
    c.add_argument("--reason", default="manual")
    c.set_defaults(func=cmd_close)

    args = p.parse_args(argv[1:] or ["brief"])
    args.func(args)


if __name__ == "__main__":
    _main(sys.argv)
