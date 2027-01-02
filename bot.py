import json, os, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ATR_LEN, MULT = 10, 3.0

# name: (source, symbol, decimals)
MARKETS = {
    "EURUSD": ("twelve", "EUR/USD", 5),
    "GBPUSD": ("twelve", "GBP/USD", 5),
    "USDJPY": ("twelve", "USD/JPY", 3),
    "BTCUSD": ("twelve", "BTC/USD", 2),
    "US30":   ("yahoo", "YM=F", 0),   # Dow futures
    "NAS100": ("yahoo", "NQ=F", 2),   # Nasdaq 100 futures
}

def get_json(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def send(text):
    token = os.environ["TELEGRAM_TOKEN"].strip()
    body = urllib.parse.urlencode({"chat_id": os.environ["CHAT_ID"].strip(), "text": text}).encode()
    get_json(f"https://api.telegram.org/bot{token}/sendMessage", body)

def twelve(symbol):
    q = urllib.parse.urlencode({"symbol": symbol, "interval": "30min", "outputsize": 500,
                                "timezone": "UTC", "apikey": os.environ["DATA_KEY"].strip()})
    res = get_json("https://api.twelvedata.com/time_series?" + q)
    if "values" not in res:
        raise ValueError(res.get("message", "no data"))
    return [(datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc),
             float(v["high"]), float(v["low"]), float(v["close"])) for v in reversed(res["values"])]

def yahoo(symbol):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + urllib.parse.quote(symbol) + "?interval=30m&range=1mo")
    res = get_json(url)["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    latest = res["meta"].get("regularMarketTime", 0)  # how far the feed has got
    now = datetime.now(timezone.utc).timestamp()
    out = []
    for ts, h, l, c in zip(res["timestamp"], q["high"], q["low"], q["close"]):
        done = latest >= ts + 1800 or now >= ts + 2700  # candle fully received
        if None not in (h, l, c) and ts % 1800 == 0 and done:
            out.append((datetime.fromtimestamp(ts, timezone.utc), h, l, c))
    return out

def weekend(t):
    """Forex and US index markets are shut from Friday 17:00 to Sunday 17:00 New York time."""
    ny = t.astimezone(ZoneInfo("America/New_York"))
    day, hour = ny.weekday(), ny.hour  # Monday is 0
    return (day == 4 and hour >= 17) or day == 5 or (day == 6 and hour < 17)

def candles(source, symbol):
    rows = twelve(symbol) if source == "twelve" else yahoo(symbol)
    now = datetime.now(timezone.utc)
    rows = [r for r in rows if r[0] + timedelta(minutes=30) <= now]  # closed candles only
    if symbol != "BTC/USD":  # Bitcoin trades all weekend
        rows = [r for r in rows if not weekend(r[0])]
    if len(rows) < 100:
        raise ValueError("not enough candles")
    return rows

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
        prev_close, prev_d = c[i-1][3], d
        lo = new_lo if new_lo > lo or prev_close < lo else lo
        up = new_up if new_up < up or prev_close > up else up
        if prev_d == 1:
            d = -1 if close > up else 1
        else:
            d = 1 if close < lo else -1
        if d != prev_d:
            out.append((t, "BUY" if d == -1 else "SELL", close))
    return out

def load_saved():
    if not os.path.exists("last.txt"):
        return {}
    text = open("last.txt").read().strip()
    try:
        return json.loads(text)
    except ValueError:
        return {"XAUUSD": text}  # file from the gold-only version

def main():
    manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and os.environ.get("QUIET") != "true"
    saved, report, working = load_saved(), [], 0
    for name, (source, symbol, dp) in MARKETS.items():
        # Twelve Data has a daily limit, so only ask it just after a candle closes
        due = manual or os.environ.get("GITHUB_EVENT_NAME") == "schedule" \
              or datetime.now(timezone.utc).minute % 30 <= 3
        if source == "twelve" and not due:
            continue
        try:
            c = candles(source, symbol)
        except Exception as e:  # one failing market must not stop the others
            print(name, "failed:", e)
            report.append(f"{name}: FAILED ({e})")
            continue
        working += 1
        report.append(f"{name}: {c[-1][3]:.{dp}f}")
        s = signals(c)
        if not s:
            continue
        t, side, price = s[-1]
        closed = t + timedelta(minutes=30)
        age = datetime.now(timezone.utc) - closed
        limit = 10 if source == "twelve" else 15  # minutes; older signals are not sent
        if age <= timedelta(minutes=limit) and saved.get(name) != t.isoformat():
            sast = timezone(timedelta(hours=2))  # Johannesburg time
            send(f"{side} {name} (30m) at {price:.{dp}f}\n"
                 f"Chart candle: {t.astimezone(sast):%H:%M} (closed {closed.astimezone(sast):%H:%M})\n"
                 f"Johannesburg time\n"
                 "Always check your chart before entering a trade.")
            saved[name] = t.isoformat()
            with open("last.txt", "w") as f:
                json.dump(saved, f)
    if manual:
        send("Bot check:\n" + "\n".join(report))
    if report and not working:
        raise SystemExit("All markets failed")

if __name__ == "__main__":
    main()
