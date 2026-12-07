#!/usr/bin/env python3
"""Gleicht offizielle Aufstellungen mit den Standardschuetzinnen aus engine/standards.json ab.

Aufruf: python3 engine/standard_check.py aufstellungen_neu.json engine/standards.json
Ausgabe (eine JSON-Zeile): Liste "wechsel" mit Verein, Art, wer fehlt, ob sie auf der Bank sitzt,
und wer laut Hierarchie uebernimmt. Leere Liste: nichts zu melden.
"""
import json, sys, unicodedata

KZ = {"FC Bayern": "FCB", "VfL Wolfsburg": "WOB", "Eintracht Frankfurt": "SGE", "Bayer Leverkusen": "B04", "1. FC Köln": "KOE",
      "RB Leipzig": "RBL", "Werder Bremen": "SVW", "SC Freiburg": "SCF", "Union Berlin": "FCU", "VfB Stuttgart": "VFB",
      "TSG Hoffenheim": "TSG", "Hamburger SV": "HSV", "1. FC Nürnberg": "FCN", "Mainz 05": "M05"}
ART = {"ecken": "Ecken", "freistoesse": "Freistöße", "elfmeter": "Elfmeter"}


def key(n):
    return unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower().split()[-1]


def main():
    auf = json.load(open(sys.argv[1], encoding="utf-8"))
    std = json.load(open(sys.argv[2], encoding="utf-8"))["vereine"]
    out = []
    for m in auf:
        a = m.get("aufstellung") or {}
        k = KZ.get(m.get("verein"))
        if not k or k not in std:
            continue
        elf = {key(x["n"]) for x in a.get("startelf", [])}
        bank = {key(x["n"]) for x in a.get("bank", [])}
        for art, namen in std[k].items():
            if not namen:
                continue
            erste = namen[0]
            if key(erste) in elf:
                continue
            nach = next((n for n in namen[1:] if key(n) in elf), None)
            out.append(dict(verein=m["verein"], k=k, gegner=a.get("gegner"), art=ART.get(art, art), fehlt=erste,
                            auf_bank=key(erste) in bank, uebernimmt=nach, meldung_id=m.get("id")))
    print(json.dumps({"wechsel": out}, ensure_ascii=False))


if __name__ == "__main__":
    main()
