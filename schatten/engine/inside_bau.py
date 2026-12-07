#!/usr/bin/env python3
"""WOSOINSIDER Inside: sammelt Fakten fuer den Reiter "Inside" ohne KI.

Quelle sind die Sportschau-Seiten der Frauen-Bundesliga (Spielstatistiken, Liveticker,
Elfmeterliste) plus spielplan.json und engine/termine.json (Pokal und Europapokal, von Hand gepflegt).
Beendete Spiele werden in engine/inside_cache.json gespeichert und nicht erneut geladen.

Aufruf:
  python3 engine/inside_bau.py --spielplan spielplan.json --termine engine/termine.json \
      --cache engine/inside_cache.json --out inside_daten.json
Ausgabe: inside_daten.json mit Tabelle, Rotation, Spielerinnen-Verlaeufen, Form-Kandidaten,
Standard-Belegen, Elfmetern, Karten, naechsten Spielen und Belastungskalender. Die Texte fuer
inside.json schreibt danach der woechentliche Lauf.
"""
import argparse, collections, datetime as dtm, html, json, math, re, sys, time, urllib.request

BASE = "https://www.sportschau.de/live-und-ergebnisse/fussball/deutschland-bundesliga-frauen"
UA = {"User-Agent": "Mozilla/5.0 (WOSOINSIDER; privat)"}
STATS = ["ballkontakte", "paesse", "zweikaempfe", "torschuesse", "fouls-veruebt", "gefoult-worden"]

# Kuerzel, Stadt-Koordinaten fuer Reisewege (Luftlinie)
KZ = [("Bayern", "FCB"), ("Wolfsburg", "WOB"), ("Frankfurt", "SGE"), ("Leverkusen", "B04"), ("Köln", "KOE"),
      ("Leipzig", "RBL"), ("Werder", "SVW"), ("Bremen", "SVW"), ("Freiburg", "SCF"), ("Union", "FCU"),
      ("Stuttgart", "VFB"), ("Hoffenheim", "TSG"), ("Hamburg", "HSV"), ("Nürnberg", "FCN"), ("Mainz", "M05")]
ORT = {"FCB": (48.21, 11.57), "WOB": (52.43, 10.79), "SGE": (50.12, 8.63), "B04": (51.04, 7.0), "KOE": (50.94, 6.94),
       "RBL": (51.34, 12.37), "SVW": (53.07, 8.84), "SCF": (47.99, 7.84), "FCU": (52.46, 13.57), "VFB": (48.78, 9.18),
       "TSG": (49.27, 8.85), "HSV": (53.59, 9.9), "FCN": (49.43, 11.12), "M05": (49.98, 8.22)}


def kz(name):
    for k, v in KZ:
        if k in name:
            return v
    return None


def km(a, b):
    (la1, lo1), (la2, lo2) = a, b
    la1, lo1, la2, lo2 = map(math.radians, (la1, lo1, la2, lo2))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return round(2 * 6371 * math.asin(math.sqrt(h)))


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:
            time.sleep(2 + 2 * i)
    return ""


def txt(x):
    x = re.sub(r"<script.*?</script>|<style.*?</style>", "", x, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()


def rows(page):
    tb = re.findall(r"<table.*?</table>", page, flags=re.S)
    out = []
    if not tb:
        return out
    for tr in re.findall(r"<tr.*?</tr>", tb[0], flags=re.S):
        c = [txt(x) for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S)]
        if len(c) >= 5 and c[2] and c[2] != "Name":
            out.append(c)
    return out


def num(x):
    try:
        return int(x)
    except Exception:
        return 0


def lade_spiel(base):
    """Laedt alle Statistikseiten und den Ticker eines beendeten Spiels."""
    P = {}

    def rec(r):
        n = r[2]
        if n not in P:
            P[n] = dict(n=n, team=r[3], k=kz(r[3]), min=num(r[4]), start=1, bk=0, p_ok=0, p_ges=0, zk_w=0, zk_ges=0,
                        tore=0, sch=0, fouls=0, gef=0)
        return P[n]
    for s in STATS:
        page = get(f"{base}/spiel-statistik-{s}")
        for r in rows(page):
            d = rec(r)
            if s == "ballkontakte": d["bk"] = num(r[-1])
            elif s == "paesse": d["p_ok"], d["p_ges"] = num(r[5]), num(r[7]) if len(r) > 7 else 0
            elif s == "zweikaempfe": d["zk_w"], d["zk_ges"] = num(r[5]), num(r[7]) if len(r) > 7 else 0
            elif s == "torschuesse": d["tore"], d["sch"] = num(r[5]), num(r[7]) if len(r) > 7 else 0
            elif s == "fouls-veruebt": d["fouls"] = num(r[5])
            elif s == "gefoult-worden": d["gef"] = num(r[5])
        time.sleep(0.4)
    t = txt(get(f"{base}/liveticker"))
    subs = {s.strip() for s in re.findall(r"Einwechslung bei [^:]+: ([^0-9]+?) (?=\d|\+|$)", t)}
    for n, d in P.items():
        if n in subs or any(n in x.split() or x.split()[-1] == n.split()[-1] for x in subs if x):
            d["start"] = 0
    namen = {}
    for n in P:
        namen.setdefault(n.split()[-1], n)
    tore, belege, karten, elfer_fehl = [], [], [], []
    for ev in re.split(r"(?=(?:\d{1,3}\.|\+\d+) (?:\d{1,3}\. )?\d\d:\d\d )", t):
        gm = re.search(r"Tooor für ([^,]+), (\d+:\d+) durch (.+?) (?=[A-ZÄÖÜ][a-zäöüß]+ |$)", ev)
        if gm:
            mi = re.match(r"(\d{1,3})", ev)
            tore.append(dict(team=kz(gm.group(1)), stand=gm.group(2), schuetzin=gm.group(3).strip(),
                             min=mi.group(1) if mi else "", text=ev[gm.end():gm.end() + 420].strip()))
        mv = re.search(r"Elfmeter verschossen von ([^,]+), ", ev)
        if mv:
            elfer_fehl.append(mv.group(1).strip())
        for a, n, tm in re.findall(r"(Gelb-Rote Karte|Rote Karte|Gelbe Karte) für ([^()]+) \(([^)]+)\)", ev):
            karten.append(dict(art=a, n=n.strip(), k=kz(tm)))
        for sent in re.split(r"(?<=[.!?])\s+", ev):
            if not re.search(r"Ecke|Eckball|Eckstoß|Freistoß", sent):
                continue
            for sn, n in namen.items():
                if len(sn) < 3:
                    continue
                e = re.escape(sn)
                if re.search(rf"\b{e}(?:-Ecke)|\b{e}\b[^.]{{0,25}}\b(?:bringt|schlägt|tritt|zirkelt|führt|flankt|serviert)\b[^.]{{0,30}}(?:Ecke|Eckball|Eckstoß)|(?:Ecke|Eckball|Eckstoß)\S* (?:\S+ ){{0,3}}(?:von|durch) (?:\S+ )?{e}\b", sent):
                    belege.append(dict(n=n, art="Ecke", satz=sent[:200]))
                elif re.search(rf"\b{e}-Freistoß|\b{e}\b[^.]{{0,25}}\b(?:bringt|schlägt|tritt|zirkelt|führt|flankt|schießt|zieht)\b[^.]{{0,40}}Freistoß|Freistoß\S* (?:\S+ ){{0,3}}(?:von|durch) (?:\S+ )?{e}\b|\b{e} tritt .{{0,60}}zum Freistoß an", sent):
                    belege.append(dict(n=n, art="Freistoß", satz=sent[:200]))
    return dict(spieler=list(P.values()), tore=tore, belege=belege, karten=karten, elfer_verschossen=elfer_fehl)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spielplan", default="spielplan.json")
    ap.add_argument("--termine", default="engine/termine.json")
    ap.add_argument("--cache", default="engine/inside_cache.json")
    ap.add_argument("--out", default="inside_daten.json")
    a = ap.parse_args()

    SP = json.load(open(a.spielplan, encoding="utf-8"))
    try:
        cache = json.load(open(a.cache, encoding="utf-8"))
    except Exception:
        cache = {}
    try:
        termine = json.load(open(a.termine, encoding="utf-8"))
    except Exception:
        termine = {"spiele": []}

    partien = list({p["id"]: p for t in SP["spieltage"] for p in t["partien"] + t.get("nachholspiele", [])}.values())
    fertig = [p for p in partien if p.get("status") == "beendet"]
    neu = 0
    for p in fertig:
        if p["id"] in cache:
            continue
        base = p["url"].rsplit("/", 1)[0]
        d = lade_spiel(base)
        if not d["spieler"]:
            continue
        d.update(md=p["md"], anstoss=p["anstoss"], heim=p["heim_k"], gast=p["gast_k"], ergebnis=p.get("ergebnis"))
        cache[p["id"]] = d
        neu += 1
    json.dump(cache, open(a.cache, "w", encoding="utf-8"), ensure_ascii=False)

    spiele = sorted(cache.values(), key=lambda d: (d["md"], d["anstoss"]))
    # ---------- Tabelle und Heim/Auswaerts
    T = collections.defaultdict(lambda: dict(sp=0, pkt=0, tore=0, gegen=0, h_pkt=0, h_sp=0, h_tore=0, h_gegen=0, a_pkt=0,
                                            a_sp=0, a_tore=0, a_gegen=0, zu_null=0, ohne_tor=0, folge=[]))
    for d in spiele:
        if not d.get("ergebnis"):
            continue
        x, y = map(int, d["ergebnis"])
        for k, gf, ga, h in ((d["heim"], x, y, 1), (d["gast"], y, x, 0)):
            t = T[k]; p = 3 if gf > ga else 1 if gf == ga else 0
            t["sp"] += 1; t["pkt"] += p; t["tore"] += gf; t["gegen"] += ga
            s = "h_" if h else "a_"
            t[s + "pkt"] += p; t[s + "sp"] += 1; t[s + "tore"] += gf; t[s + "gegen"] += ga
            t["zu_null"] += ga == 0; t["ohne_tor"] += gf == 0
            t["folge"].append(f"{d['md']}{'H' if h else 'A'} {gf}:{ga}")
    for k, t in T.items():
        t["gegen_pro_spiel"] = round(t["gegen"] / t["sp"], 2) if t["sp"] else None
        t["tore_pro_spiel"] = round(t["tore"] / t["sp"], 2) if t["sp"] else None

    # ---------- Spielerinnen-Verlaeufe
    S = collections.defaultdict(dict)
    team_md = collections.defaultdict(list)
    for d in spiele:
        for k in (d["heim"], d["gast"]):
            if d["md"] not in team_md[k]:
                team_md[k].append(d["md"])
        for r in d["spieler"]:
            if r["k"]:
                S[(r["n"], r["k"])][d["md"]] = r
    for k in team_md:
        team_md[k].sort()

    def serie(n, k):
        return [[md, S[(n, k)].get(md, {}).get("min", 0), S[(n, k)].get(md, {}).get("start", 0), S[(n, k)].get(md, {}).get("tore", 0),
                 S[(n, k)].get(md, {}).get("sch", 0)] for md in team_md[k]]

    spielerinnen = []
    for (n, k), ms in S.items():
        mds = team_md[k]; l3 = mds[-3:]; vor = mds[:-3]
        def agg(sel):
            rr = [ms[m] for m in sel if m in ms]
            return dict(min=sum(r["min"] for r in rr), start=sum(r["start"] for r in rr), tore=sum(r["tore"] for r in rr),
                        sch=sum(r["sch"] for r in rr), spiele=len(sel))
        g, a3, a0 = agg(mds), agg(l3), agg(vor)
        anteil = lambda x: round(x["min"] / (90 * x["spiele"]), 2) if x["spiele"] else 0
        tot = collections.Counter()
        for r in ms.values():
            for f in ("bk", "p_ok", "p_ges", "zk_w", "zk_ges", "fouls", "gef"):
                tot[f] += r[f]
        spielerinnen.append(dict(n=n, k=k, gesamt=g, letzte3=a3, davor=a0, anteil_l3=anteil(a3), anteil_davor=anteil(a0),
                                 serie=serie(n, k), **{f: tot[f] for f in tot},
                                 sch_pro90=round(g["sch"] / g["min"] * 90, 1) if g["min"] >= 270 else None))
    auf = sorted([s for s in spielerinnen if s["letzte3"]["spiele"] == 3 and s["davor"]["spiele"] >= 2],
                 key=lambda s: s["anteil_davor"] - s["anteil_l3"])[:15]
    ab = sorted([s for s in spielerinnen if s["letzte3"]["spiele"] == 3 and s["davor"]["spiele"] >= 2],
                key=lambda s: s["anteil_l3"] - s["anteil_davor"])[:15]
    heiss = sorted(spielerinnen, key=lambda s: -(s["letzte3"]["tore"] * 3 + s["letzte3"]["sch"]))[:15]

    # ---------- Rotation
    rot = {}
    for k, mds in team_md.items():
        elf = {md: {n for (n, kk), ms in S.items() if kk == k and md in ms and ms[md]["start"]} for md in mds}
        ch = [[mds[i], len(elf[mds[i]] - elf[mds[i - 1]])] for i in range(1, len(mds))]
        last4 = mds[-4:]
        gesetzt = sorted(n for n in set().union(*elf.values()) if all(n in elf[m] for m in last4)) if elf else []
        werte = [c for _, c in ch]
        rot[k] = dict(wechsel=ch, schnitt=round(sum(werte) / len(werte), 1) if werte else None,
                      letzte3=round(sum(werte[-3:]) / len(werte[-3:]), 1) if werte else None, gesetzt=gesetzt,
                      startelf={md: sorted(elf[md]) for md in mds})

    # ---------- Standards
    std = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    standardtore = []
    team_of = {n: k for (n, k) in S}
    for d in spiele:
        for b in d["belege"]:
            k = team_of.get(b["n"])
            if k:
                std[k][b["art"]][b["n"]] += 1
        for g in d["tore"]:
            if re.search(r"Ecke\b|Eckball|Eckstoß|-Ecke|Freistoß|Strafstoß|Elfmeter verwandelt|vom Punkt", g["text"][:260]):
                standardtore.append(dict(md=d["md"], team=g["team"], schuetzin=g["schuetzin"], min=g["min"], text=g["text"][:260]))
    elfer = []
    for r in rows(get(f"{BASE}/statistik-elfmeter")):
        if len(r) >= 7:
            elfer.append(dict(n=r[2], k=kz(r[3]), elfmetertore=num(r[6])))
    verschossen = [dict(n=n, md=d["md"], k=team_of.get(n)) for d in spiele for n in d["elfer_verschossen"]]

    # ---------- Karten
    gelb = collections.Counter(); rot_karten = []
    for d in spiele:
        for c in d["karten"]:
            if c["art"] == "Gelbe Karte":
                gelb[(c["n"], c["k"])] += 1
            else:
                rot_karten.append(dict(md=d["md"], **c))

    # ---------- Naechste Spiele und Belastung
    heute = dtm.datetime.now().strftime("%Y-%m-%dT%H:%M")
    offen = sorted([p for p in partien if p.get("status") != "beendet" and p["anstoss"] >= heute[:10]], key=lambda p: p["anstoss"])
    naechste_md = sorted({p["md"] for p in offen})[:3]
    naechste = {md: [dict(heim=p["heim_k"], gast=p["gast_k"], anstoss=p["anstoss"], id=p["id"]) for p in offen if p["md"] == md]
                for md in naechste_md}
    erster_anpfiff = {md: min(x["anstoss"] for x in v) for md, v in naechste.items()}
    bis = (dtm.datetime.now() + dtm.timedelta(days=22)).strftime("%Y-%m-%d")
    kalender = collections.defaultdict(list)
    for p in offen:
        if p["anstoss"][:10] <= bis:
            kalender[p["heim_k"]].append(dict(datum=p["anstoss"], art="L", ort="H", gegner=p["gast_k"]))
            kalender[p["gast_k"]].append(dict(datum=p["anstoss"], art="L", ort="A", gegner=p["heim_k"],
                                              km=km(ORT[p["gast_k"]], ORT[p["heim_k"]])))
    for s in termine.get("spiele", []):
        if heute[:10] <= s["datum"][:10] <= bis:
            e = dict(datum=s["datum"], art=s["art"], ort=s["ort"], gegner=s["gegner"])
            if s["ort"] == "A":
                e["km"] = s.get("km") or (km(ORT[s["verein"]], ORT[s["gegner_k"]]) if s.get("gegner_k") in ORT else None)
            kalender[s["verein"]].append(e)
    for k in kalender:
        kalender[k].sort(key=lambda e: e["datum"])

    out = dict(stand=heute, spieltage_ausgewertet=sorted({d["md"] for d in spiele}), neu_geladen=neu,
               tabelle=T, rotation=rot,
               form_kandidaten=dict(aufwaerts=[dict(n=s["n"], k=s["k"], l3=s["anteil_l3"], davor=s["anteil_davor"], letzte3=s["letzte3"], serie=s["serie"]) for s in auf],
                                    abwaerts=[dict(n=s["n"], k=s["k"], l3=s["anteil_l3"], davor=s["anteil_davor"], letzte3=s["letzte3"], serie=s["serie"]) for s in ab],
                                    heiss=[dict(n=s["n"], k=s["k"], letzte3=s["letzte3"], gesamt=s["gesamt"], serie=s["serie"]) for s in heiss]),
               spielerinnen={f"{s['n']}|{s['k']}": s for s in spielerinnen},
               standards={k: {art: dict(c.most_common()) for art, c in v.items()} for k, v in std.items()},
               standardtore=standardtore, elfer=elfer, elfer_verschossen=verschossen,
               gelb=[dict(n=n, k=k, anzahl=c) for (n, k), c in gelb.most_common() if c >= 3], platzverweise=rot_karten,
               naechste=naechste, erster_anpfiff=erster_anpfiff, kalender=kalender)
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False)
    print(json.dumps(dict(spiele=len(spiele), neu_geladen=neu, spieltage=out["spieltage_ausgewertet"][-1:] , naechste=naechste_md,
                          erster_anpfiff=erster_anpfiff), ensure_ascii=False))


if __name__ == "__main__":
    main()
