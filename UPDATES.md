## 1.2.1
- Behoben: 🎨 in der Editor-Leiste wechselt jetzt das Farbschema

## 1.2.0
- Voller Name auf „Entdecken“ und „Gemerkt“
- PDF nur noch unter „Export“
- 🎨 in der Editor-Leiste wechselt das Farbschema
- Serverumzug: Projekte beim Konfigurieren von einem anderen Server klonen

## 1.1.0
- Voller Name auf Startseite und Rechtsseiten
- „Präsentation erstellen“ auf der Startseite
- Tutorial beim ersten Öffnen des Editors
- Rechtliche Angaben per Konfigurator (`legal/config.json`)
- Export in den Server-Ordner zeigt keinen Dateipfad mehr
- README mit DuckDNS-Vorteilen

# PRESENTER – Updates

## Neuer Name
PRÄSI heißt jetzt **PRESENTER**. Bestehende Projekte und Links funktionieren weiter.

## Neu in der Oberfläche
- **✎ Adresse:** benennt eine Präsentation samt Link um (Ersteller und Admins). Der alte Link und gemerkte Einträge dazu gehen dabei verloren. Der Titel oben links ändert weiterhin nur den Anzeigenamen.
- **⬆ Import:** liest einen ZIP-Export ein. Ist der Name vergeben, wählst du einen anderen.
- **⬇ Export:** ein Knopf mit Auswahl: PDF (Druckansicht), ODP (Texte, Bilder, Formen, Notizen; das Aussehen kann abweichen) oder PRESENTER-Datei `presenter.<name>.zip` zum Importieren.
- **Export für Zuschauer:** dieselben drei Formate in der Seitenleiste für die angezeigte Version. Ältere Versionen gibt es nur bei veröffentlichten Präsentationen.
- **GitHub-Symbol** im Editor und Link auf der Startseite.
- Die obere Editor-Leiste lässt sich auf schmalen Bildschirmen seitlich scrollen.

## Python-Code
Alle Bearbeiter dürfen `hooks.py` ändern. Ausgeführt wird erst, was ein Admin im Python-Tab bewilligt hat; dort sind die Unterschiede zu sehen. Importierter Code muss ebenfalls bewilligt werden.

## Export
Der ZIP enthält einen Ordner `backup/` zum Importieren. Zuschauer-Exporte enthalten keinen Python-Code und Notizen nur, wenn sie für den Export freigegeben sind. Ältere ZIPs ohne `backup/` lassen sich nicht importieren.

## Behoben und Datenschutz
- Vorhandene Projekte werden nicht mehr überschrieben.
- Die Browser-ID wird erst beim Abstimmen oder Merken gespeichert.
- Neue Vorlagen für Impressum, Datenschutz und Nutzungsbedingungen.

## Konfigurator
`python3 configurate.py` führt durch `wake.json` und `tls.json`, springt leere Felder der Reihe nach an und erklärt jedes Feld.

## Auto-Update
PRESENTER sucht alle 4 Stunden nach einer neuen Version und installiert sie. Vorher entsteht `backup_vor_update.zip` (ohne Medien). Abschaltbar im Konfigurator.
