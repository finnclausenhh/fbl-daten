#!/usr/bin/env python3
"""Ausfälle aus den Vorberichten der Vereine (Finn 11.12.2026: "Aus den Vorberichten sollten wir News machen, wenn's was
Spannendes zu Ausfällen ist").

Liest die Vorberichte des laufenden Spieltags aus tools/vorberichte.json ganz (bis 8000 Zeichen), sucht Sätze mit einer
Spielerin aus spielerinnen.json und einem Ausfall-, Fraglich- oder Rückkehr-Wort und vergleicht mit ihrem letzten Status.

Ergebnis tools/vorbericht_ausfaelle.json:
  offen     neue Personalinfo (Status weicht ab), daraus muss der nächste Claude-Lauf eine Meldung machen oder sie mit
            Grund verwerfen (engine/lauf_auftrag.md, Schritt "Vorbericht-Ausfälle").
  bekannt   Ausfall steht schon so im Status, nur ein "weiterhin"-Satz wert.
  erledigt  Zu offen gibt es inzwischen eine Meldung (gleiche Spielerin, ab einem Tag vor dem Vorbericht) oder der Lauf hat
            sie in tools/vorbericht_entscheidungen.json verworfen ({"<id>": {"ergebnis": "verworfen: Grund", "zeit": ...}}).
            Diese Datei schreiben nur die Claude-Läufe, das Skript liest sie nur.
  ohne_text Vorberichte, deren Text das Skript nicht lesen kann (z. B. fcbayern.com): der Lauf liest sie per WebFetch.
Schreibt nur Dateien, keine Meldungen. Kein Claude, keine Kosten.
"""
import argparse, json, os, re, sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fbl_fetch as F  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")

RAUS = re.compile(r"\b(fehl(t|en|te|ten)|fällt\b.*\baus|fallen\b.*\baus|ausfall|ausfällt|ausfallen|verletz\w*|kreuzband\w*|"
                  r"muskel\w*|bänder\w*|sehne\w*|\w*bruch\b|gehirnerschütterung|krank\w*|infekt\w*|grippe\w*|"
                  r"nicht zur verfügung|nicht dabei|passen müssen|muss passen|müssen passen|gesperrt|\w*sperre\b|"
                  r"reha\w*|operiert|operation|zwangspause|außer gefecht|nicht im kader|kader nicht|verzichten|individuell\w*|"
                  r"aufbautraining|an (ihrem|ihren) comebacks?)", re.I)
# "arbeitet individuell an ihrem Comeback" heißt: noch nicht dabei (HSV-Vorbericht 20.11.2026)
NOCH_NICHT = re.compile(r"an (ihrem|ihren) comebacks?|individuell\w*|aufbautraining", re.I)
FRAGLICH = re.compile(r"\b(fraglich|angeschlagen|einsatz (ist )?offen|kurzfristig entschieden|entscheidet sich kurzfristig|"
                      r"fragezeichen|wackelt|steht auf der kippe|nicht sicher|abwarten|belastungssteuerung|"
                      r"leicht(e|en)? beschwerden|blessur\w*)", re.I)
ZURUECK = re.compile(r"\b(zurück\b|zurückkehr\w*|rückkehr\w*|comeback|wieder (dabei|fit|im training|einsatzbereit|an bord|"
                     r"zur verfügung|spielberechtigt|eine option|im kader|mit dabei)|steht wieder|einsatzbereit|"
                     r"sperre (ist )?abgesessen|voll(es)? training)", re.I)
NEGIERT = re.compile(r"\b(nicht|kein|keine)\s+(fraglich|verletz\w*|angeschlagen)", re.I)


def jetzt():
    return datetime.now(TZ)


def saetze(text):
    text = re.sub(r"\s+", " ", text or "")
    return [s.strip() for s in re.split(r"(?<=[.!?“\"])\s+(?=[A-ZÄÖÜ„\"])", text) if len(s.strip()) > 20]


GEWOEHNLICH = {"voll", "grund", "klein", "lang", "wolf", "kraft", "hahn", "fuchs", "jung", "alt", "neu", "frei", "weiss", "schwarz",
               "braun", "stark", "rose", "winter", "sommer", "berg", "busch", "keller", "koch", "meyer", "becker", "wagner",
               "baum", "stein", "vogel", "fischer", "kaiser", "konig", "graf", "huber", "lange", "ende", "mai", "weber"}


def namen_index(spielerinnen):
    """Voller Name immer; Nachname allein nur, wenn er im Kader eindeutig ist und mindestens 4 Zeichen hat."""
    nach = {}
    for p in spielerinnen:
        nn = p["n"].split()[-1]
        nach.setdefault(F.norm(nn).strip(), []).append(p)
    return nach


def finde(satz, spielerinnen, nach, k_verein):
    t = " " + F.norm(satz) + " "
    out = []
    for p in spielerinnen:
        if " " + F.norm(p["n"]).strip() + " " in t:
            out.append(p)
    for nn, ps in nach.items():
        if len(nn) < 4 or " " + nn + " " not in t:
            continue
        # Nachname allein nur für den eigenen Verein, groß geschrieben und kein gewöhnliches Wort
        # (Test Spieltag 10: "voll im Training" traf Charlotte Voll, "auf Grund von" traf Emilia Grund)
        if nn in GEWOEHNLICH:
            continue
        eigene = [p for p in ps if p["k"] == k_verein]
        kandid = eigene if len(eigene) == 1 else []
        for p in kandid:
            if not re.search(r"(?<![\wÄÖÜäöüß])" + re.escape(p["n"].split()[-1]) + r"(?![\wäöüß])", satz):
                continue
            if p not in out:
                out.append(p)
    return out


def art(satz):
    r, f, z = bool(RAUS.search(satz)), bool(FRAGLICH.search(satz)), bool(ZURUECK.search(satz))
    if NEGIERT.search(satz):
        f = False
    if NOCH_NICHT.search(satz):
        z = False
    if z and not r and not f:
        return "zurueck"
    if f:
        return "fraglich"
    if r and not z:
        return "raus"
    if r and z:
        return "unklar"   # etwa "nach Verletzung wieder dabei": der Lauf entscheidet
    return None


def letzter_status(p):
    v = p.get("verlauf") or []
    return (v[-1] if v else {}) or {}


def neu_gegenueber(a, st):
    alt = st.get("status") or "fit"
    if a == "unklar":
        return True
    if a == "raus":
        return alt not in ("raus",)
    if a == "fraglich":
        return alt not in ("fraglich",)
    if a == "zurueck":
        return alt in ("raus", "fraglich")
    return False


def lange_raus(st):
    g = (st.get("grund") or "") + " " + (st.get("rueckkehr") or "")
    return bool(re.search(r"kreuzband|achilles|langfristig|monate|saisonaus", g, re.I))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--md", help="nur zum Testen: anderer Spieltag, schreibt nach /tmp")
    a = ap.parse_args()
    pv = os.path.join(a.repo, "tools/vorberichte.json")
    po = os.path.join(a.repo, "tools/vorbericht_ausfaelle.json")
    vb = json.load(open(pv, encoding="utf-8"))
    sp = json.load(open(os.path.join(a.repo, "spielerinnen.json"), encoding="utf-8"))["spielerinnen"]
    news = json.load(open(os.path.join(a.repo, "news.json"), encoding="utf-8"))["meldungen"]
    alt = json.load(open(po, encoding="utf-8")) if os.path.exists(po) else {}
    nach = namen_index(sp)
    nun = jetzt()

    md = a.md or max(vb.get("spieltage", {}), key=int, default=None)
    if a.md:
        po, alt = "/tmp/vorbericht_ausfaelle_test.json", {}
    if not md:
        print("kein Spieltag"); return
    if alt.get("md") != md:
        alt = {"md": md}
    texte = alt.get("texte", {})          # url -> Text (einmal lesen reicht, Vorberichte ändern sich selten)
    pe = os.path.join(a.repo, "tools/vorbericht_entscheidungen.json")
    entscheidungen = json.load(open(pe, encoding="utf-8")) if os.path.exists(pe) else {}

    offen, bekannt, erledigt, ohne_text = [], [], [], []
    for k, e in vb["spieltage"][md].items():
        url = e["url"]
        leer = alt.get("leer_versuch", {})
        if url not in texte or (not texte[url] and leer.get(url, "") < (nun - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M")):
            leer[url] = nun.strftime("%Y-%m-%dT%H:%M")
            alt["leer_versuch"] = leer
            try:
                texte[url] = F.auszug(url, 8000) or ""
            except Exception as ex:  # noqa: BLE001
                print(f"WARN {k}: {ex}", file=sys.stderr)
                texte[url] = ""
        text = texte[url]
        if len(text) < 200:
            ohne_text.append({"verein": k, "titel": e["titel"], "url": url, "zeit": e.get("zeit")})
            continue
        gesehen = set()
        for s in saetze(text):
            a_ = art(s)
            if not a_:
                continue
            for p in finde(s, sp, nach, k):
                key = f"{p['k']}-{F.norm(p['n'].split()[-1]).strip().replace(' ', '')}-md{md}"
                if key in gesehen:
                    continue
                gesehen.add(key)
                st = letzter_status(p)
                item = {"id": key, "spielerin": p["n"], "pid": p["id"], "verein": p["verein"], "k": p["k"], "pos": p.get("pos"),
                        "art": a_, "satz": s[:400], "status_bisher": st.get("status") or "fit",
                        "grund_bisher": st.get("grund", ""), "status_stand": st.get("stand", ""),
                        "prognose": (p.get("prognose") or {}).get("st"),
                        "quelle": {"name": f"Vorbericht {e.get('titel', '')[:80]}", "url": url}, "vorbericht_zeit": e.get("zeit"),
                        "vorbericht_verein": k}
                von = (datetime.fromisoformat(e["zeit"]) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M") if e.get("zeit") else "0"
                gemeldet = next((m["id"] for m in news if m.get("spielerin") == p["n"] and m.get("zeit", "") >= von
                                 and not m["id"].startswith(("pk-", "moment-"))), None)
                if gemeldet or key in entscheidungen:
                    item["ergebnis"] = f"meldung {gemeldet}" if gemeldet else entscheidungen[key].get("ergebnis")
                    erledigt.append(item)
                elif neu_gegenueber(a_, st) and not (a_ == "raus" and st.get("status") == "raus" and lange_raus(st)):
                    offen.append(item)
                else:
                    bekannt.append(item)

    out = {"_hinweis": __doc__.strip().splitlines()[0], "stand": nun.strftime("%Y-%m-%dT%H:%M"), "md": md,
           "offen": offen, "bekannt": bekannt, "erledigt": erledigt, "ohne_text": ohne_text,
           "texte": texte, "leer_versuch": alt.get("leer_versuch", {})}
    json.dump(out, open(po, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"Spieltag {md}: {len(offen)} offen, {len(bekannt)} bekannt, {len(erledigt)} erledigt, {len(ohne_text)} ohne Text")
    for i in offen:
        print(f"  OFFEN {i['spielerin']} ({i['k']}): {i['art']} (bisher {i['status_bisher']}) | {i['satz'][:160]}")


if __name__ == "__main__":
    main()
