# Macro and Global Drivers: Implementation and Relevance
*Tested 2026-07-26 on the full panel (2020-01-02 → 2026-07-24, 1,328,306 stock-days)*

## The short version

Macro matters for IHSG in the sense everyone means — the index does fall when the S&P
falls and when the rupiah breaks — but **almost none of it is usable as a predictive
feature at our horizon**, and the reason is sample size, not theory. Testing 16 macro
features against the market's forward 10-day return leaves only 156 independent
observations in 6.5 years. Nothing survives multiple-testing correction. The one thing
with a whiff of signal is cross-sectional, not directional: a stock's standing *beta to
the rupiah*, which behaves like a risk-factor exposure rather than a macro forecast.

Recommendation: carry a small macro block as **context features** and let the Phase 3
model discover interactions itself; do not build a market-timing overlay, and do not
spend degrees of freedom on macro market direction.

## Why raw macro columns cannot help a cross-sectional ranker

The model ranks stocks *within* a day. A macro variable has one value per day, identical
for every stock, so it contributes nothing to that ordering on its own. It can only enter
three ways:

1. **Regime gating** — decide whether to trade at all today. Tested below.
2. **Stock-level sensitivity** — rolling beta to a factor, and beta × today's shock.
   These vary across stocks, so they *are* rankable. Tested below.
3. **Exposure scaling** — position size as a function of the risk backdrop. Not a
   prediction problem; deferred to portfolio construction.

## Lookahead: the one thing that must be exactly right

IDX closes 15:50 WIB. The US session for the same calendar date opens 20:30 WIB and
settles around 04:00 WIB the following morning. So for an IDX signal dated T, only foreign
closes dated **strictly before T** are known. Every foreign series is joined with
`allow_exact_matches=False`; IHSG, being local, may use date T itself because that is the
same information set the stock closes come from.

This is pinned by `test_macro_alignment_has_no_lookahead`. Getting it wrong would let
tomorrow's US rally predict today's IDX trade and manufacture an edge that does not exist.

## Result 1: market direction — nothing survives

Spearman correlation of each feature against the equal-weight universe's forward 10-day
return, thinned to non-overlapping windows (n = 156):

| feature | Spearman | t |
|---|---|---|
| ihsg_vol20 | +0.190 | 2.41 |
| spx_ret1 (overnight US) | +0.185 | 2.33 |
| spx_ret5 | +0.128 | 1.60 |
| policy_chg60 (Fed direction) | -0.116 | -1.44 |
| eem_ret1 | +0.115 | 1.43 |
| us10y_chg5 | -0.086 | -1.07 |
| usdidr_ret20 | -0.057 | -0.70 |
| crude / copper / dxy / gold / curve | < 0.05 | < 0.6 |

Sixteen features were tested, so the 5% Bonferroni threshold is about t = 2.9. The best
result is 2.41. **Read as: no evidence, not weak evidence.** With 156 observations there is
no realistic path to establishing a macro timing signal — a genuine effect would need to
be enormous to clear the bar, and if it were that large it would already be arbitraged.

Note the sign on `spx_ret1` is positive, so the overnight-US-return effect points the
conventional way; it simply is not separable from noise at this sample size.

## Result 2: regime gating — large spreads, but not ordered

Baseline expectancy (10-day hold) inside quintiles of each feature:

| feature | Q0 | Q1 | Q2 | Q3 | Q4 | spread |
|---|---|---|---|---|---|---|
| ihsg_vol20 | -1.12% | -1.58% | -1.09% | **+1.02%** | -1.55% | 2.60pp |
| vix_level | -0.80% | -0.90% | **-2.88%** | -0.64% | +0.13% | 3.00pp |
| spx_ret1 | -1.07% | -1.14% | -0.56% | -1.02% | -0.56% | 0.58pp |

The spreads look exploitable until you check ordering. Both wide ones are
**non-monotonic** — volatility's best bucket is Q3 with Q4 sharply negative, and VIX's
worst bucket is the middle one. A real regime effect is ordered; this is noise with a
2-3pp amplitude, which is a fair measure of how much apparent edge 156 windows can
fabricate. Trading it would be curve-fitting.

## Result 3: cross-sectional betas — the only live thread

Rolling 60-day betas, then daily rank correlation against forward 10-day returns
(non-overlapping, ~154 days):

| feature | mean IC | t |
|---|---|---|
| beta_usdidr_ret1 | **-0.0217** | **-2.20** |
| betashock_usdidr_ret1 | +0.0064 | +0.63 |
| betashock_spx_ret1 | +0.0049 | +0.43 |
| beta_spx_ret1 | -0.0008 | -0.09 |

Two things stand out. The **shock interactions fail** — knowing a stock is rupiah-sensitive
*and* that the rupiah just moved does not predict its next two weeks. And the **beta level
works better than the interaction**: stocks whose prices rise when the rupiah weakens
subsequently underperform (IC -0.022, t -2.20). That is not a macro forecast, it is a
standing exposure — importer/exporter and leverage characteristics that happen to be
measurable through FX beta. Cross-sectional beta dispersion is real (std 1.12 for rupiah
beta, 0.83 for S&P beta), so it genuinely separates names.

Caveat: four features tested, so t = -2.20 is borderline, and |IC| 0.02 is small. Treat as
a candidate feature to be confirmed in the Phase 3 nested comparison, not as a finding.

## What to actually implement

- **Keep** a compact macro block as context features for the gradient-boosted model:
  `spx_ret1`, `vix_level`, `usdidr_ret20`, `us10y_chg5`, `ihsg_above_200d`, `ihsg_vol20`.
  A tree model can use them as split conditions on stock-level features, which is the
  interaction story without hand-specifying it. Cost: six columns.
- **Keep** `beta_usdidr_ret1` as a stock-level characteristic.
- **Drop** the shock interactions, the commodity block, and the dollar/curve features
  unless a later test revives them — they showed nothing on either axis.
- **Do not build** a macro market-timing or regime-gating layer. The evidence does not
  support it and the sample size cannot ever support it well.
- **Confirm properly in Phase 3** via nested walk-forward comparison: identical model with
  and without the macro block, compared out-of-sample fold by fold. That is the only test
  that answers "does macro pay for its degrees of freedom", and it reuses the existing
  walk-forward splitter with its embargo.

## Honest limitations

- 6.5 years is short for macro. The panel covers COVID, the 2021-22 hiking cycle, and the
  2025-26 easing turn — roughly one and a half macro cycles. Any macro relationship
  estimated here is fitted to very few regime transitions.
- Deliberately no news-sentiment or event-study features (FOMC-day dummies, CPI surprises).
  Those need an event calendar with timestamps and would add many more tested hypotheses
  to an already sample-starved problem. If revisited, budget for the multiple testing.
- Yahoo is the single macro source. It was reliable in testing where FRED's CSV endpoint
  timed out repeatedly; Treasury bill/note yields stand in for the Fed policy rate, and
  being forward-looking they arguably beat the realized effective rate for this purpose.
