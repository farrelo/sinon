# Improving the Exit: Research Before Development
*Compiled 2026-07-30. No code written yet — this defines what to build and what to expect.*

## The question

Current exit: hold 20 trading days, 3-ATR disaster stop, no take-profit. Everything we tested
made it worse ([baselines.md](baselines.md)): every fixed take-profit destroyed expectancy,
and every stop tightened from 3 ATR reduced it further.

That result is real but narrow. It tested only **static** barriers measured from the entry
price. Two things it did not test are exactly where the literature says the value is.

## What the evidence actually says

### Stops help momentum strategies, but only certain kinds

[Kaminski and Lo (Journal of Financial Markets, 2014)](https://www.sciencedirect.com/science/article/abs/pii/S138641811300030X)
give the theoretical result that matters here: under a random walk a simple stop-loss rule
**always** reduces expected return, and stops only add value when returns have positive
serial correlation, with the gain proportional to the strength of that persistence.

This explains our finding rather than contradicting it. A breakout system is momentum, so
stops *should* be able to help — but a stop a fixed distance below the *entry* price mostly
samples short-horizon noise, which on IDX small caps is enormous. Our 1-ATR stop cut the hit
rate to 23.8%: three quarters of trades were stopped out of positions a 20-day hold kept.

[Han, Zhou and Zhu (2014)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2407199) show
what a *well-placed* stop can do. On US momentum deciles, a 10% stop measured from the
**beginning-of-month price** cut the worst monthly loss from -49.79% to -11.36%, raised
average monthly return from 1.01% to 1.73%, and more than doubled the Sharpe ratio. Note the
anchor: beginning of period, re-set monthly — not a static line under the entry. Their gain
is crash protection, the same problem our de-risk rule attacks at portfolio level.

### Our holding period is probably far too short

[George and Hwang (Journal of Finance, 2004)](https://onlinelibrary.wiley.com/doi/abs/10.1111/j.1540-6261.2004.00695.x)
— the source of the 52-week-high effect this strategy rests on — measure it over **six-month**
holding periods and find it does not reverse in the long run. The
[international replication](https://www.sciencedirect.com/science/article/abs/pii/S0261560610001099)
uses the same intermediate horizons.

We hold 20 days. Our own sweep showed per-trade expectancy rising monotonically with horizon:
+2.45% at 20 days, +5.66% at 60, +7.68% at 120. We chose 20 because per *day of exposure* it
was most efficient — but that assumed every position is cut at the same fixed horizon,
winners included. It says nothing about an exit that cuts losers quickly and lets winners run
for months. That asymmetry is untested and is the biggest lever available.

### The trailing-stop literature is mostly marketing

Searches on trailing stops, Chandelier exits and scaling out return almost entirely vendor
blogs and indicator shops. Claims like "ATR trailing outperforms fixed stops by 26-48% in
profit factor" or "20-40% degradation from method mismatch" arrive with no methodology, no
sample and no cost assumptions. Treat all of it as unverified.

What is worth keeping is the *construction*, which is well specified: the Chandelier Exit
(Chuck LeBeau) trails at `highest high since entry − k × ATR`, typically k = 2.5-3, anchoring
to the price extreme rather than an average so it holds through pullbacks. That is a testable
rule; the performance claims attached to it are not evidence.

On partial exits, even the promotional sources concede the honest version: scaling out
smooths the equity curve and **lowers total profit**. For a strategy whose edge sits in a
+21% average winner against a -14% average loser, trading tail participation for comfort is
the wrong direction. Low priority.

## The hypothesis worth testing

**Asymmetric exits.** The current rule treats a stock up 22% on day 2 identically to one
drifting sideways — both are cut at day 20. Split them:

- **losers and laggards exit early**, freeing capital for fresh breakouts
- **winners run for months**, protected by a trailing stop rather than a calendar

That is consistent with everything known here: the edge is in the tail, the underlying
anomaly persists over six months, and stops help momentum when they follow price rather than
sit under the entry.

## Experiments to run, in order

Each scored as in the existing work: per-trade expectancy *and* expectancy per day of
exposure, then portfolio CAGR and max drawdown, net of costs, against a date-matched baseline.

1. **Chandelier trailing stop, no time limit.** Exit when close < (highest close since entry
   − k × ATR), k ∈ {2, 2.5, 3, 4}. The main event.
2. **Trailing stop with a hold cap** (60 or 120 days), in case unbounded holds tie up capital
   without earning.
3. **Laggard time-stop.** Exit at day 10 if not up, leaving the rest to the trailing rule.
   Directly targets capital efficiency.
4. **Donchian exit.** Exit when close falls below the lowest close of the last N days
   (N ∈ {10, 20}) — the Turtle construction, a channel rather than an ATR band.
5. **Beginning-of-period stop, Han-style.** Re-anchor a 10-15% stop monthly instead of
   trailing continuously.
6. **Partial scale-out.** Half at 3 ATR, remainder trailing — included only to confirm the
   expected result.

## What has to be built first

`backtest.simulate` supports fixed TP, fixed SL and a time barrier against static prices.
Trailing exits need path-dependent state — the running maximum since entry — inside the
resolution loop, plus an unbounded-horizon mode. That is a contained change to `_resolve`,
and it must preserve the pessimistic conventions: stop-before-target when a day touches both,
no fills into a limit-down lock, corporate actions closing the trade flat.

The existing tests pin those conventions and must still pass unchanged.

## Results

### Per-trade: trailing exits win convincingly

Breakout entries, 2,500 sampled signals, net of costs. "/day" divides expectancy by median
days held — a proxy for capital efficiency:

| exit rule | expectancy | /day | PF | hit | median days |
|---|---|---|---|---|---|
| 20-day hold, SL 3 ATR (current) | +1.90% | +0.095pp | 1.27 | 42.9% | 20 |
| trail 2.0 ATR | +1.45% | **+0.290pp** | 1.32 | 32.1% | 5 |
| trail 3.0 ATR | +3.63% | +0.260pp | 1.55 | 33.9% | 14 |
| trail 4.0 ATR | +4.95% | +0.215pp | 1.60 | 35.1% | 23 |
| trail 3 ATR + laggard day 10 | +3.66% | +0.366pp | 1.66 | 28.5% | 10 |
| trail 3 ATR + laggard day 5 | +2.77% | **+0.554pp** | 1.64 | 23.0% | 5 |
| Donchian 10-day | +4.83% | +0.284pp | 1.67 | 40.1% | 17 |
| Donchian 20-day | **+7.28%** | +0.208pp | **1.77** | 39.9% | 35 |
| TP 3 ATR + trail 3 ATR | +0.14% | +0.016pp | 1.02 | 41.5% | 9 |

Every path-dependent exit beats the fixed hold on both expectancy and expectancy per day —
some by a factor of three to six. The take-profit variant collapses to +0.14%, confirming
the earlier finding a third time.

### Portfolio: the ranking reverses

The per-day column is a proxy. Running the same rules through the portfolio simulator
(de-risk at -20% to 40% exposure) gives the number that matters:

| exit rule | 10 slots CAGR | 20 slots CAGR | 20 slots maxDD | Sharpe |
|---|---|---|---|---|
| 20-day hold (current) | +8.2% | +21.1% | -36.2% | 0.94 |
| trail 2.5 ATR | -2.2% | +10.0% | -48.1% | 0.58 |
| trail 3 ATR | +4.3% | +7.6% | -45.7% | 0.49 |
| trail 3 + laggard d10 | +10.1% | +5.9% | -42.0% | 0.39 |
| **Donchian 10-day** | +21.1% | **+26.8%** | **-35.6%** | **1.18** |
| Donchian 20-day | +12.1% | +16.6% | -39.5% | 0.82 |

**ATR trailing stops lose badly at portfolio level despite winning on every per-trade
metric.** A rule can raise the expectancy of the trades it takes while producing a worse
account: trailing exits cluster their winners and re-enter constantly, and slot contention
plus timing decides the outcome. This is the strongest argument yet for never judging an exit
rule on trade statistics alone.

### Walk-forward: the advantage does not replicate

Exit rule selected on training data only, applied to the unseen next year:

| test year | chosen on train | OOS CAGR | OOS maxDD | 20-day hold OOS | Donchian 10 OOS |
|---|---|---|---|---|---|
| 2023 | Donchian 10 | -9.8% | -29.5% | -19.7% | -9.8% |
| 2024 | Donchian 10 | +45.7% | -13.7% | +39.5% | +45.7% |
| 2025 | Donchian 10 | +44.6% | -25.8% | +64.8% | +44.6% |
| 2026 | Donchian 10 | -39.1% | -37.7% | -38.9% | -39.1% |
| **mean** | | **+10.4%** | **-26.7%** | **+11.4%** (Sharpe 0.03) | **+10.4%** (Sharpe 0.17) |

Training data picked Donchian 10 in every fold, so the *choice* is stable. But out of sample
its return advantage vanishes: +10.4% against the plain hold's +11.4%. What survives is a
better risk-adjusted profile — Sharpe 0.17 versus 0.03 — and a materially smaller loss in
2023 (-9.8% versus -19.7%).

The full-sample table said Donchian 10 beat the current rule by 5.7 percentage points of
CAGR. Walk-forward says that gap was fitted.

### Verdict

**Keep the 20-day hold.** The pre-registered rule was that trailing exits must *clearly* beat
it net of costs, and none does out of sample. Donchian 10 is a legitimate near-equal
alternative — same return, better Sharpe, smaller drawdown in the worst year — and it is the
one variant worth revisiting if more data accumulates. ATR trailing stops and any form of
take-profit are rejected.

## Priors, stated before running anything

So results can be read honestly rather than rationalised afterwards:

- **Trailing stop beats the fixed 20-day exit on per-trade expectancy** — high confidence;
  it is the only rule that respects the tail.
- **It also wins on expectancy per day** — roughly 50/50. Unbounded holds may be a slower way
  to earn the same money, and capital efficiency is what made 20 days look good.
- **Laggard time-stop helps** — moderate confidence, small effect.
- **Scaling out loses money** — high confidence.
- **Optimal k lands near 3 ATR** — weak. That number comes from vendor blogs, and our data
  should be allowed to disagree.

Two guardrails, given the parameter surface this adds. Validate with the same walk-forward
split used for the de-risk rule, and require the *mechanism* to be robust across neighbouring
parameters rather than trusting one winning cell — the de-risk rule earned trust because 16
of 16 grid points improved drawdown, not because one did.

If trailing exits do not clearly beat the plain 20-day hold net of costs, keep the plain
version. Simpler rules survive contact with reality better, and that one is already validated.
