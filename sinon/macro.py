"""Global and macro drivers for IDX signals: fetch, lookahead-safe alignment, and
relevance testing.

Why this module is shaped the way it is: macro variables are market-level, so on any
given day every stock shares the same value. Fed a cross-sectional ranker as raw columns
they cannot rank anything — their value shows up three ways instead:

1. regime gating — is today a day to trade at all (`conditional_baseline`),
2. stock-level sensitivity — rolling beta to a factor times today's shock, which *does*
   vary across stocks (`rolling_betas`, tested by `cross_sectional_ic`),
3. exposure scaling — position size as a function of the risk backdrop.

Lookahead is the trap. IDX closes 15:50 WIB; the US session for the same calendar date
opens 20:30 WIB and settles ~04:00 WIB the next morning. So for an IDX signal dated T,
only foreign closes STRICTLY BEFORE T are known. Every foreign series is therefore joined
with `allow_exact_matches=False`. IHSG is local and may use date T itself, the same
information set as the stock closes the signal is built from.

    python -m sinon.macro fetch
    python -m sinon.macro relevance
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from sinon import backtest as bt
from sinon.data import PANEL

ROOT = Path(__file__).resolve().parents[1]
RAW_MACRO = ROOT / "data" / "macro_raw.parquet"
MACRO = ROOT / "data" / "macro.parquet"

# One host for everything. FRED's CSV endpoint carries the same rate history but timed
# out repeatedly in testing, and Treasury yields cover Fed policy adequately: the 13-week
# bill tracks the policy rate and, being forward-looking, prices hikes before they land.
# Indonesia is commodity- and flow-driven, hence crude/copper/gold and an EM risk proxy
# alongside the US rate and dollar complex.
YF_TICKERS = {
    "spx": "^GSPC",
    "vix": "^VIX",
    "usdidr": "IDR=X",
    "dxy": "DX-Y.NYB",
    "eem": "EEM",
    "crude": "CL=F",
    "copper": "HG=F",
    "gold": "GC=F",
    "us10y": "^TNX",
    "us5y": "^FVX",
    "us3m": "^IRX",
    "ihsg": "^JKSE",
}
LOCAL = {"ihsg"}  # same timezone as IDX: date T is usable at T


def fetch_raw(start: str = "2019-06-01", end: str | None = None, save: bool = True) -> pd.DataFrame:
    """Levels for every macro series on its own calendar, forward-filled over its gaps."""
    import yfinance as yf  # optional dependency, only needed to refresh macro data

    end = end or str(dt.date.today() + dt.timedelta(days=1))
    px = yf.download(list(YF_TICKERS.values()), start=start, end=end, progress=False,
                     auto_adjust=True)["Close"]
    raw = pd.DataFrame({name: px[tk] for name, tk in YF_TICKERS.items()})
    raw.index = pd.DatetimeIndex(raw.index).tz_localize(None).normalize()
    raw = raw.sort_index().ffill()
    if save:
        raw.to_parquet(RAW_MACRO)
    return raw


def _feature_frame(raw: pd.DataFrame) -> pd.DataFrame:
    """Returns/changes computed on each series' own calendar, before any alignment."""
    f = pd.DataFrame(index=raw.index)
    f["spx_ret1"] = raw["spx"].pct_change()
    f["spx_ret5"] = raw["spx"].pct_change(5)
    f["vix_level"] = np.log(raw["vix"])
    f["vix_chg5"] = np.log(raw["vix"]).diff(5)
    f["usdidr_ret1"] = raw["usdidr"].pct_change()
    f["usdidr_ret20"] = raw["usdidr"].pct_change(20)
    f["dxy_ret5"] = raw["dxy"].pct_change(5)
    f["eem_ret1"] = raw["eem"].pct_change()
    f["eem_ret5"] = raw["eem"].pct_change(5)
    f["us10y_chg5"] = raw["us10y"].diff(5)
    f["us_curve"] = raw["us10y"] - raw["us3m"]
    f["policy_chg60"] = raw["us3m"].diff(60)  # Fed direction, as priced by T-bills
    f["crude_ret5"] = raw["crude"].pct_change(5)
    f["copper_ret5"] = raw["copper"].pct_change(5)
    f["gold_ret5"] = raw["gold"].pct_change(5)
    local = pd.DataFrame(index=raw.index)
    local["ihsg_above_200d"] = (raw["ihsg"] > raw["ihsg"].rolling(200).mean()).astype(float)
    local["ihsg_vol20"] = raw["ihsg"].pct_change().rolling(20).std()
    return f.join(local)


FOREIGN_FEATURES = [
    "spx_ret1", "spx_ret5", "vix_level", "vix_chg5", "usdidr_ret1", "usdidr_ret20",
    "dxy_ret5", "eem_ret1", "eem_ret5", "us10y_chg5", "us_curve", "policy_chg60",
    "crude_ret5", "copper_ret5", "gold_ret5",
]
LOCAL_FEATURES = ["ihsg_above_200d", "ihsg_vol20"]


def align(feats: pd.DataFrame, idx_dates, strict: bool = True) -> pd.DataFrame:
    """As-of join onto IDX trading dates. strict=True takes only observations dated
    BEFORE the IDX date — the rule that keeps foreign closes out of the future."""
    target = pd.DataFrame(
        {"Date": pd.DatetimeIndex(sorted(pd.unique(pd.DatetimeIndex(idx_dates))))}
    )
    src = feats.reset_index()
    src.columns = ["Date"] + list(feats.columns)
    out = pd.merge_asof(
        target, src.sort_values("Date"), on="Date", direction="backward",
        allow_exact_matches=not strict,
    )
    return out.set_index("Date")


def features(raw: pd.DataFrame | None = None, idx_dates=None, save: bool = True) -> pd.DataFrame:
    """Macro features indexed by IDX trading date, safe to join onto the panel."""
    raw = raw if raw is not None else pd.read_parquet(RAW_MACRO)
    if idx_dates is None:
        idx_dates = pd.read_parquet(PANEL, columns=["Date"])["Date"]
    f = _feature_frame(raw)
    out = align(f[FOREIGN_FEATURES], idx_dates, strict=True).join(
        align(f[LOCAL_FEATURES], idx_dates, strict=False)
    )
    if save:
        out.to_parquet(MACRO)
    return out


# --- stock-level sensitivity ---------------------------------------------------


def daily_returns(df: pd.DataFrame) -> pd.Series:
    """Corporate-action-safe daily return: measured against the exchange reference price,
    and dropped entirely on rebasing days."""
    r = df["Close"] / df["prev_ref"] - 1
    return r.where(~df["corp_action"] & df["tradable"])


def rolling_betas(
    df: pd.DataFrame, macro: pd.DataFrame, factors=("spx_ret1", "usdidr_ret1"), window: int = 60
) -> pd.DataFrame:
    """Rolling beta of each stock to each factor, plus beta x today's shock.

    The interaction is the point: beta varies across stocks, so 'names most exposed to a
    weakening rupiah' is a cross-sectional statement a ranker can actually use.
    """
    out = df[["Date", "StockCode"]].copy()
    r = daily_returns(df)
    for factor in factors:
        f = df["Date"].map(macro[factor])
        pair = pd.DataFrame({"r": r, "f": f, "rf": r * f, "ff": f * f})
        m = pair.groupby(df["StockCode"], sort=False).transform(
            lambda s: s.rolling(window, min_periods=window // 2).mean()
        )
        cov = m["rf"] - m["r"] * m["f"]
        var = m["ff"] - m["f"] ** 2
        beta = (cov / var.where(var > 0)).clip(-5, 5)
        out[f"beta_{factor}"] = beta
        # Shock is same-day and already lookahead-safe; beta uses history only.
        out[f"betashock_{factor}"] = beta * f
    return out


# --- relevance testing ---------------------------------------------------------


def forward_returns(df: pd.DataFrame, horizon: int = 10) -> pd.Series:
    """Gross forward return over `horizon` trading rows, per stock-day."""
    fwd = df.groupby("StockCode", sort=False)["Close"].shift(-horizon)
    return fwd / df["Close"] - 1


def market_forward(df: pd.DataFrame, mask: pd.Series, horizon: int = 10) -> pd.Series:
    """Equal-weight forward return of the eligible universe, per date."""
    fwd = forward_returns(df, horizon)[mask]
    return fwd.groupby(df.loc[mask, "Date"]).mean().dropna()


def market_ic(macro: pd.DataFrame, fwd: pd.Series, horizon: int = 10) -> pd.DataFrame:
    """Does each macro feature predict the market's forward return?

    Overlapping windows inflate significance, so the sample is thinned to
    non-overlapping observations before the t-stat is computed.
    """
    rows = []
    common = macro.index.intersection(fwd.index)
    y_all = fwd.loc[common]
    for col in macro.columns:
        x_all = macro.loc[common, col]
        ok = x_all.notna() & y_all.notna()
        x, y = x_all[ok].iloc[::horizon], y_all[ok].iloc[::horizon]
        if len(x) < 30 or x.nunique() < 5:
            continue
        rho = x.corr(y, method="spearman")
        t = rho * np.sqrt(max(len(x) - 2, 1) / max(1 - rho**2, 1e-9))
        rows.append({"feature": col, "n": len(x), "spearman": rho, "t_stat": t})
    return pd.DataFrame(rows).sort_values("t_stat", key=abs, ascending=False)


def conditional_baseline(
    df: pd.DataFrame, mask: pd.Series, macro: pd.DataFrame, feature: str,
    horizon: int = 10, buckets: int = 5, sample: int = 1500, seed: int = 0
) -> pd.DataFrame:
    """Regime gating test: run the no-skill baseline separately inside each quintile of a
    macro feature. A wide spread means the feature says when to trade, not what to buy."""
    s = macro[feature].dropna()
    # Binary/low-cardinality features (regime flags) cannot be cut into quantiles.
    q = s if s.nunique() <= buckets else pd.qcut(s, buckets, labels=False, duplicates="drop")
    bucket_of_date = df["Date"].map(q)
    rng = np.random.default_rng(seed)
    rows = []
    for b in sorted(pd.unique(q.dropna())):
        idx = df.index[mask & (bucket_of_date == b)]
        if len(idx) == 0:
            continue
        if len(idx) > sample:
            idx = pd.Index(rng.choice(idx, sample, replace=False))
        s = bt.stats(bt.simulate(df.loc[idx, ["Date", "StockCode"]], df,
                                 tp_atr=None, sl_atr=None, horizon=horizon))
        rows.append({"bucket": int(b), "n": s["n"], "expectancy": s.get("expectancy", np.nan),
                     "hit_rate": s.get("hit_rate", np.nan)})
    return pd.DataFrame(rows)


def cross_sectional_ic(
    df: pd.DataFrame, values: pd.Series, mask: pd.Series, horizon: int = 10
) -> dict:
    """Daily rank correlation between a stock-level column and forward return, averaged
    over dates. This is the test that matters for a ranker: does it order stocks?"""
    fwd = forward_returns(df, horizon)
    frame = pd.DataFrame({"Date": df["Date"], "x": values, "y": fwd})[mask].dropna()
    daily = (
        frame.groupby("Date")[["x", "y"]]
        .apply(lambda g: g["x"].corr(g["y"], method="spearman") if len(g) >= 20 else np.nan)
        .dropna()
    )
    daily = daily.iloc[::horizon]  # thin to non-overlapping forward windows
    if len(daily) < 10:
        return {"n_days": len(daily)}
    t = daily.mean() / (daily.std(ddof=1) / np.sqrt(len(daily)))
    return {"n_days": len(daily), "mean_ic": float(daily.mean()),
            "ic_std": float(daily.std(ddof=1)), "t_stat": float(t)}


def _main(argv: list[str]) -> None:
    cmd = argv[1] if len(argv) > 1 else "fetch"
    if cmd == "fetch":
        raw = fetch_raw()
        f = features(raw)
        print(f"macro raw {raw.shape} -> features {f.shape} aligned to IDX dates -> {MACRO}")
    elif cmd == "relevance":
        df = bt.prepare(pd.read_parquet(PANEL)).reset_index(drop=True)
        mask = bt.universe(df)
        macro = pd.read_parquet(MACRO)
        fwd = market_forward(df, mask, horizon=10)
        print(market_ic(macro, fwd, horizon=10).to_string(index=False))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    _main(sys.argv)
