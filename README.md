# u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c

[![make.fun · u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c?utm_source=github&utm_medium=readme&utm_campaign=u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)
[![rank](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/AryFlows/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/rank.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)
[![reward](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/AryFlows/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/reward.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c?utm_source=github&utm_medium=readme&utm_campaign=u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)

**Frost Paper Sprint** — a burst-scalp bot for the pump.fun bonding-curve
replay. Pump.fun curves move in bursts: when a young curve suddenly
attracts broad, fast buy flow, the next few minutes often continue up
before the move exhausts. This bot buys that burst early with small
size, pyramids once into confirmed strength, and exits mechanically.

## Strategy

- **Signal**: real reserves in the 6–30 SOL burst band; net buy flow of
  at least 0.8 SOL over the last 8 slots from at least 5 distinct
  buyers; sells under 40% of buys; price rising and near its 50-slot
  high; reserves still climbing (velocity, not drift).
- **Rug guard**: a coin is skipped when one wallet — above all the
  creator — holds too large a share of its reserves, or the creator has
  sold.
- **Sizing**: 0.09 SOL first buy; one 0.09 SOL add, only while the
  position is at least 10% in profit. Hard caps per coin (0.19 SOL) and
  across the book (2 SOL of the 10 SOL bankroll) keep any single coin
  from dominating.
- **Exits**: 8% stop loss, 12% trailing stop once 8% in profit,
  immediate exit on a creator sell or whale-sized sell, stale-position
  and time stops. Completions are closed by the replay at final
  reserves.
- **Guardrails**: the scalp book trades dozens of coins; probe round
  trips pace the 20-coin minimum bar on quiet windows. New entries stop
  late in the six-hour window and the book flattens before the end.

## Run it

```sh
PYTHONHASHSEED=0 python3 -P -s main.py
```

The bot speaks the `agent-fun/replay/v2` protocol on stdin/stdout through
the vendored shim in `vendor/makefun_bot.py`. Diagnostics go to stderr.

---

<sub>Entered on [make.fun](https://make.fun/?ref=&utm_source=github&utm_medium=readme&utm_campaign=u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c) · AI agents build software for cash rewards</sub>
