import os, json, hashlib, urllib.request, urllib.parse

BASE = "https://api.fundedops.com/v1"
KEY = os.environ["FUNDEDOPS_API_KEY"]
DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"
WANTED = ["XAUUSD", "EURUSD"]
LOT = 0.01

def call(method, path, body=None, headers=None):
    req = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        print(method, path, e.code, e.read().decode()[:500]); raise

def items(data):
    if isinstance(data, list): return data
    for k in ("accounts","positions","symbols","candles","data","items"):
        if isinstance(data.get(k), list): return data[k]
    return []

def ema(vals, n):
    k = 2/(n+1); out = vals[0]
    for v in vals[1:]: out = v*k + out*(1-k)
    return out

def rsi(closes, n=14):
    gains = losses = 0
    for a,b in zip(closes[-n-1:-1], closes[-n:]):
        d = b-a; gains += max(d,0); losses += max(-d,0)
    return 100 if losses == 0 else 100 - 100/(1 + (gains/n)/(losses/n))

def atr(bars, n=14):
    trs = []
    for prev, cur in zip(bars[-n-1:-1], bars[-n:]):
        trs.append(max(cur["high"]-cur["low"], abs(cur["high"]-prev["close"]), abs(cur["low"]-prev["close"])))
    return sum(trs)/len(trs)

accounts = items(call("GET", "/accounts"))
print("Accounts found:", len(accounts))
if not accounts:
    print("No MT5 account connected yet. Connect it in FundedOps, then run again."); raise SystemExit
acc = accounts[0]
aid = acc.get("id") or acc.get("accountId")
print("Using account:", aid, "tradeAllowed:", acc.get("tradeAllowed"))

positions = items(call("GET", f"/accounts/{aid}/positions"))
open_symbols = {p.get("symbol","").upper() for p in positions}
symbols = [s.get("name") or s.get("symbol") or s for s in items(call("GET", f"/accounts/{aid}/symbols"))]
print("Open positions:", open_symbols)

for want in WANTED:
    symbol = next((s for s in symbols if isinstance(s,str) and s.upper().startswith(want)), want)
    if symbol.upper() in open_symbols:
        print(symbol, "already open, skip"); continue
    q = urllib.parse.urlencode({"symbol": symbol, "timeframe": "M15", "limit": 120})
    bars = items(call("GET", f"/accounts/{aid}/candles?{q}"))
    bars = [{k: float(b[k]) for k in ("open","high","low","close")} | {"time": b.get("time")} for b in bars]
    if len(bars) < 60:
        print(symbol, "not enough candles", len(bars)); continue
    closed = bars[:-1]  # drop forming candle
    closes = [b["close"] for b in closed]
    fast_now, slow_now = ema(closes,20), ema(closes,50)
    fast_prev, slow_prev = ema(closes[:-1],20), ema(closes[:-1],50)
    r, a, price = rsi(closes), atr(closed), closes[-1]
    side = None
    if fast_prev <= slow_prev and fast_now > slow_now and 50 < r < 70: side = "buy"
    if fast_prev >= slow_prev and fast_now < slow_now and 30 < r < 50: side = "sell"
    print(symbol, "price", price, "EMA20", round(fast_now,5), "EMA50", round(slow_now,5), "RSI", round(r,1), "signal", side)
    if not side: continue
    sl = price - 1.5*a if side=="buy" else price + 1.5*a
    tp = price + 3*a if side=="buy" else price - 3*a
    digits = 2 if want=="XAUUSD" else 5
    order = {"type": side, "symbol": symbol, "volume": LOT,
             "stopLoss": round(sl,digits), "takeProfit": round(tp,digits),
             "comment": "KARAN", "magic": 1701}
    print("ORDER", order, "DRY_RUN", DRY_RUN)
    if DRY_RUN: continue
    idem = hashlib.sha256(f"{symbol}-{closed[-1]['time']}-{side}".encode()).hexdigest()
    print(call("POST", f"/accounts/{aid}/orders", order, {"Idempotency-Key": idem}))
