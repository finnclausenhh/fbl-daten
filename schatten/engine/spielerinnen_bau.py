#!/usr/bin/env python3
"""Spielerinnenprofile für Suche und Profil (App und Web): schreibt spielerinnen.json.

Aufruf (im Ordner fbl):
  python3 engine/spielerinnen_bau.py --spielplan spielplan.json --cache engine/spielplan_cache.json --kader engine/kader.csv \
      --status engine/spielerstatus.csv --news news.json --standards engine/standards.json --termine engine/termine.json \
      --rueckkehr engine/rueckkehr.json --out spielerinnen.json

Rechnet nur aus vorhandenen Dateien, holt nichts aus dem Netz. Positionen (x, y) stammen aus den Sportschau-Aufstellungen
im Spielplan-Cache: x 0 = links, 1 = rechts; y 0 = eigenes Tor, 1 = gegnerisches Tor.
"""
import argparse, csv, json, math, os, re, sys, unicodedata
from collections import Counter, defaultdict
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spielplan_bau as sb  # noqa: E402

NAME_ZU_K = {v[0]: v[2] for v in sb.VEREINE.values()}          # "FC Bayern" -> "FCB"
KADER_ZU_NAME = {v[1]: v[0] for v in sb.VEREINE.values()}       # "FC Bayern München" -> "FC Bayern"
KBPOS = {"TW": "TW", "ABW": "ABW", "DM": "MF", "MF": "MF", "OM": "MF", "ST": "ST"}


def norm(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().strip()


def ma_von(url):
    m = re.search(r"/(ma\d+/[a-z0-9-]+_[a-z0-9-]+)/", url or "")
    return m.group(1) if m else None


def lade(pfad, standard):
    try:
        return json.load(open(pfad, encoding="utf-8"))
    except (OSError, ValueError):
        return standard


LINIEN = ["TW", "ABW", "DM", "MF", "OM", "ST"]


def linien_zahl(start):
    """Anzahl je Linie (lp) einer Startelf ohne Torhüterin."""
    z = Counter(q.get("lp") for q in start if q.get("lp") in LINIEN)
    return tuple(z.get(l, 0) for l in LINIEN[1:])


def system_name(z):
    return "-".join(str(n) for n in z if n)


def rolle(lp, x, reihe):
    """Positionsname aus Linie, Lage x (0.1 links bis 0.9 rechts) und allen x-Werten der Linie im selben Spiel."""
    xs = sorted(reihe) or [x]
    n = len(xs)
    seite = "links" if x < .45 else "rechts" if x > .55 else ""
    aussen = n >= 3 and (x <= xs[0] + 1e-6 or x >= xs[-1] - 1e-6)
    if lp == "TW":
        return "Tor"
    if lp == "ABW":
        if n >= 5 and aussen:
            return "Schienenspielerin " + seite
        if n == 4 and aussen:
            return "Linksverteidigerin" if seite == "links" else "Rechtsverteidigerin"
        return "Innenverteidigerin" + (" " + seite if seite else "")
    if lp == "DM":
        if n >= 3 and aussen:
            return "Mittelfeld " + seite
        return "Sechserin" + (" " + seite if seite and n == 2 else "")
    if lp == "MF":
        if n >= 3 and aussen:
            return "Mittelfeld " + seite
        return "Zentrales Mittelfeld" + (" " + seite if seite and n == 2 else "")
    if lp == "OM":
        if aussen or (n == 2 and (x <= .15 or x >= .85)):
            return "Flügel " + seite
        return "Offensives Mittelfeld " + seite if n == 2 and seite else "Zehnerin"
    if lp == "ST":
        if n >= 3 and aussen:
            return "Flügel " + seite
        return "Mittelstürmerin" if n == 1 else "Sturm" + (" " + seite if seite else "")
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spielplan", default="spielplan.json")
    ap.add_argument("--cache", default="engine/spielplan_cache.json")
    ap.add_argument("--kader", default="engine/kader.csv")
    ap.add_argument("--status", default="engine/spielerstatus.csv")
    ap.add_argument("--news", default="news.json")
    ap.add_argument("--standards", default="engine/standards.json")
    ap.add_argument("--termine", default="engine/termine.json")
    ap.add_argument("--rueckkehr", default="engine/rueckkehr.json")
    ap.add_argument("--inside", default="engine/inside_cache.json", help="Spielstatistiken der Sportschau (Inside-Cache), optional")
    ap.add_argument("--out", default="spielerinnen.json")
    ap.add_argument("--jetzt", help="Testzeit, ISO")
    a = ap.parse_args()
    jetzt = sb.datum(a.jetzt) if a.jetzt else datetime.now(sb.TZ)
    heute = jetzt.strftime("%Y-%m-%dT%H:%M")

    sp = json.load(open(a.spielplan, encoding="utf-8"))
    cache = lade(a.cache, {})
    news = lade(a.news, {}).get("meldungen", [])
    standards = lade(a.standards, {}).get("vereine", {})
    termine = lade(a.termine, {}).get("spiele", [])
    rueckkehr = lade(a.rueckkehr, {}).get("spielerinnen", {})
    kader = [r for r in csv.DictReader(open(a.kader, encoding="utf-8")) if r["verein"].strip() in KADER_ZU_NAME]
    # Spielstatistik je Spielerin aus dem Inside-Cache (Sportschau-Spielstatistiken: Schüsse, Fouls, Zweikämpfe ...)
    werte = defaultdict(lambda: defaultdict(int))
    ic = lade(a.inside, {})
    stat_md = 0
    for mk, sp_ in (ic.items() if isinstance(ic, dict) else []):
        if not isinstance(sp_, dict) or not sp_.get("spieler"):
            continue
        stat_md = max(stat_md, sp_.get("md") or 0)
        for q in sp_["spieler"]:
            w = werte[(q.get("k"), norm(q.get("n", "")))]
            w["spiele"] += 1
            for f in ("sch", "fouls", "gef", "zk_w", "zk_ges", "bk", "p_ok", "p_ges"):
                w[f] += int(q.get(f) or 0)
    status = defaultdict(list)
    for r in csv.DictReader(open(a.status, encoding="utf-8")):
        status[r["name"].strip()].append({k: (r.get(k) or "").strip() for k in ("status", "grund", "rueckkehr", "quelle", "stand")})

    # Tabelle (für den Rang der Gegner bei den nächsten Spielen)
    tab = defaultdict(lambda: [0, 0, 0])
    for t in sp.get("spieltage", []):
        for p in t.get("partien", []) + t.get("nachholspiele", []):
            if p.get("status") != "beendet" or not p.get("ergebnis"):
                continue
            x, y = (int(v) for v in p["ergebnis"])
            for v, g, h in ((p["heim"], x, y), (p["gast"], y, x)):
                tab[v][0] += 3 if g > h else 1 if g == h else 0
                tab[v][1] += g - h
                tab[v][2] += g
    rang = {v: i + 1 for i, v in enumerate(sorted(tab, key=lambda v: (-tab[v][0], -tab[v][1], -tab[v][2])))}

    # Ligaspiele je Verein (beendet, mit offizieller Aufstellung) und nächste Spiele
    spiele = defaultdict(list)       # verein -> [(md, partie, seite, gegnerseite, aufstellung, cache_seite)]
    prognose = {}                    # (verein) -> (md, partie, seite, aufstellung)
    kommend = defaultdict(list)
    for t in sorted(sp.get("spieltage", []), key=lambda t: t["nr"]):
        for p in t.get("partien", []) + t.get("nachholspiele", []):
            ma = ma_von(p.get("url"))
            for s, o, cs in (("heim", "gast", "home"), ("gast", "heim", "away")):
                v, auf = p[s], p.get(s + "_aufstellung") or {}
                if p.get("status") == "beendet" and auf.get("typ") == "offiziell":
                    c = ((cache.get(ma) or {}).get("auf") or {}).get(cs) or {}
                    spiele[v].append((t["nr"], p, s, o, auf, c))
                elif p.get("status") != "beendet":
                    if auf.get("typ") == "prognose" and v not in prognose:
                        prognose[v] = (t["nr"], p, s, auf)
                    if (p.get("anstoss") or "") >= heute[:10]:
                        kommend[v].append({"datum": p["anstoss"], "wb": "Liga", "md": t["nr"], "gegner": p[o], "gk": p.get(o + "_k"),
                                           "ha": "H" if s == "heim" else "A", **({"rang": rang[p[o]]} if p[o] in rang else {})})
    k_zu_name = {v[2]: v[0] for v in sb.VEREINE.values()}
    for x in termine:
        if (x.get("datum") or "") < heute:
            continue
        v = k_zu_name.get(x.get("verein"))
        if not v:
            continue
        g = (x.get("gegner") or "").split(", ")[0]
        kommend[v].append({"datum": x["datum"], "wb": "Pokal" if x.get("art") == "P" else "CL" if "champions" in (x.get("gegner") or "").lower() else "Europapokal",
                           "gegner": g, **({"gk": x.get("gegner_k") or NAME_ZU_K[g]} if x.get("gegner_k") or g in NAME_ZU_K else {}), "ha": x.get("ort", "H"),
                           **({"rang": rang[g]} if g in rang else {})})
    vereine_out = {}
    for v in set(list(spiele) + list(kommend)):
        k = NAME_ZU_K.get(v)
        if k:
            vereine_out[k] = {"name": v, "spiele": len(spiele[v]), "kommend": sorted(kommend[v], key=lambda z: z["datum"])[:6]}
            sysz = Counter()
            beispiel = {}
            gegner_sys = defaultdict(list)
            for md, p, s_, o, auf, c in spiele.get(v, []):
                st = c.get("start", [])
                if len(st) == 11 and all(q.get("lp") in LINIEN for q in st):
                    z = linien_zahl(st)
                    sysz[z] += 1
                    gegner_sys[z].append({"md": md, "gk": p.get(o + "_k")})
                    beispiel.setdefault(z, sorted([[q["lp"], round(q.get("x", .5), 1), rolle(q["lp"], q.get("x", .5), [r.get("x", .5) for r in st if r.get("lp") == q["lp"]])] for q in st], key=lambda t: (LINIEN.index(t[0]), t[1])))
            if sysz:
                z, n = sysz.most_common(1)[0]
                vereine_out[k]["system"] = {"name": system_name(z), "spiele": n, "slots": beispiel[z],
                                            "andere": [{"name": system_name(z2), "spiele": n2, "gegen": sorted(gegner_sys[z2], key=lambda g: g["md"])} for z2, n2 in sysz.most_common()[1:]]}

    # Pokal und Europapokal aus den Spielberichten (Feld spiel_aufstellung)
    pokal = defaultdict(list)
    gesehen = set()
    for m in news:
        for team in m.get("spiel_aufstellung") or []:
            k = team.get("k") or NAME_ZU_K.get(team.get("verein"))
            schl = (k, team.get("gegner"), team.get("wettbewerb"), team.get("ergebnis"))
            if schl in gesehen:
                continue
            gesehen.add(schl)
            datum = (m.get("zeit") or "")[:10]
            tore = team.get("tore") or []
            for c in team.get("startelf", []):
                pokal[(k, c["n"])].append({"datum": datum, "wb": team.get("wettbewerb"), "gegner": team.get("gegner"), "erg": team.get("ergebnis"),
                                           "art": "S", **({"aus": c["aus"]} if c.get("aus") else {}), "tore": c.get("tore", 0),
                                           "vorl": sum(1 for g in tore if g.get("eigen") and g.get("vorlage") == c["n"])})
            for c in team.get("eingewechselt", []):
                pokal[(k, c["n"])].append({"datum": datum, "wb": team.get("wettbewerb"), "gegner": team.get("gegner"), "erg": team.get("ergebnis"),
                                           "art": "E", **({"ein": c["ein_min"]} if c.get("ein_min") else {}), "tore": c.get("tore", 0),
                                           "vorl": sum(1 for g in tore if g.get("eigen") and g.get("vorlage") == c["n"])})
            for n in team.get("ohne_einsatz", []):
                pokal[(k, n)].append({"datum": datum, "wb": team.get("wettbewerb"), "gegner": team.get("gegner"), "erg": team.get("ergebnis"), "art": "B"})

    out = []
    for r in kader:
        name, verein = r["name"].strip(), KADER_ZU_NAME[r["verein"].strip()]
        k, nach = NAME_ZU_K[verein], name.split()[-1]
        e = {"id": r["id"], "n": name, "k": k, "verein": verein, "nr": r.get("rueckennummer", "").strip(),
             "pos": KBPOS.get(r["position"].strip(), r["position"].strip()), "nation": r.get("nation", "").strip()}
        # Ligaspiele
        sl, orte, slots = [], [], []
        for md, p, s, o, auf, c in spiele[verein]:
            st = [x for x in auf.get("startelf", []) if x.get("voll") == name]
            bk = [x for x in auf.get("bank", []) if x.get("voll") == name]
            z = {"md": md, "datum": (p.get("anstoss") or "")[:16], "gegner": p[o], "gk": p.get(o + "_k"), "ha": "H" if s == "heim" else "A", "erg": ":".join(p.get("ergebnis") or [])}
            tore = [t for t in p.get("tore", []) if t.get("seite") == s and not t.get("et")]
            if st:
                x = st[0]
                z.update(art="S", min=int(str(x.get("aus") or 90)), **({"aus": x["aus"]} if x.get("aus") else {}))
                ch = [q for q in c.get("start", []) if q.get("n") == x.get("n")]
                if len(ch) == 1:
                    orte.append((round(ch[0].get("x", .5), 2), round(ch[0].get("y", .5), 2)))
                    lp = ch[0].get("lp")
                    if lp in LINIEN:
                        reihe = [q.get("x", .5) for q in c.get("start", []) if q.get("lp") == lp]
                        slots.append((lp, round(ch[0].get("x", .5), 1), rolle(lp, ch[0].get("x", .5), reihe)))
            elif bk and bk[0].get("ein"):
                x = bk[0]
                em = int(str(x.get("ein_min") or 90))
                z.update(art="E", min=max(1, 90 - em), **({"ein": x["ein_min"]} if x.get("ein_min") else {}))
            elif bk:
                x = None
                z.update(art="B", min=0)
            else:
                x = None
                z.update(art="X", min=0)
            if x:
                tm = [t["min"] for t in tore if sb.schluessel(t["n"]) & sb.schluessel(nach)]
                if tm:
                    z["tore"] = tm
                v = sum(1 for t in tore if t.get("vorlage") and sb.schluessel(t["vorlage"]) & sb.schluessel(nach))
                if v:
                    z["vorl"] = v
                if x.get("gelb_min") or x.get("gelb"):
                    z["gelb"] = x.get("gelb_min") or True
                if x.get("rot_min") or x.get("rot"):
                    z["rot"] = x.get("rot_min") or True
                    roh = [q for q in c.get("start", []) + c.get("bank", []) if q.get("n") == x.get("n")]
                    if x.get("gr") or (len(roh) == 1 and roh[0].get("gelb") and roh[0].get("rot")):
                        z["gr"] = True  # Gelb-Rot: erst Gelb, dann Platzverweis (Liveticker-Rohdaten im Cache)
                        if roh and roh[0].get("gelb_min") and not z.get("gelb"):
                            z["gelb"] = roh[0]["gelb_min"]
                    # Platzverweis: Minuten enden mit der Karte (Aufstellung meldet sonst 90)
                    rm = re.match(r"\s*(\d+)", str(z["rot"]))
                    if rm:
                        r = int(rm.group(1))
                        z["min"] = max(1, r - (int(str(z.get("ein") or 0).split("+")[0] or 0) if z["art"] == "E" else 0))
            sl.append(z)
        e["spiele"] = sl
        # Position und Ersatz
        if slots:
            # gleiche Rolle zusammenfassen, Lage = häufigste x
            nach_rolle = defaultdict(Counter)
            for lp, x, r in slots:
                nach_rolle[(lp, r)][x] += 1
            e["slots"] = sorted([[lp, xc.most_common(1)[0][0], r, sum(xc.values())] for (lp, r), xc in nach_rolle.items()], key=lambda t: -t[3])
        if orte:
            ax, ay = sum(x for x, _ in orte) / len(orte), sum(y for _, y in orte) / len(orte)
            cnt = Counter((round(x, 1), round(y, 1)) for x, y in orte)
            e["orte"] = [[x, y, n] for (x, y), n in cnt.most_common()]
            hx, hy = cnt.most_common(1)[0][0]
            ersatz = Counter(), Counter()
            for md, p, s, o, auf, c in spiele[verein]:
                start = c.get("start", [])
                ich = [q for q in start if q.get("n") == nach]
                if not start:
                    continue
                if not ich:
                    nb = min(start, key=lambda q: math.hypot(q.get("x", .5) - hx, q.get("y", .5) - hy))
                    if math.hypot(nb.get("x", .5) - hx, nb.get("y", .5) - hy) <= .2:
                        ersatz[0][nb["n"]] += 1
                elif ich[0].get("aus") is not None:
                    rein = [b for b in c.get("bank", []) if b.get("ein_min") == ich[0]["aus"]]
                    if len(rein) == 1:
                        ersatz[1][rein[0]["n"]] += 1
            # Kein Ersatz, wer ohnehin neben ihr spielt (Finn 20.11.2026, Anlass Lattwein/Peddemors):
            # stand die Kandidatin in mehr als der Hälfte ihrer Startelf-Spiele mit ihr zusammen in der Startelf, fällt sie raus.
            mit, eigene = Counter(), 0
            for md, p, s, o, auf, c in spiele[verein]:
                start = c.get("start", [])
                if any(q.get("n") == nach for q in start):
                    eigene += 1
                    for q in start:
                        mit[q.get("n")] += 1
            for m in list(ersatz[0]):
                if m != nach and eigene and mit[m] * 2 > eigene:
                    del ersatz[0][m]
            namen = set(ersatz[0]) | set(ersatz[1])
            e["ersatz"] = sorted([{"n": m, "s": ersatz[0][m], "w": ersatz[1][m]} for m in namen], key=lambda q: (-(q["s"] * 2 + q["w"]), q["n"]))[:2]  # bei Gleichstand nach Name: stabile Reihenfolge
        # Status
        st = sorted(status.get(name, []), key=lambda q: q["stand"])
        if st:
            e["verlauf"] = st
            letzt = st[-1]
            if letzt["status"] == "gesperrt":
                # Sperre automatisch beenden, sobald sie abgesessen ist
                mN = re.search(r"(\d+)\.\s*Spieltag", letzt["rueckkehr"])
                mD = re.search(r"nach dem (\d{1,2})\.(\d{1,2})\.", letzt["rueckkehr"])
                if mN and max((z["md"] for z in sl), default=0) >= int(mN.group(1)) - 1:
                    letzt = dict(letzt, status="abgesessen")
                elif mD and heute[:10] > f"{letzt['stand'][:4]}-{int(mD.group(2)):02d}-{int(mD.group(1)):02d}":
                    letzt = dict(letzt, status="abgesessen")
            if letzt["status"] in ("raus", "fraglich"):
                # Ausfall oder fraglich automatisch beenden, sobald sie nach der Meldung gespielt hat (Liga, Pokal, Europapokal)
                gespielt = [z["datum"][:10] for z in sl if z.get("art") in ("S", "E")] + \
                           [q["datum"][:10] for q in pokal.get((k, nach), []) if q.get("art") in ("S", "E")]
                if any(d > letzt["stand"][:10] for d in gespielt if d):
                    letzt = dict(letzt, status="gespielt")
            if letzt["status"] in ("raus", "gesperrt", "fraglich"):
                e["status"] = {"s": letzt["status"], "grund": letzt["grund"], "rueckkehr": letzt["rueckkehr"], "stand": letzt["stand"]}
        w = werte.get((k, norm(name)))
        if w:
            e["stat"] = {f: w[f] for f in ("spiele", "sch", "fouls", "gef", "zk_w", "zk_ges", "bk", "p_ok", "p_ges")}
        if name in rueckkehr:
            e["einschaetzung"] = rueckkehr[name]
        # Prognose nächster Spieltag
        if verein in prognose:
            md, p, s, auf = prognose[verein]
            for key in ("startelf", "bank", "alternativ", "ausgeschlossen"):
                tr = [x for x in auf.get(key) or [] if x.get("voll") == name]
                if tr:
                    x = tr[0]
                    w = re.search(r"Einsatzwert (\d+)", x.get("warum", ""))
                    e["prognose"] = {"md": md, "st": x.get("st"), **({"wert": int(w.group(1))} if w else {}),
                                     **({"grund": x["grund"]} if x.get("grund") else {}), "warum": x.get("warum", "")}
                    break
        # Standards
        stds = {art: liste.index(nach) + 1 for art, liste in (standards.get(k) or {}).items() if isinstance(liste, list) and nach in liste}
        if stds:
            e["standards"] = stds
        if pokal.get((k, nach)):
            e["pokal"] = sorted(pokal[(k, nach)], key=lambda q: q["datum"])
        out.append(e)

    json.dump({"stand": heute, "stat_md": stat_md, "vereine": vereine_out, "spielerinnen": out}, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    mit = sum(1 for e in out if any(z["art"] in "SE" for z in e["spiele"]))
    print(json.dumps({"spielerinnen": len(out), "mit_einsatz": mit, "mit_position": sum(1 for e in out if e.get("orte")),
                      "bytes": os.path.getsize(a.out)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
