# PRÄSI – Präsentationen in HTML, gesteuert mit Python

Nur Python 3.9+ (Standardbibliothek).
Instalation auf Linux PC mit APT
```bash
rm -rf ./install.sh && wget install.sh https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/install.sh && chmod +x install.sh && sudo ./install.sh
```
Nutze am besten eine Domain von DuckDNS (duckdns.org) wenn sie erreichbarkeit aus dem Internet wollen!

```bash
python praesi.py                  # öffnet Projekt "demo" (wird beim ersten Start erzeugt)
python praesi.py meinvortrag      # neues/anderes Projekt
python praesi.py --host 0.0.0.0   # im WLAN erreichbar (Handy-Fernbedienung), Token wird angezeigt
python praesi.py export demo      # statisches HTML nach projects/demo/export/
```

* Tipp: Präsentation in einem zweiten Fenster/auf dem Beamer öffnen – Änderungen im Editor erscheinen live.

## Projektordner (`projects/<name>/`)
| Datei | Inhalt |
|---|---|
| `project.json` | Folien, Elemente, Raster, Startfolie, Tastenbelegung, Spuren, Einstellungen |
| `config.json` | Farbschemata (Hex nur hier!), Schriften – Folien nutzen nur Variablen (`var(--c-primary)` …) |
| `hooks.py` | deine Python-Logik |
| `media/` | Bilder, Videos, Audio, Schriften |

Jede Folie wird vom Python-Renderer als eigene `slides/<id>.html` erzeugt.

## Features
**Editor** – Text (mit `**fett**`, `*kursiv*`, Listen, `{{slide}}`, `{{total}}`, `{{clock}}`), Bild, Video, Audio, Formen (mit Verlauf), Web-Einbettung, eigenes HTML · Ebenen-Reihenfolge (▲▼, Sichtbarkeit, Sperren, Namen) · Ziehen/Skalieren/Drehen mit Einrasten · Undo/Redo · Duplizieren/Kopieren · Dateien per Drag & Drop · Eingangs-Animationen, Dauer-Effekte, **Einblend-Schritte** (Leertaste) · Sprechernotizen · Auto-Weiter pro Folie.

**Raster** – Folien per Drag & Drop in ein Gitter legen, ★ Startfolie, Ablage für Überlagerungen. Pfeiltasten bewegen sich im Raster; die Folien **wischen entgegen der Pfeilrichtung**; am Rand wackelt die Folie.

**Tasten** – jede Taste/Kombination (Strg/Alt/Umschalt) frei belegbar, mehrere Aktionen pro Taste = Makro. Aktionen u. a.: Gehe zu Folie (z. B. `F` → Folie 7), Spur ein-/ausblenden (z. B. `H` → Video/Audio global in Dauerschleife), Überlagerung, Konfetti/Blitz, Farbschema wechseln, Foliengitter, Notizen + Timer, Laserpointer, Zeichnen, Blackout, Lautstärke, Python-Funktion …

**Globale Spuren** – Audio/Video laufen über alle Folien (Video unter oder über den Folien, mit Ein-/Ausblenden). Für „unter den Folien“ den Folienhintergrund auf *Transparent* setzen.

**Design** – mehrere Farbschemata, live umschaltbar (`P`), eigene Schriften hochladbar.

**Python (hooks.py)**
```python
from praesi import action, on, every

@action("zaehler")                       # Taste → "Python-Funktion ausführen" → zaehler
def zaehler(ctx):
    ctx.state["n"] = ctx.state.get("n", 0) + 1
    ctx.set_text("Zähler", f"{ctx.state['n']}× gedrückt")   # Ebene mit diesem Namen

@on("slide_enter")                       # auch: "start", "reveal"
def enter(ctx):
    if ctx.slide["id"] == "finale": ctx.effect("confetti")

@every(30)
def tick(ctx): ctx.toast("30 s vorbei")
```
`ctx`: `slide`, `index`, `total`, `arg`, `state`, `goto()`, `move()`, `toast()`, `set_text()`, `track()`, `overlay()`, `effect()`, `palette()`, `key()`, `action()`, `reload()`.

## Sicherheit
* Standard: nur lokal (`127.0.0.1`). Mit `--host 0.0.0.0` brauchen fremde Geräte für Editor, Fernbedienung und API ein **Token** (steht im Terminal). Hinter einem Reverse-Proxy (`X-Forwarded-For`) gilt nie „lokal“.
* `hooks.py` läuft mit deinen Rechten – nur eigenen Code verwenden. Den Editor nie ungeschützt ins Internet stellen.
* Hochgeladene Dateien: nur Bild/Video/Audio/Schrift; Medien werden mit `Content-Security-Policy: sandbox` ausgeliefert.

## Export / Hosting
`python praesi.py export <projekt>` (oder Editor → Export → ZIP) erzeugt eine eigenständige Seite. Sie läuft auf jedem Webserver (`python -m http.server`, nginx, …), z. B. unter deiner duckdns-Domain. Ohne Server entfallen Python-Aktionen und Fernbedienung. Notizen sind standardmäßig nicht im Export (Einstellung „Notizen in den Export aufnehmen“).

## Standard-Tasten
`←↑↓→` Raster · `Leertaste`/`Bild↓` weiter (erst Schritte, dann Folie) · `Bild↑` zurück · `Pos1` Start · `O` Gitter · `N` Notizen · `B`/`W` abdunkeln · `L` Laser · `D` zeichnen · `C` löschen · `M` stumm · `+`/`−` Lautstärke · `P` Farbschema · `A` Auto-Ablauf · `Esc` schließen · `?` Übersicht · `F2` Vollbild

Demo zusätzlich: `F` Finale · `G` Überraschung · `H` Musik · `Z` Python-Zähler · `Y` Python-Gruß

Editor-Kürzel: Strg+Z/Y · Strg+D/C/V · Entf · Pfeile (1 px, +Umschalt 10 px) · Bild↑/↓ Ebene · Doppelklick Text bearbeiten · Alt beim Ziehen = ohne Einrasten.
