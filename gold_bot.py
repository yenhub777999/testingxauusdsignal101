import json, os, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

KEY = os.environ["TWELVE_KEY"]
TOKEN = os.environ["TG_TOKEN"]
CHAT = os.environ["TG_CHAT"]
TEST = os.environ.get("TEST") == "true"
NOW = datetime.now(timezone.utc)

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=30).read()

def send(text):
    data = urllib.parse.urlencode({"chat_id": CHAT, "text": text}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data, timeout=30)

def candles(interval, minutes):
    q = urllib.parse.urlencode({"symbol": "XAU/USD", "interval": interval,
                                "outputsize": 300, "timezone": "UTC", "apikey": KEY})
    res = json.loads(get("https://api.twelvedata.com/time_series?" + q))
    if "values" not in res:
        raise SystemExit("Price error: " + str(res.get("message")))
    out = []
    for v in reversed(res["values"]):
        start = datetime.fromisoformat(v["datetime"]).replace(tzinfo=timezone.utc)
        if start + timedelta(minutes=minutes) <= NOW:  # closed candles only
            out.append((start, float(v["high"]), float(v["low"]), float(v["close"])))
    return out

def ema(values, n):
    out = [values[0]]
    for x in values[1:]:
        out.append(out[-1] + (x - out[-1]) * 2 / (n + 1))
    return out

def rsi(c, n=14):
    up = down = 0
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        up += (max(d, 0) - up) / min(i, n)
        down += (max(-d, 0) - down) / min(i, n)
    return 100 if down == 0 else 100 - 100 / (1 + up / down)

def atr(rows, n=14):
    tr = [max(h - l, abs(h - p[3]), abs(l - p[3]))
          for p, (_, h, l, _) in zip(rows, rows[1:])]
    return sum(tr[-n:]) / n

def news_block():
    """Returns (blocked, note) for high-impact USD events within 60 minutes."""
    try:
        events = json.loads(get("https://nfs.faireconomy.media/ff_calendar_thisweek.json"))
        for e in events:
            if e["country"] == "USD" and e["impact"] == "High":
                if abs(datetime.fromisoformat(e["date"]) - NOW) <= timedelta(minutes=60):
                    return True, e["title"]
        return False, "No high-impact USD event within 1 hour"
    except Exception:
        return False, "WARNING: news calendar unavailable, check it yourself"

def headlines():
    try:
        root = ET.fromstring(get("https://news.google.com/rss/search?q=gold+price+when:1d&hl=en-US&gl=US&ceid=US:en"))
        return "\n".join("- " + i.findtext("title") for i in root.findall(".//item")[:3])
    except Exception:
        return "(headlines unavailable)"

def main():
    m15 = candles("15min", 15)
    h1 = [r[3] for r in candles("1h", 60)]
    close = [r[3] for r in m15]
    fast, slow = ema(close, 20), ema(close, 50)
    r = rsi(close)
    trend_up = h1[-1] > ema(h1, 50)[-1]
    price = close[-1]

    if TEST:
        send(f"Bot is working. XAUUSD {price:.2f}, 1H trend {'up' if trend_up else 'down'}, RSI {r:.0f}")
        return

    # skip old candles (weekend, holiday)
    if NOW - m15[-1][0] > timedelta(minutes=35):
        return
    buy = fast[-2] <= slow[-2] and fast[-1] > slow[-1] and 50 < r < 70 and trend_up
    sell = fast[-2] >= slow[-2] and fast[-1] < slow[-1] and 30 < r < 50 and not trend_up
    if not (buy or sell):
        return

    blocked, note = news_block()
    if blocked:
        send(f"Signal skipped: high-impact news near ({note}).")
        return

    side, d = ("BUY", 1) if buy else ("SELL", -1)
    a = atr(m15)
    send(f"{side} XAUUSD around {price:.2f}\n"
         f"Stop loss: {price - d * 1.5 * a:.2f} ({1.5 * a:.2f} away)\n"
         f"Take profit: {price + d * 3 * a:.2f} ({3 * a:.2f} away)\n\n"
         f"Why:\n- 15m EMA20 crossed {'above' if buy else 'below'} EMA50\n"
         f"- 1H trend is {'up' if trend_up else 'down'}\n- RSI {r:.0f}\n- {note}\n\n"
         f"Latest headlines (read them, not scored):\n{headlines()}")

main()
