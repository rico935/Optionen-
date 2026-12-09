#!/usr/bin/env python3
"""Holt Fear & Greed und Put/Call von CNN, den Bitcoin-Kurs, Marktkurse (Yahoo Finance) und MMFI (TradingView) und schreibt data/stimmung.json.
Läuft in GitHub Actions. Bei Fehlern bleiben die alten Werte erhalten."""
import json, sys, urllib.request, datetime, os, time, csv, io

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
            time.sleep(1.5)
    print("Yahoo", sym, "fehlgeschlagen:", last_err, file=sys.stderr)
    return None

# TradingView-Symbole (eine einzige Sammelabfrage, kaum Sperren)
TV = {
    "416904@CBOE": "SP:SPX", "320227571@SMART": "NASDAQ:QQQ", "9579970@SMART": "AMEX:IWM",
    "13455763@CBOE": "CBOE:VIX", "105068053@CBOE": "CBOE:VVIX", "825711@EUREX": "XETR:DAX",
    "51529211@SMART": "AMEX:GLD", "39039301@SMART": "AMEX:SLV", "418893644@SMART": "AMEX:USO",
    "319355766@SMART": "AMEX:UUP", "416921@CBOE": "TVC:US10Y", "73128548@SMART": "AMEX:DIA",
    "4356500@EUREX": "TVC:SX5E", "677037673@SMART": "NASDAQ:IBIT",
    "322592334@CBOE": "CBOE:VIX9D", "47511905@CBOE": "CBOE:VIX3M",
}

def post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
        "User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json",
        "Origin": "https://www.tradingview.com", "Referer": "https://www.tradingview.com/"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def tv_scan(extra=()):
    """Gibt {tv-symbol: (kurs, abs-änderung)} zurück."""
    tick = list(TV.values()) + list(extra)
    j = post("https://scanner.tradingview.com/global/scan",
             {"symbols": {"tickers": tick}, "columns": ["close", "change_abs", "change"]})
    out = {}
    for row in j.get("data", []):
        d = row.get("d") or []
        if len(d) >= 2 and d[0] is not None:
            out[row["s"]] = (float(d[0]), float(d[1] or 0))
    return out

def mkq(price, ch, ts=0, tnx=False):
    if tnx and price < 20:
        price, ch = price * 10, ch * 10
    prev = price - ch
    return {
        "last": {"price": round(price, 4), "ts": ts},
        "change": {"change": round(ch, 4), "change_pct": round(ch / prev * 100, 2) if prev else None},
        "prior_close": {"price": round(prev, 4)},
        "top-status": {"status": "DELAYED"},
    }

STQ = {"416904@CBOE": "^spx", "320227571@SMART": "qqq.us", "9579970@SMART": "iwm.us",
       "13455763@CBOE": "^vix", "825711@EUREX": "^dax", "51529211@SMART": "gld.us",
       "39039301@SMART": "slv.us", "418893644@SMART": "uso.us", "319355766@SMART": "uup.us",
       "73128548@SMART": "dia.us", "677037673@SMART": "ibit.us"}

def stooq(sym):
    req = urllib.request.Request("https://stooq.com/q/d/l/?s=%s&i=d" % urllib.request.quote(sym, safe="^."), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        rows = list(csv.DictReader(io.StringIO(r.read().decode("utf-8", "replace"))))
    rows = [x for x in rows if x.get("Close") not in (None, "", "null")]
    if len(rows) < 2:
        raise ValueError("keine Daten")
    return mkq(float(rows[-1]["Close"]), float(rows[-1]["Close"]) - float(rows[-2]["Close"]))


import re

def tv_search(text, kinds=("index", "indices")):
    """Fragt TradingView nach dem echten Symbolnamen, z. B. MMFI -> INDEX:MMFI."""
    url = "https://symbol-search.tradingview.com/symbol_search/v3/?text=%s&hl=0&lang=en&domain=production" % urllib.request.quote(text)
    j = get(url, {"Origin": "https://www.tradingview.com", "Referer": "https://www.tradingview.com/"})
    out = []
    for r in j.get("symbols", []):
        sym = re.sub("<[^>]+>", "", r.get("symbol", ""))
        if sym.upper() != text.upper():
            continue
        ex = r.get("prefix") or r.get("exchange") or ""
        out.append("%s:%s" % (ex, sym))
    return out

def tv_scan_any(tickers, cols=("close", "change_abs")):
    """Probiert mehrere TradingView-Märkte durch, gibt {ticker: [werte]} zurück."""
    res = {}
    for market in ("global", "america", "cfd", "forex"):
        try:
            j = post("https://scanner.tradingview.com/%s/scan" % market,
                     {"symbols": {"tickers": list(tickers)}, "columns": list(cols)})
        except Exception as e:
            print("TradingView", market, "fehlgeschlagen:", e, file=sys.stderr)
            continue
        for row in j.get("data", []):
            d = row.get("d") or []
            if d and d[0] is not None and row["s"] not in res:
                res[row["s"]] = d
        if len(res) >= len(tickers):
            break
    return res

def find_tv(names):
    """names: {schlüssel: suchbegriff} -> {schlüssel: (kurs, abs-änderung)}"""
    out = {}
    for key, name in names.items():
        cands = []
        try:
            cands = tv_search(name)
        except Exception as e:
            print("TradingView-Suche", name, "fehlgeschlagen:", e, file=sys.stderr)
        cands += ["CBOE:" + name, "TVC:" + name, "INDEX:" + name, "SP:" + name]
        seen = []
        for c in cands:
            if c not in seen:
                seen.append(c)
        got = tv_scan_any(seen)
        for c in seen:
            if c in got:
                d = got[c]
                out[key] = (float(d[0]), float(d[1] or 0) if len(d) > 1 else 0.0)
                print("TradingView", name, "=", c, d)
                break
        else:
            print("TradingView", name, "nicht gefunden, versucht:", seen, file=sys.stderr)
    return out


CBOE = {"105068053@CBOE": "VVIX", "322592334@CBOE": "VIX9D", "47511905@CBOE": "VIX3M", "13455763@CBOE": "VIX"}

def cboe(name):
    """Offizielle, verzögerte CBOE-Daten (Schnellabfrage, sonst Tages-CSV)."""
    try:
        d = get("https://cdn.cboe.com/api/global/delayed_quotes/quotes/_%s.json" % name)["data"]
        pr, ch = float(d["current_price"]), float(d.get("price_change") or 0)
        if pr > 0:
            return mkq(pr, ch)
    except Exception as e:
        print("CBOE", name, "Schnellabfrage fehlgeschlagen:", e, file=sys.stderr)
    req = urllib.request.Request("https://cdn.cboe.com/api/global/us_indices/daily_prices/%s_History.csv" % name, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        rows = [x for x in csv.reader(io.StringIO(r.read().decode("utf-8", "replace"))) if x]
    vals = []
    for x in rows[1:]:
        try:
            vals.append(float(x[-1]))
        except ValueError:
            pass
    if len(vals) < 2:
        raise ValueError("keine Daten")
    return mkq(vals[-1], vals[-1] - vals[-2])

def quotes():
    out = {}
    # 1) TradingView, eine Abfrage für alles
    try:
        t = tv_scan()
        for cid, sym in TV.items():
            if sym in t:
                out[cid] = mkq(t[sym][0], t[sym][1], tnx=(cid == "416921@CBOE"))
        print("TradingView-Kurse:", len(out), "von", len(TV))
    except Exception as e:
        print("TradingView-Kurse fehlgeschlagen:", e, file=sys.stderr)
    # 1b) Fehlende Symbole bei TradingView suchen
    miss = {cid: TV[cid].split(":")[1] for cid in TV if cid not in out}
    if miss:
        try:
            f = find_tv({cid: n for cid, n in miss.items()})
            for cid, (pr, ch) in f.items():
                out[cid] = mkq(pr, ch)
        except Exception as e:
            print("TradingView-Suche fehlgeschlagen:", e, file=sys.stderr)
    # 1c) CBOE selbst für die Volatilitäts-Indizes
    for cid, name in CBOE.items():
        if cid in out:
            continue
        try:
            out[cid] = cboe(name)
            print("CBOE", name, "ok")
        except Exception as e:
            print("CBOE", name, "fehlgeschlagen:", e, file=sys.stderr)
    # 2) Stooq für Fehlendes
    for cid, sym in STQ.items():
        if cid in out:
            continue
        try:
            out[cid] = stooq(sym)
        except Exception as e:
            print("Stooq", sym, "fehlgeschlagen:", e, file=sys.stderr)
    # 3) Yahoo nur für den Rest
    for cid, sym in SYMS.items():
        if cid in out:
            continue
        q = yahoo(sym)
        if q:
            out[cid] = q
    return out

def mmfi():
    try:
        f = find_tv({"mmfi": "MMFI"})
        if "mmfi" in f and 0 <= f["mmfi"][0] <= 100:
            return round(f["mmfi"][0], 1)
    except Exception as e:
        print("MMFI fehlgeschlagen:", e, file=sys.stderr)
    # Ersatz: eoddata-Seite
    try:
        req = urllib.request.Request("https://eoddata.com/stockquote/INDEX/MMFI.htm", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            html = r.read().decode("utf-8", "replace")
        txt = re.sub(r"<[^>]+>", " ", html)
        m = re.search(r"Close[^0-9\-]{0,40}(\d{1,3}\.\d{1,2})", txt)
        if m and 0 <= float(m.group(1)) <= 100:
            return round(float(m.group(1)), 1)
    except Exception as e:
        print("MMFI eoddata fehlgeschlagen:", e, file=sys.stderr)
    return None


def mmfi_hist():
    """Letzte Tagesschlusskurse des MMFI von eoddata -> {YYYY-MM-DD: wert}"""
    req = urllib.request.Request("https://eoddata.com/stockquote/INDEX/MMFI.htm", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        txt = re.sub(r"<[^>]+>", " ", r.read().decode("utf-8", "replace"))
    out = {}
    for m in re.finditer(r"(\d{1,2} [A-Z][a-z]{2} \d{2})\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", txt):
        try:
            d = datetime.datetime.strptime(m.group(1), "%d %b %y").strftime("%Y-%m-%d")
            op, cl = float(m.group(2)), float(m.group(5))
        except ValueError:
            continue
        if op > 0 and 0 < cl <= 100:
            out[d] = round(cl, 2)
    return out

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
        hist = {r[0]: r[1] for r in data.get("mmfi_hist", [])}
        try:
            hist.update(mmfi_hist())
        except Exception as e:
            print("MMFI-Verlauf fehlgeschlagen:", e, file=sys.stderr)
        if mv is not None:
            data["mmfi"] = mv
            hist[datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")] = mv
            changed = True
        if hist:
            data["mmfi_hist"] = [[d, hist[d]] for d in sorted(hist)][-250:]
    except Exception as e:
        print("MMFI fehlgeschlagen:", e, file=sys.stderr)
    if not changed:
        sys.exit(0)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print("geschrieben:", data)
