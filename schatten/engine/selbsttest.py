#!/usr/bin/env python3
"""Selbsttest zu Beginn von Schritt 1 des Laufauftrags (lauf_auftrag.md).

Aufruf (im Ordner fbl): python3 engine/selbsttest.py
Prueft, ob alle Dateien da sind, JSON und CSV lesbar sind und die Skripte ohne Syntaxfehler laden.
Letzte Ausgabezeile: {"ok": true|false, "fehlt": [...], "defekt": [...]}. Exit-Code 0 nur bei ok.
"""
import csv, json, os, sys

HIER = os.path.dirname(os.path.abspath(__file__))
WURZEL = os.path.dirname(HIER)
JSON = ["news.json", "fotos.json", "spielplan.json", "spielerinnen.json", "engine/standards.json", "engine/vereinsquellen.json",
        "engine/state.json", "engine/spielplan_cache.json", "engine/prognose_anpassungen.json", "engine/termine.json",
        "engine/stars.json", "engine/rueckkehr.json", "engine/inside_cache.json"]
CSV = ["engine/kader.csv", "engine/spielerstatus.csv"]
PY = ["engine/fbl_fetch.py", "engine/vereinsquellen.py", "engine/aufstellung_bau.py", "engine/standard_check.py",
      "engine/spielplan_bau.py", "engine/pokal_bau.py", "engine/spielerinnen_bau.py", "engine/status_check.py"]
SONST = ["index.html"]


def main():
    fehlt, defekt = [], []
    for rel in JSON + CSV + PY + SONST:
        pfad = os.path.join(WURZEL, rel)
        if not os.path.isfile(pfad) or os.path.getsize(pfad) == 0:
            fehlt.append(rel)
            continue
        try:
            if rel in JSON:
                json.load(open(pfad, encoding="utf-8"))
            elif rel in CSV:
                if not list(csv.DictReader(open(pfad, encoding="utf-8"))):
                    raise ValueError("leer")
            elif rel in PY:
                compile(open(pfad, encoding="utf-8").read(), pfad, "exec")
        except Exception as e:  # noqa: BLE001
            defekt.append(f"{rel}: {type(e).__name__}")
    print(json.dumps({"ok": not fehlt and not defekt, "fehlt": fehlt, "defekt": defekt}, ensure_ascii=False))
    sys.exit(1 if fehlt or defekt else 0)


if __name__ == "__main__":
    main()
