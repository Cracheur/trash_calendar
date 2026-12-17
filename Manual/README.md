# Kalender ergänzen

CSV-Dateien hier über „Add file → Upload files“ hochladen. UTF-8 und Semikolon verwenden. Die Kopfzeile entspricht dem Export von data.public.lu.

```csv
"Date";"Type de collecte";"Commune";"Localité";"Rue"
```

Datum im Format TT/MM/JJJJ. Für die ganze Gemeinde die Ortschaft leer lassen und als Straße „Toutes les rues“ verwenden. Für einzelne Straßen die Schreibweise von Ortschaft und Straße aus der Quelle übernehmen. Für Dudelange gelten die Namen aus Dudelange.xml und die Ortschaft Dudelange.

Unterstützte Abholungen sind Déchets ménagers en mélange, Conteneur pour déchets ménagers, Biodéchets, Papier/Carton, Verre und Valorlux. Die CSV ergänzt Termine. Identische Einträge werden zusammengefasst. Verschiebungen im zugrunde liegenden Tourenplan korrigieren.

Dudelange.xml enthält den Gemeindeplan 2026 und 2027 für 180 Straßen. Er hat in diesen Jahren Vorrang vor den lückenhaften offenen Daten. Quelle sind die kommunalen Abfallkalender 2026 und 2027. Die übrigen Gemeinden basieren auf dem [Export der Umweltverwaltung](https://data.public.lu/fr/datasets/r/c3805ec5-7836-49a4-9983-effaf81910d0) (CC0). Einzelne Abfallarten können fehlen.

GitHub Actions aktualisiert Calendars täglich um 05:17 UTC sowie nach Änderungen in Manual. Unter Actions → Trashy calendars lässt sich ein Lauf manuell starten. Der Kalender enthält die nächsten 90 Tage einschließlich heute und bis zu 14 Tage Rückblick. Bei Fehlern den letzten erfolgreichen Lauf prüfen.