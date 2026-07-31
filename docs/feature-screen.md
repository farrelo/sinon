# Feature Screen (Step 1)
*Run 2026-07-26 on the full panel: 2020-01-02 → 2026-07-24, 1,328,306 stock-days, 22 features x 3 horizons = 66 tests*

## Verdict

One feature is worth building on: **proximity to the 52-week high**. It is the only feature
whose favoured decile makes money long-only, and it beats the same period's baseline in
**7 out of 7 years**. Everything else that showed statistical significance turned out to
describe what to *avoid*, which a long-only book on IDX cannot monetise because shorting is
effectively unavailable.

Two popular ideas failed outright: raw price momentum and net foreign flow.

## Step 1a: information coefficients

Cross-sectional rank correlation with forward returns, non-overlapping windows. With 66
tests the Bonferroni 5% threshold is |t| ≈ 3.4.

| feature | horizon | mean IC | t | reading |
|---|---|---|---|---|
| amihud20 | 5/10/20 | -0.042 / -0.051 / -0.071 | -5.98 / -5.29 / -5.89 | illiquid names do worse |
| vol20 | 5/10/20 | -0.060 / -0.074 / -0.097 | -5.61 / -4.98 / -4.67 | volatile names do worse |
| atr_pct | 5/10/20 | -0.062 / -0.074 / -0.101 | -5.49 / -4.60 / -4.55 | same, in ATR terms |
| fpart20 | 5/10/20 | +0.041 / +0.054 / +0.073 | +5.02 / +4.69 / +4.91 | foreign *presence* helps |
| turnover20 | 5/10/20 | -0.040 / -0.054 / -0.078 | -4.29 / -4.12 / -4.62 | churn is a bad sign |
| log_price | 5/10 | +0.033 / +0.041 | +3.95 / +3.44 | penny stocks do worse |
| from_52w_high | 5/10/20 | +0.040 / +0.046 / +0.061 | +3.86 / +3.12 / +2.88 | strength persists |
| beta_usdidr | 5/10/20 | -0.015 / -0.022 / -0.030 | -2.30 / -2.20 / -2.35 | below threshold |
| mom5 / mom20 / mom60 / mom120 | all | — | all below 2 | **no momentum** |
| fnet1 / fnet5 / fnet20 | all | — | all below 2 | **no net-flow signal** |

Six of the seven survivors are the same underlying story — liquid, low-volatility,
higher-priced, low-churn stocks beat cheap volatile ones. Treat that as roughly *one*
finding with six correlated proxies, not six independent discoveries.

## Step 1b: does the IC convert into money?

Top vs bottom decile, 20-day hold, net of costs. "Top" is the decile the IC predicts wins:

| feature | top decile | bottom decile | spread |
|---|---|---|---|
| from_52w_high | **+1.71%** | -1.80% | +3.51pp |
| turnover20 (low) | -0.82% | -3.87% | +3.06pp |
| amihud20 (liquid) | -0.70% | -3.25% | +2.54pp |
| fpart20 (high) | -0.79% | -3.11% | +2.32pp |
| atr_pct (low) | -0.93% | -3.01% | +2.08pp |
| vol20 (low) | -0.79% | -1.98% | +1.20pp |
| log_price (high) | -0.84% | -0.80% | -0.05pp |
| composite of the above | -0.92% | -3.29% | +2.37pp |

This is the crux of the whole screen. **Every spread except one comes from the short leg.**
The favoured deciles still lose 0.7-0.9%, while the rejected deciles lose 3-4%. In a market
where retail cannot short, a feature that identifies losers is a filter, not a strategy —
and the composite is no better, because averaging six proxies for the same thing just
reproduces it.

`from_52w_high` is the exception: its top decile is genuinely profitable.

## Step 1c: is the 52-week-high signal real?

Expectancy by year, 20-day hold, net of costs, against each year's own baseline:

| year | baseline | near 52w high | edge |
|---|---|---|---|
| 2020 | +1.33% | **+8.66%** | +7.33pp |
| 2021 | +0.14% | +3.23% | +3.09pp |
| 2022 | -2.21% | -0.72% | +1.49pp |
| 2023 | -1.77% | -0.37% | +1.40pp |
| 2024 | -1.09% | -0.28% | +0.81pp |
| 2025 | +3.63% | +7.20% | +3.57pp |
| 2026 (part) | -6.66% | -6.01% | +0.65pp |
| all | -0.54% | **+0.99%** | +1.53pp |

Positive in 7 of 7 years (sign test p ≈ 0.008), including the three bad years where it cut
losses rather than made gains. That consistency, not the average size, is what makes it
credible. It also matches a documented international effect — the 52-week-high anomaly
(George & Hwang) — which is reassuring given raw momentum fails here.

Be clear about the size, though: +0.99% over 20 days across the whole sample, negative in
four individual years. As a standalone strategy that is marginal. As the backbone feature
for a model that adds selection on top, it is a reasonable place to start.

**Do not stack the junk filters onto it.** Combining near-52w-high with a tightened
liquidity/turnover universe made results *worse* (-0.18% versus +0.99% unfiltered). Part of
the effect lives in the less liquid names, so the filters cut exactly the rows that carry
it. This is the kind of interaction that would have quietly ruined a hand-built rule stack.

## Consequences

- **Phase 3 feature set:** `from_52w_high` as the core, plus the risk/liquidity block
  (`amihud20`, `vol20`, `atr_pct`, `turnover20`, `fpart20`, `log_price`) whose real job is
  helping the model learn what to skip, plus the six macro context columns from
  [macro-relevance.md](macro-relevance.md).
- **Drop** raw momentum and net foreign flow from the candidate set.
- **Do not buy per-broker data yet.** Aggregate net foreign flow showed nothing at any
  horizon, so the paid bandarmology feed (~$53/mo) has no evidence behind it. Foreign
  *participation* does work, and that is already free in the panel.
- **Expect modest results.** The best single feature clears the baseline by ~1.5pp per
  20-day holding period before any model is involved. Nothing found here suggests a
  high-return system; it suggests a small, consistent tilt that a model may sharpen.

## Caveats

- The seven "survivors" are highly correlated; the effective number of independent findings
  is closer to two (a junk axis and a strength axis).
- Decile tests use random samples of 1,800-2,500 stock-days per bucket, so individual
  numbers carry roughly ±0.3pp of sampling noise. The year-by-year sign pattern is the
  robust part, not any single cell.
- No walk-forward yet. These are full-sample statistics, which is appropriate for screening
  but not for deciding what to trade. That test comes in Phase 3.
