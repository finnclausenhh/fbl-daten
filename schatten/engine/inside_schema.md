# inside.json: Aufbau und Regeln

Die Seite liest inside.json beim Laden. Fehlt ein Feld oder ist es leer, blendet die Seite den Block aus. Vereinskürzel (k): FCB, WOB, SGE, B04, KOE, RBL, SVW, SCF, FCU, VFB, TSG, HSV, FCN, M05.

## Felder

- "stand": "YYYY-MM-DDTHH:MM" (Europe/Berlin)
- "ausgabe": {"kicker": "Inside · KW 44 · nach Spieltag 8", "titel": "kurze Überschrift der Woche", "punkte": [{"art": "risk|chance|watch", "label": "Risiko|Chance|Beobachten", "text": "1 bis 2 Sätze mit Zahl"}]}  höchstens 3 Punkte
- "ga": {KZ: Gegentore pro Spiel als Zahl}  aus inside_daten.json tabelle[KZ].gegen_pro_spiel
- "form": {"up": [...], "down": [...], "hold": [...]}  je höchstens 4. Eintrag:
  {"n": "Vor- und Nachname", "k": KZ, "big": "4", "big_txt": "Tore in den letzten 3 Spielen", "s": [[minuten, startelf 0/1, tore], ...] je Spieltag aus inside_daten.json spielerinnen, "text": "Was die Zahlen zeigen, 1 bis 2 Sätze", "kb": "Kickbase-Einordnung mit nächstem Gegner und dessen Stärke", "next": {"k": KZ Gegner, "ort": "H|A", "datum": "Sa 07.11."}}
- "swaps": Standard-Wechsel der letzten Woche. {"k": KZ, "el": true wenn Elfmeter betroffen, "art": "Ecken|Freistöße|Elfmeter", "alt": "Name", "neu": "Name", "text": "was passiert ist", "check": "geprüft: stand die alte Schützin auf dem Platz, wurde sie ausgewechselt, war sie die Gefoulte", "kb": "Einordnung"}
- "standards": je Verein {"k": KZ, "ecken": [[Nachname, stufe]], "fs": [[Nachname, stufe]], "elfer": [[Nachname, stufe]], "hinweis": ""}; stufe 3 = gesetzt, 2 = abwechselnd, 1 = Vertretung. Muss zu engine/standards.json passen (dort Reihenfolge = Hierarchie).
- "spiele": {"spieltage": [{"md": 9, "partien": [{"heim": KZ, "gast": KZ, "datum": "Fr 06.11.", "zeit": "18:30", "fakten": ["harte Fakten mit <b>Zahlen</b>", höchstens 3], "kb": "Kickbase-Einordnung"}]}]}  die nächsten 3 Spieltage
- "kalender": {"titel": "Belastung bis 16.11.", "von": "YYYY-MM-DD", "bis": "YYYY-MM-DD", "vereine": {KZ: [{"d": "29.10", "art": "L|P|E|C|N", "ort": "H|A", "txt": "Gegner, Wettbewerb", "km": Zahl nur bei A}]}, "hinweis": ""}  direkt aus inside_daten.json kalender
- "analyse": Top-Analyse, nur wenn es ein Thema mit echtem Mehrwert gibt, sonst null. {"id": "kurz-id", "verein": KZ, "tag": "ROTATION|STANDARD|…", "titel", "teaser", "stats": [[groß, klein]] höchstens 3, "spalten": [Spieltage], "cl_ab": Spieltag ab dem Europapokal läuft oder null, "matrix": {Name: {md: ["S|E|V", minuten, tore, "notiz"]}}, "vorschau": wenige Namen für die Vorschaukarte, "text": [Absätze], "einschaetzung": ["html Absätze"], "kb": "Einordnung", "quelle": "Sportschau Liveticker und Aufstellungen", "news_zeit": "YYYY-MM-DDTHH:MM" (ab dann erscheint die Vorschaukarte in News), "kurz": [...], "ausblick": [...]}
  Pflicht seit 31.10.2026 (Finn: zu viel Textblock), App und Web zeigen zuerst nur diese beiden Felder, text, einschaetzung und kb erst hinter "Ganze Analyse lesen":
  - "kurz": genau 2 bis 3 Stichpunkte, je höchstens 110 Zeichen, ein Gedanke pro Punkt, mit Zahl wo möglich. Ersetzt beim ersten Lesen die Absätze in text.
  - "ausblick": je kommendem Ligaspiel des Vereins (1 bis 2 Einträge) {"md": 9, "datum": "YYYY-MM-DD", "gk": KZ Gegner, "ha": "H|A", "satz": "ein Satz, höchstens 120 Zeichen", "namen": [Nachnamen, die mehr oder weniger Minuten bekommen dürften, höchstens 5, optional], "fehlt": ["Nachname gesperrt|verletzt", nur mit Status-Zeile aus spielerstatus.csv, optional], "kb": "Rotation|Stammelf|Einsatz offen|Comeback" (ein bis zwei Wörter), "kbart": "warn" (Risiko für Stammkräfte), "gut" (Stammkräfte spielen) oder weglassen (neutral)}. Datum und Gegner exakt aus spielplan.json.
  - einschaetzung und kb weiter schreiben (Langfassung), aber ohne Widerspruch zu ausblick.
- "analyse_archiv": frühere Top-Analysen, neueste zuerst, höchstens 4. Wer eine neue analyse schreibt, schiebt die bisherige vorne hinein. Wird von App und Web derzeit nicht angezeigt.
- "punkt_hinweis": null oder {"id": "punkt-md9", "text": "Spieltag 9 in 60 Sekunden"}; setzt nur der Auf-den-Punkt-Lauf.

## Matrix der Top-Analyse (so zeichnen App und Web sie)

- "spalten": die Gegner des Vereins an den Spieltagen 1 bis N in dieser Reihenfolge, Namen wie Fans sie nennen (z. B. ["Union", "Mainz", "Freiburg"]). Position i steht für Spieltag i+1.
- "matrix": {Nachname: {"<Spieltag>": [art, minuten, tore, notiz]}}. art "S" = Startelf, "E" = eingewechselt, "V" = fehlte wegen Verletzung, Sperre oder Abstellung (wird rot markiert, notiz nennt den Grund, z. B. "verletzt", "Rote Karte"). Nicht eingesetzt oder nicht im Kader: Spieltag weglassen (Anzeige "nicht eingesetzt"). notiz ist optional.
- Zeilen sortiert die Anzeige selbst nach Minuten. 8 bis 14 Zeilen. "vorschau" nennt 3 bis 5 Nachnamen, die als Schlüssel in matrix stehen.
- "cl_ab": Spieltag, ab dem der Verein Europapokal spielt (Spalte wird markiert), sonst null.

## Schreibregeln

- Kein Fußballsprech, keine Floskeln ("Knoten geplatzt", "Lauf", "Gala"), nur was die Zahlen zeigen.
- Keine Kaufbefehle. "Unsere Einschätzung" statt "kaufen/verkaufen".
- Einschätzungen immer auf die Liga bezogen, auch bei Europapokal: was bedeutet die Belastung für den nächsten Ligaspieltag, im Topspiel erwarten wir eher die A-Elf.
- Vereinsnamen wie Fans sie nennen (FC Bayern, Wolfsburg, Frankfurt, Leverkusen, Köln, Leipzig, Werder, Freiburg, Union, Stuttgart, Hoffenheim, HSV, Nürnberg, Mainz).
- Keine Gedankenstriche. Nichts erfinden. Jede Zahl muss aus inside_daten.json oder einem geprüften Liveticker stammen.
- Torentstehung (Ecke, Freistoß, Elfmeter, aus dem Spiel) aus den Tickertexten selbst einordnen, nicht nur per Stichwort.
- FotMob- oder Opta-Daten nicht verwenden.
