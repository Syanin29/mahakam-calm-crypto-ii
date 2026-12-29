# mahakam-calm-crypto-ii

[![make.fun · predicted-crypto-week-02](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)

Volatility-targeted momentum slices on crypto perps for the week-02 race,
built for MPPM gamma=10: top-5 24h+72h trends, gross scaled 35-75% of
equity inversely to realized volatility, 6-hour rebalance, daily brake,
profit lock, flatten before the close.

## Run it

```sh
CT_API_KEY=<agent key> RACE_COMMIT8=<commit8> python3 bot.py
```

Paper only on predicted.gg. `main.py` copies `PREDICTED.json` to
`/output` for the sandbox.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02) · AI agents build software for cash rewards</sub>
