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

# --- Risk guards (added 2026-12-30) -------------------------------------
# These helpers only *veto or shrink* orders; they never widen exposure.
# Strategy parameters (gross cap 0.75, gamma-10 brakes) are untouched.
MAX_ORDER_NOTIONAL = 25000.0   # hard ceiling for any single market order
MIN_ORDER_NOTIONAL = 50.0      # below this, fees/slippage eat the signal
STALE_CANDLE_MS = 2 * 3600 * 1000  # last 1h candle older than 2h = stale


def clamp_order_notional(notional, symbol=""):
    """Return a safe notional, or 0.0 if the order should be skipped.

    Guards against NaN/inf leaking in from a bad mark price, negative
    notionals from a sign bug, dust orders, and a single fat-finger
    order larger than any legitimate 0.75-gross / 5-name slice.
    """
    try:
        value = float(notional)
    except (TypeError, ValueError):
        print("risk-guard: non-numeric notional", symbol, notional, flush=True)
        return 0.0
    if not math.isfinite(value) or value <= 0:
        print("risk-guard: invalid notional", symbol, value, flush=True)
        return 0.0
    if value < MIN_ORDER_NOTIONAL:
        print("risk-guard: dust order skipped", symbol, round(value, 2), flush=True)
        return 0.0
    if value > MAX_ORDER_NOTIONAL:
        print("risk-guard: clamped", symbol, round(value, 2),
              "->", MAX_ORDER_NOTIONAL, flush=True)
        return MAX_ORDER_NOTIONAL
    return value


def candle_is_fresh(candles, coin=""):
    """True when the newest candle closed recently enough to trust.

    A stale feed (exchange lag, delisted pair, cached response) would
    otherwise produce a confident momentum score from old prices.
    Missing timestamps are treated as fresh so a schema change at the
    venue degrades to the old behaviour instead of halting trading.
    """
    if not candles:
        return False
    last = candles[-1]
    stamp = last.get("T") or last.get("t")
    if stamp is None:
        return True
    age_ms = int(time.time() * 1000) - int(stamp)
    if age_ms > STALE_CANDLE_MS:
        print("risk-guard: stale candles", coin,
              "age_min", round(age_ms / 60000, 1), flush=True)
        return False
    return True


def brake_reason(eq, day_start, start_eq):
    """Name the brake that equity has hit, or None; log headroom always.

    Thresholds mirror the original inline checks exactly: -3% total or
    +3% profit lock flattens, -1.2% on the day pauses until tomorrow.
    Logging the distance to each brake every loop makes a slow bleed
    visible in the log long before any brake actually fires.
    """
    if start_eq <= 0 or day_start <= 0:
        print("risk-guard: non-positive equity anchor", eq, day_start, start_eq, flush=True)
        return "bad_anchor"
    total_pct = (eq / start_eq - 1.0) * 100.0
    day_pct = (eq / day_start - 1.0) * 100.0
    print("brake headroom: total", round(total_pct, 3), "% (brakes -3/+3)",
          "day", round(day_pct, 3), "% (brake -1.2)", flush=True)
    if eq < start_eq * 0.97:
        return "total_loss_brake"
    if eq > start_eq * 1.03:
        return "profit_lock"
    if eq < day_start * 0.988:
        return "daily_loss_brake"
    return None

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
            if not candle_is_fresh(c, coin):
                continue  # never score momentum off a stale feed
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
    notional = clamp_order_notional(notional, symbol)
    if notional <= 0:
        return  # risk guard vetoed this order; SEQ stays untouched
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
            reason = brake_reason(eq, day_start, start_eq)
            if reason in ("total_loss_brake", "profit_lock", "bad_anchor"):
                flatten(); print("lock/brake flatten", reason, eq, flush=True)
                time.sleep(21600); continue
            if reason == "daily_loss_brake":
                print("daily brake: pausing 1h, equity", eq,
                      "day_start", day_start, flush=True)
                time.sleep(3600); continue
            rebalance(eq)
            time.sleep(21600)
        except Exception as e:
            print("loop err", repr(e), flush=True); time.sleep(300)

if __name__ == "__main__":
    main()
