#!/usr/bin/env python3
"""Holt Fear & Greed und Put/Call von CNN sowie den Bitcoin-Kurs und schreibt data/stimmung.json.
Läuft in GitHub Actions. Bei Fehlern bleiben die alten Werte erhalten."""
import json, sys, urllib.request, datetime, os

URL = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "stimmung.json")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"

def get(url, headers=None):
    h = {"User-Agent": UA, "Accept": "application/json"}
    h.update(headers or {})
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
        return json.load(r)

def num(x, d=2):
    try:
        return round(float(x), d)
    except (TypeError, ValueError):
        return None

def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

def cnn():
    j = get(URL, {"Origin": "https://www.cnn.com", "Referer": "https://www.cnn.com/markets/fear-and-greed"})
    fg = j.get("fear_and_greed", {})
    pc = j.get("put_call_options", {})
    pcd = pc.get("data") or []
    last = pcd[-1] if pcd else {}
    d = {
        "date": now(),
        "fg": num(fg.get("score"), 0),
        "fg_rating": fg.get("rating"),
        "fg_prev": num(fg.get("previous_close"), 0),
        "fg_week": num(fg.get("previous_1_week"), 0),
        "fg_month": num(fg.get("previous_1_month"), 0),
        "pc": num(last.get("y"), 2),
        "pc_rating": pc.get("rating"),
    }
    if d["fg"] is None:
        raise ValueError("kein Fear-&-Greed-Wert")
    return d

def btc():
    try:
        j = get("https://fapi.bitunix.com/api/v1/futures/market/tickers?symbols=BTCUSDT")
        d = j["data"][0] if isinstance(j["data"], list) else j["data"]
        l = num(d.get("lastPrice") or d.get("last"), 2)
        o = num(d.get("open") or d.get("open24h"), 2)
        if l and l > 0:
            return {"btc": l, "btc_pct": round((l - o) / o * 100, 2) if o else None, "btc_src": "Bitunix", "btc_date": now()}
    except Exception as e:
        print("Bitunix fehlgeschlagen:", e, file=sys.stderr)
    try:
        j = get("https://api.coinbase.com/v2/prices/BTC-USD/spot")
        l = num(j["data"]["amount"], 2)
        if l and l > 0:
            return {"btc": l, "btc_pct": None, "btc_src": "Coinbase", "btc_date": now()}
    except Exception as e:
        print("Coinbase fehlgeschlagen:", e, file=sys.stderr)
    return {}

if __name__ == "__main__":
    try:
        with open(OUT, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    changed = False
    try:
        data.update(cnn()); changed = True
    except Exception as e:
        print("CNN fehlgeschlagen:", e, file=sys.stderr)
    b = btc()
    if b:
        data.update(b); changed = True
    if not changed:
        sys.exit(0)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print("geschrieben:", data)
