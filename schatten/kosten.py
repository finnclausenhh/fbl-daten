#!/usr/bin/env python3
"""Schattenlauf: Kosten und Ergebnis eines Laufs festhalten.

Aufruf: python3 kosten.py /pfad/ergebnis.json
ergebnis.json ist die Ausgabe von `claude -p ... --output-format json` (Felder total_cost_usd, num_turns, duration_ms, result).
Schreibt eine Zeile nach verlauf.jsonl (Kosten plus Kurzfassung aus bericht.json) und eine Zusammenfassung für GitHub.
"""
import json, os, sys
from datetime import datetime
from zoneinfo import ZoneInfo

HIER = os.path.dirname(os.path.abspath(__file__))


def lade(pfad):
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        return {"_fehler": repr(e)}


def main():
    erg = lade(sys.argv[1]) if len(sys.argv) > 1 else {}
    if isinstance(erg, list):                      # stream-json oder mehrere Ergebnisse: das letzte Ergebnis zählt
        erg = next((x for x in reversed(erg) if isinstance(x, dict) and x.get("type") == "result"), erg[-1] if erg else {})
    ber = lade(os.path.join(HIER, "bericht.json"))
    jetzt = datetime.now(ZoneInfo("Europe/Berlin")).strftime("%Y-%m-%dT%H:%M")
    zeile = {
        "zeit": jetzt,
        "kosten_usd": round(float(erg.get("total_cost_usd") or 0), 4),
        "turns": erg.get("num_turns"),
        "dauer_s": round((erg.get("duration_ms") or 0) / 1000),
        "fehler_lauf": bool(erg.get("is_error")) or "_fehler" in erg,
        "bericht_von": ber.get("zeit"),
        "bericht_da": "zeit" in ber,
        "nichts_neu": ber.get("nichts_neu"),
        "kandidaten": ber.get("kandidaten"),
        "neue_meldungen": [m.get("headline") for m in ber.get("neue_meldungen") or [] if isinstance(m, dict)],
        "ergaenzt": len(ber.get("ergaenzt") or []),
        "fehler": ber.get("fehler") or ([erg.get("_fehler")] if "_fehler" in erg else []),
        "ende": (erg.get("result") or "")[-300:] if erg.get("is_error") else "",
    }
    with open(os.path.join(HIER, "verlauf.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(zeile, ensure_ascii=False) + "\n")
    gesamt, n = 0.0, 0
    with open(os.path.join(HIER, "verlauf.jsonl"), encoding="utf-8") as f:
        for z in f:
            try:
                gesamt += json.loads(z).get("kosten_usd") or 0
                n += 1
            except Exception:
                pass
    text = "Schattenlauf %s: %.2f USD, %s Schritte, %s s, %d neue Meldungen. Bisher %d Läufe, %.2f USD gesamt." % (
        jetzt, zeile["kosten_usd"], zeile["turns"], zeile["dauer_s"], len(zeile["neue_meldungen"]), n, gesamt)
    print(text)
    s = os.environ.get("GITHUB_STEP_SUMMARY")
    if s:
        with open(s, "a", encoding="utf-8") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
