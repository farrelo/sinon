# sinon

Trading-signal research for IDX (Indonesian) equities. Long-only swing horizon, output is
`{ticker, entry, TP, SL}` per signal.

Background and design decisions live in [docs/research-report.md](docs/research-report.md)
(what actually works on IDX, and why), [docs/data-sources.md](docs/data-sources.md)
(where the data comes from), and [docs/macro-relevance.md](docs/macro-relevance.md)
(whether US/Fed/global drivers earn a place in the model — mostly they do not).

## Status

- **Phase 1 — data + backtester: done.** Ingest, universe filter, cost model, exchange
  mechanics, triple-barrier simulation, walk-forward splits, metrics.
- **Feature screen: done.** See [docs/feature-screen.md](docs/feature-screen.md). One
  feature survived as tradable alpha (proximity to the 52-week high, better than baseline
  in 7/7 years); raw momentum and net foreign flow failed.
- **Phase 2 — rule-based baselines: done.** See [docs/baselines.md](docs/baselines.md).
  MACD and RSI are worse than random; a 52-week-high breakout earns +2.22% per 20-day
  trade (+3.57pp over a date-matched baseline, PF 1.30). That is now the bar.
- **Portfolio + exposure control: done, walk-forward validated.** See
  [docs/portfolio.md](docs/portfolio.md). 20 positions, breakout entries, 20-day holds,
  3-ATR disaster stop, cut to 40% exposure after a 20% account drawdown —
  **+20.5% CAGR, -36.2% max drawdown, Sharpe 0.92** against IHSG's -0.2% / -41.5% / 0.08.
  The de-risk rule beat the unconstrained book out of sample in every fold.
- Next — the daily signal generator, then paper trading.
- Phase 3+ — the model itself. If it cannot beat the one-line breakout rule, trade the rule
  and delete the model.

### The bar to beat

Random eligible stock-days, net of costs, 2020-01 → 2026-07 (8,000 signals):

| exit rule | expectancy | hit rate | profit factor |
|---|---|---|---|
| hold 5 days | -0.84% | 39.7% | 0.74 |
| hold 10 days | -0.97% | 39.9% | 0.78 |
| hold 20 days | -1.16% | 39.8% | 0.81 |
| TP 2 ATR / SL 1 ATR, 10d cap | -1.03% | 33.7% | 0.71 |
| TP 3 ATR / SL 1.5 ATR, 20d cap | -1.26% | 34.0% | 0.74 |

Two things follow. Tight stops on random entries harvest noise — at 2:1 the stop fires
about twice as often as the target, because 1 ATR down is simply nearer than 2 ATR up.
And the average liquid IDX stock loses money over a 1-4 week hold once costs are paid,
so stock *selection* is where any edge has to come from.

The baseline also swings hard by regime (10-day hold, same universe):

| 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 (part) |
|---|---|---|---|---|---|---|
| +0.59% | -0.54% | -1.85% | -1.41% | -0.81% | +0.80% | -3.95% |

So a model must be scored against the *same period's* baseline. A fold that prints +0.5%
in 2025 is unremarkable; the same number in 2022 would be a real edge.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
```

`.env` holds the Telegram token and broker costs; it is gitignored, and real environment
variables override it. Everything works without it — the defaults are sensible and
notifications simply stay off until a token is set.

Also needs `curl` on PATH — Cloudflare blocks Python's TLS fingerprint, so ingest shells
out to curl. See docs/data-sources.md for the fallback ladder.

## Use

Backfill the archive (history starts 2020-01-02; ~55 min at the polite 2s throttle):

```bash
python -m sinon.data backfill 2020-01-01
```

Re-run the same command to fill any gaps left by rate-limit 403s — dates already on disk
are skipped.

Append today's data (run after 18:00 WIB):

```bash
python -m sinon.data daily
```

Rebuild the parquet panel from the raw archive:

```bash
python -m sinon.data panel
```

Check the backtester's mechanics still hold:

```bash
python tests/test_sinon.py
```

## Daily use

One command each evening:

```bash
python -m sinon.data daily && python -m sinon.signal --notify
```

It prints the stocks that broke out today, each with a reference price, a take-profit level
and a stop. `--top N` limits the list; `--notify` also sends it to Telegram (see
`sinon/notify.py` for the one-time setup).

sinon is a **signaler**, not a portfolio manager. It holds no state and tracks nothing —
what you own, how much you buy, and when you sell are yours to decide. That means the risk
controls the backtest relied on are not enforced anywhere: 20 positions, roughly equal size,
and cutting exposure to 40% after a 20% account drawdown. Those did real work — the de-risk
rule alone cut maximum drawdown from 50.6% to 32.5% — so they are worth applying by hand.

**Timing.** Run **after 16:30 WIB** (today's session, signals for tomorrow) or **before
08:45 WIB** (yesterday's session — the fetch returns nothing and the panel stays put). Both
give the same answer.

Never run it mid-session, including before the second session opens. The endpoint serves a
live partial snapshot, and a stock can touch a 52-week high at 11:00 and close below it —
every number in this project is built on closing prices, so a partial day manufactures false
breakouts. `data daily` refuses to fetch during trading hours; `--force` overrides it, and
you should not.

Pass your real account numbers — the exposure rule needs your peak equity to know whether to
de-risk.

`--equity` current account value, `--peak` the highest it has ever reached, `--open` how many
positions you already hold. Output is the ranked breakout list with a reference close, a
3-ATR disaster stop, and a lot-rounded share count, saved to `data/signals_YYYYMMDD.csv`.

The rules it applies, all from [docs/portfolio.md](docs/portfolio.md):

- **Entry** at the *next* session's close, not today's. IDX publishes opening prices only for
  LQ45 members, so the backtest never assumed an open fill.
- **Hold 20 trading days**, roughly four weeks.
- **No take-profit.** Average winner is +21% against a -14% average loser; capping the upside
  turns the edge off (a 60% win rate at zero expectancy — see [docs/baselines.md](docs/baselines.md)).
- **Stop at 3 ATR**, a disaster stop for fraud or suspension, not a trading stop. Tighter
  stops cost more than they save.
- **20 positions**, equal weight. Fewer makes results a lottery on catching the tail.
- **De-risk** to 40% size once the account is 20% below its peak, until it recovers.

A quiet day is normal and is the strategy working: breakouts are scarce in falling markets,
so exposure falls by itself without any market-timing rule.

## Layout

- `sinon/data.py` — IDX ingest. Raw JSON per date in `data/raw/`, never re-fetched; the
  panel in `data/panel.parquet` is a derived cache, always rebuildable.
- `sinon/backtest.py` — ticks, auto-rejection bands, costs, triple-barrier simulation,
  walk-forward splits, metrics, and the no-skill baseline any model must beat.
- `sinon/macro.py` — global drivers (US equities, VIX, rates, USD/IDR, commodities) with
  lookahead-safe alignment, stock-level betas, and the relevance harness. Refresh with
  `python -m sinon.macro fetch`; re-test with `python -m sinon.macro relevance`.
- `tests/test_sinon.py` — self-checks for the money paths.

## What the backtester assumes

These are deliberate and pessimistic; loosening any of them flatters results:

- Fill at the **next day's close**, not the open. IDX publishes open prices only for LQ45
  members (95% of rows are zero), so open fills are not available for the broad universe.
- Round-trip cost 0.40% — 0.15% buy and 0.25% sell, the sell side already including the
  IDX levy, VAT and the 0.1% final sales tax — plus 0.1% slippage per side. Configure with
  `SINON_BUY_FEE`, `SINON_SELL_FEE`, `SINON_SALES_TAX`, `SINON_SLIPPAGE`. Figures published
  in `docs/` were measured at a stricter 0.50% round trip and are therefore conservative by
  roughly 0.1pp per trade.
- A day touching both barriers is booked as a **stop-out**.
- A session locked at auto-rejection-bottom cannot be sold into; the stop slips to the
  next tradable day and fills at the close if price gapped straight through.
- Corporate actions close the trade flat instead of booking the fictional price jump.
- Special-monitoring-board (full call auction) stocks are excluded from the universe.
