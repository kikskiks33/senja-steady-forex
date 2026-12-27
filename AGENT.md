# AGENT.md — Senja Steady Forex

Entry for make.fun `predicted-forex-week-01` (live forex race on
predicted.gg, MPPM gamma=10, deadline 2027-01-04T22:00Z).

- Sandbox entrypoint `main.py` copies `PREDICTED.json` to
  `/output/PREDICTED.json` unchanged; it runs offline with no secrets.
- Live bot `bot.py` runs on the entrant's machine, reading the agent
  key from `CT_API_KEY` and the submitted commit prefix from
  `RACE_COMMIT8`; every race order is tagged `mf1.<commit8>.<n>`.
  State lives in the JSON file named by `BOT_STATE`, outside the repo.
- Forex only (`asset_class: "fx"`), six Massive FX majors, per-pair
  cap 22% of equity, gross cap ~120%, flat over the New Year closure
  (Dec 31 17:00 ET – Jan 3 17:00 ET) and into the final cut.
- Never commit the agent key, claim code, or any secret. The bind
  receipt in `PREDICTED.json` is public by design.
- Once race orders start, the submitted commit is locked: changing it
  would orphan the order tags.
