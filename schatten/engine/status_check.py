#!/usr/bin/env python3
"""Status-Abfrage: beendet veraltete Ausfälle (Finn, 01.11.2026).

Steht eine Spielerin in engine/spielerstatus.csv zuletzt als "raus" oder "fraglich" und stand sie nach diesem
Eintrag im Spieltagskader (Startelf, eingewechselt oder Bank, Liga, Pokal oder Europapokal laut spielerinnen.json), hängt das
Skript eine Zeile mit status "zurueck" an. So zeigen Prognose, Profil, Suche und Status-Verlauf keine alten
Ausfälle mehr. Sperren bleiben unberührt (die verfallen nach Spieltagen in spielerinnen_bau.py).

Aufruf (im Ordner fbl):
  python3 engine/status_check.py --status engine/spielerstatus.csv --spielerinnen spielerinnen.json
Letzte Zeile: JSON-Zusammenfassung {"angehaengt": n, "namen": [...]}.
"""
import argparse, csv, json

FELDER = ["name", "verein", "pos", "status", "grund", "rueckkehr", "quelle", "quelle_url", "stand"]
WB = {"Pokal": "DFB-Pokal", "CL": "Champions League", "UWCL": "Champions League"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", default="engine/spielerstatus.csv")
    ap.add_argument("--spielerinnen", default="spielerinnen.json")
    a = ap.parse_args()

    zeilen = list(csv.DictReader(open(a.status, encoding="utf-8")))
    letzte = {}
    for r in zeilen:
        n = (r.get("name") or "").strip()
        if n and n != "name" and (r.get("stand") or "").strip() >= letzte.get(n, {}).get("stand", ""):
            letzte[n] = {k: (r.get(k) or "").strip() for k in FELDER}

    sp = json.load(open(a.spielerinnen, encoding="utf-8"))
    profile = {x["n"]: x for x in sp.get("spielerinnen", [])}

    neu = []
    for n, r in letzte.items():
        if r["status"] not in ("raus", "fraglich") or n not in profile:
            continue
        p = profile[n]
        einsaetze = []
        for z in p.get("spiele", []):
            if z.get("art") in ("S", "E", "B") and z.get("datum"):
                einsaetze.append((z["datum"][:10], f"Liga, {z.get('md')}. Spieltag gegen {z.get('gegner')}", z.get("art")))
        for q in p.get("pokal", []):
            if q.get("art") in ("S", "E", "B") and q.get("datum"):
                einsaetze.append((q["datum"][:10], f"{WB.get(q.get('wb'), q.get('wb') or 'Pokal')} gegen {q.get('gegner')}", q.get("art")))
        spaeter = sorted(e for e in einsaetze if e[0] > r["stand"][:10])
        if not spaeter:
            continue
        d, spiel, art = spaeter[0]
        tt = f"{int(d[8:10])}.{int(d[5:7])}."
        neu.append({"name": n, "verein": r["verein"], "pos": r["pos"], "status": "zurueck",
                    "grund": f"Wieder im Kader: {spiel} ({tt}), auf der Bank ohne Einsatz" if art == "B" else f"Wieder im Einsatz: {spiel} ({tt}), {'Startelf' if art == 'S' else 'eingewechselt'}",
                    "rueckkehr": "", "quelle": "Spielbericht", "quelle_url": "", "stand": d})

    if neu:
        with open(a.status, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FELDER)
            for r in neu:
                w.writerow(r)
    print(json.dumps({"angehaengt": len(neu), "namen": [r["name"] for r in neu]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
