# IHSG Trading-Signal Model — Research Report
*Generated: 2026-07-26 | Sources: ~30 | Confidence: Medium-High (academic sources mixed quality; flagged where weak)*

## Executive Summary

The rumor is **substantially confirmed**: the Indonesian market is technically/flow-driven at trading horizons. Retail investors now account for ~50% of daily trading value (up from ~38% in 2024), weak-form efficiency tests are mixed-to-inefficient, and the dominant local practices are technical analysis and "bandarmology" (broker-flow analysis). However, the strongest *academically robust* edges on IDX are **not** classic indicator rules (MACD/RSI studies mostly fail rigorous tests) but: (1) **flow data** — foreign/institutional net buying positively predicts returns; (2) **cross-sectional factors** — size, value, profitability/quality premia are significant; (3) classic **price momentum is weak or insignificant** on IDX, unusual vs developed markets — institutions trade momentum, retail trades contrarian, and retail loses. The recommended model: a cross-sectional ML ranking system (gradient boosting) over a liquidity-filtered universe, using technical + flow + factor features, labeled with the triple-barrier method, emitting Entry/TP/SL scaled by ATR volatility, with IDX-specific constraints (ARA/ARB caps, tick rounding, ~0.35–0.5% round-trip cost, long-only).

---

## 1. Technical vs Fundamental on IDX — the verdict

**Market efficiency: weak or absent → technical information has value.**
- Multiple studies find IDX inefficient even in weak form, including the [Indonesia Sharia Stock Index test](https://muqtasid.iainsalatiga.ac.id/index.php/muqtasid/article/view/2589) and a [BIRCI technical study of the composite](https://www.bircu-journal.com/index.php/birci/article/view/4986); other windows/segments show weak-form efficiency ([IDX80 event study](https://www.internationaljournalssrg.org/IJEMS/paper-details?Id=711), [IDX merger study, ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0275531915300076)). Net: efficiency is regime- and segment-dependent; small/illiquid names are the least efficient.

**"Very technical-heavy" — confirmed by market structure:**
- Retail share of trading value: **~38% (2024) → ~50% (2025) → 52.5% (June 2026)** — unusually high globally; OJK itself warns retail dominance fuels speculative stocks ([IDNFinancials/OJK](https://www.idnfinancials.com/news/60059/retail-investors-dominate-the-market-ojk-warns-of-speculative-stocks), [Katadata](https://databoks.katadata.co.id/en/market/statistics/698438c0e2680/foreign-investors-portion-in-stock-transactions-on-the-idx-to-decrease-by-2025)).
- Retail behavior research: herding driven by influencers and "bandarmology", low financial literacy ([Herd Behavior in Millennial Investors](https://www.researchgate.net/publication/372791349_Herd_Behavior_in_Millennial_Stock_Investors_in_Indonesia_The_Concept_of_Bandarmology), [Unraveling investment herds](https://www.journalmabis.org/mabis/article/view/808)); pump-and-dump is a recognized structural problem ([legal analysis](https://journal.pubmedia.id/index.php/jcl/article/view/5846)).
- [OJK Working Paper WP/18/04](https://www.ojk.go.id/id/data-dan-statistik/research/working-paper/Documents/WP-18-04r.pdf) (transaction-level data, 2013–2015): individuals trade frequently, small size, short holding, **contrarian**; institutions trade infrequently, large, long holding, **momentum**. Retail's contrarian + overtrading behavior "hinders better returns." Domestic investors have an information edge (Dvořák 2005; Agarwal et al. 2009 — foreigners underperform on non-initiated orders).

**But naive TA rules do NOT robustly beat buy-and-hold:**
- A rigorous MA/RSI/MACD vs buy-and-hold comparison (Jan 2008–Sep 2021) found technical rules **do not statistically outperform** buy-and-hold. Local journal studies claiming "87.5% MACD accuracy" ([big-4 banks study](https://doi.org/10.36490/value.v6i1.1749) etc.) measure signal "accuracy," not risk-adjusted returns net of costs — treat as low-quality evidence.

**Fundamentals matter cross-sectionally (for stock *selection*):**
- [Risk factors in the Indonesian stock market, Pacific-Basin Finance Journal 2023](https://www.sciencedirect.com/science/article/abs/pii/S0927538X23002469) (1991–2022, 152 factors, Bayesian): **size, value, quality, profitability significant; momentum NOT significant**. Quality/profitability alphas concentrate in non-Sharia stocks.
- [A four-factor model for Indonesia (IDX4)](https://www.sciencedirect.com/science/article/pii/S156601412600049X): market + size + value (operating cash-flow-to-price) + profitability (return on net operating assets) best explains IDX cross-section.
- Momentum nuance: price momentum weak/negative ([UI study](https://scholarhub.ui.ac.id/icmr/vol11/iss1/3/)); style momentum (size-B/M) works (1.98–2.64%/month, 2000–2015); 3m/3m formation on winners marginally works; Islamic-stock momentum works at 1/3/6-month horizons ([SEAJBEL](https://seajbel.com/wp-content/uploads/2014/12/ACC-35-The-Investigation-Of-The-Profibility-Of-Momentum-Strategy-Implementation-In-Islamic-Stocksw-In-Indonesia.pdf)).

**Flow is the strongest documented signal:**
- Foreign net purchases → higher excess returns ([Economic Modelling 2024](https://www.sciencedirect.com/science/article/abs/pii/S0264999324000865)); foreign fund flows influence the index ([SAGE 2023](https://journals.sagepub.com/doi/10.1177/21582440231201485)). High information asymmetry + low capitalization amplify this.

**Conclusion:** Use technical/flow features for *timing* (entry/exit), fundamental factors for *universe tilt* (which stocks are allowed/preferred). This hybrid matches the academic evidence better than either camp alone.

## 2. Market-structure constraints (hard rules the model must encode)

| Rule | Value | Consequence for model |
|---|---|---|
| Auto Rejection (symmetric since Apr 2025) | 35% (Rp50–200), 25% (Rp200–5,000), 20% (>Rp5,000) | Daily move caps; TP/SL beyond cap unreachable in a day; ARB lock = SL may not fill ([Reanda Bernardi](https://reandabernardi.com/2025/04/08/idx-adjusts-auto-rejection-bottom-arb-and-trading-halt-policies-to-stabilize-market-volatility/), [AEI](https://aei.or.id/en/press-release/understanding-auto-rejection-in-the-indonesia-stock-exchange-mechanisms-and-post-pandemic-adjustments)) |
| Tick sizes | Rp1 (<200), Rp2 (200–500), Rp5 (500–2,000), Rp10 (2,000–5,000), Rp25 (>5,000) | Entry/TP/SL must round to tick; tick/price ratio large on cheap stocks → wide effective spread ([KAF Sekuritas](https://www.kafsekuritas.co.id/post/price-fraction-and-auto-rejection-at-indonesia-stock-exchange)) |
| Lot | 100 shares | Position sizing granularity |
| Settlement | T+2 | Capital recycling constraint |
| Short selling | Only via licensed brokers, restricted list, intraday buyback rules; effectively unavailable to most retail ([VOI](https://voi.id/en/economy/457675)) | **Long-only model** |
| Special Monitoring Board (full call auction since Mar 2024) | Periodic auctions, no continuous trading | **Exclude FCA-board stocks** — DiD study finds wider spreads, lower volume ([UI/JAKI study](https://scholarhub.ui.ac.id/jaki/vol22/iss2/5/)) |
| Costs | Sell tax 0.1% final + IDX fee 0.04% + broker fee (~0.15/0.25% buy/sell typical) + VAT | **~0.35–0.5% round trip** — must be in backtest; kills high-frequency churn ([Ideatax](https://ideatax.id/articles/stock-exchange-transaction-tax), [MUC](https://muc.co.id/en/article/welcoming-the-coffee-stock-ipo-lets-understand-the-tax-rules-for-stock-trading)) |

## 3. ML evidence on IDX

- [JRFM 2025, LQ45 ML with technical indicators](https://doi.org/10.3390/jrfm18120714): RF/XGBoost beat linear models on error; Ridge slightly better risk-adjusted — regularization matters more than model exotica.
- [LSTM + Bayesian optimization on LQ45](https://ejurnal.stmik-budidarma.ac.id/index.php/JSON/article/view/8925): good MAPE on stable large caps only. Price-level forecasting ≠ tradable signal; prefer classification/ranking.
- [Nine-algorithm LQ45 direction comparison](https://jurnal.kdi.or.id/index.php/bt/article/view/2853): tree ensembles consistently top.
- Labeling: [triple-barrier method (López de Prado)](https://paperswithbacktest.com/course/triple-barrier-method) — label = which of TP/SL/time barrier hits first, barriers scaled by rolling volatility — matches our Entry/TP/SL output exactly ([overview](https://www.newsletter.quantreo.com/p/the-triple-barrier-labeling-of-marco)).
- Sentiment: Stockbit sentiment alone insufficient for same-day decisions ([Abacademies](https://www.abacademies.org/articles/Can-Investor-Sentiment-in-Social-Media-Be-Used-to-Make-Investment-Decision-in-Stock-Market-1528-2635-25-1-653.pdf)); [ID-SMSA dataset](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12099772/) exists for later NLP work. **Defer sentiment to v2.**
- Seasonality (day-of-week, January): mixed and weakening ([JMBE IDX80](https://journal.unika.ac.id/index.php/JMBE/article/view/4664), [JDM LQ45](https://journal.unnes.ac.id/nju/jdm/article/view/20620)) — calendar dummies as features only, not standalone strategy.

## 4. Data sources

| Source | What | Cost |
|---|---|---|
| yfinance (`.JK` suffix) | Daily+intraday OHLCV, most IDX tickers | Free — v1 backbone ([yfinance](https://github.com/ranaroussi/yfinance)) |
| [IDX website](https://www.idx.co.id/en/market-data/trading-summary/broker-summary) | Broker summary, foreign net buy/sell, official stats | Free (scrape/download) |
| [Sectors.app](https://sectors.app/) | API-first IDX data: fundamentals, broker + foreign flow, 99% coverage | Paid — best upgrade for flow features |
| IDX announcements | FCA board list, UMA, suspensions, margin/shortable list | Free — needed for universe filter |

## 5. Proposed model architecture

**Type:** cross-sectional daily ranking model, long-only, swing horizon (2–20 days). Not intraday (costs + no shorting + data limits), not price-level forecasting.

```
Universe filter ──► Feature engine ──► GBM classifier (triple-barrier labels)
                                              │
                                    score > threshold
                                              │
                              Signal: {ticker, entry, TP, SL, confidence, horizon}
```

1. **Universe filter (daily):** exclude FCA/special-monitoring board, suspensions/UMA, median 20d value traded < ~Rp5–10bn, price < Rp100 (ARB/tick distortion). Optional tilt: IDX4 factor screen (value + profitability) to prefer fundamentally sound names.
2. **Features:** technical (returns 1/5/20/60d, ATR%, RSI/MACD as *inputs not rules*, distance from MA, volume z-score, OBV), flow (foreign net buy 1/5/20d, broker concentration if available), cross-sectional ranks of all the above, calendar dummies, index regime (IHSG above/below 200d MA).
3. **Labels:** triple-barrier — TP = entry + k₁·ATR(14), SL = entry − k₂·ATR(14), vertical barrier = N days (start k₁=2, k₂=1, N=10; tune on validation). Label +1 if TP first, −1 if SL first, 0 if timeout.
4. **Model:** LightGBM/XGBoost binary (P(TP-first)). Walk-forward: train ≥3y, validate 6m, test 6m, roll. Embargo ≥ horizon between train/test to stop label leakage.
5. **Signal output:** top-k names with P > threshold → entry = next open (or limit at close), TP/SL = barrier prices rounded to tick, clipped inside ARA/ARB reachability; position size = fixed-fractional risk (≤1% equity risk per trade via SL distance), round to lots.
6. **Backtest realism:** 0.5% round-trip cost, next-day execution (no same-close fills), slippage = fraction of spread by liquidity bucket, ARB-lock scenario (SL fills at next available price, not SL price). Metrics: profit factor, max drawdown, hit rate vs payoff, turnover-adjusted Sharpe vs IHSG buy-and-hold.

## 6. Roadmap

- **Phase 1 — Data + backtester** (yfinance ingest, universe filter, cost model, walk-forward harness). Everything else is untrustworthy without this.
- **Phase 2 — Baselines:** buy-and-hold IHSG, MA crossover, 3m/3m momentum. Model must beat these net of costs or it ships nothing.
- **Phase 3 — Triple-barrier GBM** on technical features only.
- **Phase 4 — Add flow features** (IDX foreign flow, broker summary) — evidence says biggest marginal edge lives here.
- **Phase 5 — Paper trade ≥3 months** before real money. Sentiment/NLP and factor-model refinements after.

## 7. Risks & honest caveats

- Most Indonesian TA studies are methodologically weak (accuracy %, no costs, no out-of-sample). The rigorous ones say naive TA ≈ buy-and-hold. Edge must come from combination + cross-section + flow, not indicator rules.
- ARB-lock is the fat tail: consecutive locked-limit-down days mean SL cannot fill. Liquidity filter + position caps are the only real mitigation.
- Pump-and-dump names will look like beautiful momentum longs. Flow/concentration features and the FCA exclusion are the defense; still expect casualties.
- Survivorship bias: yfinance lacks delisted tickers — backtest returns will be optimistic; note it, bound it.
- Regime shift: retail share doubled in two years; pre-2024 training data may not represent current microstructure. Weight recent data or include regime features.

## Methodology
~12 web queries + full-text reads (OJK WP/18/04 PDF, RePEc abstracts). Sub-questions: (1) TA vs FA effectiveness, (2) momentum/anomalies, (3) microstructure rules, (4) retail behavior/bandarmology, (5) ML + signal-design methods. Cross-referenced where possible; single-source claims flagged inline.
