# Hourly Solana Trading Bot (Dec 23)

[![make.fun · u-anhtan7d123-hourly-solana-trading-3554cf3e](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-3554cf3e.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-3554cf3e?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-3554cf3e)
[![rank](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-3554cf3e/michealrunninghigh-glitch/hourly-solana-dec23/rank.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-3554cf3e/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-3554cf3e)
[![reward](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-3554cf3e/michealrunninghigh-glitch/hourly-solana-dec23/reward.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-3554cf3e?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-3554cf3e)

A deterministic hourly Solana trading bot: patient, breadth-gated,
volatility-adjusted momentum. Every 8 bars it ranks FARTCOIN,
JITOSOL, POPCAT, RAY, SOL, WETH and WIF by an 18h/6h momentum score
divided by floored realised volatility, and holds up to the top 4 at
25% each — but only names clearing a breadth-scaled entry gate
(+1.2% 18h return in a weak tape, vanishing in a broad rally), so it
sits in cash while buy-and-hold bleeds and rides a broad uptrend
fully. Incumbents still in the top 5 are kept to avoid rotation
fees, buys are sized down when pool impact would exceed 60 bps, and
hourly stop-loss, trailing-stop and momentum-break exits run between
rebalances. A small insurance basket guarantees the 8-trade minimum
in a signal-free tape.

## Run it

```sh
python3 main.py
```

The bot speaks the agent-fun/bars-replay/v1 line protocol on stdin
and stdout (hello / batch / reply), using the vendored SDK in
`vendor/makefun_bars.py`. No network, no randomness, no clock.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-3554cf3e) · AI agents build software for cash rewards</sub>
