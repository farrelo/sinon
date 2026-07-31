# Phase 2: Rule-Based Baselines
*Run 2026-07-26. Full panel 2020-01-02 → 2026-07-24, 20-day hold, net of costs.*

## Verdict

The classic indicators Indonesian retail traders rely on **do not beat random stock
selection**. MACD and RSI are actively worse than chance. The only rule with a real edge is
breaking out to a new 52-week high, which earns **+2.22% per 20-day trade against a
date-matched baseline of -1.35%** — an edge of +3.57pp, entirely from stock selection.

That result is now the bar Phase 3 has to clear.

## Method: why the comparison is date-matched

A rule picks both *which stocks* and *which days*. IDX years differ enormously — the average
liquid stock returned +3.6% per 20 days in 2025 and -6.7% in 2026 — so a rule that happens
to fire in good years looks skilful when it is only lucky. Each rule is therefore scored
against random eligible stocks drawn on **its own signal dates, in the same per-date
counts**. The difference isolates selection skill from timing.

This matters concretely here: breakouts fire on days when the average stock does *worse*
than usual (matched baseline -1.35% versus all-sample -0.53%), so the naive comparison would
have understated the effect rather than flattered it.

## Results

| rule | n | expectancy | matched baseline | edge | hit rate | profit factor |
|---|---|---|---|---|---|---|
| **breakout_52w_high** | 2,476 | **+2.22%** | -1.35% | **+3.57pp** | 46.5% | **1.30** |
| near_52w_high_top10 | 2,481 | +2.13% | -0.77% | +2.90pp | 46.1% | 1.29 |
| golden_cross_50_200 | 663 | -0.25% | -1.22% | +0.97pp | 39.1% | 0.96 |
| ma20_50_cross | 2,175 | -0.07% | -0.66% | +0.59pp | 39.6% | 0.99 |
| momentum_3m_top10 | 2,492 | +0.11% | -0.40% | +0.51pp | 41.5% | 1.01 |
| rsi_strong (>55) | 2,500 | -0.40% | -0.33% | -0.07pp | 41.8% | 0.93 |
| macd_bull_cross | 2,500 | -0.74% | -0.43% | **-0.31pp** | 40.5% | 0.88 |
| rsi_oversold (<30) | 2,499 | -1.40% | -0.91% | **-0.49pp** | 41.2% | 0.78 |

Three things worth reading carefully.

**MACD and RSI are worse than random.** Both have negative edges against their own matched
baselines, and RSI-oversold is the worst rule tested. Buying dips in Indonesian stocks loses
money — which is exactly the contrarian retail behaviour the OJK transaction-level study
documented, now quantified on our own panel. The local journal papers claiming "87% MACD
accuracy" were measuring signal hit-rate, not returns net of costs; this is what happens
when you measure the thing that pays.

**Moving-average crossovers are marginal, not useless.** Both cross rules land near +0.6 to
+1.0pp of edge, with profit factors just under 1. They lose money in absolute terms while
still beating random — consistent with the rigorous finding that technical rules on IDX
roughly match buy-and-hold once costs are paid.

**3-month momentum barely registers (+0.51pp)** while 52-week-high strength earns +3.57pp.
These are usually lumped together as "momentum", and on IDX they are clearly not the same
thing. This mirrors the George-Hwang result that nearness to the 52-week high carries
information that raw past return does not, and it reconciles our finding with the
Pacific-Basin conclusion that IDX momentum is insignificant.

## Robustness of the winner

Breakout, year by year, against its date-matched baseline:

| year | n | expectancy | matched | edge | PF |
|---|---|---|---|---|---|
| 2020 | 544 | +14.81% | +8.91% | +5.91pp | 4.13 |
| 2021 | 1,492 | +3.84% | -0.79% | +4.63pp | 1.52 |
| 2022 | 1,339 | -1.33% | -2.36% | +1.03pp | 0.83 |
| 2023 | 869 | -1.17% | -0.97% | -0.19pp | 0.85 |
| 2024 | 1,125 | -0.16% | -2.18% | +2.02pp | 0.98 |
| 2025 | 1,466 | +8.91% | +4.09% | +4.83pp | 2.58 |
| 2026 | 669 | -13.19% | -11.88% | -1.31pp | 0.14 |

Positive edge in 5 of 7 years, and this is where the honesty is required: **the rule is
trend-regime dependent**. It prints +14.8% in 2020 and +8.9% in 2025, then loses 13.2% per
trade in 2026 with a profit factor of 0.14. Most of that 2026 damage is market-wide (the
matched baseline lost 11.9%), but the rule did not protect against it — it amplified an
already-bad tape.

Note the contrast with the softer version: the top-decile *nearness* signal from
[feature-screen.md](feature-screen.md) beat its baseline in 7 of 7 years with a smaller
average edge. Strict breakouts are the higher-octane, less reliable expression of the same
idea. Phase 3 should treat trend strength as the core signal but is responsible for the
drawdown behaviour that the raw rule ignores.

## Market-regime filters: tested, and they fail

I expected a trend filter to help — a trend-following rule with a trend filter is a classic
pairing, and it directly targets the 2026 collapse. It does not work. Every variant made
both the overall result and 2026 specifically **worse**:

| filter | n | expectancy | edge | PF | 2026 expectancy | +edge years |
|---|---|---|---|---|---|---|
| none | 2,186 | +2.45% | +2.93pp | 1.33 | -13.19% | 5/7 |
| IHSG > 200d MA | 2,172 | +1.81% | +2.26pp | 1.23 | -14.76% | 5/7 |
| IHSG > 50d MA | 2,178 | +2.78% | +2.40pp | 1.39 | -14.88% | 5/7 |
| calm market (low IHSG vol) | 2,170 | +1.97% | +2.61pp | 1.26 | -15.49% | 3/7 |
| 200d MA + calm | 2,168 | +1.22% | +2.28pp | 1.15 | -15.49% | 3/7 |

The 50-day filter raises per-trade expectancy slightly but lowers the date-matched edge, so
what looks like improvement is just trading in better months, not picking better stocks. The
volatility filter is clearly destructive, dropping from 5/7 to 3/7 positive years.

Why 2026 gets *worse* under a trend filter: the index sat above its 200-day average through
the topping phase, so the filter kept the position on into exactly the wrong tape. Trailing
index trend is a lagging indicator, and 2026 punished the lag. This is consistent with
[macro-relevance.md](macro-relevance.md), where regime signals also looked like noise —
I expected breakouts to be the exception and they were not.

**Conclusion: no market-condition filter earns its place.** The drawdown is not a signal
problem to be filtered away; it is an exposure problem (see below).

## Holding period: read this per day, not per trade

Without any filter, per-trade results improve monotonically with holding period:

| hold | expectancy | matched | edge | PF | hit | **edge per day** |
|---|---|---|---|---|---|---|
| 10d | +0.18% | — | +0.75pp | 1.03 | 45.0% | 0.075pp |
| 20d | +2.45% | -0.48% | +2.93pp | 1.33 | 45.6% | **0.147pp** |
| 40d | +4.33% | -0.61% | +4.93pp | 1.43 | 45.8% | 0.123pp |
| 60d | +5.66% | -0.39% | +6.05pp | 1.48 | 44.0% | 0.101pp |
| 90d | +6.74% | -0.61% | +7.35pp | 1.46 | 43.6% | 0.082pp |
| 120d | +7.68% | -1.78% | +9.46pp | 1.47 | 42.7% | 0.079pp |

The per-trade column is a trap. A 120-day trade earning +7.68% is *worse* capital use than
three sequential 20-day trades earning +2.45% each (≈+7.4% for a third of the holding time,
costs already included in every figure). Normalised per day of exposure, **20 days is the
optimum** — 10 days is too short for a 0.5% round trip to amortise, and everything beyond 20
dilutes.

What longer holds genuinely buy is reliability, not return: profit factor climbs from 1.33 to
1.48, and the 60-day version has a positive edge in 6 of 7 years versus 5 of 7 at 20 days.
That is a real trade-off between capital efficiency and consistency, not a free upgrade.

At 60 days by year, note what 2026 actually looks like: -18.93% expectancy against a matched
baseline of -17.93%, an edge of -1.00pp. The signal is not what loses the money — the market
is. That distinction decides what to fix next: not the entry rule, but how much capital is
exposed.

## The bar for Phase 3

A model must clear, out-of-sample on walk-forward folds:

- expectancy > **+2.22%** per 20-day trade, net of costs
- date-matched edge > **+3.57pp**
- profit factor > **1.30**
- and ideally better than -13.2% in a 2026-style year, which is the part no rule here solves

If the model cannot beat a single-line breakout rule, the correct decision is to trade the
rule and delete the model.

## Caveats

- Samples are capped at 2,500 stock-days per rule (1,500 per year in the yearly table), so
  individual cells carry roughly ±0.3pp of noise. Sign patterns and the size ordering are
  the robust parts.
- Full-sample statistics with no walk-forward. Appropriate for setting a bar, not for
  deciding capital.
- All rules use a pure 20-day time exit, no stops. Adding ATR stops to the breakout rule is
  untested here and, per the Phase 1 baselines, likely to hurt rather than help.
- Overlapping trades are not netted into a portfolio: these are per-trade expectancies, not
  a compounded equity curve. Portfolio construction comes after Phase 3.
