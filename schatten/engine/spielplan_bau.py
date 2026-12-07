#!/usr/bin/env python3
"""WOSOINSIDER: baut spielplan.json (Spieltage, Ergebnisse, Torschützinnen, mögliche Aufstellungen).

Aufruf (im Ordner fbl):
  python3 engine/spielplan_bau.py --kader engine/kader.csv --status engine/spielerstatus.csv \
      --news news.json --cache engine/spielplan_cache.json --out spielplan.json

Quelle für Spielplan, Ergebnisse, Tore und Aufstellungen: Sportschau (Daten von Heim:Spiel).
Die letzte Ausgabezeile ist eine JSON-Zusammenfassung, z. B. {"geaendert": true, "spieltage": [8, 9], ...}.

Einstufung der möglichen Startelf (Daten plus redaktionelle Einschätzung):
  Einsatzwert aus den letzten 5 Ligaspielen, das jüngste zählt am meisten (Gewichte 1.0/0.8/0.6/0.45/0.35):
    Startelf 1.0 (vor der 60. Minute ausgewechselt 0.8), eingewechselt 0.4, nur auf der Bank 0.1.
    ab 95 % Sicher, ab 55 % Erwartet, ab 30 % Unsicher, sonst Unwahrscheinlich.
    (Sicher ab 95 %: Rückrechnung Spieltag 4 bis 8 ergab dort 91 % Startelf, ab 80 % nur 85 %.)
  Englische Woche (letztes Pflichtspiel vor weniger als 5 Tagen oder nächstes innerhalb von 4 Tagen,
    Liga plus engine/termine.json): Feldspielerinnen höchstens Erwartet, Torhüterinnen ausgenommen.
    Die Partie bekommt das Feld "belastung" je Seite, z. B. {"text": "3 Spiele in 8 Tagen", "spiele": [...]}.
  Überschreiben durch Status (engine/spielerstatus.csv, news.json, Karten aus dem letzten Spiel):
    verletzt, gesperrt, abgestellt, Pause, nicht verfügbar -> Ausgeschlossen
    Rot oder Gelb-Rot im letzten Ligaspiel -> Ausgeschlossen (automatische Sperre)
    fraglich -> höchstens Unsicher; Rückkehr -> eine Stufe hoch, höchstens Unsicher
    Torhüterinnen (Finn 13.11.2026, Reimann): Torhüterinnen werden fast nie eingewechselt, Joker gibt es im Tor nicht.
      Kehrt die Nummer 1 (Einsatzwert ab 55 %) zurück, steht sie wieder im Tor: Erwartet, ein vorheriges fraglich verfällt.
      Comeback- und Kurzeinsatz-Kappen gelten für sie nicht.
    Personal-Hinweise in Schlagzeilen nach dem letzten Spiel -> eine Stufe hoch oder runter
  Ein Status verfällt, sobald die Spielerin danach wieder im Spieltagskader stand (außer Sperren mit Zeitraum).
  Zuletzt: redaktionelle Einschätzungen aus engine/prognose_anpassungen.json (Stufe oder +/-1, mit Begründung, optional "bis").
  Weniger als 3 Spiele mit Aufstellung: keine Stufe (Datenlücke).
"""
import argparse, csv, hashlib, html, json, re, sys, time, unicodedata, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
TZ = ZoneInfo("Europe/Berlin")
SP = "https://www.sportschau.de/live-und-ergebnisse/fussball/deutschland-bundesliga-frauen/"
STUFE_NR = {v: k for k, v in {4: "sicher", 3: "erwartet", 2: "unsicher", 1: "unwahrscheinlich", 0: "ausgeschlossen"}.items()}
ANPASSUNGEN = []
W = [1.0, 0.8, 0.6, 0.45, 0.35]  # Gewicht der letzten 5 Ligaspiele, das jüngste zählt am meisten
SICHER_AB = 0.95                   # Einsatzwert für Sicher (Rückrechnung: 91 % Treffer)
EW_FENSTER = 8                     # Englische Woche: mindestens 3 Pflichtspiele in höchstens 8 Tagen
ART_NAME = {"L": "Liga", "P": "Pokal", "E": "Europapokal"}
WT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
STUFEN = {4: "sicher", 3: "erwartet", 2: "unsicher", 1: "unwahrscheinlich", 0: "ausgeschlossen"}

# Sportschau-Slug -> (Name wie in news.json, Name in kader.csv, Kürzel/Logo)
VEREINE = {
    "bayern-muenchen": ("FC Bayern", "FC Bayern München", "FCB"),
    "vfl-wolfsburg": ("VfL Wolfsburg", "VfL Wolfsburg", "WOB"),
    "eintracht-frankfurt": ("Eintracht Frankfurt", "Eintracht Frankfurt", "SGE"),
    "bayer-leverkusen": ("Bayer Leverkusen", "Bayer 04 Leverkusen", "B04"),
    "1-fc-koeln": ("1. FC Köln", "1. FC Köln", "KOE"),
    "rb-leipzig": ("RB Leipzig", "RB Leipzig", "RBL"),
    "werder-bremen": ("Werder Bremen", "Werder Bremen", "SVW"),
    "sc-freiburg": ("SC Freiburg", "SC Freiburg", "SCF"),
    "1-fc-union-berlin": ("Union Berlin", "1. FC Union Berlin", "FCU"),
    "vfb-stuttgart": ("VfB Stuttgart", "VfB Stuttgart", "VFB"),
    "tsg-hoffenheim": ("TSG Hoffenheim", "TSG Hoffenheim", "TSG"),
    "hamburger-sv": ("Hamburger SV", "Hamburger SV", "HSV"),
    "1-fc-nuernberg": ("1. FC Nürnberg", "1. FC Nürnberg", "FCN"),
    "1-fsv-mainz-05": ("Mainz 05", "1. FSV Mainz 05", "M05"),
}
NEWS_ZU_SLUG = {v[0]: k for k, v in VEREINE.items()}
POKAL_TW = {}  # slug -> Nachnamen der Torhüterinnen, die im letzten Pokal-/Europapokalspiel begannen
KADER_ZU_SLUG = {v[1]: k for k, v in VEREINE.items()}
POS = ["TW", "ABW", "DM", "MF", "OM", "ST"]
# Linien der Spielfeldgrafik (gleiche ypos = eine Linie, von hinten nach vorn) je Anzahl Linien inkl. Torhüterin
LINIEN = {3: ["TW", "ABW", "MF"], 4: ["TW", "ABW", "MF", "ST"], 5: ["TW", "ABW", "DM", "OM", "ST"],
          6: ["TW", "ABW", "DM", "MF", "OM", "ST"]}
MITTE = {"DM", "MF", "OM"}

# Personal-Hinweise in Schlagzeilen (nur Meldungen nach dem letzten Spiel des Vereins)
HOCH = re.compile(r"\b(Startelf|beginnt|von Beginn|erste Wahl|setzt auf|zurück im Team)", re.I)
COMEBACK = re.compile(r"\bComeback", re.I)  # Finn 08.11.2026: Comeback nach Pause ist kein Startelf-Hinweis (Georgieva stand mit 70 % auf sicher)
RUNTER = re.compile(r"\b(Bank|geschont|Rotation|Pause für|nicht im Kader|ohne )", re.I)
# Kurzeinsatz gemeldet (Finn 05.11.2026): Wir sagen die Startelf voraus. "ein paar Minuten", "Kurzeinsatz", "von der Bank" heißt höchstens unwahrscheinlich
KURZ = re.compile(r"(Kurzeinsatz|ein paar Minuten|einige Minuten|wenige Minuten|Minuten sammeln|von der Bank kommen|Einsatz von der Bank)", re.I)


# ---------------------------------------------------------------- Hilfen
def get(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    for versuch in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "ignore")
        except Exception as e:
            if versuch == 2:
                print(f"WARN {url[-90:]}: {e}", file=sys.stderr)
                return ""
            time.sleep(2 * (versuch + 1))


TRANS = str.maketrans({"ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae", "ß": "ss", "ð": "d", "Ð": "d", "þ": "th", "ł": "l", "Ł": "l", "đ": "d"})


def schluessel(s):
    """Zwei Vergleichsformen: Umlaute als ae/oe/ue (wie in Sportschau-Slugs) und ohne Akzente."""
    s = s.lower().replace("’", "").replace("'", "")
    a = s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").translate(TRANS)
    b = s.translate(TRANS)
    out = set()
    for x in (a, b):
        x = unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode()
        out.add(re.sub(r"[^a-z0-9]+", "", x))
    return out


def nach(name):
    return name.split()[-1] if name.split() else name


UMSCHALTEN_STUNDEN = 5  # Spielplan springt so lange nach dem letzten regulären Anstoß auf den nächsten Spieltag


def berlin(iso_utc):
    return datetime.fromisoformat(iso_utc.replace("Z", "+00:00")).astimezone(TZ)


def datum(s):
    """'YYYY-MM-DD' oder 'YYYY-MM-DDTHH:MM' -> datetime in Berlin."""
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s if "T" in s else s + "T12:00")
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=TZ)


# ---------------------------------------------------------------- Kader
class Kader:
    def __init__(self, pfad):
        self.rows = []
        for r in csv.DictReader(open(pfad, encoding="utf-8")):
            slug = KADER_ZU_SLUG.get(r["verein"].strip())
            if not slug:
                continue
            self.rows.append({"name": r["name"].strip(), "slug": slug, "pos": r["position"].strip(),
                              "nr": r.get("rueckennummer", "").strip(),
                              "voll": schluessel(r["name"]), "nach": schluessel(nach(r["name"]))})

    def finde(self, slug_verein, voll=None, nachname=None):
        kand = [r for r in self.rows if r["slug"] == slug_verein]
        if voll:
            k = schluessel(voll)
            treffer = [r for r in kand if r["voll"] & k]
            if len(treffer) == 1:
                return treffer[0]
        if nachname:
            k = schluessel(nachname)
            treffer = [r for r in kand if r["nach"] & k or r["voll"] & k]
            if len(treffer) == 1:
                return treffer[0]
        return None


# ---------------------------------------------------------------- Sportschau lesen
def lies_spieltag(pfad):
    seite = get(SP + pfad if not pfad.startswith("http") else pfad)
    md_sel = re.search(r'<option selected="selected" value="([^"]+/spieltag/md(\d+)/spiele-und-ergebnisse)"', seite)
    optionen = re.findall(r'<option[^>]*value="([^"]+/spieltag/md(\d+)/spiele-und-ergebnisse)"', seite)
    spiele = []
    for mid, dtm, cls, body in re.findall(r'<li data-match_id="(\d+)" data-datetime="([^"]+)"[^>]*class="([^"]*)"(.*?)</li>', seite, re.S):
        ma = re.search(r'deutschland-bundesliga-frauen/(ma\d+/([a-z0-9-]+)_([a-z0-9-]+))/', body)
        if not ma or ma.group(2) not in VEREINE or ma.group(3) not in VEREINE:
            continue
        tore = dict(re.findall(r'match-result match-result-(home|away)"><div class="match-result match-result-0">([^<]*)<', body))
        status_txt = html.unescape((re.findall(r'match-status[^"]*">([^<]*)<', body) or [""])[0]).strip()
        zeit_txt = html.unescape((re.findall(r'match-time[^"]*">([^<]*)<', body) or [""])[0]).strip()
        k = cls.split()
        if "finished" in k or status_txt == "Beendet":
            st = "beendet"
        elif "upcoming" in k:
            st = "geplant"
        elif any(x in k for x in ("postponed", "cancelled", "canceled", "abandoned")) or re.search(r"abgesagt|verlegt|abgebrochen", status_txt, re.I):
            st = "abgesagt"
        else:
            st = "live"
        spiele.append({"ma": ma.group(1), "id": mid, "anstoss_utc": dtm, "heim": ma.group(2), "gast": ma.group(3),
                       "status": st, "tore_heim": tore.get("home", ""), "tore_gast": tore.get("away", ""),
                       "minute": (status_txt or zeit_txt) if st == "live" else ""})
    return {"md": int(md_sel.group(2)) if md_sel else None,
            "pfade": {int(n): p for p, n in optionen}, "spiele": spiele}


def lies_aufstellung(ma):
    """Startelf (mit Position aus der Grafik), Bank, Karten. None, solange keine Aufstellung veröffentlicht ist."""
    roh = get(SP + ma + "/aufstellung")
    if "playing-lineup" not in roh:
        return None
    # Einwechselminuten aus der Ereignisliste (data-kind="substitute-in"), je Spielerinnen-Slug
    ein_min = {}
    for m in re.finditer(r'<li class="[^"]*substitution[^"]*"([^>]*)>(.*?)</li>', roh, re.S):
        if 'data-kind="substitute-in"' not in m.group(1):
            continue
        mi = re.search(r'data-minute="(\d+)"', m.group(1))
        sl = re.search(r'spielerkarte/pe\d+/([a-z0-9-]+)/', m.group(2))
        if mi and sl:
            ein_min.setdefault(sl.group(1), int(mi.group(1)))
    # Auswechselminuten je Name (data-person-out), für Eingewechselte, die wieder rausgehen (Mühlhaus 46./56., Parser-Test 06.11.2026)
    aus_min = {}
    for m in re.finditer(r'<li class="[^"]*substitution[^"]*"([^>]*)>', roh):
        mi = re.search(r'data-minute="(\d+)"', m.group(1))
        po = re.search(r'data-person-out="([^"]+)"', m.group(1))
        if mi and po:
            aus_min.setdefault(html.unescape(po.group(1)).strip(), int(mi.group(1)))
    out = {}
    for seite in ("home", "away"):
        i = roh.find(f'class="hs-starter {seite}"')
        j = roh.find("<!--end module tactic-->", i)
        block = roh[i:j] if i >= 0 else ""
        start = []
        for teil in block.split('<div class="tactic playing-lineup')[1:]:
            cls = teil.split('"', 1)[0]
            y = re.search(r'data-ypos="([0-9.]+)"', teil)
            x = re.search(r'data-xpos="([0-9.]+)"', teil)
            karten = re.findall(r'<div class="card ([a-z-]+)">', teil)
            p = re.search(r'spielerkarte/pe\d+/([a-z0-9-]+)/person-profil">([^<]+)<', teil)
            nr = re.search(r'shirtnumber[^"]*">(\d+)<', teil)
            aus = re.search(r'substitute-out">(\d+)', teil)
            if p:
                start.append({"slug": p.group(1), "n": html.unescape(p.group(2)).strip(), "nr": nr.group(1) if nr else "",
                              "y": float(y.group(1)) if y else 0.5, "x": float(x.group(1)) if x else 0.5,
                              **({"aus": int(aus.group(1))} if aus else {}),
                              "rot": bool(re.search(r"card-(red|yellow-?red|red-?yellow|second-?yellow)", cls)) or any("red" in k for k in karten),
                              "gelb": "yellow" in karten})
        bank = []
        for cls, inner in re.findall(r'<li class="(tactic playing-bench[^"]*\b' + seite + r'\b[^"]*)">(.*?)</li>', roh, re.S):
            p = re.search(r'spielerkarte/pe\d+/([a-z0-9-]+)/person-profil">([^<]+)<', inner)
            if p:
                karten = re.findall(r'<div class="card ([a-z-]+)">', inner)
                bank.append({"slug": p.group(1), "n": html.unescape(p.group(2)).strip(), "ein": "substitute-in" in cls,
                             **({"ein_min": ein_min[p.group(1)]} if "substitute-in" in cls and p.group(1) in ein_min else {}),
                             **({"aus": aus_min[html.unescape(p.group(2)).strip()]} if "substitute-out" in cls and html.unescape(p.group(2)).strip() in aus_min else {}),
                             "rot": bool(re.search(r"card-(red|yellow-?red|red-?yellow|second-?yellow)", cls)) or any("red" in k for k in karten),
                             "gelb": "yellow" in karten})
        out[seite] = {"start": start, "bank": bank}
    if len(out["home"]["start"]) < 11 or len(out["away"]["start"]) < 11:
        return None
    return out


def karten_minuten(auf, ma):
    """Hängt gelb_min und rot_min aus dem Liveticker an die Spielerinnen der Aufstellung."""
    for seite in (auf or {}).values():
        for p in seite.get("start", []) + seite.get("bank", []):
            p.update(KARTEN.get(ma, {}).get(p.get("slug"), {}))


def linien(start):
    """Positionen aus der Spielfeldgrafik: Spielerinnen mit gleicher ypos bilden eine Linie (TW zuerst).
    Setzt je Spielerin "lp" (Linie) und "lo" (Reihenfolge in der Linie) und gibt die Formation zurück, sonst None."""
    if len(start) != 11:
        return None
    ys = sorted({round(p.get("y", -1), 3) for p in start})
    namen = LINIEN.get(len(ys))
    reihen = [[p for p in start if round(p.get("y", -1), 3) == y] for y in ys]
    if not namen or len(reihen[0]) != 1:
        return None
    for lab, r in zip(namen, reihen):
        r.sort(key=lambda p: -p.get("x", 0))
        for i, p in enumerate(r):
            p["lp"], p["lo"] = lab, i
    return "-".join(str(len(r)) for r in reihen[1:])


def eindeutig(chips):
    """Gleicher Kurzname bei verschiedenen Spielerinnen (z. B. Jonna und Lotta Wrede): Initiale davor."""
    voll = {}
    for c in chips:
        voll.setdefault(c["n"], set()).add(c.get("voll", c["n"]))
    for c in chips:
        if len(voll[c["n"]]) > 1 and c.get("voll"):
            c["n"] = c["voll"].split()[0][0] + ". " + c["n"]


KARTEN = {}  # ma -> {spielerinnen-slug: {"gelb_min": "54", "rot_min": "75"}}, aus dem Liveticker


def lies_karten(roh):
    """Kartenminuten aus den Liveticker-Einträgen (data-event_action="card")."""
    k = {}
    for art, inner in re.findall(r'<li class="liveticker"[^>]*data-event_action="card"[^>]*data-event_kind="([^"]+)"[^>]*>(.*?)</li>', roh, re.S):
        mi = re.search(r'liveticker-minute">\s*([0-9]+)\.?\s*(?:\+\s*([0-9]+))?', inner)
        sl = re.search(r'spielerkarte/pe\d+/([a-z0-9-]+)/', inner)
        if not (mi and sl):
            continue
        minute = mi.group(1) + (f"+{mi.group(2)}" if mi.group(2) else "")
        feld = "rot_min" if "red" in art else "gelb_min" if "yellow" in art else None
        if feld:
            k.setdefault(sl.group(1), {}).setdefault(feld, minute)
    return k


def lies_tore(ma):
    """Tore und Platzverweise aus der Ereignisliste im Kopf der Spielseite."""
    roh = get(SP + ma + "/liveticker")
    KARTEN[ma] = lies_karten(roh)
    i = roh.find('<div class="hs-events">')
    if i < 0:
        return [], []
    j = roh.find("</ul>", i)
    tore, rot = [], []
    for cls, inner in re.findall(r'<li class="event ([^"]*)">(.*?)</li>', roh[i:j], re.S):
        name = html.unescape((re.findall(r'person-name[^"]*">([^<]*)<', inner) or [""])[0]).strip()
        kurz = html.unescape((re.findall(r'person-surname[^"]*">([^<]*)<', inner) or [""])[0]).strip()
        vorlage = html.unescape((re.findall(r'person-shortname[^"]*">([^<]*)<', inner) or [""])[0]).strip()
        vorlage = re.sub(r"^[A-ZÄÖÜ][a-zäöü]?\.\s*", "", vorlage)
        m = re.search(r'match_event-minute">([0-9]+)\.(?:<span class="extra-minute">\+?(\d+)</span>)?', inner)
        minute = (m.group(1) + (f"+{m.group(2)}" if m.group(2) else "")) if m else ""
        seite = "heim" if " home" in f" {cls}" else "gast"
        if cls.startswith("goal"):
            eigentor = "own" in cls
            if eigentor:  # zählt für die andere Mannschaft
                seite = "gast" if seite == "heim" else "heim"
            art = "Elfmeter" if "penalty" in cls else ""
            tore.append({"seite": seite, "n": kurz or nach(name), "voll": name, "min": minute,
                         **({"vorlage": vorlage} if vorlage and not eigentor else {}),
                         **({"et": True} if eigentor else {}), **({"art": art} if art else {})})
        elif re.search(r"card.*(red|yellow-?red|second)", cls) or re.search(r"\b(red|yellowred|yellow-red)\b", cls):
            rot.append({"seite": seite, "n": kurz or nach(name), "voll": name, "min": minute})
    return tore, rot


# ---------------------------------------------------------------- Status
def lade_status(pfad_csv, pfad_news, kader):
    """Ereignisse je Spielerin: (zeitpunkt, art, grund, rueckkehr). art: raus | gesperrt | fraglich | zurueck | fit"""
    ev = {}

    def add(slug, name, e):
        r = kader.finde(slug, voll=name, nachname=nach(name))
        key = (slug, r["name"] if r else name)
        ev.setdefault(key, []).append(e)

    try:
        for r in csv.DictReader(open(pfad_csv, encoding="utf-8")):
            slug = NEWS_ZU_SLUG.get(r["verein"].strip())
            if not slug:
                continue
            st = r["status"].strip()
            art = {"raus": "raus", "gesperrt": "gesperrt", "fraglich": "fraglich", "zurueck": "zurueck", "fit": "fit"}.get(st)
            if art:
                add(slug, r["name"].strip(), {"t": datum(r.get("stand", "").strip()), "art": art, "grund": r.get("grund", ""),
                                              "rueckkehr": r.get("rueckkehr", ""), "quelle": "Spielerstatus"})
    except FileNotFoundError:
        print("WARN spielerstatus.csv fehlt", file=sys.stderr)

    hinweise = []
    news = json.load(open(pfad_news, encoding="utf-8")).get("meldungen", [])
    for m in news:
        slug = NEWS_ZU_SLUG.get(m.get("verein"))
        if not slug or m.get("aufstellung"):
            continue
        t = datum(m.get("zeit"))
        st = m.get("status")
        tags = m.get("tags", [])
        text = " ".join([m.get("headline", "")] + m.get("text", []))
        art = {"verletzt": "raus", "abwesend": "raus", "gesperrt": "gesperrt", "fraglich": "fraglich", "fit": "fit"}.get(st)
        if not art:
            if "SPERRE" in tags and kader.finde(slug, voll=m["spielerin"], nachname=nach(m["spielerin"])):
                art = "gesperrt"
            elif "RÜCKKEHR" in tags:
                art = "zurueck"
            elif "VERLETZUNG" in tags:
                art = "fraglich"
        if art:
            grund = m.get("ausfall") or ("U17-WM" if re.search(r"U-?17", text) else "")
            add(slug, m["spielerin"], {"t": t, "art": art, "grund": grund or m.get("headline", ""),
                                       "rueckkehr": m.get("ausfall", ""), "quelle": "news"})
        hinweise.append({"slug": slug, "t": t, "headline": m.get("headline", ""), "spielerin": m.get("spielerin", ""), "volltext": "" if "SPIELBERICHT" in tags else " ".join([text, m.get("kickbase") or ""])})
    return ev, hinweise


def grund_kurz(g, art):
    g = g or ""
    if art == "gesperrt" or re.search(r"Rote|Gelb-Rot|gesperrt|Sperre", g, re.I):
        return "gesperrt"
    if re.search(r"U-?17|U-?20|WM|Nationalteam|Länderspiel|abgestellt", g, re.I):
        return "abgestellt"
    if re.search(r"Baby|Schwanger", g, re.I):
        return "Pause"
    if re.search(r"krank|Infekt|Erkältung|Grippe", g, re.I):
        return "krank"
    if re.search(r"Trainingsrückstand|Belastung|Schonung|geschont|persönlich|privat|familiär|Trauerfall|abwesend", g, re.I):
        return "abwesend"  # Kickbase-Status Abwesend (Finn 06.11.2026, Tomasiak)
    if re.search(r"nicht verfügbar|Grund", g, re.I):
        return "nicht verfügbar"
    return "verletzt"


def rueckkehr_vorbei(text, anstoss, md):
    """True, wenn laut Rückkehr-Angabe die Spielerin zu diesem Spiel wieder zur Verfügung steht."""
    text = text or ""
    m = re.search(r"nach dem (\d{1,2})\.(\d{1,2})\.?", text)
    if m:
        ende = datetime(anstoss.year, int(m.group(2)), int(m.group(1)), 23, 59, tzinfo=TZ)
        return anstoss > ende
    m = re.search(r"(\d+)\.\s*Spieltag", text)
    if m:
        return md >= int(m.group(1))
    return None  # unbekannt


# ---------------------------------------------------------------- Prognose
def belastung(slug, anstoss, termine_liste):
    """Englische Woche für einen Verein rund um ein Spiel. termine_liste: [(datetime, art, text)] aller Pflichtspiele
    des Vereins (Liga und termine.json), das Spiel selbst eingeschlossen. None, wenn keine Englische Woche."""
    tage = sorted(termine_liste, key=lambda x: x[0])
    i = next((k for k, x in enumerate(tage) if abs((x[0] - anstoss).total_seconds()) < 3600), None)
    if i is None:
        return None
    # Englische Woche erst ab 3 Pflichtspielen in höchstens EW_FENSTER Tagen, dieses Spiel eingeschlossen.
    # Gewählt wird das größte solche Fenster um das Spiel.
    beste = None
    for a in range(max(0, i - 7), i + 1):
        for b in range(i, min(len(tage), a + 8)):
            spanne = (tage[b][0].date() - tage[a][0].date()).days + 1
            if spanne <= EW_FENSTER and b - a + 1 >= 3:
                if beste is None or (b - a, -spanne) > (beste[1] - beste[0], -beste[2]):
                    beste = (a, b, spanne)
    if beste is None:
        return None
    a, b, spanne = beste
    kette = tage[a:b + 1]
    return {"text": f"{len(kette)} Spiele in {spanne} Tagen",
            "spiele": [f"{WT[t.weekday()]} {t.strftime('%d.%m.')} {txt}" + (" (dieses Spiel)" if k == i - a else "")
                       for k, (t, art, txt) in enumerate(kette)]}


def prognose(slug, gegner, spiel, md, historie, kader, status_ev, hinweise, sperre_letztes, gesperrt_ab, englisch=False):
    """Mögliche Startelf mit Einstufung. historie: die letzten Ligaspiele des Vereins vor diesem Spiel (neueste zuerst).
    englisch: Englische Woche, Feldspielerinnen höchstens Erwartet."""
    anstoss = berlin(spiel["anstoss_utc"])
    letzte = historie[:5]
    luecke = len(letzte) < 3
    gew = W[:len(letzte)]
    spieler = {}  # key -> Daten

    def eintrag(p):
        r = kader.finde(slug, voll=p["slug"].replace("-", " "), nachname=p["n"])
        key = r["name"] if r else p["n"]
        d = spieler.setdefault(key, {"n": p["n"], "voll": r["name"] if r else p["slug"].replace("-", " ").title(),
                                     "pos": r["pos"] if r else None, "y": [], "s": 0, "k": 0, "zuletzt_s": False,
                                     "zuletzt_t": None, "w": 0.0})
        return d

    letzte_formation = None
    for idx, h in enumerate(letzte):
        f = linien(h["start"])
        if idx == 0:
            letzte_formation = f

    for idx, h in enumerate(letzte):
        for p in h["start"]:
            d = eintrag(p)
            d["w"] += gew[idx] * (0.8 if p.get("aus", 90) < 60 else 1.0)
            d["s"] += 1
            d["k"] += 1
            d["y"].append(p.get("y", 0.5))
            d.setdefault("xs", []).append(abs(p.get("x", 0.5) - 0.5))  # Abstand zur Mitte: klein = zentral (IV), groß = außen (AV)
            if p.get("lp") and "lp" not in d:  # jüngste Startelf zählt
                d["lp"], d["lo"] = p["lp"], p.get("lo", 9)
            d["zuletzt_s"] = d["zuletzt_s"] or idx == 0
            d["zuletzt_t"] = max(filter(None, [d["zuletzt_t"], h["t"]]), default=h["t"])
        for p in h["bank"]:
            d = eintrag(p)
            d["w"] += gew[idx] * (0.4 if p.get("ein") else 0.1)
            d["k"] += 1
            d["zuletzt_t"] = max(filter(None, [d["zuletzt_t"], h["t"]]), default=h["t"])

    # Kaderspielerinnen ohne Einsatz in den letzten Spielen ergänzen (für Ausfälle und Bank)
    for r in kader.rows:
        if r["slug"] == slug and r["name"] not in spieler:
            spieler[r["name"]] = {"n": nach(r["name"]), "voll": r["name"], "pos": r["pos"], "y": [], "s": 0, "k": 0,
                                  "zuletzt_s": False, "zuletzt_t": None, "w": 0.0}

    for key, d in spieler.items():
        if d.get("lp"):  # Position aus der Spielfeldgrafik des jüngsten Startelf-Einsatzes
            d["kp"] = d["pos"]
            d["pos"] = d["lp"]
            d["pos_quelle"] = "Grafik"
        elif not d["pos"]:  # Position aus der Spielfeldgrafik schätzen
            y = sum(d["y"]) / len(d["y"]) if d["y"] else 0.6
            d["pos"] = "TW" if y < 0.12 else "ABW" if y < 0.45 else "MF" if y < 0.75 else "ST"
            d["pos_quelle"] = "Grafik"
        # Basisstufe
        d["quote"] = d["w"] / sum(gew) if gew else 0
        q = d["quote"]
        if luecke:
            d["stufe"] = None
        else:
            d["stufe"] = 4 if q >= SICHER_AB else 3 if q >= .55 else 2 if q >= .3 else 1
        n = len(letzte)
        d["regeln"] = [] if luecke else [f"{d['s']}/{n} Startelf, {d['k']}/{n} im Kader, Einsatzwert {round(q * 100)} %"]
        d["grund"] = ""

        # Status anwenden (neuestes zuerst), verfallen lassen bei späterem Kadereinsatz
        evs = sorted(status_ev.get((slug, key), []), key=lambda e: e["t"] or datetime.min.replace(tzinfo=TZ))
        aus, kappe, hoch = False, None, False
        for e in evs:
            t = e["t"]
            if t and t > anstoss:
                continue
            spaeter_gespielt = d["zuletzt_t"] and t and d["zuletzt_t"] > t
            if e["art"] == "gesperrt":
                vorbei = rueckkehr_vorbei(e["rueckkehr"], anstoss, md)
                if vorbei is None:  # ohne Zeitraum: gilt für das erste Ligaspiel nach der Meldung
                    vorbei = bool(spaeter_gespielt) or gesperrt_ab.get(t, False)
                if not vorbei and not spaeter_gespielt:
                    aus, d["grund"] = True, "gesperrt"
                    d["regeln"].append(f"Sperre ({e['quelle']})")
            elif e["art"] == "raus":
                vorbei = rueckkehr_vorbei(e["rueckkehr"], anstoss, md)
                if spaeter_gespielt or vorbei:
                    continue
                aus, d["grund"] = True, grund_kurz(e["grund"], "raus")
                d["regeln"].append(f"Ausfall: {d['grund']} ({e['quelle']})")
            elif e["art"] == "fraglich":
                if spaeter_gespielt:
                    continue
                aus, kappe = False, 2
                d["regeln"].append(f"fraglich ({e['quelle']})")
            elif e["art"] == "zurueck":
                aus, hoch = False, True
            elif e["art"] == "fit":
                aus, kappe = False, None
        if (slug, key) in sperre_letztes:
            aus, d["grund"] = True, "gesperrt"
            d["regeln"].append("Platzverweis im letzten Spiel")

        # Personal-Hinweise nach dem letzten Spiel
        letztes_t = letzte[0]["t"] if letzte else None
        for hn in hinweise:
            if hn["slug"] != slug or not hn["t"] or (letztes_t and hn["t"] <= letztes_t) or hn["t"] > anstoss:
                continue
            if not (schluessel(d["n"]) & schluessel(nach(hn["spielerin"]))) and d["n"] not in hn["headline"]:
                continue
            tw_nr1 = d["pos"] == "TW" and d["quote"] >= .55  # Torhüterin: kein Kurzeinsatz, kein Joker (Finn 13.11.2026)
            if d["stufe"] is not None and COMEBACK.search(hn["headline"]) and not tw_nr1:
                kappe = 2 if kappe is None else min(kappe, 2)
                d["regeln"].append("Comeback nach Pause (news): Startelf höchstens unsicher")
            elif d["stufe"] is not None and KURZ.search(hn.get("volltext") or "") and d["pos"] != "TW":
                kappe = 1 if kappe is None else min(kappe, 1)
                d["regeln"].append("Kurzeinsatz gemeldet (news): Startelf höchstens unwahrscheinlich")
            elif d["stufe"] is not None and HOCH.search(hn["headline"]):
                d["stufe"] = min(4 if d["quote"] >= .9 else 3, max(d["stufe"], min(3, d["stufe"] + 1)))  # sicher nur ab 90 % Einsatzwert (Finn 08.11.2026)
                d["regeln"].append("Hinweis Startelf (news)")
            elif d["stufe"] is not None and RUNTER.search(hn["headline"]):
                d["stufe"] = max(1, d["stufe"] - 1)
                d["regeln"].append("Hinweis Bank/Pause (news)")

        if d["stufe"] is not None:
            if hoch and d["pos"] == "TW" and d["quote"] >= .55:
                d["stufe"], kappe = max(d["stufe"], 3), None
                d["regeln"].append("Nummer 1 im Tor zurück: Torhüterinnen werden kaum eingewechselt, sie steht wieder im Tor")
            elif hoch and d["stufe"] < 2:
                d["stufe"] = min(2, d["stufe"] + 1)
                d["regeln"].append("Rückkehr: +1, höchstens Unsicher")
            if kappe is not None:
                d["stufe"] = min(d["stufe"], kappe)
            if englisch and d["stufe"] == 4 and d["pos"] != "TW":
                d["stufe"] = 3
                d["regeln"].append("Englische Woche: höchstens Erwartet")
        if aus:
            d["stufe"] = 0

        # Redaktionelle Einschätzung (engine/prognose_anpassungen.json) hat das letzte Wort
        for an in ANPASSUNGEN:
            if NEWS_ZU_SLUG.get(an.get("verein")) != slug:
                continue
            if not (schluessel(an["spielerin"]) & (schluessel(key) | schluessel(d["n"]))):
                continue
            if an.get("bis") and anstoss > datum(an["bis"]).replace(hour=23, minute=59):
                continue
            if an.get("spiel") and an["spiel"] not in spiel["ma"]:
                continue
            alt = d["stufe"]
            if an.get("stufe") in STUFE_NR:
                d["stufe"] = STUFE_NR[an["stufe"]]
            elif an.get("delta") and d["stufe"]:  # ein Ausfall (Stufe 0) wird nie durch delta angehoben (Finn 05.11.2026, Viggósdóttir)
                d["stufe"] = max(1, min(4, d["stufe"] + int(an["delta"])))
            if d["stufe"] == 0:
                d["grund"] = an.get("grund_kurz") or d["grund"] or "fehlt"
            if d["stufe"] != alt or an.get("grund"):
                d["regeln"].append("Einschätzung WOSOINSIDER: " + an.get("grund", ""))
                d["redaktion"] = True

    # Torhüterin (Finn 07.11.2026, Reimann/Barth): Ist die Nummer 1 fraglich oder unwahrscheinlich, rückt die Vertreterin
    # entsprechend auf, sonst stünde auf der einzigen TW-Position niemand mit realistischer Chance. Vertreterin = wer im
    # letzten Pokal- oder Europapokalspiel im Tor begann, sonst die TW mit dem nächsthöheren Einsatzwert.
    tws = sorted([k for k, d in spieler.items() if d["pos"] == "TW" and d["stufe"] != 0], key=lambda k: spieler[k]["quote"], reverse=True)
    if len(tws) >= 2 and spieler[tws[0]]["stufe"] is not None and spieler[tws[0]]["stufe"] <= 2:
        nr1 = spieler[tws[0]]
        pk = POKAL_TW.get(slug, set())
        vert = next((k for k in tws[1:] if spieler[k]["n"] in pk), tws[1])
        d = spieler[vert]
        ziel = 3 if nr1["stufe"] <= 1 else 2
        if d["stufe"] is not None and d["stufe"] < ziel:
            d["stufe"] = ziel
            d["regeln"].append(f"vertritt {nr1['n']} ({STUFEN[nr1['stufe']]})" + (", stand im letzten Pokalspiel im Tor" if d["n"] in pk else ""))

    # Formation aus der letzten Startelf (Linien der Spielfeldgrafik, sonst Kaderpositionen)
    formation = {p: 0 for p in POS}
    if letzte and letzte_formation:
        for p in letzte[0]["start"]:
            formation[p["lp"]] += 1
    elif letzte:
        for p in letzte[0]["start"]:
            r = kader.finde(slug, voll=p["slug"].replace("-", " "), nachname=p["n"])
            k = r["name"] if r else p["n"]
            formation[spieler[k]["pos"]] += 1
    if sum(formation.values()) != 11 or formation["TW"] != 1:
        formation = {**{p: 0 for p in POS}, "TW": 1, "ABW": 4, "MF": 3, "ST": 3}

    def score(d):
        st = d["stufe"] if d["stufe"] is not None else 2
        return (st, d["quote"], d["zuletzt_s"])

    verfuegbar = {k: d for k, d in spieler.items() if d["stufe"] != 0 and (d["k"] > 0 or d.get("redaktion"))}
    # ohne Einsatz in den letzten Spielen: nur als Notnagel
    reserve = {k: d for k, d in spieler.items() if d["stufe"] != 0 and d["k"] == 0}
    elf, slot = [], {}  # slot: Position, auf der die Spielerin in dieser Formation steht
    def mitte(d):  # True zentral, False außen, None unbekannt (aus den Startelf-Grafiken)
        xs = d.get("xs") or []
        return None if not xs else sorted(xs)[len(xs) // 2] < 0.22  # Median, ein Ausreißer ändert die Rolle nicht
    for p in POS:
        pool = sorted([k for k, d in verfuegbar.items() if d["pos"] == p and k not in elf], key=lambda k: score(spieler[k]), reverse=True)
        neu = pool[:formation[p]]
        if p == "ABW" and letzte and formation[p] == 4:  # nur Viererkette: zwei innen, zwei außen
            # Zentrale und äußere Plätze aus der letzten Startelf getrennt besetzen (Finn 05.11.2026: Naschenweng nie IV)
            vor = [q for q in letzte[0]["start"] if q.get("lp") == "ABW"] if letzte_formation else []
            n_c = sum(1 for q in vor if abs(q.get("x", 0.5) - 0.5) < 0.22) if len(vor) == formation[p] else 2
            neu = list(pool[:formation[p]]); rest = pool[formation[p]:]
            for zu_viel, fehlt in ((False, True), (True, False)):  # erst zu viele Außen, dann zu viele Innen
                soll = formation[p] - n_c if zu_viel is False else n_c
                while sum(1 for k in neu if mitte(spieler[k]) is zu_viel) > soll:
                    ers = next((k for k in rest if mitte(spieler[k]) is fehlt and (spieler[k]["stufe"] if spieler[k]["stufe"] is not None else 2) >= 2), None)
                    if not ers:
                        break
                    raus = [k for k in neu if mitte(spieler[k]) is zu_viel][-1]
                    neu[neu.index(raus)] = ers; rest.remove(ers)
                    spieler[ers]["regeln"].append(f"spielt {'innen' if fehlt else 'außen'} statt {spieler[raus]['n']}, wie in der letzten Startelf")
        if len(neu) < formation[p] and p in MITTE:  # Mittelfeld: auch Spielerinnen anderer Mittelfeldlinien
            pool = sorted([k for k, d in verfuegbar.items() if d["pos"] in MITTE and k not in elf + neu and not (d.get("lp") and formation.get(d["pos"]))],
                          key=lambda k: score(spieler[k]), reverse=True)
            neu += pool[:formation[p] - len(neu)]
        for k in neu:
            slot[k] = p
        elf += neu
    # Lücken (zu wenige Spielerinnen einer Position) mit den nächstbesten Feldspielerinnen füllen
    offen = [p for p in POS for _ in range(formation[p] - sum(1 for k in elf if slot.get(k) == p))]
    while len(elf) < 11:
        pool = sorted([k for k, d in {**verfuegbar, **reserve}.items() if k not in elf and (d["pos"] != "TW" or not any(spieler[x]["pos"] == "TW" for x in elf))],
                      key=lambda k: score(spieler[k]), reverse=True)
        if not pool:
            break
        elf.append(pool[0])
        p = next((q for q in offen if q == spieler[pool[0]]["pos"] or (q in MITTE and spieler[pool[0]]["pos"] in MITTE)), offen[0] if offen else spieler[pool[0]]["pos"])
        if p in offen:
            offen.remove(p)
        slot[pool[0]] = p

    def chip(k):
        d = spieler[k]
        c = {"n": d["n"], "voll": d["voll"], "p": slot.get(k, d["pos"])}
        if d.get("kp") and d["kp"] != c["p"]:
            c["kp"] = d["kp"]  # Kickbase-Position, falls abweichend
        if d["stufe"] is not None:
            c["st"] = STUFEN[d["stufe"]]
        if d["regeln"]:
            c["warum"] = "; ".join(d["regeln"])
        if d["grund"]:
            c["grund"] = d["grund"]
        return c

    gleich = {}
    for k, d in spieler.items():
        gleich.setdefault(d["n"], set()).add(d["voll"])
    for k, d in spieler.items():
        if len(gleich[d["n"]]) > 1:
            d["n"] = d["voll"].split()[0][0] + ". " + d["n"]
    bank = sorted([k for k, d in verfuegbar.items() if k not in elf and d["k"] >= 1], key=lambda k: score(spieler[k]), reverse=True)[:9]
    # Immer eine Ersatztorhüterin auf der Bank (Finn 01.11.2026): sonst fehlt bei unsicherer Nummer 1 die Alternative
    if not any(spieler[b]["pos"] == "TW" for b in bank):
        # Vorrang: Torhüterin, die im letzten Pokal- oder Europapokalspiel (Aufstellungsmeldung in news.json) begann
        pk = POKAL_TW.get(slug, set())
        tws = sorted([k for k, d in {**verfuegbar, **reserve}.items() if d["pos"] == "TW" and k not in elf],
                     key=lambda k: (spieler[k]["n"] in pk, spieler[k]["k"], score(spieler[k])), reverse=True)
        if tws:
            bank = (bank[:8] if len(bank) >= 9 else bank) + [tws[0]]
    # Auf der Bank höchstens Unsicher (Finn, 28.10.2026): wer nicht in unserer Startelf steht, kann nicht als Erwartet oder Sicher gelten
    for k in bank:
        d = spieler[k]
        if d["stufe"] is not None and d["stufe"] > 2:
            d["stufe"] = 2
            d["regeln"].append("Startelfplätze ihrer Position vergeben, deshalb höchstens Unsicher")
    alternativ = []
    for k in elf:
        d = spieler[k]
        if d["stufe"] is not None and d["stufe"] <= 2:
            sp = slot.get(k, d["pos"])
            schon = [a["fuer"] for a in alternativ]
            ersatz = [b for b in bank if spieler[b]["pos"] == sp and b not in schon] \
                or [b for b in bank if sp in MITTE and spieler[b]["pos"] in MITTE and b not in schon] \
                or [b for b in bank if spieler[b]["pos"] != "TW" and sp != "TW" and b not in schon]
            if ersatz:
                alternativ.append({"statt": spieler[k]["n"], "fuer": ersatz[0], "p": sp})
                e = spieler[ersatz[0]]
                # Alternative für eine unwahrscheinliche Startelf-Spielerin ist mindestens Unsicher (Finn 07.11.2026, Barth)
                if d["stufe"] <= 1 and e["stufe"] is not None and e["stufe"] < 2:
                    e["stufe"] = 2
                    e["regeln"].append(f"Alternative für {d['n']} ({STUFEN[d['stufe']]}), deshalb mindestens Unsicher")
    alternativ = [{"statt": a["statt"], "fuer": spieler[a["fuer"]]["n"], "fuer_st": STUFEN.get(spieler[a["fuer"]]["stufe"]), "p": a["p"]} for a in alternativ]
    # Ausgeschlossen: nur wer zuletzt im Kader stand oder einen gemeldeten Status hat
    raus = [k for k, d in spieler.items() if d["stufe"] == 0 and (d["k"] > 0 or status_ev.get((slug, k)) or (slug, k) in sperre_letztes)]
    raus.sort(key=lambda k: (-spieler[k]["s"], -spieler[k]["k"], spieler[k]["n"]))

    ordnung = {p: i for i, p in enumerate(POS)}
    elf.sort(key=lambda k: (ordnung.get(slot.get(k, spieler[k]["pos"]), 9), spieler[k].get("lo", 9)))
    return {"typ": "prognose", "formation": "-".join(str(formation[p]) for p in POS[1:] if formation[p]),
            "startelf": [chip(k) for k in elf], "bank": [chip(k) for k in bank],
            "alternativ": alternativ, "ausgeschlossen": [chip(k) for k in raus],
            "basis": [h["ma"] for h in letzte], **({"datenluecke": "weniger als 3 Spiele mit Aufstellung"} if luecke else {})}


def offiziell(slug, seite, auf, kader, tore=(), seite_tor=""):
    ordnung = {p: i for i, p in enumerate(POS)}
    formation = linien(auf[seite]["start"])

    def chip(p, start):
        r = kader.finde(slug, voll=p["slug"].replace("-", " "), nachname=p["n"])
        pos = (p.get("lp") if start else None) or (r["pos"] if r else ("TW" if p.get("y", .5) < .12 else "ABW" if p.get("y", .5) < .45 else "MF" if p.get("y", .5) < .75 else "ST"))
        c = {"n": p["n"], "voll": r["name"] if r else p["slug"].replace("-", " ").title(), "p": pos}
        if r and r["pos"] != pos:
            c["kp"] = r["pos"]  # Kickbase-Position, falls abweichend
        if p.get("nr"):
            c["nr"] = p["nr"]
        if start and p.get("x") is not None and p.get("lp"):
            c["x"] = p["x"]  # Seite laut offizieller Grafik (0 links, 1 rechts), Finn 06.11.2026
        t = [x["min"] for x in tore if x["seite"] == seite_tor and not x.get("et") and schluessel(x["n"]) & schluessel(p["n"])]
        if t:
            c["tore"] = len(t)
        if p.get("rot") or p.get("rot_min"):
            c["rot"] = True
            if p.get("rot_min"):
                c["rot_min"] = p["rot_min"]
            if p.get("gelb") or p.get("gelb_min"):
                c["gr"] = True  # Gelb-Rot: erst Gelb, dann Platzverweis
                if p.get("gelb_min"):
                    c["gelb_min"] = p["gelb_min"]
        elif p.get("gelb") or p.get("gelb_min"):
            c["gelb"] = True
            if p.get("gelb_min"):
                c["gelb_min"] = p["gelb_min"]
        if p.get("aus") is not None:  # auch Eingewechselte, die wieder ausgewechselt wurden
            c["aus"] = str(p["aus"])
        if not start and "ein" in p:
            c["ein"] = bool(p["ein"])
            if p.get("ein_min") is not None:
                c["ein_min"] = str(p["ein_min"])  # Einwechselminute, z. B. "62"
        c["_o"] = (ordnung.get(pos, 9), p.get("lo", 9))
        return c

    s = [chip(p, True) for p in auf[seite]["start"]]
    s.sort(key=lambda c: c["_o"])
    b = [chip(p, False) for p in auf[seite]["bank"]]
    for c in s + b:
        c.pop("_o")
    eindeutig(s + b)
    return {"typ": "offiziell", **({"formation": formation} if formation else {}), "startelf": s, "bank": b}


# ---------------------------------------------------------------- Hauptablauf
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kader", default="engine/kader.csv")
    ap.add_argument("--status", default="engine/spielerstatus.csv")
    ap.add_argument("--news", default="news.json")
    ap.add_argument("--cache", default="engine/spielplan_cache.json")
    ap.add_argument("--out", default="spielplan.json")
    ap.add_argument("--anpassungen", default="engine/prognose_anpassungen.json")
    ap.add_argument("--termine", default="engine/termine.json")
    ap.add_argument("--jetzt", help="Testzeit, ISO")
    a = ap.parse_args()

    jetzt = datetime.fromisoformat(a.jetzt).replace(tzinfo=TZ) if a.jetzt else datetime.now(TZ)
    kader = Kader(a.kader)
    try:
        _nw = json.load(open(a.news, encoding="utf-8")).get("meldungen", [])
        _gr = (jetzt - timedelta(days=10)).strftime("%Y-%m-%d")
        for _m in sorted(_nw, key=lambda m: m.get("zeit", "")):
            _au = _m.get("aufstellung") or {}
            if _au.get("wettbewerb") and _m.get("zeit", "")[:10] >= _gr and _m.get("verein") in NEWS_ZU_SLUG:
                POKAL_TW[NEWS_ZU_SLUG[_m["verein"]]] = {x["n"] for x in _au.get("startelf", []) if x.get("p") == "TW"}
    except Exception:
        pass
    try:
        ANPASSUNGEN.extend(json.load(open(a.anpassungen, encoding="utf-8")).get("anpassungen", []))
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    try:
        cache = json.load(open(a.cache, encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        cache = {}
    if cache.get("_v") != 6:  # neue Felder (v6: Eigentore neu eingelesen, Auswechslung Eingewechselter; v5: Kartenminuten; v4: Einwechselminuten; v3: xpos für Linien, gelbe Karten): Spieldetails neu laden
        cache = {"_v": 6, "_md": cache.get("_md", {})}

    start = lies_spieltag("spiele-und-ergebnisse")
    if not start["spiele"] or not start["md"]:
        print(json.dumps({"fehler": "Sportschau-Spielplan nicht lesbar", "geaendert": False}))
        return
    pfade = start["pfade"]
    tage = {start["md"]: start}
    md_cache = cache.setdefault("_md", {})

    def spieltag(md, frisch=False):
        """Spieltagsseite lesen. Komplett beendete Spieltage kommen aus dem Cache, künftige höchstens alle 20 Stunden neu."""
        if md in tage or md not in pfade:
            return tage.get(md)
        c = md_cache.get(str(md))
        if c and not frisch:
            fertig = all(s["status"] == "beendet" for s in c["spiele"])
            nah = any(abs(berlin(s["anstoss_utc"]) - jetzt) < timedelta(days=2) and s["status"] != "beendet" for s in c["spiele"])
            alt = jetzt - datetime.fromisoformat(c["t"]) > timedelta(hours=20)
            if fertig or not (nah or alt):
                tage[md] = {"md": md, "spiele": c["spiele"]}
                return tage[md]
        st = lies_spieltag(pfade[md])
        if st["spiele"]:
            md_cache[str(md)] = {"t": jetzt.isoformat(), "spiele": st["spiele"]}
            tage[md] = st
        elif c:
            tage[md] = {"md": md, "spiele": c["spiele"]}
        return tage.get(md)

    md_cache[str(start["md"])] = {"t": jetzt.isoformat(), "spiele": start["spiele"]}

    # Aktueller Spieltag (Regel seit 28.10.2026): Der Spielplan springt 5 Stunden nach dem letzten regulären
    # Anstoß des Spieltags auf den nächsten um. Regulär = Anstoß höchstens 4 Tage vom mittleren Anstoß des
    # Spieltags entfernt; verlegte Nachholspiele und abgesagte Spiele zählen nicht. Unabhängig von der Vorauswahl der Sportschau.
    def umschalt_zeit(md):
        t = spieltag(md)
        zeiten = sorted(berlin(s["anstoss_utc"]) for s in (t or {}).get("spiele", []) if s.get("status") != "abgesagt" and s.get("anstoss_utc"))
        if not zeiten:
            return None
        mitte = zeiten[len(zeiten) // 2]  # Median: einzelne verlegte Spiele verschieben den Block nicht
        return max(z for z in zeiten if abs(z - mitte) <= timedelta(days=4)) + timedelta(hours=UMSCHALTEN_STUNDEN)
    aktuell = start["md"]
    for _ in range(3):  # vorwärts: aktueller Spieltag ist durch
        u = umschalt_zeit(aktuell)
        if u and jetzt >= u and (aktuell + 1) in pfade:
            aktuell += 1
        else:
            break
    for _ in range(3):  # rückwärts: Sportschau ist schon weiter, unser Umschaltzeitpunkt aber noch nicht erreicht
        u = umschalt_zeit(aktuell - 1) if (aktuell - 1) in pfade else None
        if u and jetzt < u:
            aktuell -= 1
        else:
            break
    # Prognosen nur für den aktuellen und den nächsten Spieltag (plus Nachholspiele), angezeigt wird die ganze Saison
    zeigen = [md for md in (aktuell, aktuell + 1) if md in pfade]
    for md in zeigen:
        spieltag(md, frisch=True)
    alle = []
    for md in sorted(pfade):
        st = spieltag(md)
        if st:
            alle += [{**s, "md": md} for s in st["spiele"]]

    # Nachholspiele: frühere Spieltage mit noch offener Partie
    nachhol = [s for s in alle if s["md"] < min(zeigen) and s["status"] in ("geplant", "live")]

    def details(s):
        """Aufstellung, Tore, Platzverweise. Beendete Spiele aus dem Cache."""
        c = cache.get(s["ma"])
        if c and c.get("beendet"):
            return c
        if s["status"] == "geplant":
            if berlin(s["anstoss_utc"]) - jetzt > timedelta(minutes=90):
                return None
            auf = lies_aufstellung(s["ma"])
            return {"auf": auf, "tore": [], "rot": [], "beendet": False} if auf else None
        auf = lies_aufstellung(s["ma"])
        tore, rot = lies_tore(s["ma"])
        karten_minuten(auf, s["ma"])
        d = {"auf": auf, "tore": tore, "rot": rot, "beendet": s["status"] == "beendet" and auf is not None}
        if d["beendet"]:
            cache[s["ma"]] = d
        return d

    det = {}
    for s in alle:
        if s["status"] in ("beendet", "live") or (s["md"] in zeigen or s in nachhol) and s["status"] == "geplant":
            det[s["ma"]] = details(s)

    # Historie je Verein (beendete Spiele mit Aufstellung, neueste zuerst)
    hist = {v: [] for v in VEREINE}
    for s in sorted(alle, key=lambda s: s["anstoss_utc"], reverse=True):
        d = det.get(s["ma"])
        if s["status"] != "beendet" or not d or not d.get("auf"):
            continue
        for v, seite in ((s["heim"], "home"), (s["gast"], "away")):
            rot_namen = {p["n"] for p in d["auf"][seite]["start"] + d["auf"][seite]["bank"] if p.get("rot")}
            hist[v].append({"ma": s["ma"], "t": berlin(s["anstoss_utc"]), "md": s["md"],
                            "start": d["auf"][seite]["start"], "bank": d["auf"][seite]["bank"], "rot": rot_namen})

    status_ev, hinweise = lade_status(a.status, a.news, kader)

    # Pflichtspiele je Verein (Liga plus Pokal und Europapokal aus termine.json) für die Englische Woche
    kz_zu_slug = {v[2]: k for k, v in VEREINE.items()}
    try:
        termine = json.load(open(a.termine, encoding="utf-8")).get("spiele", [])
    except (FileNotFoundError, json.JSONDecodeError):
        termine = []
        print("WARN termine.json fehlt, Englische Woche nur aus Ligaspielen", file=sys.stderr)
    pflicht = {v: [] for v in VEREINE}
    for s in alle:
        if s["status"] == "abgesagt":
            continue
        t = berlin(s["anstoss_utc"])
        pflicht[s["heim"]].append((t, "L", f"Liga gegen {VEREINE[s['gast']][0]}"))
        pflicht[s["gast"]].append((t, "L", f"Liga bei {VEREINE[s['heim']][0]}"))
    for e in termine:
        v = kz_zu_slug.get(e.get("verein"))
        t = datum(e.get("datum"))
        if not v or not t:
            continue
        name, _, wett = e.get("gegner", "").partition(", ")
        pflicht[v].append((t, e.get("art", "P"), f"{wett or ART_NAME.get(e.get('art'), 'Pflichtspiel')} {'bei' if e.get('ort') == 'A' else 'gegen'} {name}"))

    def sperre_aus_letztem(v, anstoss):
        h = [x for x in hist[v] if x["t"] < anstoss]
        if not h:
            return set()
        out = set()
        for n in h[0]["rot"]:
            r = kader.finde(v, nachname=n)
            out.add((v, r["name"] if r else n))
        return out

    def gesperrt_ab_fuer(v):
        """Für Sperr-Meldungen ohne Zeitraum: Spiele des Vereins nach der Meldung -> Sperre verbüßt."""
        out = {}
        for (slug, _), evs in status_ev.items():
            if slug != v:
                continue
            for e in evs:
                if e["art"] == "gesperrt" and e["t"]:
                    out[e["t"]] = any(x["t"] > e["t"] for x in hist[v])
        return out

    nachhol_ma = {s["ma"] for s in nachhol}

    def partie(s):
        anstoss = berlin(s["anstoss_utc"])
        d = det.get(s["ma"]) or {}
        out = {"id": s["id"], "md": s["md"], "heim": VEREINE[s["heim"]][0], "gast": VEREINE[s["gast"]][0],
               "heim_k": VEREINE[s["heim"]][2], "gast_k": VEREINE[s["gast"]][2],
               "anstoss": anstoss.strftime("%Y-%m-%dT%H:%M"), "status": s["status"],
               "url": SP + s["ma"] + "/liveticker"}
        if s["status"] in ("beendet", "live"):
            out["ergebnis"] = [s["tore_heim"], s["tore_gast"]]
            if s["status"] == "live":
                out["minute"] = s["minute"]
            out["tore"] = [{k: v for k, v in t.items() if k != "voll"} for t in d.get("tore", [])]
            out["platzverweise"] = [{k: v for k, v in t.items() if k != "voll"} for t in d.get("rot", [])]
        auf = d.get("auf")
        bel = {}
        if s["status"] in ("geplant", "live"):
            for slug, k in ((s["heim"], "heim"), (s["gast"], "gast")):
                b = belastung(slug, anstoss, pflicht[slug])
                if b:
                    bel[k] = b
            if bel:
                out["belastung"] = bel
        for slug, seite, gs, schl in ((s["heim"], "home", s["gast"], "heim_aufstellung"), (s["gast"], "away", s["heim"], "gast_aufstellung")):
            if auf:
                out[schl] = offiziell(slug, seite, auf, kader, d.get("tore", []), "heim" if seite == "home" else "gast")
                out[schl]["quelle"] = SP + s["ma"] + "/aufstellung"
            elif s["status"] == "geplant" and (s["md"] in zeigen or s["ma"] in nachhol_ma):
                h = [x for x in hist[slug] if x["t"] < anstoss]
                out[schl] = prognose(slug, gs, s, s["md"], h, kader, status_ev, hinweise,
                                     sperre_aus_letztem(slug, anstoss), gesperrt_ab_fuer(slug),
                                     englisch=(schl[:4] in bel))
        return out

    ergebnis = {"stand": jetzt.strftime("%Y-%m-%dT%H:%M"), "aktuell": aktuell, "saison": "2026/27", "prognose_spieltage": zeigen,
                "hinweis": "Mögliche Aufstellungen sind eine Einschätzung von WOSOINSIDER: Einsätze der letzten fünf Ligaspiele (das jüngste zählt am meisten), "
                           "gemeldete Ausfälle und Sperren, dazu redaktionell abgewogen. In Englischen Wochen stufen wir Feldspielerinnen höchstens als Erwartet ein. "
                           "Keine Quelle behauptet sie. Offizielle Aufstellungen ca. 60 Minuten vor Anpfiff.",
                "quelle": {"name": "Sportschau", "url": SP + "spiele-und-ergebnisse"},
                "spieltage": []}
    for md in sorted(tage):
        spiele = sorted(tage[md]["spiele"], key=lambda s: (s["anstoss_utc"], s["id"]))
        eintrag = {"nr": md, "partien": [partie({**s, "md": md}) for s in spiele]}
        if md == aktuell and nachhol:
            eintrag["nachholspiele"] = [partie(s) for s in sorted(nachhol, key=lambda s: s["anstoss_utc"])]
        ergebnis["spieltage"].append(eintrag)

    # Änderung erkennen (ohne "stand")
    def fp(x):
        y = dict(x)
        y.pop("stand", None)
        return hashlib.sha1(json.dumps(y, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    try:
        alt = json.load(open(a.out, encoding="utf-8"))
        geaendert = fp(alt) != fp(ergebnis)
    except (FileNotFoundError, json.JSONDecodeError):
        geaendert = True

    json.dump(ergebnis, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    # Cache: beendete Spiele der Saison und Spieltagsseiten (bleiben bis Saisonende gültig)
    json.dump(cache, open(a.cache, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))

    alle_p = [p for t in ergebnis["spieltage"] for p in t["partien"] + t.get("nachholspiele", [])]
    print(json.dumps({"geaendert": geaendert, "spieltage": zeigen, "partien": len(alle_p),
                      "live": sum(p["status"] == "live" for p in alle_p),
                      "offizielle_aufstellungen": sum(1 for p in alle_p for k in ("heim_aufstellung", "gast_aufstellung")
                                                      if p.get(k, {}).get("typ") == "offiziell" and p["status"] == "geplant"),
                      "naechster_anstoss": min((p["anstoss"] for p in alle_p if p["status"] == "geplant"), default=None)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
