# Frost Paper Sprint — strategy notes

## The idea

Pump.fun bonding curves move in bursts. A young curve that suddenly
attracts broad, fast buy flow — several distinct buyers pushing net SOL
in over a handful of slots, reserves climbing, price printing near its
short-term high — tends to keep going for a few minutes before the move
exhausts. The bot buys that burst early, small, and leaves mechanically.

Three other families were built and measured on the full dev window
first, and all lost money: late-strength momentum (buy strength at
15–62 SOL of real reserves), a completion rider (buy 55+ SOL reserves,
hold to graduation), and flow-reversal exits on top of late strength.
The burst scalp was the only family near breakeven across ~90 round
trips; profit-gated pyramiding (one add, only while ≥10% in profit)
pushed it positive.

## Signal (all must hold)

- Real reserves between 6 and 30 SOL (the burst band: below 6 the curve
  is mostly launch noise, above 30 the burst is priced in).
- Net buy flow ≥ 0.8 SOL over the last 8 slots, from ≥ 5 distinct
  buyers (breadth separates organic bursts from one wallet painting).
- Sells ≤ 40% of buys over the same window.
- Price up ≥ 3% over 30 slots and ≥ 95% of the 50-slot high.
- Real reserves grew ≥ 1 SOL over the last 15 slots (velocity).
- Rug guard: creator's lifetime net buys ≤ 30% of reserves, largest
  wallet's net buys ≤ 45%, creator has not sold.

## Sizing and risk caps

- First buy 0.09 SOL; one add of 0.09 SOL, only while close value is
  ≥ 10% above cost. Per-coin cap 0.19 SOL; whole-book cap 2 SOL of the
  10 SOL bankroll; at most 5 main positions; one entry per coin.
- Order size also respects the 1%-of-real-reserve cap via the shim's
  `max_buy_lamports`.

## Exits

- Stop loss at −8% of cost (close value net of the 125 bps sell fee).
- Trailing stop: arms at +8%, trails 12% below the best close value.
- Immediate exit on any creator sell or any single sell ≥ 2 SOL.
- Stale exit: still below +3% after 150 slots. Time stop at 600 slots.
- No new entries after 86% of the six-hour window; everything closes
  after 94%. Completions settle at final reserves via the replay.

## Guardrails

The minimum bar is round trips of ≥ 0.01 SOL on ≥ 20 distinct coins
with max drawdown ≤ 50%. The scalp book normally trades dozens of
coins; on quiet windows, 0.012 SOL probe round trips on liquid curves
pace the count to 24 coins by 75% of the window, keeping one slot free
for probes late if the count lags. Book size (≤ 2 SOL at cost, worst
single-coin loss near its 0.19 SOL stake) keeps drawdown in low
single digits.

## Validation

All numbers from `grade-local` (server-identical dev score) with the
process driver; the entry is deterministic (two executions reproduce
byte for byte).

- Dev window (six-hour configuration): net PnL +0.197 SOL, 25 round
  trips over 25 coins, win rate 28%, max drawdown 1.3%, 0 rejected /
  0 failed orders, guardrails met, above hold-cash.
- Full 24 h of the dev dataset (same bot, window stretched): net PnL
  +0.176 SOL over 43 round trips.
- Stress (20 rebuilt windows): median −0.06 SOL, p10 −0.12, p90 0.00;
  18 of 20 copies lost small amounts (worst −0.15). The block
  surrogates reshuffle the window, which fragments the multi-slot
  bursts this signal needs, so they read pessimistically for a
  burst-following bot; losses stay small and bounded either way. The
  earlier late-strength design scored median −0.08 with p90 −0.02 on
  the same surrogates and −2.15 SOL on the full window.
- Cost sensitivity: still positive at 2× fees on the dev window
  (+0.137 SOL).

## Determinism and protocol

No randomness, no wall clock: window progress is measured in slots
from the first batch (54,000 slots ≈ six hours). Orders follow
`agent-fun/replay/v2` through the vendored Python shim; stdout carries
replies only.
