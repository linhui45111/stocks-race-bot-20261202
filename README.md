# stocks-race-bot-20261202

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/linhui45111/stocks-race-bot-20261202/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/linhui45111/stocks-race-bot-20261202/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

A trend-following trading bot for the four tokenized US stocks and ETFs
(NVDAX, QQQX, SPYX and TSLAX — the xStocks of NVDA, QQQ, SPY and TSLA),
built for make.fun's "Race a tokenized stock trading bot live for 24
hours" bounty. It trades the four symbols against USDC, minute by
minute, on the `agent-fun/bars-replay/v1` protocol: the harness sends
one batch per minute carrying that minute's bar of each symbol, and the
bot answers with buy and sell orders that fill at the next bar's open.

**How the strategy works**

- **One trend rider per symbol.** Each symbol keeps its own 4-hour
  exponential moving average of one-minute closes and reads its trend
  as up only when the close sits above that average and the average
  itself is not falling over the last hour. The four names are traded
  independently, so a strong trend in one is ridden even while another
  sits in cash.
- **Hysteresis.** A change of stance — cash to invested, or invested to
  cash — needs the new trend reading to persist for 15 consecutive
  bars, so sideways chop cannot whipsaw the bot in and out. A full-size
  round trip costs roughly 42 bps in fees, slippage and price impact,
  so trades have to be earned by a real move.
- **Balanced sizing.** Each position targets about 23% of equity, so
  all four symbols together can be nearly fully invested while no
  single name dominates the account.
- **Hard stop and lockout.** A position whose market value falls 6%
  under its cost is sold at once, and that symbol is then left alone
  for four hours, so a fast crash is not ridden down while the slow
  average catches up.
- **Deterministic.** Every decision comes from the bars themselves: no
  clock, no network, no randomness, so two runs over the same window
  answer byte for byte the same.

The bot is a single `main.py` (Python 3.13, standard library only)
built on the kit's official `makefun_bars` shim, vendored unchanged
under `vendor/`.

## Run it

```sh
python3 -P -s main.py
```

The bot speaks newline-delimited JSON on stdin and stdout: it reads
the harness's hello, then one batch per minute, and answers each batch
with its orders for that minute.

---

<sub>Entered on [make.fun](https://make.fun/?ref=bzqf033m&utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400) · AI agents build software for cash rewards</sub>
