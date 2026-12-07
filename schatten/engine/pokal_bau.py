#!/usr/bin/env python3
"""Aufstellungen aus DFB-Pokal und Champions League für Bundesliga-Vereine (Feld "spiel_aufstellung" in Spielberichten).

Aufruf (im Ordner fbl):
  python3 engine/pokal_bau.py --termine engine/termine.json --spielplan spielplan.json --kader engine/kader.csv --out pokal_aufstellungen.json

Liest beendete Pflichtspiele außerhalb der Liga aus engine/termine.json (art P oder E, Anstoß vor 2 bis 96 Stunden),
holt die Aufstellung von der Sportschau (Spielseite /aufstellung, wie engine/spielplan_bau.py) und vergleicht sie
mit der Startelf des letzten Ligaspiels (spielplan.json). Schreibt je Spiel einen Eintrag:
  {"spiel": "KOE-RBL-2026-10-31", "vereine": ["KOE", "RBL"], "datum": ..., "teams": [<Team>, ...]}
  Team: {"verein", "k", "gegner", "wettbewerb", "ergebnis" (aus Sicht des Vereins), "vergleich" ("8. Spieltag"),
         "tore": [{"min","n","eigen": bool,"vorlage"?,"art"?}] (alle Tore des Spiels nach Minute),
         "startelf": [{"n","p","f"?: "neu","aus"?,"tore"?,"gelb"?,"gelb_min"?,"rot"?,"rot_min"?}], "eingewechselt": [{"n","p","ein_min"}],
         "raus": [{"n","p","wo": "Bank"|"nicht im Kader"}], "ohne_einsatz": ["Name", ...],
         "elfmeterschiessen"?: [{"stand","n","seite","trifft","eigen"}], "ergebnis_ie"?: "4:2" (aus Sicht des Vereins)}
  Startelf und Eingewechselte tragen zusätzlich "vorl" (Anzahl Vorlagen); Eingewechselte auch "tore", Karten und "aus".
Europa Cup hat bei der Sportschau keine Aufstellungen: solche Spiele stehen mit "quelle_fehlt": true in der Datei,
der Lauf baut sie dann von Hand aus dem Spielbericht des Vereins (siehe engine/lauf_auftrag.md).
"""
import argparse, json, os, re, sys, unicodedata
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spielplan_bau as sb  # noqa: E402

BASIS = "https://www.sportschau.de/live-und-ergebnisse/fussball/"
WETTBEWERB = {"P": ("deutschland-dfb-pokal-frauen/", "DFB-Pokal"), "CL": ("uefa-champions-league-frauen/", "Champions League")}
KZ_ZU_SLUG = {v[2]: k for k, v in sb.VEREINE.items()}


def norm(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().strip()


def letzte_elf(spielplan, k, vor):
    """Startelf und Positionen des letzten beendeten Ligaspiels von Verein k vor dem Datum vor."""
    best = None
    for t in spielplan.get("spieltage", []):
        for p in t.get("partien", []) + t.get("nachholspiele", []):
            if p.get("status") != "beendet":
                continue
            d = sb.datum(p.get("anstoss"))
            if not d or d >= vor:
                continue
            for seite in ("heim", "gast"):
                a = p.get(seite + "_aufstellung") or {}
                if p.get(seite + "_k") == k and a.get("typ") == "offiziell" and (best is None or d > best[0]):
                    best = (d, t["nr"], a)
    return best


def karte(c, p):
    """Karten mit Minute (gelb_min, rot_min aus dem Liveticker)."""
    if p.get("rot") or p.get("rot_min"):
        c["rot"] = True
        if p.get("rot_min"):
            c["rot_min"] = p["rot_min"]
    elif p.get("gelb") or p.get("gelb_min"):
        c["gelb"] = True
        if p.get("gelb_min"):
            c["gelb_min"] = p["gelb_min"]
    return c


def tor_liste(tore, seite_tor):
    """Alle Tore des Spiels nach Minute, "eigen": true für Tore des Vereins, mit Vorlage und Art."""
    def num(m):
        a, _, b = str(m).partition("+")
        return int(a or 0) * 100 + int(b or 0)
    out = []
    for t in sorted(tore, key=lambda t: num(t.get("min", "0"))):
        out.append({"min": t.get("min", ""), "n": t["n"], "eigen": t["seite"] == seite_tor,
                    **({"vorlage": t["vorlage"]} if t.get("vorlage") else {}),
                    **({"art": "Eigentor"} if t.get("et") else {"art": t["art"]} if t.get("art") else {})})
    return out


DFB_SEITE = "https://datencenter.dfb.de/competitions/dfb-pokal-1132/seasons/2026-27"
_DFB = {}


def _dfb_get(url):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "WOSOINSIDER (+https://wosoinsider.de)"})
    return urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore")


def elfmeterschiessen(heim_slug, gast_slug):
    """Elfmeterschießen aus dem DFB-Datencenter (Sportschau führt es nicht): [{"stand","n","seite": "heim"|"gast","trifft": bool}].
    Finn 01.11.2026: Torschützinnen im Elfmeterschießen im Spielbericht zeigen. Leere Liste, wenn keins oder Seite nicht erreichbar."""
    import html as H
    try:
        if "liste" not in _DFB:
            _DFB["liste"] = sorted(set(re.findall(r'https://datencenter\.dfb\.de/matches/([a-z0-9-]+-\d{6,})', _dfb_get(DFB_SEITE))))
        kenn = lambda sl: max([t for t in sl.split("-") if len(t) > 3 and t not in ("frauen", "damen")] or [sl], key=len)
        kh, kg = kenn(heim_slug), kenn(gast_slug)
        m = next((x for x in _DFB["liste"] if 0 <= x.find(kh) < x.find(kg)), None)
        if not m:
            return []
        h = _dfb_get("https://datencenter.dfb.de/matches/" + m)
    except Exception as e:
        print(f"WARN DFB Elfmeterschießen: {e}", file=sys.stderr)
        return []
    i = h.find(">Elfmeterschießen<")
    if i < 0:
        return []
    teil = h[i:h.find("m-MatchDetails-lineup", i) if h.find("m-MatchDetails-lineup", i) > 0 else len(h)]
    out = []
    for item in teil.split('class="m-MatchDetails-history-item"')[1:]:
        stand = re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", (re.findall(r'history-minute">(.*?)</div>', item, re.S) or [""])[0]))
        for ev in item.split('m-MatchDetails-history-event m-MatchDetails-history-event--')[1:]:
            if ev.startswith(("home is-empty", "away is-empty")):
                continue
            seite = "heim" if ev.startswith("home") else "gast"
            seg = re.findall(r'history-event-text-segment">(.*?)</div>', ev, re.S)
            txt = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", " ".join(seg))).replace("\xa0", " ")).strip()
            mt = re.match(r"(.+?) (trifft|verschießt|scheitert.*|vergibt.*)$", txt)
            if mt:
                out.append({"stand": stand, "n": mt.group(1).strip(), "seite": seite, "trifft": mt.group(2) == "trifft"})
    return out


def team(auf, seite, k, gegner_name, wettbewerb, ergebnis, vorher, kader):
    slug = KZ_ZU_SLUG[k]
    md, la = (vorher[1], vorher[2]) if vorher else (None, {"startelf": [], "bank": []})
    pos_alt = {norm(x["n"]): x.get("p") for x in la.get("startelf", []) + la.get("bank", [])}
    elf_alt = [x for x in la.get("startelf", [])]
    elf_alt_n = {norm(x["n"]) for x in elf_alt}

    def pos(p):
        if norm(p["n"]) in pos_alt and pos_alt[norm(p["n"])]:
            return pos_alt[norm(p["n"])]
        r = kader.finde(slug, voll=p["slug"].replace("-", " "), nachname=p["n"])
        return r["pos"] if r else "MF"

    a = auf[seite]
    eig = "heim" if seite == "home" else "gast"
    vorl_n = [norm(t["vorlage"]) for t in auf.get("_tore", []) if t["seite"] == eig and t.get("vorlage") and not t.get("et")]

    def scorer(c, p):
        """Tore und Vorlagen der Spielerin (Finn 01.11.2026: im Spielbericht am Foto kennzeichnen)."""
        n_t = sum(1 for t in tore_n if t == norm(p["n"]))
        if n_t:
            c["tore"] = n_t
        n_v = sum(1 for v in vorl_n if v == norm(p["n"]) or v.split()[-1:] == norm(p["n"]).split()[-1:])
        if n_v:
            c["vorl"] = n_v
        return c
    tore_n = [norm(t["n"]) for t in auf.get("_tore", []) if t["seite"] == ("heim" if seite == "home" else "gast") and not t.get("et")]
    start = []
    for p in a["start"]:
        c = {"n": p["n"], "p": pos(p)}
        if elf_alt_n and norm(p["n"]) not in elf_alt_n:
            c["f"] = "neu"
        if p.get("aus") is not None:
            c["aus"] = str(p["aus"])
        scorer(c, p)
        karte(c, p)
        start.append(c)
    ordnung = {x: i for i, x in enumerate(sb.POS)}
    start.sort(key=lambda c: ordnung.get(c["p"], 9))
    jetzt = {norm(p["n"]) for p in a["start"]}
    bank_n = {norm(p["n"]) for p in a["bank"]}
    ein = sorted([karte(scorer({"n": p["n"], "p": pos(p), **({"ein_min": str(p["ein_min"])} if p.get("ein_min") is not None else {}),
                                **({"aus": str(p["aus"])} if p.get("aus") is not None else {})}, p), p)
                  for p in a["bank"] if p.get("ein")], key=lambda c: int(c.get("ein_min", 99)))
    raus = [{"n": x["n"], "p": x.get("p"), "wo": "Bank" if norm(x["n"]) in bank_n else "nicht im Kader"}
            for x in elf_alt if norm(x["n"]) not in jetzt]
    return {"verein": sb.VEREINE[slug][0], "k": k, "gegner": gegner_name, "wettbewerb": wettbewerb, "ergebnis": ergebnis,
            "tore": tor_liste(auf.get("_tore", []), "heim" if seite == "home" else "gast"),
            **({"vergleich": f"{md}. Spieltag"} if md else {}), "startelf": start, "eingewechselt": ein, "raus": raus,
            "ohne_einsatz": [p["n"] for p in a["bank"] if not p.get("ein")]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--termine", default="engine/termine.json")
    ap.add_argument("--spielplan", default="spielplan.json")
    ap.add_argument("--kader", default="engine/kader.csv")
    ap.add_argument("--out", default="pokal_aufstellungen.json")
    ap.add_argument("--stunden", type=int, default=96)
    ap.add_argument("--jetzt", help="Testzeit, ISO")
    a = ap.parse_args()
    jetzt = sb.datum(a.jetzt) if a.jetzt else datetime.now(sb.TZ)
    termine = json.load(open(a.termine, encoding="utf-8")).get("spiele", [])
    spielplan = json.load(open(a.spielplan, encoding="utf-8"))
    kader = sb.Kader(a.kader)

    faellig, gesehen = [], set()
    for t in termine:
        d = sb.datum(t.get("datum"))
        if not d or not (jetzt - timedelta(hours=a.stunden) <= d <= jetzt - timedelta(hours=2)):
            continue
        art = t.get("art")
        typ = "P" if art == "P" else "CL" if "champions" in (t.get("gegner") or "").lower() else "EC" if art == "E" else None
        if not typ:
            continue
        schl = (typ, t.get("datum"), tuple(sorted([t["verein"], t.get("gegner_k", "")])))
        if schl in gesehen:
            continue
        gesehen.add(schl)
        faellig.append((typ, d, t))

    out, seiten_cache = [], {}
    for typ, d, t in faellig:
        k = t["verein"]
        gegner_name = re.sub(r",\s*(Pokal|Champions League|Europa Cup).*$", "", t.get("gegner", "")).strip()
        eintrag = {"spiel": f"{k}-{t.get('gegner_k') or norm(gegner_name).replace(' ', '-')[:20]}-{d.date()}",
                   "vereine": [x for x in (k, t.get("gegner_k")) if x], "datum": t["datum"],
                   "wettbewerb": "Europa Cup" if typ == "EC" else WETTBEWERB[typ][1]}
        if typ == "EC":
            out.append({**eintrag, "quelle_fehlt": True, "hinweis": "Aufstellung aus dem Spielbericht des Vereins übernehmen"})
            continue
        pfad, wname = WETTBEWERB[typ]
        if pfad not in seiten_cache:
            seiten_cache[pfad] = sb.get(BASIS + pfad)
        slug = KZ_ZU_SLUG[k]
        ma = next((m for m in sorted(set(re.findall(r"ma\d{8}/[a-z0-9-]+_[a-z0-9-]+", seiten_cache[pfad])))
                   if slug in m.split("/")[1].split("_")), None)
        if ma and ma in gesehen:
            continue
        gesehen.add(ma)
        if not ma:
            out.append({**eintrag, "quelle_fehlt": True, "hinweis": "Spiel bei der Sportschau nicht gefunden"})
            continue
        sb.SP = BASIS + pfad
        auf = sb.lies_aufstellung(ma)
        if not auf:
            out.append({**eintrag, "quelle_fehlt": True, "hinweis": "Aufstellung noch nicht veröffentlicht"})
            continue
        tore, _ = sb.lies_tore(ma)
        sb.karten_minuten(auf, ma)
        auf["_tore"] = tore
        heim_slug, gast_slug = ma.split("/")[1].split("_")
        th, tg = sum(1 for x in tore if x["seite"] == "heim"), sum(1 for x in tore if x["seite"] == "gast")
        teams = []
        elf = elfmeterschiessen(heim_slug, gast_slug) if th == tg else []
        for seite, s_slug, o_slug, erg in (("home", heim_slug, gast_slug, f"{th}:{tg}"), ("away", gast_slug, heim_slug, f"{tg}:{th}")):
            if s_slug not in sb.VEREINE:
                continue
            kk = sb.VEREINE[s_slug][2]
            gname = sb.VEREINE[o_slug][0] if o_slug in sb.VEREINE else (gegner_name if s_slug == slug else o_slug.replace("-", " ").title())
            tm = team(auf, seite, kk, gname, wname, erg, letzte_elf(spielplan, kk, d), kader)
            if elf:
                eig = "heim" if seite == "home" else "gast"
                tm["elfmeterschiessen"] = [{**x, "eigen": x["seite"] == eig} for x in elf]
                tm["ergebnis_ie"] = f"{sum(1 for x in elf if x['seite'] == eig and x['trifft'])}:{sum(1 for x in elf if x['seite'] != eig and x['trifft'])}"
            teams.append(tm)
        out.append({**eintrag, "vereine": [x["k"] for x in teams], "quelle": sb.SP + ma + "/aufstellung", "teams": teams})

    json.dump({"stand": jetzt.strftime("%Y-%m-%dT%H:%M"), "spiele": out}, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"spiele": len(out), "mit_aufstellung": sum(1 for x in out if x.get("teams")),
                      "ohne_quelle": [x["spiel"] for x in out if x.get("quelle_fehlt")]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
