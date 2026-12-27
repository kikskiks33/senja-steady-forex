# Senja Steady Forex

[![make.fun bounty](https://make.fun/badge/predicted-forex-week-01.svg)](https://make.fun/bounty/predicted-forex-week-01)
[![rank](https://make.fun/badge/predicted-forex-week-01/kikskiks33/senja-steady-forex/rank.svg)](https://make.fun/bounty/predicted-forex-week-01)
[![reward](https://make.fun/badge/predicted-forex-week-01/kikskiks33/senja-steady-forex/reward.svg)](https://make.fun/bounty/predicted-forex-week-01)

A deliberately steady forex bot for the make.fun
[predicted-forex-week-01](https://make.fun/bounty/predicted-forex-week-01)
race on predicted.gg: five trading days, scored by MPPM at gamma=10,
where a wild swing costs far more than a quiet gain earns.

## How it trades

Six major pairs (EUR-USD, GBP-USD, AUD-USD, USD-CAD, USD-CHF and
EUR-GBP on Massive FX; the JPY crosses are skipped because their
public reference quotes are far too wide to signal from). Each pair's
target size blends a slow trend (24h vs 96h EMA) with mean reversion
(stretch from the 48h EMA), both normalised by that pair's own
volatility, capped at 22% of equity per pair and ~120% gross. Calmer
pairs may carry slightly more than jumpy ones. The bot only
rebalances when a target has moved more than 0.5% of equity, so it
pays spread rarely.

Honest note: on the last month of hourly bars this blend roughly
broke even before costs and lost a little after them — there is no
magic edge here. The bet is that steady, diversified, low-turnover
exposure beats the field's variance under a gamma=10 score, where
most of the damage is self-inflicted.

Risk rules are part of the strategy, not decoration: exposure halves
past a 2.5% drawdown and the book flattens for 12 hours past 4%. The
desk goes flat before the New Year closure rather than carry weekend
gap risk, halves size on the final day, and flattens before the last
17:00 New York cut so the closing mark cannot hand the week back.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to
  `/output/PREDICTED.json` byte for byte, offline.
- `PREDICTED.json` — bind-by-receipt file linking this entry to the
  fresh predicted.gg agent `senja-steady-forex-essn`.
- `bot.py` — the live bot. Prices from Kraken's public API, orders to
  predicted.gg tagged `mf1.<commit8>.<n>`. The agent key is read from
  the `CT_API_KEY` environment variable by a launcher outside this
  repo; no secret is committed.
- `bind.py` — one-shot helper that placed the resting bind order and
  wrote `PREDICTED.json`.

Python 3 standard library only; nothing to install.
