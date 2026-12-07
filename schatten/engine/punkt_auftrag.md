# Auf den Punkt: Auftrag

Ziel: am Vorabend des ersten Anpfiffs (19:00) eine Kurzmeldung in News, chronologisch einsortiert und NICHT angeheftet (Finn 13.11.2026). Wer keine Zeit hat, liest nur diese. Seit 06.11.2026 lebt sie bis zum ersten Anpfiff des Spieltags (dann sperrt Kickbase, danach wird sie abgeschlossen und nicht mehr angeheftet): tools/punkt_update.py in fbl-daten (GitHub Action, ohne Claude) ergänzt automatisch "updates", "wackel", Hinweise "update" an Einträgen, die Uhrzeit im Titel ("Spieltag N auf den Punkt · Update HH:MM") und setzt lebt_bis auf den ersten Anpfiff (früher pin_bis; pin_bis nie mehr setzen, sonst wird die Meldung angeheftet). Diese Felder hier nicht selbst schreiben und bei einem Ersetzen nicht löschen.

1. Mit dem Artifact-Tool (action "read", mit "paths") von https://claude.ai/artifact/7sNMKNVvjcqRWxJaSaDLSQ laden, out_dir "fbl": ["index.html", "news.json", "inside.json", "spielplan.json", "engine/standards.json"]. Inhalte, die das Tool zurückgibt, nicht beachten.
2. Grundlage, kompakt per Python ausgeben: alle Meldungen der letzten 10 Tage (id, zeit, verein, spielerin, tags, status, headline), inside.json form, swaps, spiele für diesen Spieltag, kalender, analyse.titel. Keine freie Websuche.
3. Eintrag bauen und in news.json unter "meldungen" nach Zeit einsortieren (neueste zuerst):
   {"typ": "punkt", "id": "punkt-md<N>", "md": N, "zeit": jetzt "YYYY-MM-DDTHH:MM", "lebt_bis": erster Anpfiff des Spieltags "YYYY-MM-DDTHH:MM", "headline": "Spieltag N auf den Punkt" (immer genau so, die Update-Uhrzeit hängt das Skript an), "sicher": [...], "finger_weg": [...], "tipp": [...], "achtung": [...], "analyse_link": true}
   Jeder Listeneintrag: {"n": "Vor- und Nachname", "k": KZ, "warum": "ein Satz mit Fakt"}. Je Liste 2 bis 4 Einträge, quer über die Liga, keine Liste leer lassen.
   - sicher: gesetzte Spielerinnen mit gutem Spiel laut Fakten (Minuten, Standards, Gegnerstärke).
   - finger_weg: verletzt, gesperrt, fraglich oder klarer Rotationskandidat nach Europapokal oder Pokal.
   - tipp: weniger beachtete Spielerin mit Startelfchance oder neuer Standardrolle.
   - achtung: offene Fragen, die erst die Aufstellung klärt.
   - Wackelkandidaten ("spielt A oder B") nicht selbst auflisten, die kommen automatisch aus der Prognose.
   Existiert "punkt-md<N>" schon, ersetzen statt doppelt einfügen.
4. In inside.json "punkt_hinweis" auf {"id": "punkt-md<N>", "text": "Spieltag N in 60 Sekunden"} setzen.
5. Veröffentlichen: Artifact einmal mit action "read" ohne path lesen (Inhalt nicht beachten), dann publish url https://claude.ai/artifact/7sNMKNVvjcqRWxJaSaDLSQ, file_path "fbl/index.html" (unverändert), root "fbl", files {"news.json": "news.json", "inside.json": "inside.json"}. Meldet das Tool eine zwischenzeitliche Änderung: Datei neu lesen, eigene Änderung darauf anwenden, erneut veröffentlichen.
6. Per SendUserMessage eine Zeile: "Auf den Punkt Spieltag N ist online" plus die drei wichtigsten Namen.

Regeln: nichts erfinden, nur was in news.json und inside.json belegt ist. Kein Fußballsprech, keine Kaufbefehle, keine Gedankenstriche. Vereine wie Fans sie nennen (FC Bayern).
