"""Hourly Solana bot (Dec 23): patient, breadth-gated momentum.

72 unseen hourly bars, 7 Solana tokens, long only, 25% max weight,
10 bps fee + 5 bps slippage per side, guardrails >=8 trades and
<=25% drawdown, prize only for beating equal-weight buy-and-hold.
With 72 bars the binding costs are churn and entering a falling
tape, so the bot trades rarely and only on strength:

- Every 8 bars, rank by volatility-adjusted dual-horizon (18h/6h)
  momentum; the vol denominator is floored at 0.8%/h so a dead-flat
  coin cannot win on a tiny denominator, and a steady trend
  outranks a spike that gives its move back in one bar.
- Hold up to the top 4 at the 25% cap, only names whose 18h return
  clears a breadth-scaled gate: +1.2% when the universe median 18h
  return is weak (mostly cash beats a falling tape), +0.6% when the
  median exceeds +0.8%, no gate above +2.0% (ride a broad rally,
  since the benchmark is buy-and-hold).
- Keep an incumbent still ranked top 5 and clearing the gate:
  rotating on a hair's difference pays ~30 bps round trip.
- Hourly exits between rebalances: -5% from entry close, -7% from
  post-entry peak close, or 6h return below -4% (momentum broken).
- Buys are impact-aware: pool impact above 60 bps halves the spend
  once, and it is skipped if still extreme.
- Rotation sells first, buys next bar (sale proceeds never fund a
  same-reply buy); pending buys are re-checked for a momentum break.
- Guardrail insurance: fewer than 8 orders by bar 48 buys a 5%-each
  basket of the best-ranked unheld names (second wave 8 bars later
  only if still short), sold at bar 62.

Dev-window variants (first/last 72 bars, sign-mirrored, rolling
starts, 2x fees, official grader) favoured the 8-bar rebalance over
4/6/10/12, the 1.2% weak-tape gate over a stricter 2.0% gate at the
same trade count, and the -4% momentum exit over -2.5% (equal on
dev, less whipsaw in simulation). Deterministic: no clock/network.
"""

import math
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

LONG, SHORT, TOP_N, KEEP_RANK, EVERY = 18, 6, 4, 5, 8
GATE, MILD, STRONG, WEIGHT = 0.012, 0.008, 0.02, 0.25
STOP, TRAIL, EXIT_MOM, VOL_FLOOR = 0.05, 0.07, -0.04, 0.008
MAX_IMPACT, MAX_SLIP = 60, 300
INS_BAR, INS_EXIT, INS_WEIGHT = 48, 62, 0.05

closes, entry_close, peak_close = {}, {}, {}
insurance, pending_buys = set(), []
last_rebalance = last_insurance = -10**9
orders_sent = 0


def ret(symbol, bars):
    hist = closes.get(symbol, [])
    if len(hist) <= bars or hist[-1 - bars] <= 0:
        return None
    return hist[-1] / hist[-1 - bars] - 1.0


def score(symbol):
    long_r, short_r = ret(symbol, LONG), ret(symbol, SHORT)
    hist = closes.get(symbol, [])
    if long_r is None or short_r is None or len(hist) <= LONG:
        return -9.0
    window = hist[-1 - LONG:]
    rets = [window[i + 1] / window[i] - 1.0
            for i in range(len(window) - 1) if window[i] > 0]
    if len(rets) < 3:
        return -9.0
    vol = max(statistics.pstdev(rets), VOL_FLOOR)
    return (0.5 * long_r + 0.5 * short_r) / vol / math.sqrt(LONG)


def ranked(symbols):
    return sorted(symbols, key=lambda s: (-score(s), s))


def entry_gate(symbols):
    rets = [r for s in symbols if (r := ret(s, LONG)) is not None]
    if not rets:
        return GATE
    median = statistics.median(rets)
    return 0.0 if median > STRONG else GATE / 2 if median > MILD else GATE


def capped_spend(state, symbol, spend):
    impact = state.impact_bps(symbol, spend)
    if impact is None or impact <= MAX_IMPACT:
        return spend
    halved = spend // 2
    impact = state.impact_bps(symbol, halved)
    return 0 if impact is not None and impact > MAX_IMPACT * 2 else halved


def buy_orders(state, picks, weight):
    orders, cash = [], state.cash
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    for symbol in picks:
        held = state.positions.get(symbol)
        held_value = state.value(symbol, held.qty) if held else 0
        spend = min(int(state.equity * weight) - held_value, cash,
                    state.weight_room(symbol))
        if spend < min_notional:
            continue
        spend = capped_spend(state, symbol, spend)
        if spend < min_notional:
            continue
        orders.append({"side": "buy", "symbol": symbol,
                       "notional_quote_units": spend,
                       "max_slippage_bps": MAX_SLIP})
        cash -= spend
        # Improvement: only anchor stops on a real close; a missing
        # close would otherwise poison entry/peak with None/0.
        if held_value == 0 and state.close(symbol):
            entry_close[symbol] = peak_close[symbol] = state.close(symbol)
    return orders


def sell_orders(state, symbols):
    orders = []
    for symbol in sorted(symbols):
        holding = state.positions.get(symbol)
        if holding and holding.qty > 0:
            orders.append({"side": "sell", "symbol": symbol,
                           "qty": holding.qty, "max_slippage_bps": MAX_SLIP})
            entry_close.pop(symbol, None)
            peak_close.pop(symbol, None)
            insurance.discard(symbol)
    return orders


def exit_candidates(state):
    exiting = set()
    for symbol, holding in list(state.positions.items()):
        if holding.qty <= 0:
            continue
        now = state.close(symbol)
        if now and (peak_close.get(symbol) is None or now > peak_close[symbol]):
            peak_close[symbol] = now
        entry, peak, mom = entry_close.get(symbol), peak_close.get(symbol), ret(symbol, SHORT)
        if now and entry and now / entry - 1.0 < -STOP:
            exiting.add(symbol)
        elif now and peak and now / peak - 1.0 < -TRAIL:
            exiting.add(symbol)
        elif mom is not None and mom < EXIT_MOM:
            exiting.add(symbol)
    return exiting


def choose_picks(state, symbols, gate, exiting):
    order = ranked(symbols)
    rank_of = {s: i for i, s in enumerate(order)}
    picks = [s for s in order[:TOP_N]
             if (ret(s, LONG) or -9) > gate and s not in exiting]
    for symbol, holding in state.positions.items():
        if (holding.qty > 0 and symbol not in picks and symbol not in exiting
                and symbol not in insurance and len(picks) < TOP_N
                and rank_of.get(symbol, 99) < KEEP_RANK
                and (ret(symbol, LONG) or -9) > gate):
            picks.append(symbol)
    return picks


def on_batch(state, batch):
    global last_rebalance, orders_sent, pending_buys, last_insurance
    for bar in batch["bars"]:
        closes.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    symbols = [s["symbol"] for s in state.hello["symbols"]]
    rel, orders = state.seq - state.warmup_bars, []

    if pending_buys:  # rotation buys land the bar after the sells
        picks, pending_buys = pending_buys, []
        # Improvement: de-duplicate (order-preserving) so a symbol can
        # never be bought twice against the same target weight.
        picks = [s for s in dict.fromkeys(picks)
                 if (ret(s, SHORT) or 0) >= EXIT_MOM]
        orders += buy_orders(state, picks, WEIGHT)
        orders_sent += len(orders)
        return orders

    exiting = exit_candidates(state)
    if rel >= INS_EXIT:
        exiting |= {s for s in insurance if s in state.positions}
    orders += sell_orders(state, exiting)
    have_history = all(len(closes.get(s, [])) > LONG for s in symbols)

    if have_history and rel - last_rebalance >= EVERY:
        last_rebalance = rel
        picks = choose_picks(state, symbols, entry_gate(symbols), exiting)
        stale = {s for s, h in state.positions.items()
                 if h.qty > 0 and s not in picks and s not in exiting
                 and s not in insurance}
        orders += sell_orders(state, stale)
        if orders:  # any sell this reply defers buys to next bar
            pending_buys = [s for s in picks if s not in state.positions
                            or state.value(s, state.positions[s].qty)
                            < int(state.equity * WEIGHT * 0.9)]
        else:
            orders += buy_orders(state, picks, WEIGHT)
    elif (have_history and INS_BAR <= rel < INS_EXIT
          and orders_sent + len(orders) < 8
          and rel - last_insurance >= EVERY):
        projected = (orders_sent + len(orders)
                     + len([s for s in insurance if s in state.positions]))
        if projected >= 8:
            orders_sent += len(orders)
            return orders
        last_insurance = rel
        basket = [s for s in ranked(symbols) if s not in state.positions][:TOP_N]
        bought = buy_orders(state, basket, INS_WEIGHT)
        insurance.update(o["symbol"] for o in bought)
        orders += bought

    orders_sent += len(orders)
    return orders


if __name__ == "__main__":
    makefun_bars.run(on_batch)
