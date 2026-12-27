# PRESENTER

**Professional Rendering Environment for Slides, Editing, Navigation, Teamwork, Export and Replay**

Selbst gehostete Präsentationen in HTML, mit Editor im Browser und eigener Python-Logik.

## Installation

```bash
rm -rf ./install.sh && wget https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/install.sh && chmod +x install.sh && sudo ./install.sh
```

## Vorteile mit DuckDNS

Kostenlose feste Adresse (`name.duckdns.org`), auch bei wechselnder IP, nutzbar für HTTPS-Zertifikate.

## Rechtliches

`sudo python3 configurate.py` fragt die Angaben ab und speichert sie in `legal/config.json`.

## Funktionen

### Folien und Editor
- Editor im Browser mit Rückgängig, Wiederholen, Ebenen und Ausrichten
- Texte, Bilder, Videos, Audio, Formen, eingebettete Webseiten und eigenes HTML
- Folien im Raster, frei belegbare Tasten
- Animationen, Übergänge und Dauer-Effekte
- Farbschemata und Schriften, Medienverwaltung
- Speichern und Änderungsverlauf

### Präsentieren
- Player mit Folienübersicht, Notizen, Laserpointer, Zeichnen und Schwarzbild
- Fernbedienung per Handy
- Adresse je Präsentation: `/p/NAME/`

### Teamarbeit
- Anmeldung über Wake, Einladen weiterer Bearbeiter
- Präsentationen umbenennen und löschen
- Veröffentlichen, Entdecken, Likes und Dislikes, Merken
- Matrix-Benachrichtigungen (optional)

### Python
- Eigene Aktionen, Ereignisse und wiederkehrende Aufgaben in `hooks.py`
- Alle Bearbeiter dürfen den Code ändern, ausgeführt wird er erst nach Bewilligung durch einen Admin

### Export und Import
- PDF, ODP oder `presenter.<name>.zip`, auch für Zuschauer
- Import der ZIP-Datei mit Namensprüfung
- Statischer Export in einen Server-Ordner

PDF und ODP verlieren Animationen und Python-Aktionen.

### Betrieb
- Konfigurator mit Textoberfläche: `python3 configurate.py`
- Automatisches HTTPS (selbst ausgestellt oder Let's Encrypt)
- Auto-Update alle 4 Stunden mit Sicherung vorher, abschaltbar
- Seiten für Impressum, Datenschutz und Nutzungsbedingungen (vor dem Betrieb ausfüllen)

## DuckDNS ist nativ integriert

Trage in `configurate.py` deine `….duckdns.org`-Domain und den DuckDNS-Token ein und aktiviere Let's Encrypt. PRESENTER setzt den nötigen DNS-Eintrag für das Zertifikat selbst, Port 80 muss dafür nicht offen sein. Ein zusätzliches certbot-Plugin brauchst du nicht.

Die IP-Adresse deiner Domain aktualisiert PRESENTER nicht. Dafür nutzt du einen DuckDNS-Updater oder deinen Router.

## Voraussetzungen

Linux, Python 3.9 oder neuer (ohne pip-Pakete), `openssl`, für Let's Encrypt `certbot` und ein Wake-Server für die Anmeldung.
