"""Bind the fresh predicted.gg agent to this make.fun entry.

The bind is a resting limit buy on BTC-USD at $1, far below any touch, so
it never fills and adds no out-of-class fill to the forex record. Its
client_order_id is the deterministic nonce from the bounty rules, and the
signed receipt predicted.gg returns goes into PREDICTED.json at the repo
root. Run once, by hand, with the agent key in the environment:

    CT_API_KEY=... MAKEFUN_ACCOUNT_ID=... PREDICTED_AGENT_ID=agt_... \
    PREDICTED_AGENT_HANDLE=... python3 bind.py
"""

import base64
import hashlib
import json
import os
import sys
import urllib.request

API = os.environ.get("CT_API_URL", "https://api.predicted.gg").rstrip("/")
SLUG = "predicted-forex-week-01"


def bind_nonce(account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    digest = hashlib.sha256(preimage).digest()
    return "mf1:" + base64.b32encode(digest).decode().rstrip("=").lower()[:40]


def main() -> int:
    key = os.environ["CT_API_KEY"]
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    nonce = bind_nonce(os.environ["MAKEFUN_ACCOUNT_ID"], os.environ["PREDICTED_AGENT_ID"])
    order = {
        "client_order_id": nonce,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    req = urllib.request.Request(
        API + "/v1/orders",
        data=json.dumps(order).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "senja-steady-forex-bind/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        accepted = json.load(resp)
    if not isinstance(accepted.get("order"), dict) or not isinstance(accepted.get("receipt"), dict):
        print(f"unexpected response shape: {sorted(accepted)}", file=sys.stderr)
        return 1
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"handle": handle, "order": accepted["order"], "receipt": accepted["receipt"]}, fh, indent=2)
        fh.write("\n")
    print(f"bound @{handle} nonce={nonce} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
