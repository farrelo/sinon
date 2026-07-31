"""Self-checks for the exchange mechanics and barrier simulation.

    python tests/test_sinon.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sinon import backtest as bt  # noqa: E402
from sinon import macro as mc  # noqa: E402

WARMUP = 20  # flat bars so ATR(14) is defined and equals 20.0


def make_panel(bars, code: str = "TEST", remarks: str = "", previous=None) -> pd.DataFrame:
    """bars: (high, low, close) tuples appended after a flat 1000-price warmup.

    previous: optional override for the exchange reference price column, keyed by row
    index — used to fake a corporate action (Previous rebased away from the prior close).
    """
    rows = [(1010.0, 990.0, 1000.0)] * WARMUP + list(bars)
    closes = [r[2] for r in rows]
    prev = [closes[0]] + closes[:-1]
    for i, value in (previous or {}).items():
        prev[i] = value
    dates = pd.bdate_range("2024-01-01", periods=len(rows))
    return pd.DataFrame(
        {
            "Date": dates,
            "StockCode": code,
            "High": [r[0] for r in rows],
            "Low": [r[1] for r in rows],
            "Close": closes,
            "Previous": prev,
            "Volume": 1_000_000.0,
            "Value": 1e10,
            "Remarks": remarks,
        }
    )


def one_trade(bars, panel=None, **kw):
    df = bt.prepare(panel if panel is not None else make_panel(bars))
    signal = pd.DataFrame({"Date": [df["Date"].iloc[WARMUP - 1]], "StockCode": ["TEST"]})
    trades = bt.simulate(signal, df, **kw)
    assert len(trades) == 1, f"expected 1 trade, got {len(trades)}"
    return trades.iloc[0]


def test_ticks():
    assert [bt.tick_size(p) for p in (50, 199, 200, 499, 500, 1999, 2000, 4999, 5000, 20000)] == [
        1, 1, 2, 2, 5, 5, 10, 10, 25, 25
    ]
    assert bt.round_tick(1002, "down") == 1000
    assert bt.round_tick(1002, "up") == 1005
    assert bt.round_tick(1002, "nearest") == 1000
    assert bt.round_tick(1003, "nearest") == 1005


def test_auto_rejection():
    assert bt.ar_limits(100) == (65.0, 135.0)          # 35% band
    assert bt.ar_limits(1000) == (750.0, 1250.0)       # 25% band
    assert bt.ar_limits(10000) == (8000.0, 12000.0)    # 20% band
    assert bt.ar_limits(1000, arb_pct=0.07)[0] == 930.0  # COVID-era override


def test_costs():
    assert bt.net_return(100, 100) < 0, "flat trade must lose to costs"
    assert abs(bt.net_return(100, 100) - (99.55 / 100.25 - 1)) < 1e-12
    # 0.5% round trip means a 2% gross gain nets clearly less
    assert bt.net_return(1000, 1020) < 0.02 - 0.004


def test_take_profit():
    t = one_trade([(1000.0, 1000.0, 1000.0), (1050.0, 1000.0, 1045.0)])
    assert (t.entry, t.tp, t.sl) == (1000.0, 1040.0, 980.0), (t.entry, t.tp, t.sl)
    assert t.reason == "tp" and t.exit == 1040.0
    assert t.net_ret > 0


def test_stop_loss():
    t = one_trade([(1000.0, 1000.0, 1000.0), (1005.0, 970.0, 975.0)])
    assert t.reason == "sl" and t.exit == 980.0


def test_both_barriers_same_day_assumes_stop():
    t = one_trade([(1000.0, 1000.0, 1000.0), (1050.0, 970.0, 1045.0)])
    assert t.reason == "sl" and t.exit == 980.0, "must not credit the optimistic fill"


def test_locked_limit_down_defers_exit():
    """A session locked at ARB has no bid: the stop cannot fill that day."""
    bars = [
        (1000.0, 1000.0, 1000.0),  # entry
        (750.0, 750.0, 750.0),     # locked at the 25% floor
        (800.0, 740.0, 790.0),     # trading resumes, still below the stop
    ]
    t = one_trade(bars)
    df = bt.prepare(make_panel(bars))
    assert t.reason == "sl"
    assert t.exit_date == df["Date"].iloc[WARMUP + 2], "exit must slip past the locked day"
    assert t.exit == 790.0, "gapped through the stop: fills at close, not at the stop price"
    assert t.net_ret < -0.2


def test_corporate_action_closes_trade_instead_of_faking_a_stop():
    """A 1:2 split halves the raw price. Without handling, that books a -50% stop-out."""
    bars = [
        (1000.0, 1000.0, 1000.0),  # entry
        (505.0, 495.0, 500.0),     # post-split prices, Previous rebased to 500
    ]
    panel = make_panel(bars, previous={WARMUP + 1: 500.0})
    t = one_trade(bars, panel=panel)
    assert t.reason == "corp_action", t.reason
    assert t.exit == 1000.0, "must exit on the last pre-action close"
    assert -0.01 < t.net_ret < 0, "flat trade, only costs lost"

    df = bt.prepare(panel)
    assert df["corp_action"].sum() == 1
    # ATR must not absorb the split as a real 500-point range
    assert df["atr"].iloc[-1] < 30


def test_trailing_stop_follows_the_peak():
    """The trailing stop must ratchet up with the high and never be set by today's own
    peak — otherwise a spike day could stop the trade out at its own high."""
    bars = [
        (1000.0, 1000.0, 1000.0),  # entry at 1000
        (1100.0, 1000.0, 1100.0),  # runs up; peak 1100 applies only from the NEXT bar
        (1120.0, 1000.0, 1010.0),  # gives back more than 3 ATR -> trailing stop hit
    ]
    t = one_trade(bars, tp_atr=None, sl_atr=None, horizon=20, trail_atr=3.0)
    assert t.reason == "trail", t.reason
    assert t.days_held == 2, "must not stop out on the bar that set the peak"
    # Exit sits below the 1100 peak but above the entry: the trail locked in part of the run.
    # The exact level tracks ATR, which itself rises after a large move, so bound it.
    assert 1000.0 < t.exit < 1100.0, t.exit
    assert t.net_ret > 0

    # A position that never gives back 3 ATR runs to the time barrier instead.
    runner = [(1000.0, 1000.0, 1000.0)] + [
        (1000.0 + 50 * i, 990.0 + 50 * i, 1000.0 + 50 * i) for i in range(1, 8)
    ]
    t2 = one_trade(runner, tp_atr=None, sl_atr=None, horizon=5, trail_atr=3.0)
    assert t2.reason == "time" and t2.net_ret > 0.2


def test_laggard_and_donchian_exits():
    flat = [(1000.0, 1000.0, 1000.0)] + [(1005.0, 995.0, 1000.0)] * 10
    t = one_trade(flat, tp_atr=None, sl_atr=None, horizon=20, laggard_day=5)
    assert t.reason == "laggard" and t.days_held == 5, (t.reason, t.days_held)

    bars = [(1000.0, 1000.0, 1000.0), (1050.0, 1000.0, 1050.0), (1100.0, 1040.0, 1100.0),
            (1110.0, 1090.0, 1100.0), (1100.0, 1000.0, 1010.0)]
    t2 = one_trade(bars, tp_atr=None, sl_atr=None, horizon=20, donchian_n=3)
    assert t2.reason == "donchian" and t2.exit == 1010.0


def test_time_barrier():
    t = one_trade([(1000.0, 1000.0, 1000.0)] + [(1010.0, 995.0, 1000.0)] * 12, horizon=10)
    assert t.reason == "time" and t.days_held == 10


def test_barriers_can_be_disabled():
    """baseline_hold needs a pure time exit. Disabled barriers must not drop the trade."""
    bars = [(1000.0, 1000.0, 1000.0)] + [(1400.0, 600.0, 1000.0)] * 6
    t = one_trade(bars, tp_atr=None, sl_atr=None, horizon=5)
    assert t.reason == "time", "wild swings must not resolve when barriers are off"
    assert t.days_held == 5


def test_baseline_hold_returns_trades():
    df = bt.prepare(make_panel([(1010.0, 995.0, 1000.0)] * 12)).reset_index(drop=True)
    out = bt.baseline_hold(df, bt.universe(df), horizon=5, sample=None)
    assert out["n"] > 0, "baseline must produce trades, not silently zero"


def test_universe_filters():
    df = bt.prepare(make_panel([(1000.0, 1000.0, 1000.0)]))
    assert bt.universe(df).iloc[-1]

    fca = bt.prepare(make_panel([(1000.0, 1000.0, 1000.0)], remarks="--U-41000E614-X"))
    assert not bt.universe(fca).iloc[-1], "special monitoring board must be excluded"

    illiquid = make_panel([(1000.0, 1000.0, 1000.0)])
    illiquid["Value"] = 1e6
    assert not bt.universe(bt.prepare(illiquid)).iloc[-1]

    cheap = make_panel([(60.0, 40.0, 50.0)])
    cheap["Close"] = 50.0
    assert not bt.universe(bt.prepare(cheap)).iloc[-1]


def test_walk_forward_has_no_leakage():
    dates = pd.bdate_range("2019-01-01", "2026-01-01")
    folds = list(bt.walk_forward(dates, train_years=3, test_months=6, embargo_days=10))
    assert len(folds) >= 4
    for train, test in folds:
        assert len(train) and len(test)
        assert train.max() < test.min(), "train must end before test starts"
        assert (test.min() - train.max()).days > 10, "embargo gap missing"
        assert not set(train) & set(test)


def test_macro_alignment_has_no_lookahead():
    """A foreign close dated T is not known when IDX trades T — it settles overnight.
    Getting this wrong invents profit, so it is pinned down here."""
    days = pd.bdate_range("2024-01-01", periods=4)
    feats = pd.DataFrame({"spx_ret1": [0.01, 0.02, 0.03, 0.04]}, index=days)

    strict = mc.align(feats, days, strict=True)
    assert pd.isna(strict["spx_ret1"].iloc[0]), "first IDX date has no prior foreign close"
    assert strict["spx_ret1"].iloc[1] == 0.01, "must read the PREVIOUS session, not today's"
    assert strict["spx_ret1"].iloc[3] == 0.03

    local = mc.align(feats, days, strict=False)
    assert local["spx_ret1"].iloc[1] == 0.02, "local series may use same-day data"

    # A weekend/holiday gap must carry the last known value forward, not skip ahead.
    sparse = pd.DataFrame({"spx_ret1": [0.01]}, index=days[:1])
    assert mc.align(sparse, days, strict=True)["spx_ret1"].iloc[3] == 0.01


def test_rolling_beta_recovers_known_sensitivity():
    n = 80
    rng = __import__("numpy").random.default_rng(0)
    shocks = rng.normal(0, 0.01, n)
    closes = 1000.0 * (1 + 2 * pd.Series(shocks)).cumprod()  # stock moves 2x the factor
    dates = pd.bdate_range("2024-01-01", periods=n)
    panel = pd.DataFrame(
        {"Date": dates, "StockCode": "TEST", "High": closes * 1.01, "Low": closes * 0.99,
         "Close": closes, "Previous": closes.shift(1).fillna(closes.iloc[0]),
         "Volume": 1e6, "Value": 1e10, "Remarks": ""}
    )
    macro = pd.DataFrame({"spx_ret1": shocks}, index=dates)
    out = mc.rolling_betas(bt.prepare(panel).reset_index(drop=True), macro,
                           factors=("spx_ret1",), window=40)
    beta = out["beta_spx_ret1"].iloc[-1]
    assert 1.7 < beta < 2.3, f"expected beta near 2, got {beta}"
    shock = out["betashock_spx_ret1"].iloc[-1]
    assert abs(shock - beta * shocks[-1]) < 1e-12


def test_deviation_report_prices_an_early_exit():
    """Taking profit early is allowed, but it must be measured: the edge lives in a few
    large winners, so cutting them short is the deviation that quietly removes it."""
    from sinon import brief

    dates = pd.bdate_range("2024-01-01", periods=40)
    closes = [1000.0] * 10 + list(pd.Series(range(30)) * 500 / 29 + 1000)
    panel = pd.DataFrame({"Date": dates, "StockCode": "TEST", "Close": closes})
    positions = pd.DataFrame([{
        "StockCode": "TEST", "entry_date": dates[0], "entry_price": 1000.0, "shares": 100,
        "stop": 900.0, "status": "closed", "exit_date": dates[5], "exit_price": 1000.0,
        "exit_reason": "tp",
    }])
    dev = brief.deviation_report(positions, panel, hold_days=20)
    assert len(dev) == 1, "an exit on day 5 of a 20-day plan must be reported"
    row = dev.iloc[0]
    assert row["held"] == 5
    assert row["planned"] > row["actual"], "holding to plan was worth more here"
    assert row["cost"] < 0 and row["rupiah"] < 0, "the shortfall must be signed as a cost"

    # An exit at the planned horizon is not a deviation and must not be reported.
    on_plan = positions.assign(exit_date=[dates[20]])
    assert brief.deviation_report(on_plan, panel, hold_days=20).empty


def test_stats():
    trades = pd.DataFrame(
        {"net_ret": [0.1, -0.05, 0.2, -0.05], "days_held": [3, 4, 5, 6],
         "reason": ["tp", "sl", "tp", "sl"]}
    )
    s = bt.stats(trades)
    assert s["n"] == 4 and s["hit_rate"] == 0.5
    assert abs(s["profit_factor"] - 3.0) < 1e-9
    assert s["exits"] == {"tp": 2, "sl": 2}
    assert bt.stats(pd.DataFrame()) == {"n": 0}


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in tests:
        fn()
        print(f"ok  {fn.__name__}")
    print(f"\n{len(tests)} checks passed")
