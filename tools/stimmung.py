#!/usr/bin/env python3
"""Holt Fear & Greed und Put/Call von CNN, den Bitcoin-Kurs, Marktkurse (Yahoo Finance) und MMFI (TradingView) und schreibt data/stimmung.json.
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

# Schlüssel = Contract-IDs wie in der Seite, Wert = Yahoo-Symbol
SYMS = {
    "416904@CBOE": "^GSPC", "320227571@SMART": "QQQ", "9579970@SMART": "IWM",
    "13455763@CBOE": "^VIX", "105068053@CBOE": "^VVIX", "825711@EUREX": "^GDAXI",
    "51529211@SMART": "GLD", "39039301@SMART": "SLV", "418893644@SMART": "USO",
    "319355766@SMART": "UUP", "416921@CBOE": "^TNX", "73128548@SMART": "DIA",
    "4356500@EUREX": "^STOXX50E", "677037673@SMART": "IBIT",
    "322592334@CBOE": "^VIX9D", "47511905@CBOE": "^VIX3M",
}

def yahoo(sym):
    q = urllib.request.quote(sym, safe="")
    last_err = None
    for host in ("query1", "query2"):
        try:
            j = get("https://%s.finance.yahoo.com/v8/finance/chart/%s?range=5d&interval=1d" % (host, q))
            r = j["chart"]["result"][0]
            m = r["meta"]
            price = num(m.get("regularMarketPrice"), 4)
            closes = [c for c in (r["indicators"]["quote"][0].get("close") or []) if c is not None]
            if price is None or not closes:
                raise ValueError("keine Daten")
            prev = closes[-2] if len(closes) >= 2 and abs(closes[-1] - price) < 1e-9 else closes[-1]
            if sym == "^TNX" and price < 20:  # Yahoo liefert Prozent, die Seite erwartet das Zehnfache
                price, prev = price * 10, prev * 10
            ch = price - prev
            return {
                "last": {"price": round(price, 4), "ts": int(m.get("regularMarketTime") or 0)},
                "change": {"change": round(ch, 4), "change_pct": round(ch / prev * 100, 2) if prev else None},
                "prior_close": {"price": round(prev, 4)},
                "top-status": {"status": "DELAYED"},
            }
        except Exception as e:
            last_err = e
    print("Yahoo", sym, "fehlgeschlagen:", last_err, file=sys.stderr)
    return None

def quotes():
    out = {}
    for cid, sym in SYMS.items():
        q = yahoo(sym)
        if q:
            out[cid] = q
    return out

def mmfi():
    for sym in ("INDEX:MMFI", "INDEX:S5FI", "AMEX:MMFI"):
        try:
            j = get("https://scanner.tradingview.com/symbol?symbol=%s&fields=close&no_404=true" % urllib.request.quote(sym, safe=""))
            v = num(j.get("close"), 1)
            if v is not None and 0 <= v <= 100:
                return v
        except Exception as e:
            print("MMFI", sym, "fehlgeschlagen:", e, file=sys.stderr)
    return None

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
    try:
        qd = quotes()
        if qd:
            data["q"] = qd
            data["qdate"] = now()
            changed = True
    except Exception as e:
        print("Kurse fehlgeschlagen:", e, file=sys.stderr)
    try:
        mv = mmfi()
        if mv is not None:
            data["mmfi"] = mv
            changed = True
    except Exception as e:
        print("MMFI fehlgeschlagen:", e, file=sys.stderr)
    if not changed:
        sys.exit(0)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print("geschrieben:", data)
