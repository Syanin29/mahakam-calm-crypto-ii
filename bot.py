"""Mahakam Calm Crypto II: vol-targeted momentum slices on crypto perps.

Week-02 race, MPPM gamma=10: variance is taxed hard, so gross scales
inversely with realized 72h volatility (35%-75% of equity), spread over
the five strongest 24h+72h trends, rebalanced every 6 hours. Brakes:
-1.2% daily pause, -3% total flatten, +3% profit lock, flatten 2h
before the 2027-01-04T21:54Z close. Paper only on predicted.gg.
Orders tagged mf1.<commit8>.<n> for the >=80% tagged-share gate.
"""
import json, math, os, time, urllib.request, urllib.error
API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
KEY = os.environ["CT_API_KEY"]
COMMIT8 = os.environ.get("RACE_COMMIT8", "dev00000")
SEQ = int(os.environ.get("SEQ_START", "1"))
UNIVERSE = ["BTC", "ETH", "SOL", "XRP", "HYPE", "NEAR", "ZEC", "DOGE"]
CLOSE_TS = 1799090040  # 2027-01-04T21:54Z

def call(method, path, body=None):
    req = urllib.request.Request(API + path,
        data=json.dumps(body).encode() if body else None, method=method,
        headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def hl(body):
    req = urllib.request.Request("https://api.hyperliquid.xyz/info",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))

def signals():
    now = int(time.time() * 1000); rows = []
    for coin in UNIVERSE:
        try:
            c = hl({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1h",
                    "startTime": now - 73 * 3600 * 1000, "endTime": now}})
            closes = [float(x["c"]) for x in c]
            if len(closes) < 70:
                continue
            rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
            vol = math.sqrt(sum(r * r for r in rets) / len(rets)) * math.sqrt(24)
            score = 0.55 * (closes[-1] / closes[-25] - 1) + 0.45 * (closes[-1] / closes[0] - 1)
            rows.append((score, coin, vol))
        except Exception as e:
            print("hl err", coin, e, flush=True)
    rows.sort(key=lambda t: abs(t[0]), reverse=True)
    return rows[:5]

def positions():
    d = call("GET", "/v1/positions")
    return d.get("items") or d.get("positions") or []

def equity():
    d = call("GET", "/v1/account")
    for dom in d.get("domains", []):
        if dom.get("domain") == "crypto_perp":
            return float(dom.get("domain_equity") or 100000)
    return float(d.get("equity") or d.get("cash") or 100000)

def place(symbol, side, notional):
    global SEQ
    body = {"client_order_id": f"mf1.{COMMIT8}.{SEQ}", "symbol": symbol,
            "asset_class": "crypto", "side": side, "type": "market",
            "time_in_force": "day", "notional": str(round(notional, 2))}
    SEQ += 1
    try:
        d = call("POST", "/v1/orders", body); o = d.get("order", d)
        print("order", symbol, side, round(notional, 2), o.get("status"), o.get("id"), flush=True)
    except urllib.error.HTTPError as e:
        print("order refused", symbol, e.code, e.read()[:300], flush=True)

def flatten():
    global SEQ
    for p in positions():
        qty = float(p.get("qty", 0))
        if qty == 0:
            continue
        body = {"client_order_id": f"mf1.{COMMIT8}.{SEQ}", "symbol": p["symbol"],
                "asset_class": "crypto", "side": "sell" if qty > 0 else "buy",
                "type": "market", "time_in_force": "day", "qty": str(abs(qty))}
        SEQ += 1
        try:
            call("POST", "/v1/orders", body); print("flatten", p["symbol"], qty, flush=True)
        except Exception as e:
            print("flatten err", p["symbol"], e, flush=True)

def rebalance(eq):
    rows = signals()
    if not rows:
        return
    avg_vol = sum(v for _, _, v in rows) / len(rows)
    gross = max(0.35, min(0.75, 0.022 / max(avg_vol, 0.01)))
    print("avg_vol", round(avg_vol, 4), "gross", round(gross, 3), flush=True)
    targets = {}
    for score, coin, _ in rows:
        if abs(score) < 0.0035:
            continue
        targets[coin + "-PERP.HYPERLIQUID"] = (1 if score > 0 else -1) * gross * eq / 5
    held = {p["symbol"]: float(p.get("qty", 0)) * float(p.get("mark_price") or p.get("avg_price") or 0)
            for p in positions()}
    for sym, cur in held.items():
        if sym not in targets and abs(cur) > 100:
            place(sym, "sell" if cur > 0 else "buy", abs(cur)); time.sleep(65)
    for sym, want in targets.items():
        delta = want - held.get(sym, 0.0)
        if abs(delta) > 700:
            place(sym, "buy" if delta > 0 else "sell", abs(delta)); time.sleep(65)
    print("targets", {k: round(v) for k, v in targets.items()}, flush=True)

def main():
    start_eq = equity(); day_start = start_eq; day = time.gmtime().tm_yday
    print("start equity", start_eq, flush=True)
    while True:
        try:
            eq = equity(); print("equity", eq, flush=True)
            if time.time() > CLOSE_TS - 7200:
                flatten(); print("flattened before close", flush=True); return
            if time.gmtime().tm_yday != day:
                day = time.gmtime().tm_yday; day_start = eq
            if eq < start_eq * 0.97 or eq > start_eq * 1.03:
                flatten(); print("lock/brake flatten", eq, flush=True); time.sleep(21600); continue
            if eq < day_start * 0.988:
                print("daily brake", flush=True); time.sleep(3600); continue
            rebalance(eq)
            time.sleep(21600)
        except Exception as e:
            print("loop err", repr(e), flush=True); time.sleep(300)

if __name__ == "__main__":
    main()
