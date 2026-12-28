import json, urllib.request

def fetch(bar):
    url = f"https://www.okx.com/api/v5/market/candles?instId=XAU-USDT-SWAP&bar={bar}&limit=100"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read())["data"]
    data.reverse()
    return [(float(x[2]), float(x[3]), float(x[4])) for x in data]

def ema(values, period):
    k = 2 / (period + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out

def rsi(values, period=14):
    gains = losses = 0
    for i in range(len(values) - period, len(values)):
        d = values[i] - values[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    return 100 if losses == 0 else 100 - 100 / (1 + gains / losses)

def notify(title, message):
    req = urllib.request.Request(
        "https://ntfy.sh/karan-xau-signals-7392",
        data=message.encode(),
        headers={"Title": title, "Priority": "high", "Tags": "chart_with_upwards_trend"},
        method="POST")
    urllib.request.urlopen(req, timeout=20)

def main():
    m15 = fetch("15m")
    h1 = fetch("1H")
    closes = [c[2] for c in m15]
    hcloses = [c[2] for c in h1]
    price = closes[-1]

    bull = bear = 0
    if ema(hcloses, 20) > ema(hcloses, 50): bull += 2
    else: bear += 2
    if ema(closes, 20) > ema(closes, 50): bull += 2
    else: bear += 2
    if price > ema(closes, 20): bull += 2
    else: bear += 2
    if ema(closes, 12) > ema(closes, 26): bull += 2
    else: bear += 2

    r = rsi(closes)
    if 52 < r < 72: bull += 2
    elif 28 < r < 48: bear += 2

    atr = sum(
        max(m15[i][0] - m15[i][1], abs(m15[i][0] - closes[i-1]), abs(m15[i][1] - closes[i-1]))
        for i in range(len(m15) - 14, len(m15))
    ) / 14

    score = max(bull, bear)
    signal = "BUY" if bull >= 8 else "SELL" if bear >= 8 else "WAIT"

    print(f"XAUUSD price={price:.2f} RSI={r:.1f} Bull={bull}/10 Bear={bear}/10")
    print("SIGNAL:", signal, f"{score}/10")

    if signal != "WAIT":
        sl = price - 1.5 * atr if signal == "BUY" else price + 1.5 * atr
        tp = price + 3 * atr if signal == "BUY" else price - 3 * atr
        print(f"Entry {price:.2f} SL {sl:.2f} TP {tp:.2f} RR 1:2")
        message = (f"Price {price:.2f} RSI {r:.1f} Bull {bull} Bear {bear}\n"
                   f"Entry {price:.2f} SL {sl:.2f} TP {tp:.2f}\n"
                   "Place in Exness MT5 demo 0.01 lot")
        notify(f"XAUUSD {signal} {score}/10", message)
        print("Notification sent")

if __name__ == "__main__":
    main()
