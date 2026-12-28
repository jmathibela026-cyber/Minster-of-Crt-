import json, os, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

ATR_LEN, MULT = 10, 3.0

def get_json(url, data=None):
    with urllib.request.urlopen(url, data=data, timeout=30) as r:
        return json.load(r)

def send(text):
    token = os.environ["TELEGRAM_TOKEN"].strip()
    body = urllib.parse.urlencode({"chat_id": os.environ["CHAT_ID"].strip(), "text": text}).encode()
    get_json(f"https://api.telegram.org/bot{token}/sendMessage", body)

def candles():
    q = urllib.parse.urlencode({"symbol": "XAU/USD", "interval": "30min", "outputsize": 500,
                                "timezone": "UTC", "apikey": os.environ["DATA_KEY"].strip()})
    res = get_json("https://api.twelvedata.com/time_series?" + q)
    if "values" not in res:
        raise SystemExit("Data error: " + str(res.get("message", res)))
    now = datetime.now(timezone.utc)
    out = []
    for v in reversed(res["values"]):
        t = datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        if t + timedelta(minutes=30) <= now:  # closed candles only
            out.append((t, float(v["high"]), float(v["low"]), float(v["close"])))
    return out

def signals(c):
    """Same logic as TradingView ta.supertrend. Returns [(open_time, side, close)]."""
    tr = [h - l if i == 0 else max(h - l, abs(h - c[i-1][3]), abs(l - c[i-1][3]))
          for i, (_, h, l, _) in enumerate(c)]
    out, atr, up, lo, d = [], None, None, None, 1
    for i in range(ATR_LEN - 1, len(c)):
        t, h, l, close = c[i]
        atr = sum(tr[:ATR_LEN]) / ATR_LEN if atr is None else (atr * (ATR_LEN - 1) + tr[i]) / ATR_LEN
        new_up, new_lo = (h + l) / 2 + MULT * atr, (h + l) / 2 - MULT * atr
        if up is None:
            up, lo = new_up, new_lo
            continue
        prev_close, prev_up, prev_d = c[i-1][3], up, d
        lo = new_lo if new_lo > lo or prev_close < lo else lo
        up = new_up if new_up < up or prev_close > up else up
        if prev_d == 1:
            d = -1 if close > up else 1
        else:
            d = 1 if close < lo else -1
        if d != prev_d:
            out.append((t, "BUY" if d == -1 else "SELL", close))
    return out

def main():
    c = candles()
    s = signals(c)
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
        send(f"Bot is working. XAUUSD last closed price: {c[-1][3]:.2f}")
    if not s:
        return
    t, side, price = s[-1]
    close_time = t + timedelta(minutes=30)
    saved = open("last.txt").read().strip() if os.path.exists("last.txt") else ""
    fresh = datetime.now(timezone.utc) - close_time < timedelta(hours=2)
    if fresh and saved != t.isoformat():
        local = close_time + timedelta(hours=2)  # South Africa time
        send(f"{side} XAUUSD (30m) at {price:.2f}\nCandle closed {local:%H:%M}")
        open("last.txt", "w").write(t.isoformat())

if __name__ == "__main__":
    main()
