"""IDX daily stock summary ingest.

Source: unofficial idx.co.id JSON endpoint (see docs/data-sources.md).
Raw responses are archived per date and never re-fetched. The parquet panel is a
derived cache — always rebuildable from data/raw/.

    python -m sinon.data backfill 2020-01-01 2026-07-25
    python -m sinon.data daily
    python -m sinon.data gaps
    python -m sinon.data panel
"""

from __future__ import annotations

import datetime as dt
import gzip
import json
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

import pandas as pd

URL = "https://www.idx.co.id/primary/TradingSummary/GetStockSummary"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
# Cloudflare fingerprints TLS, not headers: python-requests gets 403 with any header set,
# curl (Schannel) gets 200. Shelling out to curl avoids a dependency.
# ponytail: if curl goes missing or starts getting blocked, swap in curl_cffi
# (requests-compatible, impersonates Chrome's TLS).
CURL = "curl"
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PANEL = ROOT / "data" / "panel.parquet"

# ForeignBuy/ForeignSell are share counts, not rupiah. Value/NonRegularValue are rupiah.
NUMERIC = [
    "Previous", "OpenPrice", "High", "Low", "Close", "Change", "Volume", "Value",
    "Frequency", "Bid", "BidVolume", "Offer", "OfferVolume", "ListedShares",
    "TradebleShares", "WeightForIndex", "ForeignBuy", "ForeignSell",
    "NonRegularVolume", "NonRegularValue", "NonRegularFrequency",
]
KEEP = ["Date", "StockCode", "StockName", "Remarks", "DelistingDate"] + NUMERIC


def raw_path(date: dt.date) -> Path:
    return RAW / f"{date:%Y%m%d}.json.gz"


def curl_bytes(url: str, timeout: int = 90, tries: int = 3) -> bytes:
    for attempt in range(1, tries + 1):
        proc = subprocess.run(
            [CURL, "-sS", "--fail", "--compressed", "-A", USER_AGENT, "--max-time", "60", url],
            capture_output=True,
            timeout=timeout,
        )
        if proc.returncode == 0:
            return proc.stdout
        err = proc.stderr.decode(errors="replace")[:200]
        if attempt == tries:
            raise RuntimeError(f"curl exit {proc.returncode} after {tries} tries: {err}")
        time.sleep(3 * attempt)
    raise AssertionError("unreachable")


def fetch_day(date: dt.date) -> list[dict]:
    """Rows for one date. Empty list on weekends/holidays (endpoint returns 0 records)."""
    query = urllib.parse.urlencode({"length": 9999, "start": 0, "date": f"{date:%Y%m%d}"})
    body = curl_bytes(f"{URL}?{query}")
    try:
        return json.loads(body).get("data", [])
    except json.JSONDecodeError as e:
        raise RuntimeError(f"non-JSON response: {body[:200]!r}") from e


def archive_day(date: dt.date, force: bool = False) -> int:
    """Fetch and store one date. Returns row count (0 = non-trading day, nothing written)."""
    path = raw_path(date)
    if path.exists() and not force:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return len(json.load(f))
    rows = fetch_day(date)
    if not rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(rows, f)
    return len(rows)


def backfill(start: dt.date, end: dt.date, sleep: float = 2.0, tries: int = 3) -> None:
    """Archive every date in range. Polite throttle; skips dates already on disk.

    Gaps corrupt corporate-action detection (a missing day makes the previous close
    disagree with the exchange reference price), so failures are retried with backoff
    rather than left behind. Re-running the command fills whatever still failed.
    """
    date = start
    while date <= end:
        if date.weekday() < 5 and not raw_path(date).exists():
            for attempt in range(1, tries + 1):
                try:
                    print(f"{date} {archive_day(date)} rows", flush=True)
                    break
                except Exception as e:  # transient network / Cloudflare rate limit
                    print(f"{date} attempt {attempt}/{tries} {type(e).__name__}: {e}", flush=True)
                    time.sleep(sleep * 5 * attempt)
            else:
                print(f"{date} FAILED", flush=True)
            time.sleep(sleep)
        date += dt.timedelta(days=1)


TRADING_START = dt.time(8, 45)
TRADING_END = dt.time(16, 20)


def market_open_now() -> bool:
    now = dt.datetime.now()
    return now.weekday() < 5 and TRADING_START <= now.time() <= TRADING_END


def catch_up(force: bool = False) -> str:
    """Fetch every session missing since the last archived one, then rebuild the panel.
    Returns a one-line status. Safe to call on every run: it is a no-op once current.

    Refuses while IDX is open — the endpoint serves a live partial snapshot mid-session, and
    a stock can touch a 52-week high at 11:00 and close below it, so signals built on that
    would be false breakouts.
    """
    if market_open_now() and not force:
        return "IDX is open, skipped fetch (partial data would fake breakouts)"
    today = dt.date.today()
    last = last_archived()
    start = (last + dt.timedelta(days=1)) if last else today
    if start > today:
        return f"already current through {last}"
    before = len(list(RAW.glob("*.json.gz")))
    backfill(start, today)
    fetched = len(list(RAW.glob("*.json.gz"))) - before
    if not fetched:
        return f"no new sessions (current through {last})"
    df = build_panel()  # only when something arrived: the rebuild reads every raw file
    return f"fetched {fetched} session(s), panel through {df.Date.max().date()}"


def last_archived() -> dt.date | None:
    """Most recent date present in the raw archive."""
    files = sorted(RAW.glob("*.json.gz"))
    return dt.datetime.strptime(files[-1].name[:8], "%Y%m%d").date() if files else None


def gaps(start: dt.date, end: dt.date) -> list[dt.date]:
    """Business days in range with no archived file. Mixes real IDX holidays with
    fetch failures — re-run backfill to settle which is which (holidays stay empty)."""
    days = pd.bdate_range(start, end).date
    return [d for d in days if not raw_path(d).exists()]


def build_panel(save: bool = True) -> pd.DataFrame:
    """Raw archive -> tidy stock-day panel."""
    frames = []
    for path in sorted(RAW.glob("*.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            frames.append(pd.DataFrame(json.load(f)))
    if not frames:
        raise FileNotFoundError(f"no raw files in {RAW} — run backfill first")
    df = pd.concat(frames, ignore_index=True)
    df["Date"] = pd.to_datetime(df["Date"]).dt.tz_localize(None).dt.normalize()
    df["DelistingDate"] = pd.to_datetime(df["DelistingDate"], errors="coerce").dt.tz_localize(None)
    for col in NUMERIC:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = (
        df[KEEP]
        .drop_duplicates(["Date", "StockCode"], keep="last")
        .sort_values(["StockCode", "Date"])
        .reset_index(drop=True)
    )
    if save:
        PANEL.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(PANEL, index=False)
    return df


def load_panel() -> pd.DataFrame:
    return pd.read_parquet(PANEL)


def _main(argv: list[str]) -> None:
    cmd = argv[1] if len(argv) > 1 else "daily"
    if cmd == "backfill":
        start = dt.date.fromisoformat(argv[2])
        end = dt.date.fromisoformat(argv[3]) if len(argv) > 3 else dt.date.today()
        backfill(start, end)
    elif cmd == "daily":
        print(catch_up(force="--force" in argv))
    elif cmd == "gaps":
        start = dt.date.fromisoformat(argv[2]) if len(argv) > 2 else dt.date(2020, 1, 1)
        end = dt.date.fromisoformat(argv[3]) if len(argv) > 3 else dt.date.today()
        missing = gaps(start, end)
        print(f"{len(missing)} business days without data (holidays + failures):")
        print(", ".join(str(d) for d in missing))
    elif cmd == "panel":
        df = build_panel()
        print(f"{len(df):,} stock-days | {df.StockCode.nunique()} tickers | "
              f"{df.Date.min().date()} .. {df.Date.max().date()} -> {PANEL}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    _main(sys.argv)
