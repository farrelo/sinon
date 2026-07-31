# IHSG Model — Data Source Research
*Generated: 2026-07-26 | Status: endpoints verified live from this machine*

## Verdict

**No paid API needed for v1.** The official IDX website exposes a free JSON endpoint with complete daily stock summaries — including foreign buy/sell per stock — and it accepts historical dates for backfill. Combined with KSEI's free monthly ownership files and yfinance for adjusted price series, this covers every feature in the model plan except intraday data and per-broker detail (neither needed for v1).

## Verified free endpoints (tested 2026-07-26)

### 1. IDX Stock Summary (primary dataset) — VERIFIED ✅

```
GET https://www.idx.co.id/primary/TradingSummary/GetStockSummary?length=9999&start=0&date=YYYYMMDD
```

- Returns all ~900+ stocks for the given trading date. Tested `date=20240102` → 906 records.
- **History starts 2020-01-02** (671 records). Every 2019 date probed returns HTTP 200 with 0 records — the endpoint's retention, not an error. Non-trading days also return 0 records, so "0 rows" is not distinguishable from "before retention"; treat pre-2020 as unavailable. Universe grows over time: 671 stocks (Jan 2020) → 906 (Jan 2024).
- **Cloudflare fingerprints TLS, not headers.** `python-requests` gets 403 with any header set; `curl` (Schannel on Windows) gets 200. The ingest shells out to curl for this reason. Upgrade path if curl stops working: `curl_cffi` (requests-compatible, impersonates Chrome TLS), then Playwright — the [odhyp/idx-daily](https://github.com/odhyp/idx-daily) scraper already does the browser route.
- Intermittent 403s (~5-10%) appear during sustained backfill even at 1 request/2s — rate limiting, not a hard block. Failed dates write no file, so simply re-running the backfill fills the gaps.
- Row fields (verified): `StockCode, StockName, Previous, OpenPrice, High, Low, Close, Change, Volume, Value, Frequency, Offer, OfferVolume, Bid, BidVolume, ListedShares, TradebleShares, WeightForIndex, ForeignSell, ForeignBuy, DelistingDate, NonRegularVolume, NonRegularValue, NonRegularFrequency, Remarks`.
- **`ForeignBuy`/`ForeignSell` per stock per day** — the flow feature the research report flagged as the biggest edge, free.
- **`DelistingDate` present** and historical dates return stocks as they were listed then → mitigates survivorship bias that yfinance suffers.
- `Remarks` carries board/notation info — useful for the special-monitoring-board exclusion filter.
- Backfill cost: full history (2020-01 → now) ≈ 1,600 trading days. Throttle to ~1 req/2s ≈ 55 min. Cache raw JSON locally; never re-fetch.
- **`OpenPrice`/`FirstTrade` are populated only for ~45 stocks per day (LQ45 members); 95% of rows are 0.** Open-price fills are therefore impossible for the broad universe — the backtester fills at the next day's close instead.
- `Previous` (exchange reference price) is present on every row and is what auto-rejection bands are computed from; prefer it over a shifted close for daily returns, since corporate actions make the two diverge.

### 2. KSEI Holding Composition (ownership flow, monthly) — free download

```
https://www.ksei.co.id/archive_download/holding_composition
```

- Monthly per-stock local vs foreign holdings, split into 9 investor categories (Insurance, Corporate, Pension Fund, Financial Institution, Individual, Mutual Fund, Securities Co, Foundation, Other) ([KSEI](https://www.ksei.co.id/archive_download/holding_composition?setLocale=en-US)).
- Gives the institutional-vs-retail ownership shift feature (institutions = momentum = the smart money per OJK WP/18/04).

### 3. yfinance (`.JK`) — adjusted prices + corporate actions

- Free daily OHLCV, dividends, splits ([yfinance](https://github.com/ranaroussi/yfinance)). IDX endpoint prices are unadjusted; yfinance provides the adjustment factors.
- Known issues: intermittent false "possibly delisted" errors ([#2453](https://github.com/ranaroussi/yfinance/issues/2453)), no delisted-ticker history, occasional gaps. Use as *secondary* series for adjustment + cross-validation, not as the source of truth.

### 4. IDX website misc (free)

- FCA/special-monitoring board list, UMA notices, suspensions, margin/shortable securities list — downloadable from idx.co.id; needed for the daily universe filter.
- Quarterly financial statements (XBRL/xlsx) for the fundamental tilt — free but heavier to parse; defer to Phase 4+, or use yfinance's basic ratios meanwhile.
- [Broker summary page](https://www.idx.co.id/en/market-data/trading-summary/broker-summary) — aggregate per-broker values (not per-stock-per-broker; true bandarmology detail is paid-only, see below).

## Paid fallbacks (only if/when needed)

| Provider | Price | What it adds | When to buy |
|---|---|---|---|
| [Sectors.app](https://sectors.app/pricing) | Standard ≈ $49/mo; Insider ≈ $53/mo (annual billing; verify at checkout) | Insider = REST API (5,000 credits/mo), broker analysis/bandarmology, order books, insider transactions, deep financials, 99.99% IDX coverage | Phase 4 if per-broker flow features prove necessary |
| [EODHD](https://eodhd.com/pricing) | $19.99/mo All-World | Clean adjusted EOD incl. Jakarta, single API, long history | If IDX scraping breaks and maintenance annoys |
| [goapi.io](https://goapi.io/api-data-saham-indonesia/) / [Invezgo](https://invezgo.com/data-api-saham-indonesia) / [OHLC.dev](https://ohlc.dev/indonesia-stock-exchange-idx-api) | Cheap local tiers, free registration | Real-time quotes, ready-made JSON | If dashboard needs live prices later |

IDX's own [data services](https://www.idx.co.id/en/products/idx-data-services/) = institutional pricing — skip, as suspected.

## Recommended ingest architecture (Phase 1 input)

```
daily job (after 18:00 WIB):
  fetch GetStockSummary?date=today  ──► raw JSON archive (data/raw/YYYYMMDD.json)
                                              │
backfill script (one-off, 5y)  ──────────────►│
                                              ▼
                                   parquet/SQLite store (one row per stock-day)
                                              ▲
monthly job: KSEI holding composition ────────┤
weekly job: yfinance adjusted close sync ─────┘  (validation + adjustment factors)
```

- Store raw responses forever (cheap, re-parseable when schema understanding improves).
- Validation rule: |IDX Close − yfinance unadjusted Close| must be 0 for sampled liquid names; alert otherwise.

## Caveats

- `GetStockSummary` is an **unofficial** internal endpoint — no SLA, can change or get stricter Cloudflare rules any day. Mitigations: raw archive (history is safe once fetched), Playwright fallback, EODHD as paid escape hatch.
- Respect the source: throttle, cache, off-peak fetches, personal use.
- Foreign buy/sell in the summary = regular-market foreign flow; crossing/negotiated trades sit in NonRegular fields — keep them separate (research-report flow evidence is about regular-market flow).
- Per-broker per-stock detail (true bandarmology) is not free anywhere; Sectors Insider is the cheapest legitimate source found.

## Sources
- IDX endpoint + fields: verified live (curl, 2026-07-26); [odhyp/idx-daily](https://github.com/odhyp/idx-daily); [ExRonin/Stock-Scrapper-IDX](https://github.com/ExRonin/Stock-Scrapper-IDX); [wildangunawan/Dataset-Saham-IDX](https://github.com/wildangunawan/Dataset-Saham-IDX) (ready historical dataset, alternative backfill)
- [KSEI holding composition download](https://www.ksei.co.id/archive_download/holding_composition?setLocale=en-US)
- [Sectors.app pricing](https://sectors.app/pricing) (read live 2026-07-26); [EODHD pricing](https://eodhd.com/pricing); [goapi.io](https://goapi.io/api-data-saham-indonesia/); [Invezgo](https://invezgo.com/data-api-saham-indonesia); [OHLC.dev](https://ohlc.dev/indonesia-stock-exchange-idx-api)
- [yfinance](https://github.com/ranaroussi/yfinance) + issue tracker
