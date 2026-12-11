"""Frost Paper Sprint: a burst-scalp bot for pump.fun bonding curves.

Strategy in one paragraph: pump.fun curves move in bursts. When a young
curve suddenly attracts broad, fast buy flow -- several distinct buyers
pushing net SOL in over a handful of slots, reserves climbing, price
printing near its short-term high -- the next few minutes often continue
up before the move exhausts. This bot buys that burst early with small
size, pyramids once into confirmed strength, and exits mechanically:
tight stop loss, tight trailing stop, instant exit on a creator sell or
a whale-sized sell, stale and time stops. Late-strength and
completion-rider variants of this design lost money on the full dev
window; the burst scalp is the family that stayed near breakeven across
90 round trips and then turned positive with profit-gated pyramiding.

Risk shape: tiny per-coin stakes (0.09 SOL, 0.19 with the add), a 2 SOL
book cap against the 10 SOL bankroll, and exits that cap the worst
single-coin loss near the stake. No coin can dominate the result, which
is what lets the edge survive window rebuilds instead of leaning on a
few lucky coins. A rug guard skips coins whose reserves are mostly one
wallet's money, above all the creator's.

Guardrails: the competition requires round trips of at least 0.01 SOL
on 20 distinct coins and max drawdown under 50%. The scalp book itself
trades dozens of coins; small probe round trips top the count up on
quiet windows.

Determinism: no randomness, no wall clock; every decision is a pure
function of the batch stream, so two executions match byte for byte.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot

LAMPORTS = 1_000_000_000
WINDOW_SLOTS = 54000  # six hours of chain time at ~0.4 s per slot
NO_ENTRY_AFTER = 0.86  # stop opening positions after this share
FLATTEN_AFTER = 0.94  # close everything after this share

# --- entry signal -----------------------------------------------------------
RQ_MIN = 6.0  # real SOL reserves: the burst band's floor
RQ_MAX = 30.0  # ...and its ceiling (past this the burst is priced in)
FLOW_WINDOW = 8  # slots of tape for the burst-flow test
MIN_FLOW_SOL = 0.8  # net buy SOL over the flow window
MIN_BUYERS = 5  # distinct buyers inside the flow window
MAX_SELL_RATIO = 0.4  # sells as a share of buys over the flow window
UP_WINDOW = 30  # slots for the price-rise test
MIN_UP = 0.03  # price rise over UP_WINDOW
HIGH_WINDOW = 50  # slots for the near-high test
NEAR_HIGH = 0.95  # price now at least this share of the HIGH_WINDOW high
RQ_VELOCITY = 1.0  # real reserves must have grown at least this much (SOL)
RQ_VELOCITY_WINDOW = 15  # ...over this many slots (a burst, not drift)
MAX_CREATOR_SHARE = 0.30  # creator's net buys at most this share of reserves
MAX_WHALE_SHARE = 0.45  # largest wallet's net buys at most this share

# --- sizing -----------------------------------------------------------------
INITIAL_SOL = 0.09  # first buy of a position
ADD_SOL = 0.09  # the single profit-gated add
ADD_MIN_GAIN = 0.10  # the add needs close value at least cost * (1 + this)
POSITION_CAP_SOL = 0.19  # most SOL into one coin, both buys together
EXPOSURE_CAP_SOL = 2.0  # most SOL at cost across all positions
MAX_MAIN = 5  # main positions at once (probes take a slot only when free)
MIN_BUY_SOL = 0.011  # smallest buy worth sending (guardrail floor is 0.01)
BUY_SLIP_BPS = 2500

# --- exits ------------------------------------------------------------------
STOP_LOSS = 0.08  # exit when close value falls this far under cost
TRAIL = 0.12  # trailing stop distance from the best close value
TRAIL_ARM = 0.08  # trailing stop arms once value reached cost * (1 + this)
BIG_SELL_SOL = 2.0  # exit on any single recorded sell at least this large
MAX_HOLD = 600  # slots held before the time stop
STALE_SLOTS = 150  # exit a position that is still flat after this long
STALE_GAIN = 0.03  # ...flat means value below cost * (1 + this)
COOLDOWN = 600  # slots after an exit before the same coin may re-enter
MAX_ENTRIES = 1  # entries per coin over the run

# --- probes (guardrail pacing) ----------------------------------------------
PROBE_SOL = 0.012  # probe round-trip size (just above the 0.01 bar)
PROBE_TARGET = 24  # qualifying coins to reach (bar is 20)
PROBE_PACE_SLOTS = 40500  # reach the target by this many elapsed slots
PROBE_MIN_RQ = 1.5  # probe only curves with at least this much real SOL
PROBE_HOLD = 120  # slots before a probe sells back

TAPE_SLOTS = 400  # slots of per-coin tape kept for signal maths


class Tape:
    __slots__ = ("creator", "trades", "entries", "last_exit", "dev_sold", "creator_net", "user_net")

    def __init__(self):
        self.creator = None
        self.trades = []  # (slot, is_buy, sol, user, price, rq)
        self.entries = 0
        self.last_exit = -10**12
        self.dev_sold = False
        self.creator_net = 0.0  # creator's buys minus sells, SOL, lifetime
        self.user_net = {}  # wallet -> net SOL bought, lifetime (pruned small)


class Held:
    __slots__ = ("opened", "invested", "peak_value", "last_value", "exiting", "filled", "added")

    def __init__(self, opened, invested):
        self.opened = opened
        self.invested = invested  # SOL sent in buys for this position
        self.peak_value = 0.0
        self.last_value = 0.0
        self.exiting = False
        self.filled = False
        self.added = False


tapes = {}
held = {}
qualifying_coins = set()
slot0 = None


def burst_signal(t, now, rq_sol):
    """True when a young curve shows a broad, fast buy burst."""
    if rq_sol < RQ_MIN or rq_sol > RQ_MAX:
        return False
    if t.dev_sold:
        return False
    # Rug guard: a coin whose reserves are mostly one wallet's money -- above
    # all the creator's -- is a dump waiting for an audience.
    if t.creator_net > MAX_CREATOR_SHARE * rq_sol:
        return False
    for net in t.user_net.values():
        if net > MAX_WHALE_SHARE * rq_sol:
            return False
    buy_sol = 0.0
    sell_sol = 0.0
    buyers = set()
    base_price = -1.0
    base_rq = -1.0
    high = 0.0
    last = 0.0
    for slot, is_buy, sol, user, price, rq in t.trades:
        if slot <= now - UP_WINDOW:
            base_price = price
        if slot <= now - RQ_VELOCITY_WINDOW:
            base_rq = rq
        if slot > now - FLOW_WINDOW:
            if is_buy:
                buy_sol += sol
                buyers.add(user)
            else:
                sell_sol += sol
        if slot > now - HIGH_WINDOW and price > high:
            high = price
        last = price
    if buy_sol - sell_sol < MIN_FLOW_SOL:
        return False
    if len(buyers) < MIN_BUYERS:
        return False
    if buy_sol <= 0 or sell_sol > MAX_SELL_RATIO * buy_sol:
        return False
    if base_price <= 0 or last <= 0:
        return False
    if last / base_price - 1.0 < MIN_UP:
        return False
    if last < high * NEAR_HIGH:
        return False
    if base_rq >= 0 and rq_sol - base_rq < RQ_VELOCITY:
        return False
    return True


def on_batch(state, msg):
    global slot0
    orders = []
    events = msg.get("events") or []
    slot = msg.get("slot") or 0
    if slot0 is None:
        slot0 = slot
    elapsed = max(0, slot - slot0)
    share = elapsed / WINDOW_SLOTS
    flattening = share >= FLATTEN_AFTER
    caps = state.hello["caps"]
    tx_fee = state.tx_fee_lamports() / LAMPORTS

    traded = []
    traded_seen = set()
    big_sells = set()
    dev_sells = set()
    for e in events:
        kind = e.get("event")
        mint = e.get("mint")
        if mint is None:
            continue
        if kind == "CreateEvent":
            t = tapes.setdefault(mint, Tape())
            if t.creator is None:
                t.creator = e.get("creator")
            continue
        if kind != "TradeEvent":
            continue
        t = tapes.setdefault(mint, Tape())
        sol = int(e["sol_amount"]) / LAMPORTS
        vt = int(e["virtual_token_reserves"])
        price = int(e["virtual_quote_reserves"]) / vt if vt > 0 else 0.0
        rq_now = int(e["real_quote_reserves"]) / LAMPORTS
        t.trades.append((e["slot"], bool(e["is_buy"]), sol, e["user"], price, rq_now))
        signed = sol if e["is_buy"] else -sol
        net = t.user_net.get(e["user"], 0.0) + signed
        if net > 0.05:
            t.user_net[e["user"]] = net
        elif e["user"] in t.user_net:
            del t.user_net[e["user"]]
        if mint not in traded_seen:
            traded_seen.add(mint)
            traded.append(mint)
        if t.creator is not None and e["user"] == t.creator:
            t.creator_net += signed
            if not e["is_buy"]:
                t.dev_sold = True
                dev_sells.add(mint)
        if not e["is_buy"] and sol >= BIG_SELL_SOL:
            big_sells.add(mint)

    # prune old tape
    cutoff = slot - TAPE_SLOTS
    for mint in traded:
        t = tapes[mint]
        while t.trades and t.trades[0][0] < cutoff:
            t.trades.pop(0)

    # track fills: a held entry counts once the position exists; record
    # qualifying round trips from closed positions
    for mint in list(held):
        pos = state.positions.get(mint)
        if pos is not None and pos.token_amount > 0:
            held[mint].filled = True
        elif held[mint].filled and not state.pending:
            if held[mint].invested >= 0.01:
                qualifying_coins.add(mint)
            t = tapes.get(mint)
            if t is not None:
                t.last_exit = slot
            del held[mint]

    exposure = 0.0
    for mint, h in held.items():
        pos = state.positions.get(mint)
        if pos is not None:
            exposure += pos.cost_lamports / LAMPORTS
        else:
            exposure += h.invested

    # mints with a sell already in flight: never stack a second one
    pending_sells = set()
    for p in state.pending.values():
        if p.order.get("side") == "sell":
            pending_sells.add(p.order.get("mint"))

    # --- exits --------------------------------------------------------------
    for mint in list(held):
        h = held[mint]
        pos = state.positions.get(mint)
        if pos is None or pos.token_amount <= 0:
            continue
        if mint in pending_sells:
            continue
        curve = state.curves.get(mint)
        cost = pos.cost_lamports / LAMPORTS
        value = 0.0
        if curve is not None and curve.virtual_token_reserves > 0:
            # close value: curve proceeds for the whole position, net of the
            # 125 bps protocol+creator fee the replay charges on sells
            gross = curve.virtual_quote_reserves * pos.token_amount / (curve.virtual_token_reserves + pos.token_amount)
            value = gross * 0.9875 / LAMPORTS
        h.last_value = value
        if value > h.peak_value:
            h.peak_value = value
        exit_all = flattening
        if not exit_all and cost > 0 and value < cost * (1.0 - STOP_LOSS):
            exit_all = True
        if not exit_all and h.peak_value >= cost * (1.0 + TRAIL_ARM) and value < h.peak_value * (1.0 - TRAIL):
            exit_all = True
        if not exit_all and mint in big_sells:
            exit_all = True
        if not exit_all and mint in dev_sells:
            exit_all = True
        if not exit_all and slot - h.opened > STALE_SLOTS and value < cost * (1.0 + STALE_GAIN):
            exit_all = True
        if not exit_all and slot - h.opened > MAX_HOLD:
            exit_all = True
        if exit_all:
            orders.append({"side": "sell", "mint": mint, "token_amount": pos.token_amount, "max_slippage_bps": 10000})
            h.exiting = True
            continue
        # profit-gated pyramid: one add, only into confirmed strength
        if not h.added and cost > 0 and value >= cost * (1.0 + ADD_MIN_GAIN):
            room = POSITION_CAP_SOL - h.invested
            add_sol = min(ADD_SOL, room, EXPOSURE_CAP_SOL - exposure)
            if curve is not None:
                add_sol = min(add_sol, state.max_buy_lamports(mint) / LAMPORTS)
            if add_sol >= MIN_BUY_SOL and not flattening:
                lamports = int(add_sol * LAMPORTS)
                orders.append({"side": "buy", "mint": mint, "quote_lamports": lamports, "max_slippage_bps": BUY_SLIP_BPS})
                h.invested += add_sol + tx_fee
                h.added = True
                exposure += add_sol

    if flattening or share >= NO_ENTRY_AFTER:
        return orders
    if len(orders) >= caps["max_orders_per_batch"]:
        return orders

    free = state.free_cash_lamports() / LAMPORTS
    slots_left = caps["max_open_positions"] - state.committed_position_count()
    main_left = MAX_MAIN - len(held)
    if len(qualifying_coins) < 20 and share > 0.55:
        # Late and still short of the guardrail: keep one slot for probes.
        main_left = min(main_left, caps["max_open_positions"] - 1 - len(held))

    # --- entries ------------------------------------------------------------
    for mint in traded:
        if main_left <= 0 or slots_left <= 0:
            break
        if len(orders) >= caps["max_orders_per_batch"]:
            break
        if mint in held:
            continue
        t = tapes.get(mint)
        if t is None or t.entries >= MAX_ENTRIES:
            continue
        if slot - t.last_exit < COOLDOWN:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        rq_sol = curve.real_quote_reserves / LAMPORTS
        if not burst_signal(t, slot, rq_sol):
            continue
        buy_sol = min(INITIAL_SOL, EXPOSURE_CAP_SOL - exposure, free - tx_fee)
        buy_sol = min(buy_sol, state.max_buy_lamports(mint) / LAMPORTS)
        if buy_sol < MIN_BUY_SOL:
            continue
        lamports = int(buy_sol * LAMPORTS)
        orders.append({"side": "buy", "mint": mint, "quote_lamports": lamports, "max_slippage_bps": BUY_SLIP_BPS})
        held[mint] = Held(slot, buy_sol + tx_fee)
        t.entries += 1
        exposure += buy_sol
        free -= buy_sol + tx_fee
        main_left -= 1
        slots_left -= 1

    # --- probes -------------------------------------------------------------
    need = PROBE_TARGET - len(qualifying_coins)
    if need > 0 and slots_left > 0 and len(orders) < caps["max_orders_per_batch"]:
        pace = min(1.0, elapsed / PROBE_PACE_SLOTS)
        due = int(PROBE_TARGET * pace) - len(qualifying_coins)
        if due > 0:
            for mint in traded:
                if slots_left <= 0 or len(orders) >= caps["max_orders_per_batch"]:
                    break
                if mint in held or mint in qualifying_coins:
                    continue
                curve = state.curves.get(mint)
                if curve is None or curve.complete:
                    continue
                if curve.real_quote_reserves / LAMPORTS < PROBE_MIN_RQ:
                    continue
                buy_sol = min(PROBE_SOL, state.max_buy_lamports(mint) / LAMPORTS)
                if buy_sol < MIN_BUY_SOL or free < buy_sol + tx_fee:
                    continue
                lamports = int(buy_sol * LAMPORTS)
                orders.append({"side": "buy", "mint": mint, "quote_lamports": lamports, "max_slippage_bps": BUY_SLIP_BPS})
                held[mint] = Held(slot, buy_sol + tx_fee)
                free -= buy_sol + tx_fee
                slots_left -= 1
                break

    # probe exits: sell back after PROBE_HOLD slots
    for mint in list(held):
        h = held[mint]
        if h.invested > PROBE_SOL + tx_fee + 0.001:
            continue
        if mint in pending_sells:
            continue
        pos = state.positions.get(mint)
        if pos is None or pos.token_amount <= 0:
            continue
        if slot - h.opened > PROBE_HOLD:
            orders.append({"side": "sell", "mint": mint, "token_amount": pos.token_amount, "max_slippage_bps": 10000})
            h.exiting = True

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
