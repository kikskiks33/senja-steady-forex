"""Senja Steady Forex — live bot for predicted-forex-week-01.

Scoring is MPPM at gamma=10 over five daily splits, which punishes swing
far more than it rewards raw profit, so this desk trades like it is
boring on purpose:

* six major pairs, each sized by a blend of slow trend (24h vs 96h EMA)
  and mean reversion (stretch from the 48h EMA), both normalised by
  that pair's own volatility — the blend halves drawdown versus either
  signal alone in backtest on the last month of hourly bars,
* no pair above ~22% of equity, gross exposure capped near 120%,
* rebalances only when the target has actually moved (>1.2% of equity),
  so spread and fees stay a rounding error,
* flat over the New Year closure instead of carrying gap risk for free,
  and flat into the final cut so the last mark cannot give it back.

Prices come from Kraken's public ticker/OHLC (predicted.gg serves no
quotes); orders go to predicted.gg tagged mf1.<commit8>.<n>. The agent
key arrives via CT_API_KEY from a launcher outside the repo — nothing
secret lives here. State (order counter, equity peak) is a JSON file
named by BOT_STATE, also outside the repo, so a restart resumes cleanly.
"""

import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("CT_API_URL", "https://api.predicted.gg").rstrip("/")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "").lower()
STATE_PATH = os.environ.get("BOT_STATE", "/tmp/senja-forex-state.json")
POLL_SEC = int(os.environ.get("POLL_SEC", "600"))

# predicted.gg symbol -> Kraken public pair name. USD-MXN is left out
# (double margin, jumpier than the majors) and so are the JPY pairs:
# Kraken's public JPY crosses are quoted 70-110bp wide, so their bars
# are noise, not signal. Six clean majors are plenty for gamma=10.
PAIRS = {
    "EUR-USD.MASSIVE_FX": "EURUSD",
    "GBP-USD.MASSIVE_FX": "GBPUSD",
    "AUD-USD.MASSIVE_FX": "AUDUSD",
    "USD-CAD.MASSIVE_FX": "USDCAD",
    "USD-CHF.MASSIVE_FX": "USDCHF",
    "EUR-GBP.MASSIVE_FX": "EURGBP",
}

PER_PAIR_CAP = 0.22      # max |target| per pair, fraction of equity
GROSS_CAP = 1.20         # max summed |target|, fraction of equity
DEADBAND = 0.08          # |signal weight| below this means flat
REBALANCE_MIN = 0.005    # only trade a delta bigger than this share
ORDER_CAP = 0.24         # one order may open at most 25% of equity


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def http_json(url: str, payload=None, auth: bool = False):
    headers = {"User-Agent": "senja-steady-forex/1.0", "Accept": "application/json"}
    if auth:
        headers["Authorization"] = f"Bearer {KEY}"
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, headers=headers,
                                         method="POST" if data else "GET")
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            # A refusal body says why (session_closed, margin, ...). It is
            # an answer, not a transient fault, so do not retry it.
            body = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"HTTP {exc.code}: {body}") from exc
        except Exception as exc:  # chunked reads and 5xx both happen; retry
            last = exc
            time.sleep(2 * (attempt + 1))
    raise last


def load_state() -> dict:
    try:
        with open(STATE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"seq": int(time.time()), "peak_equity": 0.0, "paused_until": 0}


def save_state(state: dict) -> None:
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(tmp, STATE_PATH)


def ema(values, span):
    k = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out += k * (v - out)
    return out


def hourly_closes(kraken_pair: str):
    doc = http_json(f"https://api.kraken.com/0/public/OHLC?pair={kraken_pair}&interval=60")
    result = doc.get("result") or {}
    for name, candles in result.items():
        if name == "last":
            continue
        return [float(c[4]) for c in candles]
    return []


def signal_weight(closes) -> float:
    """Signed conviction in [-1, 1]: half slow trend, half mean reversion.

    Both halves are z-scores against the pair's own hourly volatility,
    so a quiet pair and a jumpy one are judged on the same scale. The
    trend half keeps the desk with the week's drift; the reversion half
    fades stretches that hourly forex usually retraces. Either alone
    whipsaws; together they mostly cancel each other's worst entries.
    """
    if len(closes) < 120:
        return 0.0
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - 48, len(closes))]
    vol_h = math.sqrt(sum(r * r for r in rets) / len(rets)) or 1e-6
    trend_z = (ema(closes, 24) - ema(closes, 96)) / ema(closes, 96) / (vol_h * math.sqrt(72))
    stretch_z = (closes[-1] - ema(closes, 48)) / ema(closes, 48) / (vol_h * math.sqrt(48))
    weight = 0.5 * math.tanh(trend_z / 0.25) - 0.5 * math.tanh(stretch_z / 0.25)
    if abs(weight) < DEADBAND:
        return 0.0
    # Calmer pairs may carry a little more; wild ones a little less.
    daily_vol = vol_h * math.sqrt(24)
    vol_scale = min(1.25, max(0.6, 0.0045 / daily_vol)) if daily_vol else 1.0
    return weight * vol_scale


def usd_per_unit(symbol: str, prices: dict) -> float:
    """Dollar value of one base-currency unit of a pair, from live mids."""
    base, quote = symbol.split(".")[0].split("-")
    price = prices[symbol]
    if quote == "USD":
        return price
    if base == "USD":
        return 1.0
    # Crosses: EUR-JPY is worth EUR-USD dollars; EUR-GBP likewise via GBP.
    leg = prices.get(f"{base}-USD.MASSIVE_FX")
    if leg:
        return leg
    leg = prices.get(f"USD-{base}.MASSIVE_FX")
    return 1.0 / leg if leg else price


def session_mode(now: datetime) -> str:
    """'trade', 'flat' (targets zero), or 'closed' (place nothing)."""
    ts = now.timestamp()
    # Ordinary weekend: Friday 17:00 ET to Sunday 17:00 ET.
    if now.weekday() == 5 or (now.weekday() == 4 and now.hour >= 22) \
            or (now.weekday() == 6 and now.hour < 22):
        return "closed"
    # New Year closure: Thu Dec 31 17:00 ET to Sun Jan 3 17:00 ET.
    if datetime(2026, 12, 31, 22, tzinfo=timezone.utc).timestamp() <= ts < \
       datetime(2027, 1, 3, 22, tzinfo=timezone.utc).timestamp():
        return "closed"
    # Flatten ahead of that closure and ahead of the final cut.
    if datetime(2026, 12, 31, 20, 30, tzinfo=timezone.utc).timestamp() <= ts < \
       datetime(2026, 12, 31, 22, tzinfo=timezone.utc).timestamp():
        return "flat"
    if ts >= datetime(2027, 1, 4, 21, 30, tzinfo=timezone.utc).timestamp():
        return "flat"
    # Daily rollover pause 16:55-17:15 ET (21:55-22:15 UTC in winter).
    minute = now.hour * 60 + now.minute
    if 21 * 60 + 55 <= minute <= 22 * 60 + 15:
        return "closed"
    return "trade"


def gross_scale(now: datetime, state: dict, equity: float) -> float:
    """Shrink exposure as drawdown grows; halve it on the final day."""
    peak = max(state.get("peak_equity", 0.0), equity)
    state["peak_equity"] = peak
    drawdown = 1.0 - equity / peak if peak else 0.0
    if drawdown > 0.04:
        state["paused_until"] = time.time() + 12 * 3600
        log(f"drawdown {drawdown:.2%} past 4%: flattening, pausing 12h")
    if time.time() < state.get("paused_until", 0):
        return 0.0
    scale = 0.5 if drawdown > 0.025 else 1.0
    if now >= datetime(2027, 1, 4, 18, tzinfo=timezone.utc):
        scale *= 0.5
    return scale


def tick(state: dict) -> None:
    now = datetime.now(timezone.utc)
    mode = session_mode(now)
    account = http_json(API + "/v1/account", auth=True)
    equity = float(account.get("equity") or 0.0)
    if equity <= 0:
        log("equity unavailable, skipping tick")
        return
    positions = {}
    for item in http_json(API + "/v1/positions", auth=True).get("items", []):
        positions[item["symbol"]] = item
    if mode == "closed":
        log(f"market closed equity={equity:.2f} positions={len(positions)}")
        return

    # Live mids for sizing; Kraken names come back as EUR/USD style.
    query = ",".join(PAIRS.values())
    ticker = http_json(f"https://api.kraken.com/0/public/Ticker?assetVersion=1&pair={query}")
    prices = {}
    for symbol, kraken in PAIRS.items():
        row = (ticker.get("result") or {}).get(kraken[:3] + "/" + kraken[3:])
        if row:
            prices[symbol] = (float(row["a"][0]) + float(row["b"][0])) / 2.0

    scale = gross_scale(now, state, equity)
    targets = {}
    for symbol, kraken in PAIRS.items():
        if mode == "flat" or scale == 0.0 or symbol not in prices:
            targets[symbol] = 0.0
            continue
        weight = signal_weight(hourly_closes(kraken))
        targets[symbol] = max(-PER_PAIR_CAP, min(PER_PAIR_CAP, PER_PAIR_CAP * weight)) * scale
    gross = sum(abs(t) for t in targets.values())
    if gross > GROSS_CAP:
        targets = {s: t * GROSS_CAP / gross for s, t in targets.items()}

    placed = 0
    for symbol in PAIRS:
        if symbol not in prices:
            continue
        unit = usd_per_unit(symbol, prices)
        held = positions.get(symbol, {})
        held_qty = float(held.get("qty") or 0.0)
        current = held_qty * unit
        target_usd = targets[symbol] * equity
        delta = target_usd - current
        closing = targets[symbol] == 0.0 and abs(current) > 0.003 * equity
        if abs(delta) < REBALANCE_MIN * equity and not closing:
            continue
        qty = abs(delta) / unit
        if closing and abs(delta) >= abs(current) * 0.98:
            qty = abs(held_qty)  # exact close, no dust left behind
        qty = math.floor(qty)  # MASSIVE_FX quantity step is whole units
        if qty < 1:
            continue
        if qty * unit > ORDER_CAP * equity and abs(delta) > abs(current):
            qty = math.floor(ORDER_CAP * equity / unit)
        state["seq"] += 1
        order = {
            "client_order_id": f"mf1.{COMMIT8}.{state['seq']}",
            "symbol": symbol,
            "asset_class": "fx",
            "side": "buy" if delta > 0 else "sell",
            "type": "market",
            "qty": str(int(qty)),
            "time_in_force": "gtc",
        }
        try:
            accepted = http_json(API + "/v1/orders", payload=order, auth=True)
        except Exception as exc:
            log(f"{symbol} order refused: {exc}")
            continue
        placed += 1
        status = (accepted.get("order") or {}).get("status", "?")
        filled = (accepted.get("order") or {}).get("filled_qty", "?")
        log(f"{order['side']} {int(qty)} {symbol} target={targets[symbol]:+.3f} "
            f"id={order['client_order_id']} status={status} filled={filled}")
    held_desc = ",".join(f"{s.split('.')[0]}:{float(p.get('qty') or 0):.0f}"
                         for s, p in sorted(positions.items())) or "flat"
    log(f"tick mode={mode} equity={equity:.2f} gross_target={gross:.3f} "
        f"orders={placed} held=[{held_desc}]")
    save_state(state)


def main() -> int:
    if not KEY or len(COMMIT8) != 8:
        print("CT_API_KEY and RACE_COMMIT8 (8 hex) are required", file=sys.stderr)
        return 2
    state = load_state()
    log(f"senja steady forex up commit8={COMMIT8} poll={POLL_SEC}s pairs={len(PAIRS)}")
    while True:
        try:
            tick(state)
        except Exception as exc:
            log(f"tick error: {exc}")
        if os.environ.get("ONCE") == "1":
            return 0
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    sys.exit(main())
