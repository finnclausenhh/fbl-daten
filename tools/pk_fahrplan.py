"""PK-Fahrplan vor dem Spieltag (Finn 13.11.2026).

Jeden Freitag vor einem Liga-Spieltag eine News: welche Vereine vor dem Spiel eine Pressekonferenz geben,
wann, wo man sie sieht, und dass bis zur offiziellen Aufstellung noch Last-Minute-Updates kommen können.

Quellen der Angaben:
  - tools/pk_termine.json: bestätigte Termine je Spieltag (von Claude-Läufen oder von Hand eingetragen),
    z. B. {"10": {"FCB": {"wann": "Fr 13.11., 12:00", "wer": "José Barcala", "quelle": "FC Bayern"}}}
  - GEWOHNHEIT unten: was die Vereine bisher regelmäßig machen (Stand 13.11.2026, geprüft an EintrachtTV,
    FC Bayern TV, vfl-wolfsburg.de). Für alle anderen gibt es keine feste Vorab-PK, Personal kommt im Vorbericht.
Regeln:
  - Nur eine Meldung je Spieltag (id pk-mdNN). Läuft nur, wenn der erste Anstoß des nächsten Spieltags
    in den nächsten 4 Tagen liegt (Freitagsspiel am selben Abend zählt mit).
  - Keine erfundenen Uhrzeiten: ohne Eintrag in pk_termine.json steht "Uhrzeit gibt der Verein kurzfristig bekannt".
Erweiterung 13.11.2026 (Finn): Die News zeigt auch, wann welcher Verein seinen Vorbericht bringt, mit Link,
sobald er da ist (tools/vorberichte.json, gefüllt von tools/vorberichte.py), sonst die gelernte Gewohnheit.
Die News wird nicht angeheftet und behält ihre erste Zeit, damit der Feed chronologisch bleibt; der Workflow
frischt sie Freitag bis Montag alle 3 Stunden auf (--auffrischen), wenn neue Vorberichte gefunden wurden.
Erweiterung 21.11.2026 (Finn: "Lesen ist langweilig"): Die Meldung trägt zusätzlich das Feld "fahrplan" mit einem
Eintrag je Verein (Vorbericht da oder "erwartet bis" aus dem Verlauf, Vereinsseite, PK), daraus zeichnet der Ticker
die Fahrplan-Ansicht (ein Kasten je Verein, sortiert nach Dringlichkeit). fahrplan.pin_bis = erster Anpfiff des
Spieltags: bis dahin heftet der Ticker die News oben an. Text und Quellen bleiben für ältere App-Versionen erhalten.
Die News behält ihre erste Zeit auch dann, wenn sie zwischendurch aus news.json verschwindet (pk_news_zeit in
tools/vorberichte.json); der Workflow baut sie nach jedem fremden Push auf news.json sofort wieder ein.
Aufruf: python3 tools/pk_fahrplan.py --repo . [--jetzt 2026-11-13T09:00] [--neu] [--auffrischen]
"""
import argparse
import json
import re
import os
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    BERLIN = ZoneInfo("Europe/Berlin")
except Exception:  # pragma: no cover
    BERLIN = timezone(timedelta(hours=1))

WT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

# Gewohnheit: "immer" = vor jedem Pflichtspiel, "top" = vor Topspielen (Gegner unter den ersten 4) und Europapokal
GEWOHNHEIT = {
    "FCB": {"art": "immer", "wer": "Trainer José Barcala", "wo": "FC Bayern TV, Aussagen meist auch auf fcbayern.com",
            "quelle": ("FC Bayern Frauen", "https://fcbayern.com/frauen/de")},
    "WOB": {"art": "top", "wer": "Trainer Stephan Lerch", "wo": "Zusammenfassung auf vfl-wolfsburg.de",
            "quelle": ("VfL Wolfsburg", "https://www.vfl-wolfsburg.de/")},
    "SGE": {"art": "top", "wer": "Trainer Niko Arnautis mit einer Spielerin", "wo": "live auf EintrachtTV",
            "quelle": ("EintrachtTV", "https://tv.eintracht.de/")},
}


# Wohin der Kasten führt, solange der Vorbericht fehlt (News-Bereich der Frauen auf der Vereinsseite)
VEREINSSEITE = {"FCB": "https://fcbayern.com/frauen/de", "WOB": "https://www.vfl-wolfsburg.de/", "SGE": "https://frauen.eintracht.de/",
                "B04": "https://www.bayer04.de/", "KOE": "https://fc.de/", "RBL": "https://rbleipzig.com/", "SVW": "https://www.werder.de/",
                "SCF": "https://www.scfreiburg.com/", "FCU": "https://www.fc-union-berlin.de/", "VFB": "https://www.vfb.de/",
                "TSG": "https://www.tsg-hoffenheim.de/", "HSV": "https://www.hsv.de/", "FCN": "https://www.fcn.de/", "M05": "https://www.mainz05.de/"}


def erwartet_bis(verlauf, anstoss, md):
    """Spätester bisheriger Zeitpunkt aus dem Verlauf: kleinster Abstand in Tagen (ohne den Spieltag selbst und ohne
    den laufenden Spieltag), dazu die späteste Uhrzeit an solchen Tagen, auf die Viertelstunde gerundet.
    Ohne Uhrzeit im Verlauf nur der Tag. Rückgabe {"bis": "2026-11-20T14:30", "uhr": True} oder {"bis": "2026-11-20", "uhr": False}."""
    vs = [v for v in verlauf or [] if v.get("md") != md and (v.get("tage_vorher") or 0) >= 1]
    if not vs:
        return None
    t = min(v["tage_vorher"] for v in vs)
    tag = anstoss.date() - timedelta(days=t)
    uhren = sorted(v["uhr"] for v in vs if v["tage_vorher"] == t and v.get("uhr"))
    if not uhren:
        return {"bis": tag.isoformat(), "uhr": False}
    h, mi = map(int, uhren[-1].split(":"))
    mi = int(round(mi / 15.0)) * 15
    if mi == 60:
        h, mi = h + 1, 0
    if h > 23:
        h, mi = 23, 45
    return {"bis": f"{tag.isoformat()}T{h:02d}:{mi:02d}", "uhr": True}


def tag_vorher(anstoss):
    d = anstoss.date() - timedelta(days=1)
    return f"{WT[d.weekday()]} {d.day}.{d.month}."


def zeit_txt(anstoss):
    return f"{WT[anstoss.weekday()]} {anstoss.day}.{anstoss.month}., {anstoss:%H:%M} Uhr"


def tabelle_top4(sp):
    """Erste 4 nach Punkten und Tordifferenz aus den beendeten Partien in spielplan.json."""
    t = {}
    for st in sp.get("spieltage", []):
        for p in st.get("partien", []):
            e = p.get("ergebnis")
            if isinstance(e, str):
                e = e.split(":")
            if p.get("status") != "beendet" or not e or len(e) < 2:
                continue
            try:
                a, b = int(e[0]), int(e[1])
            except (TypeError, ValueError):
                continue
            for k, tp, tm in ((p["heim_k"], a, b), (p["gast_k"], b, a)):
                r = t.setdefault(k, [0, 0])
                r[0] += 3 if tp > tm else 1 if tp == tm else 0
                r[1] += tp - tm
    return {k for k, _ in sorted(t.items(), key=lambda x: (-x[1][0], -x[1][1]))[:4]}


def vb_zeit(z):
    if not z:
        return "online"
    d = datetime.fromisoformat(z)
    return f"seit {WT[d.weekday()]} {d.day}.{d.month}." + ("" if z.endswith("T00:00") else f", {d:%H:%M} Uhr")


def aus_news(news, name, an, jetzt):
    """Finn 11.12.2026: Der Fahrplan zeigte "0 von 14 Vorberichten" und "Bayern-PK noch nicht terminiert", obwohl im Feed schon
    die Oberdorf-Meldung aus der Bayern-PK stand. Eigene Meldungen mit Tag VORBERICHT (Vorbericht, Pressekonferenz,
    Trainerstimme vor dem Spiel) zählen jetzt als Beleg: höchstens 4 Tage vor Anstoß und vor dem Anstoß erschienen."""
    von = (an - timedelta(days=4)).strftime("%Y-%m-%dT%H:%M")
    bis = min(an, jetzt).strftime("%Y-%m-%dT%H:%M")
    treffer = [m for m in news.get("meldungen", [])
               if m.get("verein") == name and "VORBERICHT" in (m.get("tags") or [])
               and not m.get("id", "").startswith(("pk-", "fehlt-", "aufstellung-", "endstand-"))
               and von <= (m.get("zeit") or "") <= bis]
    return sorted(treffer, key=lambda m: m["zeit"])


def bauen(repo, jetzt, neu=False, auffrischen=False):
    sp = json.load(open(os.path.join(repo, "spielplan.json"), encoding="utf-8"))
    pfad_news = os.path.join(repo, "news.json")
    news = json.load(open(pfad_news, encoding="utf-8"))
    termine_p = os.path.join(repo, "tools", "pk_termine.json")
    termine = json.load(open(termine_p, encoding="utf-8")) if os.path.exists(termine_p) else {}

    # nächster Spieltag, der noch nicht ganz gespielt ist (Freitagsspiel läuft schon: Spieltag bleibt derselbe)
    st = None
    for s in sp.get("spieltage", []):
        ps = [p for p in s.get("partien", []) if p.get("anstoss")]
        if ps and any(p.get("status") != "beendet" for p in ps):
            st = s
            break
    if not st:
        print("kein offener Spieltag")
        return None
    md = st["nr"]
    partien = sorted(st["partien"], key=lambda p: p["anstoss"])
    erster = datetime.fromisoformat(partien[0]["anstoss"]).replace(tzinfo=BERLIN)
    letzter = datetime.fromisoformat(partien[-1]["anstoss"]).replace(tzinfo=BERLIN)
    grenze = letzter if auffrischen else erster + timedelta(hours=1)
    if not (jetzt <= grenze and erster - jetzt <= timedelta(days=4)):
        print(f"Spieltag {md} beginnt {erster}, noch nicht dran")
        return None
    mid = f"pk-md{md}"
    alle = news["meldungen"]
    alt = next((m for m in alle if m.get("id") == mid), None)
    if alt and not (neu or auffrischen):
        print("schon da:", mid)
        return None

    vb_p = os.path.join(repo, "tools", "vorberichte.json")
    vb = json.load(open(vb_p, encoding="utf-8")) if os.path.exists(vb_p) else {}
    try:
        from vorberichte import gewohnheit
    except Exception:  # noqa: BLE001
        import sys
        sys.path.insert(0, os.path.join(repo, "tools"))
        from vorberichte import gewohnheit
    vb_md = vb.get("spieltage", {}).get(str(md), {})
    top4 = tabelle_top4(sp)
    tm = termine.get(str(md), {})
    zeilen, quellen, mit_pk = [], [], []
    pk_k = {}
    for p in partien:
        an = datetime.fromisoformat(p["anstoss"]).replace(tzinfo=BERLIN)
        for k, gegner in ((p["heim_k"], p["gast_k"]), (p["gast_k"], p["heim_k"])):
            g = GEWOHNHEIT.get(k)
            t = tm.get(k)
            if not t and not (g and (g["art"] == "immer" or gegner in top4)):
                continue
            name = p["heim"] if k == p["heim_k"] else p["gast"]
            gname = p["gast"] if k == p["heim_k"] else p["heim"]
            wann = (t or {}).get("wann")
            wer = (t or {}).get("wer") or (g or {}).get("wer", "Trainerteam")
            wo = (t or {}).get("wo") or (g or {}).get("wo", "")
            if wann:
                zeilen.append(f"{name} (gegen {gname}, {zeit_txt(an)}): Pressekonferenz {wann}, mit {wer}" + (f", {wo}" if wo else "") + ".")
            else:  # nur Gewohnheit, Termin nicht bestätigt
                zeilen.append(f"{name} (gegen {gname}, {zeit_txt(an)}): Vor solchen Spielen gibt es üblicherweise eine Pressekonferenz mit {wer}, meist am Vortag ({tag_vorher(an)}). Einen Termin hat der Verein noch nicht genannt" + (f", danach {wo}" if wo else "") + ".")
            # PK schon gelaufen? Belegt durch eine eigene Vorbericht-Meldung ab dem Vortag, oder der Vortag ist vorbei.
            belege = [m for m in aus_news(news, name, an, jetzt) if m["zeit"][:10] >= (an.date() - timedelta(days=1)).isoformat()]
            vortag_vorbei = jetzt.date() >= an.date()
            if belege or vortag_vorbei:
                zeilen.pop()
                if belege:
                    zeilen.append(f"{name} (gegen {gname}, {zeit_txt(an)}): Die Pressekonferenz ist gelaufen ({tag_vorher(an)}). Was zum Personal gesagt wurde, steht in unseren News: "
                                  + "; ".join(f"„{m['headline']}“" for m in belege[:3]) + ".")
                else:
                    zeilen.append(f"{name} (gegen {gname}, {zeit_txt(an)}): Die Pressekonferenz war üblicherweise am Vortag ({tag_vorher(an)}). Neue Personalinfos daraus haben wir nicht gefunden.")
                pk_k[k] = {"tag": tag_vorher(an), "bestaetigt": True, "kurz": f"{tag_vorher(an)}, gelaufen", "gelaufen": True}
                for m in belege[:2]:
                    for q in m.get("quellen", [])[:1]:
                        quellen.append(q)
            else:
                mit_pk.append(name)
                pk_k[k] = {"tag": tag_vorher(an), "bestaetigt": bool(wann), "kurz": (t or {}).get("kurz")}
            q = (t or {}).get("quelle")
            if q and isinstance(q, dict):
                quellen.append(q)
            elif g:
                quellen.append({"name": g["quelle"][0], "url": g["quelle"][1]})
    ohne = [p for p in partien]
    ohne_namen = []
    gelaufen = {n for p in partien for k, n in ((p["heim_k"], p["heim"]), (p["gast_k"], p["gast"])) if (pk_k.get(k) or {}).get("gelaufen")}
    for p in ohne:
        for n in (p["heim"], p["gast"]):
            if n not in mit_pk and n not in gelaufen:
                ohne_namen.append(n)

    text = [f"Vor dem {md}. Spieltag geben nur wenige Vereine eine Pressekonferenz. Was dort zum Personal gesagt wird, ist oft die letzte Info vor der offiziellen Aufstellung."]
    text += zeilen if zeilen else ["Diesmal ist bei keinem Verein eine Pressekonferenz vor dem Spiel bekannt."]
    if ohne_namen:
        text.append(f"Keine Pressekonferenz vor dem Spiel bekannt: {', '.join(ohne_namen)}. Dort steht das Personal meist im Vorbericht des Vereins, siehe unten.")
    # Vorberichte je Partie
    text.append("Wann die Vereine ihre Vorberichte bringen (die Links stehen unten bei den Quellen):")
    vb_quellen, n_da = [], 0
    vereine = []
    for p in partien:
        an = datetime.fromisoformat(p["anstoss"]).replace(tzinfo=BERLIN)
        teile = []
        for k, name in ((p["heim_k"], p["heim"]), (p["gast_k"], p["gast"])):
            e = vb_md.get(k)
            if not e:
                hn = aus_news(news, name, an, jetzt)
                if hn:
                    m0 = hn[0]
                    e = {"zeit": m0["zeit"], "titel": m0["headline"], "url": (m0.get("quellen") or [{}])[0].get("url") or VEREINSSEITE.get(k, ""),
                         "news_id": m0["id"]}
            vereine.append({"k": k, "name": name, "anstoss": p["anstoss"],
                            "vb": ({"zeit": e.get("zeit"), "titel": e["titel"].strip(), "url": e["url"]} | ({"news_id": e["news_id"]} if e.get("news_id") else {})) if e else None,
                            "erwartet": None if e else erwartet_bis(vb.get("verlauf", {}).get(k, []), an, md),
                            "seite": VEREINSSEITE.get(k), "pk": pk_k.get(k)})
            if e:
                n_da += 1
                t = e["titel"].strip()
                t = t if re.search(r'[„“"]', t) else f"„{t}“"
                teile.append(f"{name} {vb_zeit(e.get('zeit'))}: {t}")
                vb_quellen.append({"name": f"Vorbericht {name}", "url": e["url"]})
            else:
                g = gewohnheit(vb.get("verlauf", {}).get(k, []))
                if jetzt >= an:
                    teile.append(f"{name} ohne Vorbericht")
                else:
                    teile.append(f"{name} noch nicht da" + (f", {g}" if g else ", noch kein fester Rhythmus bekannt"))
        text.append(f"{p['heim']} gegen {p['gast']} ({zeit_txt(an)}): " + "; ".join(teile) + ".")
    text.append("Die offiziellen Aufstellungen kommen etwa eine Stunde vor Anpfiff, wir melden sie automatisch. Bis dahin sind Last-Minute-Änderungen möglich, gerade bei Vereinen, die unter der Woche im Europapokal gespielt haben.")
    if mit_pk:
        kick = (f"Aufstellung erst nach den Pressekonferenzen festzurren ({', '.join(dict.fromkeys(mit_pk))})."
                " Bei allen anderen ist die offizielle Aufstellung vor Anpfiff die erste sichere Info.")
    else:
        kick = ("Die Pressekonferenzen sind gelaufen, die Infos daraus stehen in den News." if gelaufen else "Diesmal gibt es keine Pressekonferenz.") + \
               " Die nächste sichere Info ist die offizielle Aufstellung etwa eine Stunde vor Anpfiff."
    seen, qn = set(), []
    for q in quellen:
        if q["url"] not in seen:
            seen.add(q["url"])
            qn.append(q)
    qn = vb_quellen + qn
    # Erste Zeit der News merken (tools/vorberichte.json, pk_news_zeit): überschreibt der Spiegel aus dem Artifact news.json,
    # kommt die News mit ihrer ursprünglichen Zeit zurück statt als neue Meldung von jetzt (Befund 21.11.2026).
    zeit0 = vb.get("pk_news_zeit", {}).get(str(md)) or (alt or {}).get("zeit") or jetzt.strftime("%Y-%m-%dT%H:%M")
    if vb.get("pk_news_zeit", {}).get(str(md)) != zeit0 and os.path.exists(vb_p):
        vb.setdefault("pk_news_zeit", {})[str(md)] = zeit0
        json.dump(vb, open(vb_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    m = {"id": mid, "zeit": zeit0, "spielerin": "Pressekonferenzen", "verein": "", "nr": "", "pos": f"{md}. Spieltag", "symbol": "pk",
         "tags": ["UPDATE"], "headline": f"Vor dem {md}. Spieltag: Pressekonferenzen, Vorberichte und späte Updates",
         "kurz": f"{md}. Spieltag: wer wann spricht, wer wann berichtet ({n_da} von {2 * len(partien)} Vorberichten da)", "text": text, "kickbase": kick,
         "quellen": qn or [{"name": "DFB-Datencenter", "url": "https://datencenter.dfb.de/"}],
         "fahrplan": {"md": md, "pin_bis": partien[0]["anstoss"], "vereine": vereine}}
    alt_fp = {x: y for x, y in ((alt or {}).get("fahrplan") or {}).items() if x != "stand"}
    if alt and all(alt.get(f) == m.get(f) for f in ("headline", "kurz", "text", "kickbase", "quellen")) and alt_fp == m["fahrplan"]:
        print("unverändert:", mid)
        return None
    m["fahrplan"]["stand"] = jetzt.strftime("%Y-%m-%dT%H:%M")
    news["meldungen"] = [x for x in alle if x.get("id") != mid] + [m]
    news["meldungen"].sort(key=lambda x: x.get("zeit", ""), reverse=True)  # chronologisch, nicht angeheftet
    news["stand"] = jetzt.strftime("%Y-%m-%dT%H:%M")
    json.dump(news, open(pfad_news, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("neu:", mid)
    return m


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--repo", default=".")
    a.add_argument("--jetzt")
    a.add_argument("--neu", action="store_true")
    a.add_argument("--auffrischen", action="store_true", help="vorhandene News mit neuen Vorberichten aktualisieren, Zeit bleibt")
    o = a.parse_args()
    j = datetime.fromisoformat(o.jetzt).replace(tzinfo=BERLIN) if o.jetzt else datetime.now(BERLIN)
    bauen(o.repo, j, o.neu, o.auffrischen)
