# Portfolio Simulation
*Run 2026-07-26. Rp 100m starting capital, breakout rule, 20-day hold, 3-ATR disaster stop, net of costs, 2020-01 → 2026-07.*

## Verdict

The strategy makes money as a portfolio — roughly **+17% to +19% CAGR against IHSG's -0.2%**
over the same period. But it does so with a **maximum drawdown of 45-58%**, which is as bad
as or worse than simply holding the index (-41.5%). The edge is real; the risk profile is
not yet tradable by anyone who has to live with the equity curve.

The blocker is no longer signal quality. It is that the book sits ~90% invested at all
times, including straight through the 2026 decline.

## Capacity: far more signals than capital

7,730 breakout trades fire over 6.5 years (roughly 540-1,610 per year). With realistic
position limits only **6-29% of them can be taken**. Capital, not signal generation, is the
binding constraint — which reframes what a model would be for. It would not need to find
more trades; it would need to choose among the ones already found.

## Position count: mostly a variance story

Five random seeds per configuration, since with a low position count *which* signals you
happen to catch matters more than the rule:

| slots | CAGR (mean) | spread across seeds | max drawdown |
|---|---|---|---|
| 10 | +8.7% | sd 8.5, range -6.9% to +17.5% | -57.4% |
| 20 | +16.5% | sd 3.7, range +11.2% to +21.6% | -49.9% |
| 30 | +19.0% | sd 2.4, range +14.4% to +21.1% | -48.5% |

The first single-seed run showed 10 slots *losing* 6.9% while 30 slots gained 19.3%, which
looked like a strong argument for wide diversification. The seed sweep shows most of that
gap was luck: at 10 positions the outcome ranges from -6.9% to +17.5% purely on which
signals got picked. The genuine effect is variance reduction — per-trade returns are wildly
skewed (average winner +21%, average loser -14%), so a concentrated book is a lottery on
catching the tail. Twenty-plus positions is where results stabilise.

## Ranking: reduces bad luck, does not add return

Taking the best-ranked signals instead of random ones, by various quality measures:

| ranking | 10 slots CAGR | 20 slots CAGR | 20 slots maxDD |
|---|---|---|---|
| random | +8.7% (sd 8.5) | +16.5% (sd 3.7) | -49.9% |
| most liquid (low Amihud) | +19.1% | +7.8% | -51.8% |
| largest value traded | +18.8% | +16.1% | -46.1% |
| strongest (from_52w_high) | +14.3% | +18.0% | -48.6% |
| highest foreign participation | +15.6% | +13.0% | -40.5% |
| calmest (low volatility) | +12.2% | +6.0% | -51.6% |

At 20 slots no ranking beats random selection outside the seed noise band (±3.7). At 10
slots the ranked versions sit around +19% against a random mean of +8.7%, but random's
spread there is ±8.5, so this is roughly one standard deviation — suggestive, not
established. The fair reading: **ranking mainly protects you from an unlucky draw when
concentrated; it does not manufacture alpha.**

One result is worth keeping: ranking by foreign participation gave the best drawdown at 20
slots (-40.5% versus -49.9% random) at a modest cost in return. Ranking by low volatility
gave the best drawdown seen anywhere (-37.6% at 10 slots), also at a return cost.

## The real problem

Average exposure is **87-91%** across every configuration. The book is essentially always
fully long, which is exactly why the drawdown tracks and exceeds the index's. In 2026 the
average liquid Indonesian stock fell sharply, the strategy stayed fully invested, and the
account took the full hit.

Nothing in the entry rule can fix this, and [baselines.md](baselines.md) already showed that
predictive market filters (200-day MA, 50-day MA, volatility regime) make results *worse*.
The remaining levers are all on the exposure side:

- a cash floor, so the book can never be 100% long
- volatility targeting — scale position size by recent market volatility
- a reactive de-risking rule that cuts exposure *after* the account or index draws down, and
  restores it after recovery (lagging on purpose, unlike the failed predictive filters)
- capping sector or correlation clusters, since breakouts arrive in bunches from the same
  sector and effective diversification is lower than the position count suggests

## Exposure control: the fix works, and it is reactive

Tested at 20 positions, averaged over 3 seeds. "Capital" is the average fraction of equity
actually at risk (slot occupancy is not a risk measure — when exposure controls shrink
position sizes, slots still fill, just with less money in each):

| configuration | CAGR | max drawdown | Sharpe | capital deployed |
|---|---|---|---|---|
| unconstrained | +16.5% | -50.6% | 0.71 | 85% |
| **de-risk: -15% drawdown → 0.3 exposure** | **+17.4%** | **-32.5%** | **0.98** | **49%** |
| de-risk: -20% → 0.5 | +17.4% | -38.5% | 0.86 | — |
| de-risk: -10% → 0.4 | +10.1% | -32.9% | 0.65 | — |
| cash floor 50% | +10.1% | -28.7% | 0.78 | 43% |
| cash floor 30% | +13.7% | -37.6% | 0.78 | — |
| vol target 15% | +18.5% | -46.2% | 0.81 | — |
| vol target 20% | +16.7% | -47.5% | 0.73 | — |
| exp 0.7 + vol 20% + de-risk | +12.5% | -28.0% | 0.88 | 43% |

The de-risking rule is the standout: **drawdown falls from 50.6% to 32.5% while return rises
slightly and Sharpe improves 38%, using barely half the capital.** Return per rupiah actually
deployed roughly doubles.

Note what did *not* work. Cash floors cut drawdown but cost proportionate return — they are
always-on insurance. Volatility targeting barely moved drawdown at all, because IDX
volatility (median 12.2% annualised) rises *with* the decline rather than before it.
Stacking controls together was worse than the de-risk rule alone, since each one is already
cutting exposure at the same moments.

The pattern is consistent with [baselines.md](baselines.md) and
[macro-relevance.md](macro-relevance.md): every *predictive* market signal failed, while a
purely *reactive* rule — wait until the account has actually fallen 15%, then cut to 30%
exposure until it recovers — works. On this market, reacting beats forecasting.

## Calendar years

| year | unconstrained | de-risk -15% | cash floor 50% | IHSG |
|---|---|---|---|---|
| 2020 | +28.8% | +28.4% | +17.9% | -4.8% |
| 2021 | +91.9% | **+123.1%** | +45.2% | +7.8% |
| 2022 | -16.1% | -22.0% | -7.1% | +2.8% |
| 2023 | +6.5% | +0.6% | +3.5% | +6.2% |
| 2024 | -17.8% | -4.9% | -6.4% | -3.3% |
| 2025 | +107.1% | +69.5% | +47.1% | +20.7% |
| 2026 | -43.6% | **-23.0%** | -23.9% | -29.2% |

Two things to be honest about.

**The return is concentrated in two years.** 2021 and 2025 carry the entire result; strip
them out and the strategy loses money across the other five. That is characteristic of trend
following — it pays in trending markets and bleeds otherwise — but it means a new account
could easily wait years for a payoff, and the average annual return badly misrepresents the
experience.

**The de-risk rule is not uniformly better.** It improved 2024 (-4.9% versus -17.8%) and
2026 (-23.0% versus -43.6%, beating the index), but hurt 2022 (-22.0% versus -16.1%) and gave
back a third of 2025 (+69.5% versus +107.1%) by cutting exposure into a drawdown that then
recovered. It buys tail protection and pays for it in whipsaw.

## Walk-forward validation of the de-risk rule

The parameters above were picked on the same data they were measured on, so they were tested
properly: a 4x4 grid (trigger 10/15/20/25%, exposure 20/30/40/50%) selected on training data
only, then applied to the following unseen year. Selection is deterministic here — signals
ranked by value traded rather than drawn at random — so no seed noise contaminates the test.

| test year | params chosen on train | OOS CAGR | OOS maxDD | unconstrained CAGR | unconstrained maxDD |
|---|---|---|---|---|---|
| 2023 | (0.20, 0.4) | -19.7% | -26.8% | -24.1% | -29.6% |
| 2024 | (0.20, 0.4) | +39.5% | -18.4% | +39.5% | -18.4% |
| 2025 | (0.20, 0.4) | +64.8% | -24.7% | +63.7% | -24.9% |
| 2026 | (0.20, 0.4) | -43.4% | -35.8% | -65.7% | -52.2% |
| **mean** | | **+10.3%** | **-26.4%** | **+3.4%** | **-31.3%** |

Three things this establishes.

**The parameters are stable.** The training data chose (0.20, 0.4) — cut to 40% exposure
after a 20% drawdown — in every single fold. A rule whose optimal setting drifts fold to fold
is fitted; one that lands on the same point four times from different training windows is
not.

**It generalises.** Out of sample the rule beats the unconstrained book on both return
(+10.3% versus +3.4%) and drawdown (-26.4% versus -31.3%). The protection shows up exactly
where it should: 2026 loses 43.4% instead of 65.7%.

**The earlier hand-picked setting was mildly overfit.** The -15%/0.3 pair I favoured above
returns only +1.0% out of sample against the selected rule's +10.3%. It cuts drawdown a
little better (-23.7%) but gives up most of the return doing it. Walk-forward found the
better rule, which is the entire reason for running it.

Grid robustness on the full sample confirms the mechanism rather than the numbers:
**16 of 16 grid points reduce drawdown** versus unconstrained, while only 8 of 16 improve
Sharpe. So "cut exposure after a drawdown" reliably reduces pain at any sensible setting; the
specific parameters decide whether you also keep the return.

**Recommended configuration:** 20 positions, breakout entries, 20-day holds, 3-ATR disaster
stop, cut to 40% exposure after a 20% account drawdown. Full-sample result: +20.5% CAGR,
-36.2% max drawdown, Sharpe 0.92.

## Honest read

Against IHSG buy-and-hold (-0.2% CAGR, -41.5% drawdown, Sharpe 0.08), the validated
configuration — 20 positions, breakout entries, 20-day holds, 3-ATR disaster stop, cut to 40%
exposure after a 20% account drawdown — returns **+20.5% CAGR at a 36.2% maximum drawdown,
Sharpe 0.92**, and beats the unconstrained book out of sample on both return and drawdown.

That is a real strategy: better return, better risk-adjusted return, and a smaller drawdown
than the index, on a market where the index returned nothing over six and a half years. It is
not a comfortable one — a 36% drawdown and a return concentrated in two of seven years asks
more patience than most people have.

The de-risk mechanism survived walk-forward validation with stable parameters across all four
folds, so it is no longer provisional. What remains unvalidated is everything upstream of it:
the entry rule, the universe filter and the 20-day holding period were all chosen on the full
sample. They are simple and theory-backed, which limits the fitting risk, but they have not
been through the same test.

## Caveats

- Position sizing is equal-weight with no lot rounding; real fills are in 100-share lots, a
  minor drag not modelled here.
- Open positions are marked to market at closing prices with costs applied only at exit, so
  intra-trade equity is very slightly optimistic.
- No sector or correlation limits, so the effective number of independent bets is lower than
  the position count.
- Full-sample, single-path simulation. The seed sweep captures selection luck but not
  parameter uncertainty; nothing here is walk-forward validated.
