#!/usr/bin/env python3
"""Holt Fear & Greed und Put/Call von CNN und schreibt data/stimmung.json.
Läuft in GitHub Actions. Bei Fehlern bleibt die alte Datei unverändert."""
import json, sys, urllib.request, datetime, os

URL = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "stimmung.json")

def fetch():
    req = urllib.request.Request(URL, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
        "Accept": "application/json",
        "Origin": "https://www.cnn.com",
        "Referer": "https://www.cnn.com/markets/fear-and-greed",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def num(x, d=2):
    try:
        return round(float(x), d)
    except (TypeError, ValueError):
        return None

def build(j):
    fg = j.get("fear_and_greed", {})
    pc = j.get("put_call_options", {})
    pcd = pc.get("data") or []
    last = pcd[-1] if pcd else {}
    return {
        "date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "fg": num(fg.get("score"), 0),
        "fg_rating": fg.get("rating"),
        "fg_prev": num(fg.get("previous_close"), 0),
        "fg_week": num(fg.get("previous_1_week"), 0),
        "fg_month": num(fg.get("previous_1_month"), 0),
        "pc": num(last.get("y"), 2),
        "pc_rating": pc.get("rating"),
    }

if __name__ == "__main__":
    try:
        d = build(fetch())
        if d["fg"] is None:
            raise ValueError("kein Fear-&-Greed-Wert")
    except Exception as e:
        print("Abruf fehlgeschlagen:", e, file=sys.stderr)
        sys.exit(0)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    print("geschrieben:", d)
