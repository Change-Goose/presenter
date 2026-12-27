#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PRESENTER – Präsentationen als HTML bauen, gesteuert mit Python-Logik.
 
  python praesi.py                 # Projekt "demo" öffnen (Editor + Player)
  python praesi.py meinprojekt     # anderes Projekt öffnen / neu anlegen
  python praesi.py --host 0.0.0.0  # im Netzwerk erreichbar (Handy-Fernbedienung)
  python praesi.py export demo     # statisches HTML exportieren
  python praesi.py --site-url https://praesentation.duckdns.org   # öffentliche Adresse für den Wake-Login
 
Nur Python-Standardbibliothek (3.9+). Mehr in README.md.
HTTPS:         automatisch mit selbst ausgestelltem Zertifikat (Programm "openssl"), auf Wunsch Let's Encrypt (Programm
               "certbot"). Einstellungen in tls.json (wird beim ersten Start angelegt). --no-tls = nur HTTP.
               Mit behind_proxy (wake.json) bleibt praesi bei HTTP, dann verschlüsselt der Proxy.
 
EDITOR-ZUGANG: nur per Wake-Login (wake.html im Programmordner, Einstellungen in wake.json).
MEHRBENUTZER:  jeder Wake-Server ist erlaubt (nur gesperrte nicht). Jeder legt eigene Präsentationen an; bearbeiten dürfen
               nur der Ersteller und von ihm Eingeladene (name@wake-server); ansehen darf jeder unter /p/NAME/.
  python praesi.py admin name@wake-server          # Administrator eintragen (wake.json)
  python praesi.py owner PROJEKT name@wake-server  # Besitzer eines alten Projekts setzen
MATRIX:        OPTIONAL – matrix.py + matrix.config (neben praesi.py): pro Präsentation ein Matrix-Raum, Meldung bei jeder Änderung,
               Update-Meldungen für PRESENTER selbst. Ohne matrix.config oder mit "enabled": false passiert nichts.
RECHTLICHES:   /legal (Impressum, Datenschutz, Nutzungsbedingungen) – Texte liegen als legal/*.html neben praesi.py und
               müssen vor dem öffentlichen Betrieb angepasst werden (beim ersten Start entsteht eine Vorlage).
"""
import hmac
import odp
import updater
import difflib
import argparse, copy, datetime, html, io, json, math, mimetypes, os, re, secrets
import shlex, shutil, socket, subprocess, sys, threading, time, traceback, wave, zipfile
import fnmatch, hashlib, http.client, ipaddress, ssl, urllib.error, urllib.request
from array import array
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse
 
BASE = Path(__file__).resolve().parent
WEB = BASE / "web"
PROJECTS = BASE / "projects"
sys.path.insert(0, str(BASE))
from feed import Feed
sys.modules.setdefault("praesi", sys.modules[__name__])  # "from praesi import action" in hooks.py
 
for _ext, _t in ((".js", "text/javascript"), (".svg", "image/svg+xml"), (".webp", "image/webp"),
                 (".woff2", "font/woff2"), (".woff", "font/woff"), (".ttf", "font/ttf"),
                 (".otf", "font/otf"), (".opus", "audio/ogg"), (".m4a", "audio/mp4"),
                 (".avif", "image/avif"), (".json", "application/json")):
    mimetypes.add_type(_t, _ext)
 
# ───────────────────────────── Hilfsfunktionen ─────────────────────────────
 
def esc(s):
    return html.escape("" if s is None else str(s), quote=True)
 
def num(v, d=0):
    try:
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return d
        return int(f) if f == int(f) else round(f, 3)
    except (TypeError, ValueError):
        return d
 
def clamp(v, a, b):
    return max(a, min(b, v))
 
def uid(p="e"):
    return p + secrets.token_hex(3)
 
def pick(v, options, default):
    return v if v in options else default
 
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
 
def slug(s):
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", str(s)).strip("-").lower()
    return s or "x"
 
def write_json(path, obj):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
 
# ───────────────────────────── Konstanten / Katalog ─────────────────────────────
 
TOKENS = ["primary", "secondary", "accent", "background", "text", "muted"]
TOKEN_LABELS = {"primary": "Primär", "secondary": "Sekundär", "accent": "Akzent",
                "background": "Hintergrund", "text": "Text", "muted": "Gedämpft"}
EXTRA_COLORS = [("transparent", "Transparent"), ("white", "Weiß"), ("black", "Schwarz")]
 
def col(v, default="transparent"):
    """Farben im HTML sind immer Variablen (aus config.json) – nie Hex."""
    if v in TOKENS:
        return f"var(--c-{v})"
    if v in ("transparent", "white", "black"):
        return v
    return default
 
DEFAULT_PALETTES = {
    "Mitternacht": dict(primary="#7aa2ff", secondary="#1b2440", accent="#ffcf5c", background="#0e1320", text="#eef2ff", muted="#8b95b5"),
    "Papier": dict(primary="#1f4fd8", secondary="#e3e8f5", accent="#e4572e", background="#fbfaf7", text="#1a1d29", muted="#6b7280"),
    "Sonnenuntergang": dict(primary="#ff6b6b", secondary="#2d1b3d", accent="#ffd166", background="#1a1025", text="#fff4ec", muted="#c9a9c7"),
    "Wald": dict(primary="#7bd389", secondary="#16302b", accent="#f4d35e", background="#0d1f1c", text="#e9f5ec", muted="#8fb3a3"),
    "Neon": dict(primary="#00f0ff", secondary="#1a0f3c", accent="#ff2ea6", background="#07030f", text="#f5f0ff", muted="#8f84b8"),
}
FONT_CHOICES = {
    "System (Sans)": 'system-ui, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
    "Serif": 'Georgia, "Times New Roman", serif',
    "Humanist": '"Trebuchet MS", "Gill Sans", Verdana, sans-serif',
    "Display (fett)": 'Impact, "Arial Black", Haettenschweiler, sans-serif',
    "Mono": 'ui-monospace, "Cascadia Code", Consolas, "Courier New", monospace',
    "Handschrift": '"Segoe Print", "Comic Sans MS", "Bradley Hand", cursive',
}
DEFAULT_FONTS = {"heading": "System (Sans)", "body": "System (Sans)", "mono": "Mono"}
COLOR_RE = re.compile(r"^[#\w%.,()\s/-]{1,60}$")
FONT_EXT = (".woff2", ".woff", ".ttf", ".otf")
MEDIA_KINDS = {
    "image": (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif"),
    "video": (".mp4", ".webm", ".ogv", ".mov", ".m4v"),
    "audio": (".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac", ".opus"),
    "font": FONT_EXT,
}
 
def media_kind(name):
    ext = Path(name).suffix.lower()
    for k, exts in MEDIA_KINDS.items():
        if ext in exts:
            return k
    return None
 
ACTIONS = [
    # id, Label, Gruppe, arg-Typ, arg2-Typ
    ("move", "Im Raster bewegen (Pfeil)", "Navigation", "dir", None),
    ("goto", "Gehe zu Folie …", "Navigation", "slide", None),
    ("advance", "Weiter (Schritt, sonst nächste Folie)", "Navigation", None, None),
    ("back", "Zurück (Schritt, sonst vorige Folie)", "Navigation", None, None),
    ("next", "Nächste Folie (Reihenfolge)", "Navigation", None, None),
    ("prev", "Vorige Folie (Reihenfolge)", "Navigation", None, None),
    ("start", "Zur Startfolie", "Navigation", None, None),
    ("reveal", "Einblend-Schritte", "Navigation", "reveal", None),
    ("track_toggle", "Spur ein-/ausblenden", "Medien", "track", None),
    ("track_play", "Spur starten", "Medien", "track", None),
    ("track_stop", "Spur beenden", "Medien", "track", None),
    ("track_pause", "Spur pausieren/fortsetzen", "Medien", "track", None),
    ("tracks_stop", "Alle Spuren beenden", "Medien", None, None),
    ("mute", "Ton stumm / laut", "Medien", None, None),
    ("volume", "Gesamtlautstärke", "Medien", "volume", None),
    ("overlay", "Überlagerung ein-/ausblenden", "Darstellung", "slide", "overlay_anim"),
    ("overlay_close", "Alle Überlagerungen schließen", "Darstellung", None, None),
    ("effect", "Effekt auslösen", "Darstellung", "effect", None),
    ("blackout", "Bild abdunkeln", "Darstellung", "blackout", None),
    ("palette", "Farbschema wechseln", "Darstellung", "palette", None),
    ("overview", "Foliengitter anzeigen", "Darstellung", None, None),
    ("notes", "Notizen & Timer", "Darstellung", None, None),
    ("timer_reset", "Timer zurücksetzen", "Darstellung", None, None),
    ("laser", "Laserpointer", "Werkzeuge", None, None),
    ("draw", "Zeichnen an/aus", "Werkzeuge", None, None),
    ("draw_clear", "Zeichnung löschen", "Werkzeuge", None, None),
    ("fullscreen", "Vollbild", "Werkzeuge", None, None),
    ("autoplay", "Automatischer Ablauf", "Werkzeuge", None, None),
    ("help", "Tastenübersicht", "Werkzeuge", None, None),
    ("python", "Python-Funktion ausführen", "Python", "text", "text"),
    ("reload", "Projekt neu laden", "Python", None, None),
]
ARG_OPTIONS = {
    "dir": [["left", "← Links"], ["right", "→ Rechts"], ["up", "↑ Hoch"], ["down", "↓ Runter"]],
    "reveal": [["next", "Nächsten Schritt zeigen"], ["all", "Alle zeigen"], ["reset", "Zurücksetzen"]],
    "blackout": [["black", "Schwarz"], ["white", "Weiß"]],
    "effect": [["confetti", "Konfetti"], ["flash", "Blitz"], ["shake", "Wackeln"]],
    "volume": [["up", "Lauter"], ["down", "Leiser"]],
    "overlay_anim": [["fade", "Einblenden"], ["zoom", "Zoom"], ["up", "Von unten"], ["down", "Von oben"],
                     ["left", "Von rechts"], ["right", "Von links"]],
}
ANIMS_IN = [("none", "Keine"), ("fade", "Einblenden"), ("up", "Von unten"), ("down", "Von oben"),
            ("left", "Von rechts"), ("right", "Von links"), ("zoom", "Zoom"), ("flip", "Drehen (Flip)"),
            ("wipe", "Aufwischen"), ("bounce", "Springen")]
LOOPS = [("none", "Keine"), ("pulse", "Pulsieren"), ("float", "Schweben"), ("spin", "Drehen"),
         ("blink", "Blinken"), ("wobble", "Wackeln")]
TRANSITIONS = [("inherit", "Wie Einstellung"), ("slide", "Wischen"), ("fade", "Überblenden"),
               ("zoom", "Zoom"), ("flip", "Flip"), ("none", "Ohne")]
 
def F(k, label, t="text", **kw):
    return dict(k=k, label=label, t=t, **kw)
 
FONT_ROLES = [("heading", "Überschrift"), ("body", "Fließtext"), ("mono", "Mono")]
FIT = [("contain", "Einpassen"), ("cover", "Füllen (beschneiden)"), ("fill", "Strecken"), ("none", "Original")]
SCHEMA = {
    "text": [
        F("text", "Text", "textarea", rows=5, hint="**fett**, *kursiv*, `code`, „- “ für Listen; {{slide}} {{total}} {{name}} {{clock}}"),
        F("size", "Schriftgröße (px)", "number", min=8, max=800),
        F("font", "Schrift", "select", opts=FONT_ROLES),
        F("weight", "Stärke", "select", opts=[("300", "Leicht"), ("400", "Normal"), ("600", "Halbfett"), ("800", "Extrafett")]),
        F("italic", "Kursiv", "bool"),
        F("align", "Ausrichtung", "select", opts=[("left", "Links"), ("center", "Zentriert"), ("right", "Rechts"), ("justify", "Blocksatz")]),
        F("valign", "Vertikal", "select", opts=[("top", "Oben"), ("middle", "Mitte"), ("bottom", "Unten")]),
        F("color", "Textfarbe", "color"),
        F("lineHeight", "Zeilenhöhe", "number", min=0.6, max=3, step=0.05),
        F("spacing", "Buchstabenabstand", "number", min=-10, max=60, step=0.5),
        F("shadow", "Textschatten", "bool"),
        F("bg", "Box-Hintergrund", "color"),
        F("pad", "Innenabstand", "number", min=0, max=400),
        F("radius", "Rundung", "number", min=0, max=999),
    ],
    "image": [
        F("src", "Bild", "media", kinds=["image"]),
        F("fit", "Anpassung", "select", opts=FIT),
        F("radius", "Rundung", "number", min=0, max=999),
        F("shadow", "Schatten", "bool"),
        F("alt", "Beschreibung (alt)", "text"),
    ],
    "video": [
        F("src", "Video", "media", kinds=["video"]),
        F("fit", "Anpassung", "select", opts=FIT),
        F("autoplay", "Automatisch starten", "bool"),
        F("loop", "Wiederholen", "bool"),
        F("muted", "Stumm", "bool"),
        F("controls", "Bedienelemente", "bool"),
        F("radius", "Rundung", "number", min=0, max=999),
    ],
    "audio": [
        F("src", "Audio", "media", kinds=["audio"]),
        F("autoplay", "Beim Folienstart abspielen", "bool"),
        F("loop", "Wiederholen", "bool"),
    ],
    "shape": [
        F("kind", "Form", "select", opts=[("rect", "Rechteck"), ("ellipse", "Ellipse")]),
        F("fill", "Füllfarbe", "color"),
        F("fill2", "Verlauf bis (Transparent = kein Verlauf)", "color"),
        F("angle", "Verlaufswinkel °", "number", min=0, max=360),
        F("stroke", "Randfarbe", "color"),
        F("strokeW", "Randdicke", "number", min=0, max=100),
        F("radius", "Rundung", "number", min=0, max=999),
        F("shadow", "Schatten", "bool"),
    ],
    "embed": [F("url", "Webadresse (https://…)", "text", hint="Manche Seiten verbieten das Einbetten.")],
    "html": [F("code", "HTML", "textarea", rows=8, hint="Eigenes HTML/CSS. <script> wird nicht ausgeführt.")],
}
POS_FIELDS = [
    F("x", "X", "number"), F("y", "Y", "number"),
    F("w", "Breite", "number", min=1), F("h", "Höhe", "number", min=1),
    F("rot", "Drehung °", "number"), F("opacity", "Deckkraft", "range", min=0, max=1, step=0.05),
]
ANIM_FIELDS = [
    F("anim.in", "Eingang", "select", opts=ANIMS_IN),
    F("anim.delay", "Verzögerung (ms)", "number", min=0, step=50),
    F("anim.dur", "Dauer (ms)", "number", min=50, step=50),
    F("anim.step", "Einblend-Schritt", "number", min=0, step=1,
      hint="0 = sofort. 1, 2, … = erscheint beim 1., 2., … Druck auf „Weiter“ (Leertaste)."),
    F("anim.loop", "Dauer-Effekt", "select", opts=LOOPS),
]
SLIDE_FIELDS = [
    F("name", "Name", "text"),
    F("bg", "Hintergrundfarbe", "color"),
    F("bgImage", "Hintergrundbild", "media", kinds=["image"]),
    F("transition", "Übergang zu dieser Folie", "select", opts=TRANSITIONS),
    F("autoAdvance", "Auto-Weiter nach (s, 0 = aus)", "number", min=0, step=1,
      hint="Wirkt nur, wenn „Automatischer Ablauf“ aktiv ist."),
    F("notes", "Sprechernotizen", "textarea", rows=6),
]
TRACK_SCHEMA = [
    F("name", "Name", "text"),
    F("src", "Datei", "media", kinds=["audio", "video"]),
    F("loop", "Dauerschleife", "bool"),
    F("volume", "Lautstärke", "range", min=0, max=1, step=0.05),
    F("fade", "Ein-/Ausblenden (ms)", "number", min=0, step=100),
    F("autostart", "Beim Start automatisch", "bool"),
    F("reset", "Beim Beenden zurück an den Anfang", "bool"),
    F("layer", "Video-Ebene", "select", opts=[("under", "Unter den Folien (Folien-Hintergrund transparent!)"), ("over", "Über den Folien")]),
    F("x", "Video X", "number"), F("y", "Video Y", "number"),
    F("w", "Video Breite", "number", min=1), F("h", "Video Höhe", "number", min=1),
    F("opacity", "Video Deckkraft", "range", min=0, max=1, step=0.05),
    F("fit", "Video Anpassung", "select", opts=FIT),
]
SETTINGS_SCHEMA = [
    F("duration", "Übergangsdauer (ms)", "number", min=0, max=5000, step=50),
    F("easing", "Beschleunigung", "select", opts=[("cubic-bezier(.65,0,.35,1)", "Weich"), ("ease-out", "Auslaufend"), ("linear", "Linear"), ("cubic-bezier(.34,1.56,.64,1)", "Mit Überschwingen")]),
    F("gotoMode", "Übergang bei „Gehe zu“, Weiter, Zurück", "select", opts=[("auto", "Automatisch (Richtung im Raster)"), ("fade", "Überblenden"), ("zoom", "Zoom"), ("flip", "Flip"), ("none", "Ohne")]),
    F("edgeBounce", "Wackeln am Rand (keine Nachbarfolie)", "bool"),
    F("skipEmpty", "Leere Rasterfelder überspringen", "bool"),
    F("loopEnd", "Nach der letzten Folie wieder von vorn", "bool"),
    F("clickAdvance", "Mausklick = weiter, Rechtsklick = zurück", "bool"),
    F("startScreen", "Startbildschirm anzeigen", "bool"),
    F("fullscreenOnStart", "Beim Start Vollbild", "bool"),
    F("progress", "Fortschrittsbalken", "bool"),
    F("slideNumber", "Foliennummer einblenden", "bool"),
    F("cursorHideMs", "Mauszeiger ausblenden nach (ms, 0 = nie)", "number", min=0, step=100),
    F("clearDrawing", "Zeichnung beim Folienwechsel löschen", "bool"),
    F("exportNotes", "Notizen in den Export aufnehmen", "bool"),
]
DEFAULT_SETTINGS = dict(duration=550, easing="cubic-bezier(.65,0,.35,1)", gotoMode="auto", edgeBounce=True,
                        skipEmpty=True, loopEnd=False, clickAdvance=False, startScreen=True,
                        fullscreenOnStart=True, progress=True, slideNumber=False, cursorHideMs=2500,
                        clearDrawing=True, exportNotes=False)
STAGE_PRESETS = [["16:9 (1920×1080)", 1920, 1080], ["16:10 (1920×1200)", 1920, 1200],
                 ["4:3 (1440×1080)", 1440, 1080], ["1:1 (1080×1080)", 1080, 1080], ["9:16 (1080×1920)", 1080, 1920]]
COMMON_DEFAULTS = dict(name="", x=160, y=140, w=600, h=200, rot=0, opacity=1, hidden=False, locked=False,
                       anim={"in": "none", "delay": 0, "dur": 700, "step": 0, "loop": "none"})
TYPE_DEFAULTS = {
    "text": dict(text="Neuer Text", size=64, font="body", weight="400", italic=False, align="left", valign="top",
                 color="text", lineHeight=1.25, spacing=0, shadow=False, bg="transparent", pad=0, radius=0),
    "image": dict(w=600, h=400, src="", fit="contain", radius=0, shadow=False, alt=""),
    "video": dict(w=800, h=450, src="", fit="contain", autoplay=True, loop=False, muted=False, controls=False, radius=0),
    "audio": dict(w=200, h=80, src="", autoplay=True, loop=False),
    "shape": dict(w=400, h=300, kind="rect", fill="primary", fill2="transparent", angle=135, stroke="transparent",
                  strokeW=0, radius=0, shadow=False),
    "embed": dict(w=960, h=540, url=""),
    "html": dict(w=600, h=300, code="<div style=\"font-size:48px\">HTML</div>"),
}
TYPE_LABELS = {"text": "Text", "image": "Bild", "video": "Video", "audio": "Audio", "shape": "Form",
               "embed": "Einbettung", "html": "HTML"}
 
def new_element(t, **kw):
    el = {"id": uid(), "type": t}
    el.update(copy.deepcopy(COMMON_DEFAULTS))
    el.update(copy.deepcopy(TYPE_DEFAULTS[t]))
    el.update(kw)
    return el
 
def new_slide(name="Neue Folie", pos=None, **kw):
    s = dict(id=uid("s"), name=name, pos=pos, bg="background", bgImage="", transition="inherit",
             autoAdvance=0, notes="", elements=[])
    s.update(kw)
    return s
 
DEFAULT_BINDINGS = [
    ("ArrowRight", "move", "right"), ("ArrowLeft", "move", "left"), ("ArrowUp", "move", "up"),
    ("ArrowDown", "move", "down"), ("Space", "advance"), ("PageDown", "advance"), ("PageUp", "back"),
    ("Home", "start"), ("o", "overview"), ("n", "notes"), ("b", "blackout", "black"), ("w", "blackout", "white"),
    ("l", "laser"), ("d", "draw"), ("c", "draw_clear"), ("m", "mute"), ("+", "volume", "up"),
    ("-", "volume", "down"), ("p", "palette", "next"), ("a", "autoplay"), ("Escape", "overlay_close"),
    ("?", "help"), ("F2", "fullscreen"),
]
 
def default_bindings():
    return [dict(key=b[0], action=b[1], arg=b[2] if len(b) > 2 else "", arg2="") for b in DEFAULT_BINDINGS]
 
def meta():
    return dict(
        actions=[dict(id=a[0], label=a[1], group=a[2], arg=a[3], arg2=a[4]) for a in ACTIONS],
        argOptions=ARG_OPTIONS, tokens=[[t, TOKEN_LABELS[t]] for t in TOKENS], extraColors=[list(e) for e in EXTRA_COLORS],
        schema=SCHEMA, pos=POS_FIELDS, anim=ANIM_FIELDS, slideFields=SLIDE_FIELDS, trackSchema=TRACK_SCHEMA,
        settingsSchema=SETTINGS_SCHEMA, defaults=dict(TYPE_DEFAULTS), common=COMMON_DEFAULTS,
        typeLabels=TYPE_LABELS, stagePresets=STAGE_PRESETS, fontChoices=list(FONT_CHOICES),
        defaultBindings=default_bindings(), newSlide=new_slide("Neue Folie"),
    )
 
# ───────────────────────────── Projekt laden / normalisieren ─────────────────────────────
 
def project_name(s):
    return re.sub(r"[^A-Za-z0-9_-]+", "-", str(s)).strip("-")[:40] or "projekt"
 
def normalize_slide(s):
    base = new_slide()
    base.update(s if isinstance(s, dict) else {})
    if not SAFE_ID.match(str(base["id"])):
        base["id"] = uid("s")
    base["name"] = str(base.get("name") or "Folie")
    base["autoAdvance"] = max(0, num(base.get("autoAdvance"), 0))
    base["transition"] = pick(base.get("transition"), [t for t, _ in TRANSITIONS], "inherit")
    pos = base.get("pos")
    base["pos"] = {"c": int(num(pos.get("c"), 0)), "r": int(num(pos.get("r"), 0))} \
        if isinstance(pos, dict) and "c" in pos and "r" in pos else None
    els, seen = [], set()
    NUMERIC = dict(x=0, y=0, w=200, h=100, rot=0, opacity=1)
    for i, e in enumerate(base.get("elements") or []):
        if not isinstance(e, dict) or e.get("type") not in TYPE_DEFAULTS:
            continue
        el = new_element(e["type"])
        el.update(e)
        a = dict(COMMON_DEFAULTS["anim"])
        a.update(e.get("anim") if isinstance(e.get("anim"), dict) else {})
        el["anim"] = a
        if not el.get("id") or el["id"] in seen:
            el["id"] = uid()
        seen.add(el["id"])
        el["z"] = num(e.get("z"), i)
        for k, d in NUMERIC.items():
            el[k] = num(el.get(k), d)
        els.append(el)
    base["elements"] = els
    return base
 
def normalize_project(p):
    p = p if isinstance(p, dict) else {}
    q = dict(version=1, title="Präsentation", stage={"w": 1920, "h": 1080}, grid={"cols": 4, "rows": 3},
             start=None, slides=[], bindings=None, tracks=[], settings={})
    q.update({k: v for k, v in p.items() if k in q})
    q["title"] = str(q["title"])[:120]
    st = q["stage"] if isinstance(q["stage"], dict) else {}
    q["stage"] = {"w": int(clamp(num(st.get("w"), 1920), 320, 7680)), "h": int(clamp(num(st.get("h"), 1080), 240, 4320))}
    gr = q["grid"] if isinstance(q["grid"], dict) else {}
    cols, rows = int(clamp(num(gr.get("cols"), 4), 1, 30)), int(clamp(num(gr.get("rows"), 3), 1, 30))
    settings = dict(DEFAULT_SETTINGS)
    if isinstance(q["settings"], dict):
        settings.update({k: v for k, v in q["settings"].items() if k in DEFAULT_SETTINGS})
    q["settings"] = settings
    slides, ids, cells = [], set(), set()
    for s in q["slides"] if isinstance(q["slides"], list) else []:
        s = normalize_slide(s)
        while s["id"] in ids:
            s["id"] = uid("s")
        ids.add(s["id"])
        if s["pos"]:
            key = (s["pos"]["c"], s["pos"]["r"])
            if key[0] < 0 or key[1] < 0 or key in cells:
                s["pos"] = None
            else:
                cells.add(key)
                cols, rows = max(cols, key[0] + 1), max(rows, key[1] + 1)
        slides.append(s)
    q["slides"], q["grid"] = slides, {"cols": min(cols, 30), "rows": min(rows, 30)}
    if q["start"] not in ids:
        placed = slide_order(q)
        q["start"] = placed[0]["id"] if placed else (slides[0]["id"] if slides else None)
    if q["bindings"] is None:
        q["bindings"] = default_bindings()
    q["bindings"] = [dict(key=str(b["key"]), action=str(b.get("action", "")), arg=str(b.get("arg", "") or ""),
                          arg2=str(b.get("arg2", "") or ""))
                     for b in q["bindings"] if isinstance(b, dict) and b.get("key") and b.get("action")]
    tr, tids = [], set()
    for t in q["tracks"] if isinstance(q["tracks"], list) else []:
        if not isinstance(t, dict):
            continue
        d = dict(id=uid("t"), name="Spur", type="audio", src="", loop=True, volume=0.8, fade=600, autostart=False,
                 reset=True, layer="over", x=0, y=0, w=q["stage"]["w"], h=q["stage"]["h"], opacity=1, fit="cover")
        d.update(t)
        if not SAFE_ID.match(str(d["id"])) or d["id"] in tids:
            d["id"] = uid("t")
        tids.add(d["id"])
        d["type"] = media_kind(d["src"]) if media_kind(d["src"]) in ("audio", "video") else pick(d["type"], ["audio", "video"], "audio")
        tr.append(d)
    q["tracks"] = tr
    return q
 
def slide_order(p):
    placed = [s for s in p["slides"] if s.get("pos")]
    return sorted(placed, key=lambda s: (s["pos"]["r"], s["pos"]["c"]))
 
def slide_index(p, sid):
    for i, s in enumerate(slide_order(p)):
        if s["id"] == sid:
            return i + 1
    return 0
 
def load_config(d):
    cfg = {}
    f = d / "config.json"
    if f.exists():
        try:
            cfg = json.loads(f.read_text("utf-8"))
        except Exception:
            cfg = {}
    pals = cfg.get("palettes") if isinstance(cfg.get("palettes"), dict) and cfg.get("palettes") else copy.deepcopy(DEFAULT_PALETTES)
    clean = {}
    for name, p in pals.items():
        base = dict(DEFAULT_PALETTES["Mitternacht"])
        if isinstance(p, dict):
            base.update({k: str(v) for k, v in p.items() if k in TOKENS and COLOR_RE.match(str(v))})
        clean[str(name)[:40]] = base
    fonts = dict(DEFAULT_FONTS)
    if isinstance(cfg.get("fonts"), dict):
        fonts.update({k: str(v)[:60] for k, v in cfg["fonts"].items() if k in DEFAULT_FONTS})
    active = cfg.get("palette") if cfg.get("palette") in clean else next(iter(clean))
    return {"palette": active, "palettes": clean, "fonts": fonts}
 
def font_stack(choice):
    if choice in FONT_CHOICES:
        return FONT_CHOICES[choice]
    return '"%s", system-ui, sans-serif' % re.sub(r'[^\w .-]', "", choice)
 
def theme_css(cfg, media_dir):
    out = ["/* automatisch aus config.json erzeugt – dort ändern, nicht hier */"]
    if media_dir.exists():
        for f in sorted(media_dir.iterdir()):
            if f.suffix.lower() in FONT_EXT:
                out.append('@font-face{font-family:"%s";src:url("media/%s")}' % (re.sub(r'[^\w .-]', "", f.stem), quote(f.name)))
    fonts = "".join(f"--f-{k}:{font_stack(v)};" for k, v in cfg["fonts"].items())
    def block(sel, p):
        return sel + "{" + "".join(f"--c-{t}:{p[t]};" for t in TOKENS) + "}"
    out.append(block(":root", cfg["palettes"][cfg["palette"]]).replace("}", fonts + "}"))
    for name, p in cfg["palettes"].items():
        out.append(block(f'html[data-palette="{slug(name)}"]', p))
    return "\n".join(out) + "\n"
 
def theme_info(cfg):
    return {"active": slug(cfg["palette"]), "palettes": [{"name": n, "slug": slug(n)} for n in cfg["palettes"]]}
 
def public_project(p, cfg, with_notes=True):
    q = json.loads(json.dumps(p))
    if not with_notes:
        for s in q["slides"]:
            s["notes"] = ""
    q["_actions"] = {a[0]: a[1] for a in ACTIONS}
    q["_theme"] = theme_info(cfg)
    return q
 
# ───────────────────────────── Renderer (Python-Logik) ─────────────────────────────
 
def media_url(src):
    src = (src or "").strip()
    if not src:
        return ""
    if re.match(r"^https?://", src, re.I):
        return esc(quote(src, safe=":/?&=#%+@,;~!*$()"))
    return "media/" + esc(quote(Path(src).name))
 
def inline_md(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r"<i>\1</i>", s)
    return s
 
def sub_vars(s, ctx):
    def rep(m):
        k = m.group(1)
        if k.startswith("_"):
            return m.group(0)
        if k == "clock":
            return '<span data-var="clock">--:--</span>'
        return esc(ctx.get(k, m.group(0)))
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", rep, s)
 
def render_text_body(text, ctx):
    out, ul = [], False
    for ln in str(text).split("\n"):
        m = re.match(r"^\s*[-•*]\s+(.*)$", ln)
        if m:
            if not ul:
                out.append("<ul>")
                ul = True
            out.append("<li>" + sub_vars(inline_md(m.group(1)), ctx) + "</li>")
        else:
            if ul:
                out.append("</ul>")
                ul = False
            out.append("<p>" + (sub_vars(inline_md(ln), ctx) or "&nbsp;") + "</p>")
    if ul:
        out.append("</ul>")
    return "".join(out)
 
SHADOW = "0 18px 50px rgba(0,0,0,.45)"
 
def html_frame(code, cfg):
    """Eigenes HTML läuft in einem Sandbox-iframe: kein Script, kein Zugriff auf Seite, Cookies oder Editor."""
    v = ""
    if cfg:
        pal = cfg["palettes"][cfg["palette"]]
        v = "".join(f"--c-{t}:{pal[t]};" for t in TOKENS) + "".join(f"--f-{k}:{font_stack(f)};" for k, f in cfg["fonts"].items())
    doc = ('<!doctype html><meta charset="utf-8"><style>:root{' + v + '}html,body{margin:0;background:transparent;'
           'color:var(--c-text);font-family:var(--f-body)}</style>' + str(code))
    return ('<iframe sandbox referrerpolicy="no-referrer" tabindex="-1" srcdoc="' + esc(doc) + '" '
            'style="width:100%;height:100%;border:0;background:transparent;pointer-events:none"></iframe>')
 
def render_element(el, ctx):
    t = el.get("type")
    x, y = num(el.get("x"), 0), num(el.get("y"), 0)
    w, h = max(1, num(el.get("w"), 200)), max(1, num(el.get("h"), 100))
    rot, op = num(el.get("rot"), 0), clamp(num(el.get("opacity"), 1), 0, 1)
    z = int(num(el.get("z"), 0))
    a = el.get("anim") or {}
    st = f"left:{x}px;top:{y}px;width:{w}px;height:{h}px;z-index:{z};opacity:{op};"
    if rot:
        st += f"transform:rotate({rot}deg);"
    if el.get("hidden"):
        st += "display:none;"
    attrs = (f' data-id="{esc(el.get("id"))}" data-type="{esc(t)}" data-name="{esc(el.get("name", ""))}"'
             f' data-in="{esc(pick(a.get("in"), [k for k, _ in ANIMS_IN], "none"))}"'
             f' data-delay="{int(max(0, num(a.get("delay"), 0)))}" data-dur="{int(max(50, num(a.get("dur"), 700)))}"'
             f' data-step="{int(max(0, num(a.get("step"), 0)))}"')
    loop = pick(a.get("loop"), [k for k, _ in LOOPS], "none")
    lp, inner = "", ""
    radius = num(el.get("radius"), 0)
    if t == "text":
        font = pick(el.get("font"), ["heading", "body", "mono"], "body")
        sh = "text-shadow:0 4px 24px rgba(0,0,0,.5);" if el.get("shadow") else ""
        ts = (f"font-size:{num(el.get('size'), 64)}px;font-family:var(--f-{font});font-weight:{int(num(el.get('weight'), 400))};"
              f"font-style:{'italic' if el.get('italic') else 'normal'};"
              f"text-align:{pick(el.get('align'), ['left', 'center', 'right', 'justify'], 'left')};"
              f"color:{col(el.get('color'), 'var(--c-text)')};line-height:{num(el.get('lineHeight'), 1.25)};"
              f"letter-spacing:{num(el.get('spacing'), 0)}px;{sh}")
        jc = {"top": "flex-start", "middle": "center", "bottom": "flex-end"}[pick(el.get("valign"), ["top", "middle", "bottom"], "top")]
        lp = (f' style="justify-content:{jc};background:{col(el.get("bg"))};padding:{num(el.get("pad"), 0)}px;'
              f'border-radius:{radius}px"')
        inner = f'<div class="txt" style="{ts}">{render_text_body(el.get("text", ""), ctx)}</div>'
    elif t == "image":
        src = media_url(el.get("src"))
        fx = f"filter:drop-shadow({SHADOW});" if el.get("shadow") else ""
        sty = f"object-fit:{pick(el.get('fit'), ['contain', 'cover', 'fill', 'none'], 'contain')};border-radius:{radius}px;{fx}"
        inner = (f'<img src="{src}" alt="{esc(el.get("alt"))}" draggable="false" style="{sty}">' if src
                 else '<div class="ph">Bild wählen</div>')
    elif t == "video":
        src = media_url(el.get("src"))
        flags = "".join(f" {n}" for n, k in (("loop", "loop"), ("muted", "muted"), ("controls", "controls")) if el.get(k))
        if el.get("autoplay"):
            flags += " data-autoplay"
        sty = f"object-fit:{pick(el.get('fit'), ['contain', 'cover', 'fill', 'none'], 'contain')};border-radius:{radius}px;"
        inner = (f'<video src="{src}" playsinline preload="auto"{flags} style="{sty}"></video>' if src
                 else '<div class="ph">Video wählen</div>')
    elif t == "audio":
        src = media_url(el.get("src"))
        flags = (" loop" if el.get("loop") else "") + (" data-autoplay" if el.get("autoplay") else "")
        inner = f'<div class="ph aud">♪ {esc(Path(el.get("src") or "kein Audio").name)}</div>'
        if src:
            inner += f'<audio src="{src}" preload="auto"{flags}></audio>'
    elif t == "shape":
        fill, f2 = col(el.get("fill"), "var(--c-primary)"), col(el.get("fill2"))
        bgs = (f"linear-gradient({num(el.get('angle'), 135)}deg,{fill},{f2})" if f2 != "transparent" else fill)
        rad = "50%" if el.get("kind") == "ellipse" else f"{radius}px"
        bw = num(el.get("strokeW"), 0)
        sty = f"background:{bgs};border-radius:{rad};"
        if bw:
            sty += f"border:{bw}px solid {col(el.get('stroke'))};"
        if el.get("shadow"):
            sty += f"box-shadow:{SHADOW};"
        inner = f'<div class="shape" style="{sty}"></div>'
    elif t == "embed":
        url = (el.get("url") or "").strip()
        inner = (f'<iframe src="{esc(url)}" allow="autoplay; fullscreen" loading="lazy" referrerpolicy="no-referrer"></iframe>'
                 if re.match(r"^https?://", url, re.I) else '<div class="ph">Webadresse eingeben</div>')
    elif t == "html":
        inner = '<div class="rawhtml">' + html_frame(el.get("code", ""), ctx.get("_cfg")) + '</div>'
    else:
        return ""
    return (f'<div class="el"{attrs} style="{st}"><div class="in"><div class="lp" data-loop="{loop}"{lp}>'
            f'{inner}</div></div></div>')
 
def render_slide(p, s, cfg=None):
    placed = slide_order(p)
    ctx = dict(slide=slide_index(p, s["id"]) or "–", total=len(placed), name=s.get("name", ""),
               title=p.get("title", ""), date=datetime.date.today().strftime("%d.%m.%Y"), _cfg=cfg)
    st = f"background-color:{col(s.get('bg'), 'var(--c-background)')};"
    if s.get("bgImage"):
        st += f"background-image:url('{media_url(s['bgImage'])}');background-size:cover;background-position:center;"
    els = sorted(s.get("elements", []), key=lambda e: num(e.get("z"), 0))
    body = "".join(render_element(e, ctx) for e in els)
    return (f'<section class="slide" data-id="{esc(s["id"])}" data-name="{esc(s.get("name", ""))}" '
            f'data-auto="{num(s.get("autoAdvance"), 0)}" style="{st}">{body}</section>')
 
# ───────────────────────────── Python-Hooks ─────────────────────────────
 
class Hub:
    """Ereignis-Warteschlange (Fernbedienung, Hooks, Editor → Player)."""
    def __init__(self):
        self.cv, self.events, self.n = threading.Condition(), [], 0
 
    def push(self, ev):
        with self.cv:
            self.n += 1
            self.events.append(dict(ev, n=self.n))
            self.events = self.events[-300:]
            self.cv.notify_all()
 
    def get(self, since, wait=0):
        with self.cv:
            if since is None:
                return self.n, []
            if wait and self.n <= since:
                self.cv.wait_for(lambda: self.n > since, timeout=wait)
            return self.n, [e for e in self.events if e["n"] > since]
 
class Ctx:
    """Wird jeder Python-Funktion übergeben. Befehle landen beim Player."""
    def __init__(self, ws, arg=None, arg2=None, event=None, prev=None, slide=None):
        self.arg, self.arg2, self.event, self.prev_slide_id = arg, arg2, event, prev
        self.ws = ws
        self.project, self.state, self.commands = ws.project, ws.hook_state, []
        sid = slide or ws.state.get("slide")
        self.slide = next((s for s in self.project["slides"] if s["id"] == sid), None) or {"id": sid, "name": "", "elements": []}
        self.index, self.total = slide_index(self.project, sid), len(slide_order(self.project))
 
    def _cmd(self, **c):
        self.commands.append(c)
 
    def _find(self, items, ref):
        for k in ("id", "name"):
            for it in items:
                if str(it.get(k, "")).lower() == str(ref).lower():
                    return it["id"]
        return str(ref)
 
    def goto(self, ref): self._cmd(t="action", action="goto", arg=self._find(self.project["slides"], ref))
    def move(self, direction): self._cmd(t="action", action="move", arg=direction)
    def next(self): self._cmd(t="action", action="next")
    def prev(self): self._cmd(t="action", action="prev")
    def toast(self, text, kind=""): self._cmd(t="toast", text=str(text), kind=kind)
    def set_text(self, layer_name, text): self._cmd(t="set", target=str(layer_name), text=str(text))
    def track(self, ref, mode="toggle"): self._cmd(t="action", action="track_" + mode, arg=self._find(self.project["tracks"], ref))
    def overlay(self, ref, anim="fade"): self._cmd(t="action", action="overlay", arg=self._find(self.project["slides"], ref), arg2=anim)
    def effect(self, name="confetti"): self._cmd(t="action", action="effect", arg=name)
    def palette(self, name="next"): self._cmd(t="action", action="palette", arg=name)
    def key(self, k): self._cmd(t="key", key=k)
    def action(self, name, arg="", arg2=""): self._cmd(t="action", action=name, arg=arg, arg2=arg2)
    def reload(self): self._cmd(t="reload")
 
_LOADING = threading.local()
HOOKS_OFF = "Python-Funktionen (hooks.py) sind auf diesem Server nur in Projekten von Administratoren aktiv."
 
class Hooks:
    def __init__(self, ws):
        self.ws = ws
        self.actions, self.events, self.every_jobs, self.error = {}, {}, [], None
 
    def load(self, path):
        self.actions, self.events, self.every_jobs, self.error = {}, {}, [], None
        okf = path.with_name("hooks.ok.py")           # nur bewilligter Code läuft
        if not okf.exists() and path.exists() and hooks_allowed(self.ws):
            okf.write_bytes(path.read_bytes())        # Altbestand: hier durften nur Admins schreiben
        if not okf.exists():
            return
        _LOADING.hooks = self
        try:
            code = compile(okf.read_text("utf-8"), str(path), "exec")
            exec(code, {"__name__": "praesi_hooks", "__file__": str(path)})
        except Exception:
            self.error = traceback.format_exc(limit=3)
            print("[hooks.py] Fehler:\n" + self.error, file=sys.stderr)
        finally:
            _LOADING.hooks = None
 
    def call(self, fn, ctx):
        try:
            res = fn(ctx)
            if isinstance(res, str) and res:
                ctx.toast(res)
            return None
        except Exception:
            tb = traceback.format_exc()
            print("[hooks.py] Fehler:\n" + tb, file=sys.stderr)
            msg = tb.strip().splitlines()[-1]
            ctx.toast("Python: " + msg, "err")
            return msg
 
    def fire(self, event, prev=None):
        for fn in self.events.get(event, []):
            ctx = Ctx(self.ws, event=event, prev=prev)
            self.call(fn, ctx)
            for c in ctx.commands:
                self.ws.hub.push(c)
 
def _target():
    h = getattr(_LOADING, "hooks", None)
    if h is None:
        raise RuntimeError("@action/@on/@every funktionieren nur in hooks.py")
    return h
 
def action(name):
    h = _target()
    def deco(fn):
        h.actions[name] = fn
        return fn
    return deco
 
def on(event):
    h = _target()
    def deco(fn):
        h.events.setdefault(event, []).append(fn)
        return fn
    return deco
 
def every(seconds):
    h = _target()
    def deco(fn):
        h.every_jobs.append({"sec": max(0.5, float(seconds)), "fn": fn, "next": time.time() + float(seconds)})
        return fn
    return deco
 
def ticker():
    while True:
        time.sleep(0.5)
        now = time.time()
        for ws in WS.loaded():
            for job in list(ws.hooks.every_jobs):
                if now >= job["next"]:
                    job["next"] = now + job["sec"]
                    if ws.state.get("slide"):
                        ctx = Ctx(ws, event="every")
                        ws.hooks.call(job["fn"], ctx)
                        for c in ctx.commands:
                            ws.hub.push(c)
 
HOOKS_TEMPLATE = '''# hooks.py – deine eigene Python-Logik für diese Präsentation.
#
# @action("name")  → im Tab „Tasten“ an eine Taste binden:
#                    Aktion „Python-Funktion ausführen“, Parameter 1 = name
# @on("slide_enter") / @on("start") / @on("reveal") → läuft automatisch bei Ereignissen
# @every(30)        → läuft alle 30 Sekunden, solange die Präsentation läuft
#
# ctx.slide, ctx.index, ctx.total, ctx.arg, ctx.arg2, ctx.state (bleibt erhalten)
# Befehle: ctx.goto("Folienname"), ctx.move("right"), ctx.toast("Text"),
#          ctx.set_text("Ebenenname", "neuer Text"), ctx.track("Spur", "toggle"),
#          ctx.overlay("Folie", "zoom"), ctx.effect("confetti"), ctx.palette("next"),
#          ctx.key("Shift+F"), ctx.action("blackout", "black")
# Python-Funktionen brauchen den laufenden Server (nicht im statischen Export).
from praesi import action, on, every
 
 
@action("hallo")
def hallo(ctx):
    ctx.toast("Hallo aus Python! Du bist auf Folie " + str(ctx.index) + ": " + ctx.slide["name"])
 
 
@action("zaehler")
def zaehler(ctx):
    ctx.state["n"] = ctx.state.get("n", 0) + 1
    ctx.set_text("Zähler", "Python hat %d× gezählt" % ctx.state["n"])
 
 
@on("slide_enter")
def beim_betreten(ctx):
    if ctx.slide.get("id") == "finale":
        ctx.effect("confetti")
'''
 
# ───────────────────────────── Arbeitsbereich ─────────────────────────────
 
IDENT_RE = re.compile(r"^[a-z0-9_.-]{3,32}@[a-z0-9.-]+(:\d{1,5})?$")
 
def norm_ident(s):
    """'Name@Wake-Server' -> kleingeschrieben, oder '' wenn das Format nicht passt."""
    s = str(s or "").strip().lower()
    return s if IDENT_RE.match(s) else ""
 
def load_access(d):
    a = {"owner": "", "editors": [], "created": ""}
    f = d / "access.json"
    if f.exists():
        try:
            data = json.loads(f.read_text("utf-8"))
            a["owner"] = norm_ident(data.get("owner"))
            a["created"] = str(data.get("created") or "")
            for e in data.get("editors") or []:
                e = norm_ident(e)
                if e and e != a["owner"] and e not in a["editors"]:
                    a["editors"].append(e)
        except Exception:
            pass
    return a
 
def save_access(d, a):
    write_json(d / "access.json", {"owner": a["owner"], "editors": a["editors"], "created": a.get("created", "")})
 
class Workspace:
    """Ein Projekt im Speicher: Folien, Config, Zugriffsliste, Hooks, Live-Zustand (Token, Ereignisse)."""
    def __init__(self, name):
        self.name = name
        self.dir = PROJECTS / name
        self.lock = threading.RLock()
        self.token = secrets.token_urlsafe(9)
        self.hub = Hub()
        self.hooks = Hooks(self)
        self.hook_state, self.state = {}, {}
        self.project = self.config = None
        self.drafts = {}      # Nutzer -> noch ungespeicherter Stand (nur für die Editor-Vorschau, nie auf der Platte)
        self.access = {"owner": "", "editors": [], "created": ""}
        self.load()
 
    def load(self):
        with self.lock:
            self.project = normalize_project(json.loads((self.dir / "project.json").read_text("utf-8")))
            self.config = load_config(self.dir)
            self.access = load_access(self.dir)
            self.hook_state = {}
            self.state = {"slide": None, "index": 0, "total": len(slide_order(self.project)), "step": 0}
            self.hooks.load(self.dir / "hooks.py")
 
    def save_project(self, p, quiet=False):
        """quiet=True (Auto-Speichern): offene Player werden nicht zum Neuladen gezwungen."""
        with self.lock:
            self.project = normalize_project(p)
            write_json(self.dir / "project.json", self.project)
            self.drafts.clear()          # gespeicherter Stand ist jetzt maßgeblich
        if not quiet:
            self.hub.push({"t": "reload"})
 
    def save_config(self, c):
        with self.lock:
            (self.dir / "config.json").write_text(json.dumps(c, ensure_ascii=False, indent=2), "utf-8")
            self.config = load_config(self.dir)
            write_json(self.dir / "config.json", self.config)
        self.hub.push({"t": "reload"})
 
    def save_access(self):
        with self.lock:
            save_access(self.dir, self.access)
 
# ───────────────────────────── Verlauf (wie Commits bei GitHub) ─────────────────────────────
# projects/NAME/history/index.json  = Liste der Einträge (älteste zuerst)
# projects/NAME/history/s-ID.json   = kompletter Stand (project + config) zu diesem Eintrag

HISTORY_MAX = 300
HISTORY_ID_RE = re.compile(r"^[A-Za-z0-9-]{1,40}$")
FIELD_LABELS = {"x": "Position", "y": "Position", "w": "Größe", "h": "Größe", "rot": "Drehung", "text": "Text",
                "src": "Datei", "z": "Ebene", "hidden": "Sichtbarkeit", "locked": "Sperre", "name": "Name",
                "notes": "Notizen", "bg": "Hintergrund", "bgImage": "Hintergrundbild", "autoAdvance": "Automatisch weiter"}

def hist_dir(ws):
    return ws.dir / "history"

def hist_index(ws):
    try:
        v = json.loads((hist_dir(ws) / "index.json").read_text("utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in v if isinstance(e, dict) and HISTORY_ID_RE.match(str(e.get("id", "")))] if isinstance(v, list) else []

def hist_snapshot(ws, hid):
    if not HISTORY_ID_RE.match(str(hid or "")):
        return None
    try:
        v = json.loads((hist_dir(ws) / f"s-{hid}.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return v if isinstance(v, dict) else None

def _el_label(e):
    n = str(e.get("name") or "").strip()
    if n:
        return f"„{n}“"
    t = e.get("type", "")
    if t == "text":
        x = " ".join(str(e.get("text", "")).split())[:24]
        if x:
            return f"Text „{x}“"
    return TYPE_LABELS.get(t, t or "Element")

def project_diff(old, new):
    """Lesbare Liste, was sich zwischen zwei Ständen geändert hat."""
    out = []
    om = {s.get("id"): s for s in old.get("slides", [])}
    nm = {s.get("id"): s for s in new.get("slides", [])}
    for sid, s in nm.items():
        if sid not in om:
            out.append(f"Folie „{s.get('name', '')}“ hinzugefügt")
    for sid, s in om.items():
        if sid not in nm:
            out.append(f"Folie „{s.get('name', '')}“ gelöscht")
    for sid, s in nm.items():
        o = om.get(sid)
        if o is None:
            continue
        name = s.get("name", "")
        if o.get("name") != name:
            out.append(f"Folie „{o.get('name', '')}“ umbenannt in „{name}“")
        if o.get("pos") != s.get("pos"):
            out.append(f"Folie „{name}“ im Raster verschoben")
        oe = {e.get("id"): e for e in o.get("elements", [])}
        ne = {e.get("id"): e for e in s.get("elements", [])}
        for i, e in ne.items():
            if i not in oe:
                out.append(f"Folie „{name}“: {_el_label(e)} hinzugefügt")
        for i, e in oe.items():
            if i not in ne:
                out.append(f"Folie „{name}“: {_el_label(e)} entfernt")
        for i, e in ne.items():
            if i in oe and oe[i] != e:
                keys = {k for k in set(e) | set(oe[i]) if e.get(k) != oe[i].get(k)}
                what = sorted({FIELD_LABELS.get(k, k) for k in keys})
                out.append(f"Folie „{name}“: {_el_label(e)} geändert ({', '.join(what)})")
        keys = {k for k in set(s) | set(o) if k not in ("id", "name", "pos", "elements") and s.get(k) != o.get(k)}
        if keys:
            out.append(f"Folie „{name}“: " + ", ".join(sorted({FIELD_LABELS.get(k, k) for k in keys})) + " geändert")
    for key, label in (("title", "Titel"), ("start", "Startfolie"), ("grid", "Raster"), ("stage", "Bühnengröße"),
                       ("settings", "Einstellungen"), ("bindings", "Tastenbelegung"), ("tracks", "Medienspuren")):
        if old.get(key) != new.get(key):
            out.append(f"{label} geändert")
    if len(out) > 60:
        out = out[:60] + [f"… und {len(out) - 60} weitere Änderungen"]
    return out

def _hist_stamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def _hist_new_id():
    return time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)

def _hist_write(ws, entry, project, config):
    d = hist_dir(ws)
    d.mkdir(exist_ok=True)
    write_json(d / f"s-{entry['id']}.json", {"project": project, "config": config})

def history_commit(ws, p, note, author, base=None, force=False):
    """Speichert das Projekt und legt einen Verlaufseintrag an.
    Rückgabe: (Eintrag oder None, ID des neuesten Eintrags, Konflikt-Eintrag oder None)."""
    note = " ".join(str(note or "").split())[:200]
    with ws.lock:
        idx = hist_index(ws)
        if not idx:      # erster Eintrag: vorher den Ausgangsstand sichern, damit man dorthin zurückkehren kann
            base_e = {"id": _hist_new_id(), "ts": _hist_stamp(), "author": "system",
                      "note": "Ausgangsstand (vor dem Verlauf)", "changes": [], "slides": len(ws.project.get("slides", []))}
            _hist_write(ws, base_e, ws.project, ws.config)
            idx = [base_e]
            write_json(hist_dir(ws) / "index.json", idx)
            base = base_e["id"] if base is None else base
        head = idx[-1]
        if not force and (base or None) != head["id"]:
            return None, head["id"], head
        newp = normalize_project(p)
        prev = hist_snapshot(ws, head["id"]) or {}
        changes = project_diff(prev.get("project") or ws.project, newp)
        if prev.get("config") is not None and prev["config"] != ws.config:
            changes.append("Design geändert")
        if not changes and not note:
            ws.save_project(newp)
            return None, head["id"], None
        entry = {"id": _hist_new_id(), "ts": _hist_stamp(), "author": author, "note": note,
                 "changes": changes, "slides": len(newp["slides"])}
        _hist_write(ws, entry, newp, ws.config)
        ws.save_project(newp)
        idx.append(entry)
        while len(idx) > HISTORY_MAX:
            old = idx.pop(0)
            try:
                (hist_dir(ws) / f"s-{old['id']}.json").unlink()
            except OSError:
                pass
        write_json(hist_dir(ws) / "index.json", idx)
        return entry, entry["id"], None

class Registry:
    """Alle geladenen Projekte (Name -> Workspace)."""
    def __init__(self):
        self.items, self.lock = {}, threading.RLock()
        self.host, self.port, self.default_name = "192.168.1.234", 9443, None
 
    def get(self, name):
        name = str(name or "")
        if not SAFE_ID.match(name):
            return None
        with self.lock:
            ws = self.items.get(name)
            if ws is None:
                real = canon_name(name)
                if not real:
                    return None
                ws = self.items.get(real) or self.items.setdefault(real, Workspace(real))
            return ws
 
    def default(self):
        return self.get(self.default_name)
 
    def loaded(self):
        with self.lock:
            return list(self.items.values())
 
    def by_token(self, tok):
        tok = tok.encode("utf-8", "replace")
        for ws in self.loaded():
            if secrets.compare_digest(tok, ws.token.encode()):
                return ws
        return None
 
WS = Registry()
 
def list_projects():
    return sorted(p.name for p in PROJECTS.iterdir() if (p / "project.json").exists()) if PROJECTS.exists() else []
 
def canon_name(name):
    """Tatsächlicher Ordnername (Groß-/Kleinschreibung egal) oder None."""
    low = str(name or "").lower()
    return next((n for n in list_projects() if n.lower() == low), None)
 
def name_taken(name):
    """Ordner mit Inhalt zählt als belegt (Groß-/Kleinschreibung egal)."""
    low = project_name(name).lower()
    return PROJECTS.exists() and any(p.name.lower() == low and (not p.is_dir() or any(p.iterdir())) for p in PROJECTS.iterdir())

def delete_project(ws):
    """Löscht eine Präsentation endgültig (Ordner + Speicher). Wirft OSError, wenn der Ordner nicht entfernt werden kann."""
    d = ws.dir.resolve()
    if PROJECTS.resolve() not in d.parents or not (d / "project.json").exists():
        raise OSError("Ungültiger Projektordner")
    with WS.lock:                                  # solange gelöscht wird, kann WS.get() das Projekt nicht neu laden
        ws.hooks.every_jobs = []
        shutil.rmtree(d)
        WS.items.pop(ws.name, None)
    MX.project_deleted(ws.name)
    ws.hub.push({"t": "reload"})                   # offene Player/Fernbedienungen laden neu (-> "nicht gefunden")

def dir_size(d):
    return sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) if d.exists() else 0
 
def list_media(d):
    md = d / "media"
    out = []
    if md.exists():
        for f in sorted(md.iterdir()):
            k = media_kind(f.name)
            if f.is_file() and k:
                out.append({"name": f.name, "kind": k, "size": f.stat().st_size})
    return out
 
def make_demo_wav(path):
    sr, dur = 22050, 8.0
    freqs = [110.0, 220.0, 277.125, 329.625, 440.0]  # ganze Perioden in 8 s → nahtlose Schleife
    n, buf = int(sr * dur), array("h")
    for i in range(n):
        t = i / sr
        v = sum(math.sin(2 * math.pi * f * t) * (0.5 if f < 200 else 1) for f in freqs) / 4.5
        v *= 0.7 + 0.3 * math.sin(2 * math.pi * t / dur * 2)
        buf.append(int(v * 0.35 * 32767))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(buf.tobytes())
 
DEMO_LOGO = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
             '<stop offset="0" stop-color="#7aa2ff"/><stop offset="1" stop-color="#ff2ea6"/></linearGradient></defs>'
             '<rect x="10" y="10" width="180" height="180" rx="40" fill="url(#g)"/>'
             '<path d="M70 150V55h38a28 28 0 0 1 0 56H70" fill="none" stroke="#fff" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/></svg>')
 
def demo_project():
    an = lambda k="none", delay=0, dur=700, step=0, loop="none": {"in": k, "delay": delay, "dur": dur, "step": step, "loop": loop}
    E = new_element
    def S(sid, name, pos, els, notes="", **kw):
        for i, e in enumerate(els):
            e.setdefault("z", i)
        return new_slide(name, {"c": pos[0], "r": pos[1]} if pos else None, id=sid, elements=els, notes=notes, **kw)
    def title(text, **kw):
        return E("text", text=text, x=140, y=70, w=1640, h=130, size=84, weight="800", font="heading", anim=an("up"), **kw)
    slides = [
        S("titel", "Titel", (0, 0), [
            E("shape", kind="ellipse", x=1180, y=-200, w=1000, h=1000, fill="accent", opacity=0.18, anim=an("zoom", 0, 1400)),
            E("shape", x=160, y=330, w=160, h=14, fill="accent", anim=an("wipe", 200, 800)),
            E("text", text="PRESENTER", x=150, y=360, w=1400, h=260, size=180, weight="800", font="heading", anim=an("up", 100, 900)),
            E("text", text="Präsentationen in HTML – gesteuert mit Python", x=160, y=640, w=1400, h=140, size=58, color="muted", anim=an("fade", 600)),
            E("text", text="Pfeiltasten = im Raster bewegen  ·  Leertaste = weiter  ·  ? = alle Tasten", x=160, y=930, w=1600, h=60, size=34, color="primary", anim=an("fade", 1100, 700, 0, "float")),
        ], "Willkommen! Diese Demo zeigt die wichtigsten Funktionen."),
        S("raster", "Das Raster", (1, 0), [
            title("Folien liegen in einem Raster"),
            E("text", text="**←  →  ↑  ↓**  springen zur Nachbarfolie", x=160, y=300, w=1600, h=100, size=60, anim=an("left", 0, 600, 1)),
            E("text", text="Die Folien wischen **entgegen** der Pfeilrichtung", x=160, y=440, w=1600, h=100, size=60, anim=an("left", 0, 600, 2)),
            E("text", text="Am Rand wackelt die Folie kurz – es gibt dort keine Nachbarn", x=160, y=580, w=1600, h=100, size=60, anim=an("left", 0, 600, 3)),
            E("text", text="Tipp: Leertaste blendet Punkt für Punkt ein (Einblend-Schritte)", x=160, y=860, w=1600, h=70, size=36, color="muted"),
        ], "Einblend-Schritte: Leertaste drücken."),
        S("anim", "Animationen", (2, 0), [
            title("Animationen & Dauer-Effekte"),
            E("shape", x=170, y=330, w=300, h=300, radius=40, fill="primary", anim=an("up", 100, 800, 0, "pulse")),
            E("shape", x=560, y=330, w=300, h=300, kind="ellipse", fill="accent", anim=an("zoom", 250, 800, 0, "float")),
            E("shape", x=950, y=330, w=300, h=300, radius=40, fill="primary", fill2="accent", anim=an("flip", 400, 900, 0, "spin")),
            E("shape", x=1340, y=330, w=300, h=300, radius=150, fill="secondary", stroke="primary", strokeW=10, anim=an("bounce", 550, 1200, 0, "wobble")),
            E("text", text="Pulsieren", x=170, y=670, w=300, h=60, size=40, align="center", anim=an("fade", 700)),
            E("text", text="Schweben", x=560, y=670, w=300, h=60, size=40, align="center", anim=an("fade", 800)),
            E("text", text="Drehen", x=950, y=670, w=300, h=60, size=40, align="center", anim=an("fade", 900)),
            E("text", text="Wackeln", x=1340, y=670, w=300, h=60, size=40, align="center", anim=an("fade", 1000)),
        ]),
        S("ebenen", "Ebenen", (3, 0), [
            title("Ebenen: höhere Zahl = weiter vorn"),
            E("shape", x=300, y=300, w=700, h=450, radius=36, fill="secondary", stroke="muted", strokeW=4, shadow=True, z=1),
            E("shape", x=520, y=380, w=700, h=450, radius=36, fill="primary", shadow=True, z=2, anim=an("right", 300)),
            E("shape", x=740, y=460, w=700, h=450, radius=36, fill="accent", shadow=True, z=3, anim=an("right", 600)),
            E("text", text="Ebene 1", x=340, y=330, w=400, h=70, size=48, z=4),
            E("text", text="Ebene 2", x=560, y=410, w=400, h=70, size=48, color="background", weight="800", z=5),
            E("text", text="Ebene 3", x=780, y=490, w=400, h=70, size=48, color="background", weight="800", z=6),
        ], "Im Editor: Ebenen-Liste rechts, Pfeile ändern die Reihenfolge."),
        S("tasten", "Tasten", (1, 1), [
            title("Jede Taste ist belegbar"),
            E("text", text=("- **F** → Folie 7 (Finale)\n- **H** → Ambient-Spur ein/aus (Dauerschleife, in jeder Folie)\n"
                            "- **G** → Überlagerung + Konfetti\n- **P** → Farbschema wechseln\n- **O** → Foliengitter  ·  **N** → Notizen\n"
                            "- **L** → Laserpointer  ·  **D** → Zeichnen  ·  **?** → alle Tasten"),
              x=160, y=260, w=1600, h=700, size=54, lineHeight=1.5, anim=an("up", 200, 800)),
        ]),
        S("python", "Python-Logik", (2, 1), [
            title("Mit Python-Logik"),
            E("text", text="- Eigene Funktionen in **hooks.py**, auf Tasten legbar\n- Ereignisse: Folie betreten, Start, alle n Sekunden\n- Text live ändern, Folien/Spuren steuern",
              x=160, y=260, w=1600, h=400, size=52, lineHeight=1.5),
            E("text", text="Drücke Z …", name="Zähler", x=160, y=720, w=1100, h=120, size=76, color="accent", font="mono", weight="800"),
            E("text", text="Uhrzeit: {{clock}}  ·  Folie {{slide}} von {{total}}", x=160, y=900, w=1600, h=60, size=36, color="muted"),
        ], "Taste Z ruft die Python-Funktion „zaehler“ auf."),
        S("finale", "Finale", (3, 1), [
            E("shape", kind="ellipse", x=560, y=140, w=800, h=800, fill="primary", fill2="accent", opacity=0.25, anim=an("zoom", 0, 1400, 0, "pulse")),
            E("text", text="Danke!", x=260, y=330, w=1400, h=300, size=260, weight="800", font="heading", align="center", anim=an("bounce", 100, 1300)),
            E("text", text="Jetzt baust du deine eigene Präsentation.", x=260, y=650, w=1400, h=100, size=56, align="center", color="muted", anim=an("fade", 900)),
        ]),
        S("ueberraschung", "Überraschung (Überlagerung)", None, [
            E("shape", x=0, y=0, w=1920, h=1080, fill="black", opacity=0.72),
            E("text", text="🎉 Überraschung!", x=160, y=330, w=1600, h=240, size=190, weight="800", align="center", color="accent", anim=an("zoom", 0, 700)),
            E("text", text="Noch einmal G drücken zum Schließen", x=160, y=620, w=1600, h=80, size=46, align="center", anim=an("fade", 500)),
        ], bg="transparent"),
    ]
    p = dict(title="PRESENTER Demo", stage={"w": 1920, "h": 1080}, grid={"cols": 4, "rows": 2}, start="titel", slides=slides,
             settings=dict(DEFAULT_SETTINGS), bindings=default_bindings(),
             tracks=[dict(id="amb", name="Ambient-Loop", type="audio", src="demo_ambient.wav", loop=True, volume=0.5, fade=900)])
    p["bindings"] += [
        dict(key="f", action="goto", arg="finale", arg2=""), dict(key="g", action="overlay", arg="ueberraschung", arg2="zoom"),
        dict(key="g", action="effect", arg="confetti", arg2=""), dict(key="h", action="track_toggle", arg="amb", arg2=""),
        dict(key="z", action="python", arg="zaehler", arg2=""), dict(key="y", action="python", arg="hallo", arg2=""),
    ]
    return p
 
def create_project(name, demo=False, owner=""):
    d = PROJECTS / project_name(name)
    if name_taken(name):
        raise FileExistsError(d.name)
    (d / "media").mkdir(parents=True)          # schlägt fehl, falls gleichzeitig angelegt
    if demo:
        p = demo_project()
        make_demo_wav(d / "media" / "demo_ambient.wav")
        (d / "media" / "logo.svg").write_text(DEMO_LOGO, "utf-8")
    else:
        p = dict(title=name, slides=[new_slide("Titel", {"c": 0, "r": 0}, elements=[
            new_element("text", text=name, x=160, y=380, w=1600, h=200, size=140, weight="800", font="heading")])])
    write_json(d / "project.json", normalize_project(p))
    write_json(d / "config.json", load_config(d))
    if owner:
        save_access(d, {"owner": norm_ident(owner), "editors": [],
                        "created": datetime.datetime.now().isoformat(timespec="seconds")})
    (d / "hooks.py").write_text(HOOKS_TEMPLATE, "utf-8")
    MX.project_created(d.name)                      # Matrix: Raum anlegen (nur wenn aktiviert)
 
# ───────────────────────────── Export ─────────────────────────────
 
PLAYER_FILES = ["index.html", "player.js", "player.css", "shared.js"]
 
def collect_export(d, project, cfg):
    """Liefert (Pfad im Export, Bytes | Path)."""
    items = [(f, WEB / f) for f in PLAYER_FILES]
    items.append(("theme.css", theme_css(cfg, d / "media").encode("utf-8")))
    pub = public_project(project, cfg, with_notes=bool(project["settings"].get("exportNotes")))
    items.append(("project.json", json.dumps(pub, ensure_ascii=False, indent=1).encode("utf-8")))
    for s in project["slides"]:
        items.append((f"slides/{s['id']}.html", render_slide(project, s, cfg).encode("utf-8")))
    for m in list_media(d):
        items.append((f"media/{m['name']}", d / "media" / m["name"]))
    return items
 
def export_to_disk(name):
    d = PROJECTS / name
    p = normalize_project(json.loads((d / "project.json").read_text("utf-8")))
    out = d / "export"
    shutil.rmtree(out, ignore_errors=True)
    for arc, src in collect_export(d, p, load_config(d)):
        t = out / arc
        t.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(src, Path):
            shutil.copyfile(src, t)
        else:
            t.write_bytes(src)
    return out
 
def import_zip(data, name, owner, limit):
    """Liest nur bekannte Dateien aus backup/. Python-Code bleibt bis zur Bewilligung inaktiv."""
    z = zipfile.ZipFile(io.BytesIO(data))
    if len(z.infolist()) > 2000 or sum(i.file_size for i in z.infolist()) > limit:
        raise ValueError("zu groß")
    project = normalize_project(json.loads(z.read("backup/project.json")))
    names = z.namelist()
    cfg = json.loads(z.read("backup/config.json")) if "backup/config.json" in names else None
    create_project(name, owner=owner)
    d = PROJECTS / project_name(name)
    write_json(d / "project.json", project)
    if isinstance(cfg, dict) and {"palette", "palettes", "fonts"} <= set(cfg):
        write_json(d / "config.json", cfg)
    for n in names:
        base = n[len("backup/media/"):]
        if n.startswith("backup/media/") and base and Path(base).name == base and "\\" not in base and not base.startswith(".") and media_kind(base):
            (d / "media" / base).write_bytes(z.read(n))
    if "backup/hooks.py" in names:
        (d / "hooks.ok.py").write_text("", "utf-8")
        (d / "hooks.py").write_bytes(z.read("backup/hooks.py"))

def export_zip(ws, project=None, cfg=None, public=False):
    project, cfg = project or ws.project, cfg or ws.config
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for arc, src in collect_export(ws.dir, project, cfg):
            if isinstance(src, Path):
                z.write(src, arc)
            else:
                z.writestr(arc, src)
        # Vollständige Sicherung: Originaldateien inkl. Notizen, Einstellungen, Python und aller Medien
        src = json.loads(json.dumps(project))
        if public and not src["settings"].get("exportNotes"):
            for sl in src["slides"]:
                sl["notes"] = ""
        z.writestr("backup/project.json", json.dumps(src, ensure_ascii=False, indent=1))
        z.writestr("backup/config.json", json.dumps(cfg, ensure_ascii=False, indent=1))
        if not public and (ws.dir / "hooks.py").is_file():
            z.write(ws.dir / "hooks.py", "backup/hooks.py")
        for m in sorted((ws.dir / "media").rglob("*")):
            if m.is_file() and not m.is_symlink():
                z.write(m, "backup/media/" + m.relative_to(ws.dir / "media").as_posix())
        z.writestr("LIESMICH.txt", "Abspielen: in diesem Ordner 'python3 -m http.server 9000' starten und http://localhost:9000 öffnen.\n"
                   "backup/ enthält Notizen und Python-Code: nicht mit auf einen öffentlichen Webserver laden.\n")
    return buf.getvalue()
 
# ───────────────────────────── Wake-Login (Zugang zum Editor) ─────────────────────────────
# Gleicher Ablauf wie wake.py (Flask-Client), hier mit der Standardbibliothek umgesetzt:
#   /wake (wake.html) -> POST /wake/start -> Wake-Server /authorize -> /wake/callback?code&state
#   -> POST {server}/api/verify -> Session-Cookie "praesi_wake" -> Editor.
# Einstellungen: wake.json neben praesi.py (wird beim ersten Start angelegt).
 
WAKE_FILE = BASE / "wake.json"
WAKE_DEFAULTS = {
    "site_url": "",                  # leer = automatisch: die Adresse, unter der du praesi gerade aufrufst (Gerätename:Port im LAN, Domain hinter nginx).
                                     # Nur fest eintragen (ohne Slash am Ende), wenn nginx/Proxy Host & X-Forwarded-Proto nicht weiterreicht.
    "blocked_servers": [],           # BLACKLIST: gesperrte Wake-Server ("host", "host:port", "*.beispiel.de", ".beispiel.de")
    "blocked_users": [],             # gesperrte Konten "name@server" (Muster mit * erlaubt, z. B. "*@boese.de")
    "block_private": False,          # True = Wake-Server im LAN/lokal (192.168.x.x, localhost …) ablehnen (empfohlen bei öffentlichem Betrieb)
    "admins": [],                    # Administratoren "name@server": bearbeiten alles und dürfen Python-Hooks (hooks.py)
    "public_home": "",               # Projekt, das auf "/" ohne Anmeldung gezeigt wird (leer = nur Startseite ohne Präsentation)
    "behind_proxy": False,           # True hinter nginx: Client-IP aus X-Real-IP, kein Sonderrecht für "lokale" Zugriffe
    "max_projects": 10,              # Präsentationen pro Nutzer (0 = unbegrenzt; Admins immer unbegrenzt)
    "max_upload_mb": 200,            # größte Einzeldatei beim Hochladen (Admins: 1500)
    "max_project_mb": 1000,          # Medien pro Projekt insgesamt (Admins: unbegrenzt)
    "tls_verify": "ask",             # true = streng | "ask" = bei unbekanntem Zertifikat warnen & Fingerabdruck merken | false = nie prüfen
    "ca_file": "",                   # Zertifikat (.pem) des Wake-Servers, falls du es hast
    "trusted_certs": {},             # gemerkte Fingerabdrücke (trägt praesi selbst ein)
    "auto_update": True,             # alle 4 Stunden nach neuer Version suchen
    "use_proxy": False,              # True = System-Proxy für den Aufruf an den Wake-Server benutzen
}
WAKE_MAX_SESSIONS = 20000
WAKE_OBSOLETE = ("allowed_servers", "trusted_servers", "http_servers", "allow_local", "allowed_users")   # alte Whitelist-Schlüssel
WAKE_COOKIE = "praesi_wake"
WAKE_TTL = 12 * 3600
WAKE_SERVER_RE = re.compile(r"^[A-Za-z0-9.-]+(:\d{1,5})?$")
WAKE_USER_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
SITE_HOST_RE = re.compile(r"^(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9_.-]+)(:\d{1,5})?$")   # Host-Header: name[:port] oder [ipv6][:port]
LOOPBACK_HOSTS = ("localhost", "192.168.1.234", "::1", "[::1]")
# Diese Schnittstellen gehören zum Editor und verlangen eine Wake-Anmeldung
WAKE_API_USER = {"/api/projects", "/api/open"}   # nur Anmeldung nötig (Projektliste, anlegen, wechseln)
WAKE_API_GET = {"/api/project", "/api/config", "/api/media", "/api/hooks", "/api/access", "/api/history", "/api/publish"}   # Bearbeitungsrecht nötig
WAKE_API_POST = {"/api/render", "/api/upload", "/api/hooks", "/api/export", "/api/access", "/api/delete", "/api/commit", "/api/publish"}
 
_RATE, _RATE_LOCK = {}, threading.Lock()
 
def rate_ok(key, limit, per):
    now = time.time()
    with _RATE_LOCK:
        if len(_RATE) > 5000:
            _RATE.clear()
        hits = [t for t in _RATE.get(key, []) if now - t < per]
        ok = len(hits) < limit
        if ok:
            hits.append(now)
        _RATE[key] = hits
        return ok
 
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None
 
class _PinMismatch(ssl.SSLError):
    pass
 
def _safe_connect(host, port, timeout, allow_private):
    """TCP-Verbindung nur zu öffentlichen IPs; aufgelöst wird genau einmal (kein DNS-Rebinding)."""
    last = OSError(f"{host}: keine passende Adresse")
    for _fam, _typ, _proto, _cn, sa in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(sa[0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not allow_private and (not ip.is_global or ip.is_multicast):
            last = OSError(f"{host}: private oder lokale Adresse nicht erlaubt")
            continue
        try:
            return socket.create_connection(sa[:2], timeout)
        except OSError as e:
            last = e
    raise last
 
class _SafeHTTPS(urllib.request.HTTPSHandler):
    """HTTPS mit frei wählbarem Kontext; optional SHA-256-Fingerabdruck des Zertifikats prüfen."""
    def __init__(self, ctx, pin=None, allow_private=False, std=False):
        super().__init__(context=ctx)
        self.pin, self.ap, self.std = pin, allow_private, std
 
    def https_open(self, req):
        pin, ap, std = self.pin, self.ap, self.std
 
        class Conn(http.client.HTTPSConnection):
            def connect(self):
                if std or self._tunnel_host:
                    super().connect()
                else:
                    sock = _safe_connect(self.host, self.port, self.timeout, ap)
                    self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                if pin:
                    fp = hashlib.sha256(self.sock.getpeercert(binary_form=True)).hexdigest()
                    if not secrets.compare_digest(fp, pin):
                        self.close()
                        raise _PinMismatch("Zertifikat stimmt nicht mit dem bestätigten Fingerabdruck überein")
        return self.do_open(Conn, req, context=self._context)
 
class _SafeHTTP(urllib.request.HTTPHandler):
    def __init__(self, allow_private=False, std=False):
        super().__init__()
        self.ap, self.std = allow_private, std
 
    def http_open(self, req):
        ap, std = self.ap, self.std
 
        class Conn(http.client.HTTPConnection):
            def connect(self):
                if std:
                    return super().connect()
                self.sock = _safe_connect(self.host, self.port, self.timeout, ap)
        return self.do_open(Conn, req)
 
def _split_server(server):
    host, _, port = server.partition(":")
    return host, int(port or 443)
 
class WakeAuth:
    def __init__(self):
        self.cfg = json.loads(json.dumps(WAKE_DEFAULTS))
        self.obsolete = []
        self.tls = False            # True = praesi spricht selbst HTTPS
        self.schemes = {}           # server -> ("https"|"http", gültig bis)
        self.sessions = {}          # sid -> {"exp", "user", "pending", "warn", "project"}
        self.lock = threading.Lock()
 
    def load(self, site_url):
        if WAKE_FILE.exists():
            try:
                data = json.loads(WAKE_FILE.read_text("utf-8"))
                self.cfg.update({k: data[k] for k in WAKE_DEFAULTS if k in data})
                self.obsolete = [k for k in WAKE_OBSOLETE if data.get(k)]
            except Exception as e:
                print(f"  ! wake.json nicht lesbar ({e}) – Standardwerte", file=sys.stderr)
        else:
            try:
                write_json(WAKE_FILE, dict(WAKE_DEFAULTS, site_url=site_url or ""))
            except OSError:
                pass
        self.cfg["site_url"] = (site_url or self.cfg.get("site_url") or "").rstrip("/")
 
    def save_pin(self, server, fp):
        try:
            data = json.loads(WAKE_FILE.read_text("utf-8")) if WAKE_FILE.exists() else dict(WAKE_DEFAULTS)
        except Exception:
            data = dict(WAKE_DEFAULTS)
        data.setdefault("trusted_certs", {})[server] = fp
        try:
            write_json(WAKE_FILE, data)
        except OSError as e:
            print(f"  ! wake.json konnte nicht gespeichert werden: {e}", file=sys.stderr)
        self.cfg.setdefault("trusted_certs", {})[server] = fp
 
    def secure(self, site=None):
        return (self.cfg["site_url"] if site is None else site).startswith("https://")
 
    def cookie(self, sid, clear=False, site=None):
        c = f"{WAKE_COOKIE}={'' if clear else sid}; Path=/; HttpOnly; SameSite=Lax; Max-Age={0 if clear else WAKE_TTL}"
        return c + ("; Secure" if self.secure(site) else "")
 
    def site_for(self, headers):
        """Adresse DIESER Seite so, wie der Browser sie gerade benutzt (z. B. http://stinger:9443 oder https://praesi.duckdns.org).
        Daraus entsteht die Rücksprung-Adresse für den Wake-Server. Sie muss zu der Adresse passen, unter der /wake aufgerufen wurde –
        sonst fehlt dem Rücksprung das Session-Cookie (Cookies gelten nur für den Host, bei dem sie gesetzt wurden).
        Ist site_url fest eingetragen, gilt sie hinter einem Proxy immer; direkt im LAN nur, wenn der Browser genau diese Adresse benutzt."""
        fixed = self.cfg["site_url"]
        proxied = bool(self.cfg.get("behind_proxy")) or any(
            headers.get(h) for h in ("X-Forwarded-For", "X-Real-IP", "Forwarded", "X-Forwarded-Host", "X-Forwarded-Proto"))
        if fixed and proxied:
            return fixed
        host = ((headers.get("X-Forwarded-Host") or "").split(",")[0].strip() if proxied else "") or (headers.get("Host") or "").strip()
        if not SITE_HOST_RE.match(host):
            host = ""
        if fixed and host:
            name = host.lower().split("]")[0] + "]" if host.startswith("[") else host.lower().rsplit(":", 1)[0]
            if host.lower() == urlparse(fixed).netloc.lower() or name in LOOPBACK_HOSTS:
                return fixed   # derselbe Host wie eingetragen – oder Loopback (meist ein Proxy, der den Host-Header nicht weitergibt)
        if not host:
            return fixed
        proto = "https" if self.tls else "http"
        if proxied:
            p = (headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
            if p in ("http", "https"):
                proto = p
        return f"{proto}://{host}"
 
    def _sid(self, headers):
        try:
            return SimpleCookie(headers.get("Cookie", "")).get(WAKE_COOKIE).value
        except Exception:
            return ""
 
    def _purge(self):
        now = time.time()
        for k in [k for k, v in self.sessions.items() if v["exp"] < now]:
            del self.sessions[k]
 
    def user(self, headers):
        """Angemeldeter Wake-Nutzer (dict) oder None."""
        with self.lock:
            self._purge()
            s = self.sessions.get(self._sid(headers))
            return s.get("user") if s else None
 
    def lst(self, key):
        v = self.cfg.get(key)
        return [str(x).strip().lower() for x in v if str(x).strip()] if isinstance(v, list) else []
 
    @staticmethod
    def listed(server, patterns):
        host = server.split(":")[0]
        return any(fnmatch.fnmatchcase(server, p) or fnmatch.fnmatchcase(host, p) or (p.startswith(".") and host.endswith(p))
                   for p in patterns)
 
    def private_ok(self, server):
        """Dürfen LAN-/lokale Adressen angesprochen werden? Ja, außer block_private ist an."""
        return not self.cfg.get("block_private")
 
    def server_check(self, server):
        """None = erlaubt, sonst "invalid" oder "blocked". Blacklist + SSRF-Schutz (keine privaten/lokalen Adressen)."""
        if not WAKE_SERVER_RE.match(server):
            return "invalid"
        if self.listed(server, self.lst("blocked_servers")):
            return "blocked"
        if self.private_ok(server):
            return None
        try:
            for info in socket.getaddrinfo(server.split(":")[0], None):
                ip = ipaddress.ip_address(info[4][0].split("%")[0])
                ip = getattr(ip, "ipv4_mapped", None) or ip
                if not ip.is_global or ip.is_multicast:
                    return "invalid"
        except (OSError, ValueError):
            return "invalid"
        return None
 
    def server_ok(self, server):
        return self.server_check(server) is None
 
    def ssl_ctx(self):
        if self.cfg.get("ca_file"):
            return ssl.create_default_context(cafile=str(self.cfg["ca_file"]))
        return ssl.create_default_context()
 
    def scheme(self, server, strict=False):
        """https oder http – wird automatisch erkannt (kein Eintrag nötig) und 10 Minuten gemerkt."""
        hit = self.schemes.get(server)
        if hit and hit[1] > time.time():
            return hit[0]
        host, _, port = server.partition(":")
        ap, sch = self.private_ok(server), None
        try:
            with _safe_connect(host, int(port or 443), 6, ap) as s:
                ssl._create_unverified_context().wrap_socket(s, server_hostname=host).close()
            sch = "https"
        except Exception:
            try:
                with _safe_connect(host, int(port or 80), 6, ap) as s:
                    s.settimeout(6)
                    s.sendall(b"HEAD / HTTP/1.0\r\nHost: " + host.encode() + b"\r\n\r\n")
                    if s.recv(5) == b"HTTP/":
                        sch = "http"
            except Exception:
                pass
        if sch is None:
            if strict:
                raise OSError(f"{server} ist nicht erreichbar")
            return "https"
        self.schemes[server] = (sch, time.time() + 600)
        return sch
 
    def allowed(self, username, sub, server):
        ident = f"{username}@{server}".lower()
        if any(fnmatch.fnmatchcase(ident, p) for p in self.lst("blocked_users")):
            return False
        return True
 
    def start(self, headers, server, username, site=None):
        """Neuen Login vorbereiten -> ((authorize-URL, sid), None) oder (None, Grund)."""
        server, username = str(server or "").strip().lower(), str(username or "").strip()
        bad = self.server_check(server)
        if bad or not WAKE_USER_RE.match(username):
            return None, bad or "invalid"
        try:
            scheme = self.scheme(server, strict=True)
        except Exception:
            return None, "unreachable"
        state = secrets.token_urlsafe(24)
        site = (site or self.site_for(headers) or "").rstrip("/")
        ret = site + "/wake/callback"      # genau diese Adresse geht an /authorize UND später an /api/verify
        print(f"  Wake: Anmeldung bei {server} gestartet – Rücksprung-Adresse: {ret}")
        with self.lock:
            self._purge()
            sid = self._sid(headers)
            if sid not in self.sessions:
                if len(self.sessions) >= WAKE_MAX_SESSIONS:
                    return None, "busy"
                sid = secrets.token_urlsafe(24)
                self.sessions[sid] = {"exp": time.time() + 900, "user": None}   # unangemeldet nur kurz
            self.sessions[sid]["pending"] = {"state": state, "server": server, "return": ret, "site": site, "exp": time.time() + 600}
            self.sessions[sid].pop("warn", None)
        q = urlencode({"u": username, "return": ret, "state": state})
        return (f"{scheme}://{server}/authorize?{q}", sid), None
 
    # --- Rücksprung einlösen
    def _verify(self, server, code, ret, pin=None, off=False):
        return self._post(server, "/api/verify", {"code": code, "return": ret}, pin=pin, off=off)

    def _post(self, server, path, payload, pin=None, off=False):
        req = urllib.request.Request(
            f"{self.scheme(server)}://{server}{path}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Accept": "application/json",
                     "User-Agent": "praesi-wake/1.0"}, method="POST")
        std = bool(self.cfg.get("use_proxy"))
        ap = self.private_ok(server)
        handlers = [_NoRedirect()]
        if not std:
            handlers.insert(0, urllib.request.ProxyHandler({}))
        if self.scheme(server) == "https":
            ctx = ssl._create_unverified_context() if (pin or off) else self.ssl_ctx()
            handlers.append(_SafeHTTPS(ctx, pin=pin, allow_private=ap, std=std))
        else:
            handlers.append(_SafeHTTP(allow_private=ap, std=std))
        with urllib.request.build_opener(*handlers).open(req, timeout=10) as r:
            return json.load(r)
 
    def peer_fp(self, server):
        host, port = _split_server(server)
        with _safe_connect(host, port, 6, self.private_ok(server)) as s, \
                ssl._create_unverified_context().wrap_socket(s, server_hostname=host) as t:
            return hashlib.sha256(t.getpeercert(binary_form=True)).hexdigest()
 
    def diagnose(self, server):
        """Wenn TLS scheitert: herausfinden, was auf dem Port wirklich antwortet."""
        host, port = _split_server(server)
        try:
            self.peer_fp(server)
            return " Ein direkter TLS-Test klappt, der Server selbst ist also in Ordnung – dann liegt es an der Python-Verbindung (z. B. Proxy-Einstellungen)."
        except Exception:
            pass
        try:
            with _safe_connect(host, port, 5, self.private_ok(server)) as s:
                s.settimeout(5)
                s.sendall(b"OPTIONS / HTTP/1.0\r\nHost: " + host.encode() + b"\r\n\r\n")
                if s.recv(5) == b"HTTP/":
                    return " Der Server antwortet im Klartext (ohne TLS) – die Anmeldung läuft dann ohne Verschlüsselung."
        except Exception:
            pass
        return " Weder ein TLS-Handshake noch HTTP im Klartext funktionieren auf diesem Port."
 
    def explain(self, e, server):
        hint = type(e).__name__
        if isinstance(e, urllib.error.HTTPError):
            try:
                body = e.read(300).decode("utf-8", "replace")
            except Exception:
                body = ""
            hint = f"HTTP {e.code}"
            print(f"  ! Wake /api/verify: HTTP {e.code} von {server} – Antwort: {body!r}", file=sys.stderr)
        else:
            reason = getattr(e, "reason", e)
            print(f"  ! Wake /api/verify an {server} fehlgeschlagen: {type(e).__name__}: {e}", file=sys.stderr)
            if isinstance(reason, ssl.SSLCertVerificationError):
                hint = "Zertifikat nicht vertrauenswürdig (wake.json: tls_verify steht auf true)"
            elif isinstance(reason, _PinMismatch):
                hint = ("Das Zertifikat des Servers hat sich geändert und passt nicht zum gemerkten Fingerabdruck. "
                        "Ist das gewollt, lösche den Eintrag in wake.json → trusted_certs und melde dich neu an")
            elif isinstance(reason, ssl.SSLError):
                hint = f"TLS-Fehler: {reason.reason or reason}." + self.diagnose(server)
                print("  ! " + hint, file=sys.stderr)
            else:
                hint = f"{type(reason).__name__}: {reason}"
        return f"Wake-Server hat die Anmeldung nicht bestätigt ({hint}). Details stehen im Konsolenfenster von praesi."
 
    def finish(self, headers, code, state):
        """-> ("ok", (user, sid)) | ("error", Text) | ("warn", {"server", "fp"})"""
        with self.lock:
            sid = self._sid(headers)
            s = self.sessions.get(sid)
            pend = s.pop("pending", None) if s else None
        if s is None:
            return "error", ("Kein Anmeldeversuch zu diesem Browser gefunden. Meistens wurde die Anmeldung unter einer anderen Adresse gestartet "
                             "als der Rücksprung ankam (z. B. Gerätename:Port beim Start, aber 192.168.1.234 beim Rücksprung) – Cookies gelten nur für "
                             "genau eine Adresse. Bitte unter der Adresse, die du benutzen willst, bei /wake neu starten.")
        if not code or not state or not pend or pend["exp"] < time.time() \
                or not secrets.compare_digest(state.encode(), pend["state"].encode()):
            return "error", "Ungültiger oder abgelaufener Anmeldeversuch – bitte bei /wake neu starten."
        server, ret = pend["server"], pend["return"]
        mode = self.cfg.get("tls_verify", "ask")
        pin = (self.cfg.get("trusted_certs") or {}).get(server)
        if mode is False and not pin:
            print(f"  ! Wake: Zertifikat von {server} wird NICHT geprüft (tls_verify: false)", file=sys.stderr)
        try:
            res = self._verify(server, code, ret, pin=pin, off=(mode is False))
        except Exception as e:
            reason = getattr(e, "reason", e)
            if mode == "ask" and not pin and self.scheme(server) == "https" \
                    and isinstance(reason, ssl.SSLCertVerificationError):
                try:
                    fp = self.peer_fp(server)
                except Exception as e2:
                    return "error", self.explain(e2, server)
                with self.lock:
                    s = self.sessions.get(sid)
                    if s is not None:   # der Code wurde nie beim Wake-Server eingelöst und bleibt gültig
                        s["warn"] = {"code": code, "server": server, "fp": fp, "return": ret, "exp": time.time() + 600}
                return "warn", {"server": server, "fp": fp}
            return "error", self.explain(e, server)
        return self._login(sid, server, res, pin=pin, off=(mode is False))
 
    def trust(self, headers):
        """Nutzer hat das unbekannte Zertifikat bestätigt -> merken und Anmeldung abschließen."""
        with self.lock:
            sid = self._sid(headers)
            s = self.sessions.get(sid)
            w = s.pop("warn", None) if s else None
        if not w or w["exp"] < time.time():
            return "error", "Die Bestätigung ist abgelaufen – bitte bei /wake neu anmelden."
        try:
            res = self._verify(w["server"], w["code"], w["return"], pin=w["fp"])
        except Exception as e:
            return "error", self.explain(e, w["server"])
        st, data = self._login(sid, w["server"], res, pin=w["fp"])
        if st == "ok":
            self.save_pin(w["server"], w["fp"])
            print(f"  Wake: Zertifikat von {w['server']} gemerkt (SHA-256 {w['fp']})")
        return st, data
 
    def learn_matrix(self, server, ident, token, pin=None, off=False):
        """Fragt mit dem data_token die Matrix-Adresse ab (API.md 1.4). Klappt nur, wenn der Nutzer in Wake das Feld „matrix“
        für diese Seite freigegeben hat – sonst "denied". Läuft im Hintergrund, der Login wartet nicht darauf."""
        try:
            r = self._post(server, "/api/data", {"token": token, "fields": ["matrix"]}, pin=pin, off=off)
            e = ((r or {}).get("data") or {}).get("matrix") or {}
            st = e.get("status")
            if st == "granted" and isinstance(e.get("value"), str):
                MX.set_mxid(ident, e["value"])
            elif st in ("denied", "empty"):
                MX.set_mxid(ident, None, why=st)
            else:
                MX.set_mxid(ident, None, why="Wake-Server kennt das Feld „matrix“ nicht" if st == "unknown" else "unerwartete Antwort")
        except Exception as e:
            print(f"  ! Matrix: Abfrage der Matrix-Adresse bei {server} fehlgeschlagen ({type(e).__name__}: {e})", file=sys.stderr)

    def _login(self, sid, server, res, pin=None, off=False):
        if not isinstance(res, dict) or not res.get("ok") or not res.get("username") or not res.get("sub"):
            print(f"  ! Wake /api/verify: unerwartete Antwort von {server}: {str(res)[:200]}", file=sys.stderr)
            return "error", "Wake-Anmeldung abgelehnt (unerwartete Antwort des Wake-Servers)."
        username = str(res["username"])
        if not WAKE_USER_RE.match(username):
            return "error", "Wake-Anmeldung abgelehnt (ungültiger Nutzername)."
        if not self.allowed(username, res["sub"], server):
            return "error", f"Das Konto „{username}@{server}“ ist auf dieser Seite gesperrt."
        # Identität = Name + der Server, den WIR gefragt haben – nie ein "server"-Feld aus der Antwort (sonst Identitätsklau)
        user = {"username": username, "sub": str(res["sub"]), "server": server, "ident": f"{username}@{server}".lower()}
        with self.lock:
            s = self.sessions.get(sid)
            if s is None:
                return "error", "Die Sitzung ist abgelaufen – bitte bei /wake neu anmelden."
            s["user"], s["exp"] = user, time.time() + WAKE_TTL
        if MX.enabled and res.get("data_token"):
            threading.Thread(target=self.learn_matrix, args=(server, user["ident"], str(res["data_token"]), pin, off), daemon=True).start()
        elif MX.enabled:
            print(f"  ! Matrix: {server} hat beim Login kein data_token geliefert – Matrix-Adresse von {user['ident']} bleibt unbekannt", file=sys.stderr)
        return "ok", (user, sid)
 
    def current_project(self, headers):
        with self.lock:
            s = self.sessions.get(self._sid(headers))
            return s.get("project") if s else None
 
    def set_project(self, headers, name):
        with self.lock:
            s = self.sessions.get(self._sid(headers))
            if s is not None:
                s["project"] = name
 
    def logout(self, headers):
        with self.lock:
            self.sessions.pop(self._sid(headers), None)
 
WAKE = WakeAuth()

# ───────────────────────────── Matrix (optional, siehe matrix.py / matrix.config) ─────────────────────────────
class _MatrixOff:
    """Ersatz, falls matrix.py fehlt oder kaputt ist: alle Aufrufe tun nichts."""
    enabled = False
    def __getattr__(self, name):
        return lambda *a, **k: None
    def status_lines(self):
        return []

try:
    from matrix import Matrix as _Matrix
    MX = _Matrix(BASE)
except Exception as _e:            # fehlende Datei, Syntaxfehler … PRESENTER läuft trotzdem
    if not isinstance(_e, ImportError):
        print(f"  ! matrix.py konnte nicht geladen werden ({type(_e).__name__}: {_e}) – Matrix bleibt aus.", file=sys.stderr)
    MX = _MatrixOff()

def _mx_access(name):
    d = PROJECTS / str(name)
    return load_access(d) if (d / "project.json").exists() else None
 
# ───────────────────────────── Rechte: Ersteller, Eingeladene, Admins ─────────────────────────────
# Ansehen: jeder (Link /p/NAME/). Bearbeiten: Ersteller, Eingeladene und Admins. Einladen: Ersteller und Admins.
# Python-Hooks (führen Code aus!): nur Admins – und nur in Projekten von Admins (oder alten Projekten ohne Besitzer).
 
def user_ident(u):
    return str(u.get("ident") or f"{u['username']}@{u['server']}").lower() if u else ""
 
def is_admin(u):
    return bool(u) and user_ident(u) in WAKE.lst("admins")
 
def can_edit_access(a, u):
    if not u:
        return False
    i = user_ident(u)
    return is_admin(u) or i == a["owner"] or i in a["editors"]
 
def can_edit(ws, u):
    return bool(ws) and can_edit_access(ws.access, u)
 
def can_manage(ws, u):
    return bool(ws and u) and (is_admin(u) or user_ident(u) == ws.access["owner"])
 
def hooks_allowed(ws):
    o = ws.access.get("owner") or ""
    return not o or o in WAKE.lst("admins")
 
def accessible_names(u):
    return [n for n in list_projects() if can_edit_access(load_access(PROJECTS / n), u)]
 
def owned_count(ident):
    return sum(1 for n in list_projects() if load_access(PROJECTS / n)["owner"] == ident)
 
def project_limit_reached(u):
    lim = int(num(WAKE.cfg.get("max_projects"), 10))
    return bool(lim) and not is_admin(u) and owned_count(user_ident(u)) >= lim
 
def create_user_project(u):
    if project_limit_reached(u):
        return None
    base = project_name(u["username"])
    name, i = base, 1
    while name_taken(name):
        i += 1
        name = f"{base[:36]}-{i}"
    create_project(name, owner=user_ident(u))
    return WS.get(name)
 
FEED = Feed(PROJECTS, write_json, lambda n: load_access(PROJECTS / n))

# ───────────────────────────── Rechtliches (Impressum, Datenschutz, …) ─────────────────────────────
# Die Texte liegen als HTML-Schnipsel in legal/NAME.html neben praesi.py und gehören dir: bitte anpassen!
# Fehlt eine Datei, legt praesi beim Start eine Vorlage an. Stellen mit „BITTE AUSFÜLLEN“ sind Platzhalter.
LEGAL_DIR = BASE / "legal"
LEGAL_PAGES = [("impressum", "Impressum", "Wer betreibt diese Seite?"),
               ("datenschutz", "Datenschutz", "Welche Daten verarbeitet PRESENTER?"),
               ("nutzungsbedingungen", "Nutzungsbedingungen", "Spielregeln für Präsentationen und Konten")]
LEGAL_TEMPLATES = {
"impressum": """<h1>Impressum</h1>
<p><mark>BITTE AUSFÜLLEN: Das hier ist nur eine Vorlage. Trage deine echten Angaben in die Datei <code>legal/impressum.html</code> ein, bevor PRESENTER öffentlich erreichbar ist.</mark></p>
<h2>Angaben gemäß § 5 DDG</h2>
<p><mark>BITTE AUSFÜLLEN: Vor- und Nachname</mark><br>
<mark>BITTE AUSFÜLLEN: Straße und Hausnummer</mark><br>
<mark>BITTE AUSFÜLLEN: PLZ und Ort</mark></p>
<h2>Kontakt</h2>
<p>E-Mail: <mark>BITTE AUSFÜLLEN: E-Mail-Adresse</mark><br>
Telefon (optional): <mark>BITTE AUSFÜLLEN: Telefonnummer</mark></p>
<h2>Inhalte der Nutzer</h2>
<p>Präsentationen werden von angemeldeten Nutzern erstellt. Für deren Inhalte sind die jeweiligen Ersteller verantwortlich.
Hinweise auf rechtswidrige Inhalte bitte an die oben genannte E-Mail-Adresse – betroffene Präsentationen werden geprüft und bei Bedarf gelöscht.</p>
""",
"datenschutz": """<h1>Datenschutzerklärung</h1>
<p><mark>BITTE AUSFÜLLEN: Das hier ist eine Vorlage, die zur Arbeitsweise von PRESENTER passt. Bitte prüfen, ergänzen und an deinen Betrieb anpassen (Datei <code>legal/datenschutz.html</code>). Sie ersetzt keine Rechtsberatung.</mark></p>
<h2>1. Verantwortlicher</h2>
<p>Verantwortlich ist der im <a href="/legal/impressum">Impressum</a> genannte Betreiber.</p>
<h2>2. Präsentationen ansehen</h2>
<p>Wer einen Präsentationslink (<code>/p/NAME/</code>) aufruft, braucht keine Anmeldung. Dabei verarbeitet der Server technisch notwendig die IP-Adresse und die Anfragedaten, um die Seite auszuliefern.
PRESENTER selbst schreibt dazu keine Protokolldatei. Ein vorgeschalteter Webserver oder Proxy (z. B. nginx) kann Zugriffe protokollieren:
<mark>BITTE AUSFÜLLEN: Angaben zu Protokollierung und Speicherdauer oder „keine Protokollierung“</mark>.
Rechtsgrundlage ist Art. 6 Abs. 1 lit. f DSGVO (sicherer und stabiler Betrieb).</p>
<h2>3. Anmeldung über Wake</h2>
<p>Präsentationen erstellen und bearbeiten kannst du nur nach einer Anmeldung über einen Wake-Server. Dabei leitet PRESENTER dich zu deinem Wake-Server weiter, du meldest dich dort an.
Danach fragt PRESENTER bei diesem Server ab, ob die Anmeldung gültig ist, und erhält deinen Wake-Benutzernamen und den Namen des Servers (<code>name@server</code>). Dein Wake-Passwort sieht PRESENTER nie.
Die Anmeldung wird nur im Arbeitsspeicher des Servers gehalten und läuft spätestens nach 12 Stunden ab. Rechtsgrundlage ist Art. 6 Abs. 1 lit. b DSGVO (Bereitstellung der Bearbeitungsfunktion).</p>
<h2>4. Gespeicherte Daten</h2>
<p>Dauerhaft gespeichert werden: deine Kennung <code>name@server</code> als Ersteller einer Präsentation, die Kennungen eingeladener Bearbeiter, die Inhalte der Präsentation (Folien, Einstellungen) und hochgeladene Dateien (Bilder, Audio, Video, Schriften).
Der Ersteller kann seine Präsentation jederzeit in deren Einstellungen löschen – dabei werden Folien, Dateien und Zugriffsliste endgültig entfernt.</p>
<h2>5. Cookies</h2>
<p>PRESENTER setzt nur technisch notwendige Cookies: <code>praesi_wake</code> (Anmeldung, höchstens 12 Stunden) und <code>praesi_token</code> (Zugangsschlüssel für Fernbedienung und Beamer-Rechner, nur wenn ein solcher Link benutzt wird).
Dafür ist keine Einwilligung nötig (§ 25 Abs. 2 Nr. 2 TDDDG). Tracking oder Werbung gibt es nicht.</p>
<h2>6. Inhalte Dritter in Präsentationen</h2>
<p>Ersteller können in Folien externe Webseiten einbetten oder Adressen einbinden. Beim Ansehen solcher Folien baut dein Browser eine Verbindung zu diesen Anbietern auf, die dabei z. B. deine IP-Adresse erhalten. Darauf hat der Betreiber von PRESENTER keinen Einfluss.</p>
<h2>7. Deine Rechte</h2>
<p>Du hast das Recht auf Auskunft, Berichtigung, Löschung, Einschränkung der Verarbeitung, Datenübertragbarkeit und Widerspruch (Art. 15–21 DSGVO) sowie das Recht auf Beschwerde bei einer Datenschutz-Aufsichtsbehörde (Art. 77 DSGVO).
Wende dich dazu an die Adresse im <a href="/legal/impressum">Impressum</a>.</p>
""",
"nutzungsbedingungen": """<h1>Nutzungsbedingungen</h1>
<p><mark>BITTE AUSFÜLLEN: Vorlage – bitte prüfen und anpassen (Datei <code>legal/nutzungsbedingungen.html</code>).</mark></p>
<h2>Konto</h2>
<p>Zum Erstellen und Bearbeiten brauchst du ein Konto auf einem Wake-Server. Der Betreiber kann einzelne Konten oder ganze Server sperren.</p>
<h2>Deine Inhalte</h2>
<p>Du bist für deine Präsentationen selbst verantwortlich. Lade nur Inhalte hoch, an denen du die nötigen Rechte hast, und verbreite nichts Rechtswidriges.
Präsentationen sind für jeden mit dem Link sichtbar, erscheinen aber in keiner öffentlichen Liste.</p>
<h2>Löschen</h2>
<p>Der Ersteller kann seine Präsentation jederzeit in den Einstellungen löschen. Gelöschte Präsentationen können nicht wiederhergestellt werden.
Der Betreiber darf Präsentationen entfernen, die gegen diese Bedingungen oder gegen geltendes Recht verstoßen.</p>
<h2>Verfügbarkeit</h2>
<p>PRESENTER wird ohne Gewähr für ständige Verfügbarkeit betrieben. Sichere wichtige Präsentationen am besten über den Export (ZIP).</p>
""",
}
LEGAL_CSS = ("body{margin:0;background:#0c0a22;color:#f0eeff;font:16px/1.6 'Courier New',monospace}"
             "header{display:flex;flex-wrap:wrap;gap:.6em 1.4em;align-items:center;padding:.8em 1.2em;background:#08061c;border-bottom:2px solid #ff3b5c}"
             "header .brand{font-weight:800;letter-spacing:.12em;color:#f0eeff;text-decoration:none}"
             "nav{display:flex;flex-wrap:wrap;gap:.4em 1.2em}nav a{color:#3d8bff;text-decoration:none}nav a.on,nav a:hover{color:#3dff9a;text-decoration:underline}"
             "main{max-width:760px;margin:0 auto;padding:1.4em 1.2em 3em}h1{margin-top:.2em}h2{margin-top:1.6em;font-size:1.1em;color:#3dff9a}"
             "a{color:#3d8bff}code{color:#3dff9a;word-break:break-all}mark{background:#ffcf5c;color:#1a1500;padding:0 .25em}"
             "ul.pages{list-style:none;padding:0}ul.pages li{margin:.7em 0}ul.pages small{display:block;opacity:.7}")

def ensure_legal_files():
    """Legt fehlende Vorlagen in legal/ an (vorhandene Dateien bleiben unverändert)."""
    LEGAL_DIR.mkdir(exist_ok=True)
    for slug, text in LEGAL_TEMPLATES.items():
        f = LEGAL_DIR / f"{slug}.html"
        if not f.exists():
            f.write_text(text, "utf-8")

def legal_open_placeholders():
    out = []
    for slug, title, _ in LEGAL_PAGES:
        try:
            if "BITTE AUSFÜLLEN" in (LEGAL_DIR / f"{slug}.html").read_text("utf-8"):
                out.append(slug)
        except OSError:
            out.append(slug)
    return out

def fill_legal(html):
    """Ersetzt Platzhalter durch die Werte aus legal/config.json."""
    try:
        cfg = json.loads((LEGAL_DIR / "config.json").read_text("utf-8"))
    except (OSError, ValueError):
        return html
    return re.sub(r"<mark>BITTE AUSFÜLLEN: (.*?)</mark>",
                  lambda m: esc(cfg[m[1]]) if cfg.get(m[1]) else m[0], html)


def render_legal(slug=""):
    titles = {s: t for s, t, _ in LEGAL_PAGES}
    nav = "".join(f'<a href="/legal/{s}"{" class=on" if s == slug else ""}>{esc(t)}</a>' for s, t, _ in LEGAL_PAGES)
    if slug:
        try:
            body = fill_legal((LEGAL_DIR / f"{slug}.html").read_text("utf-8"))
        except OSError:
            body = LEGAL_TEMPLATES[slug]
    else:
        body = ("<h1>Rechtliches</h1><ul class=pages>" +
                "".join(f'<li><a href="/legal/{s}">{esc(t)}</a><small>{esc(d)}</small></li>' for s, t, d in LEGAL_PAGES) + "</ul>")
    title = titles.get(slug, "Rechtliches") + " – PRESENTER"
    return ("<!doctype html><html lang=de><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)}</title><style>" + LEGAL_CSS + "</style>"
            f"<header><a class=brand href='/'>PRESENTER<br><small style='font-size:.55em'>Professional Rendering Environment for Slides, Editing, Navigation, Teamwork, Export and Replay</small></a><nav><a href='/legal'{' class=on' if not slug else ''}>Übersicht</a>{nav}</nav></header>"
            "<main>" + body + "</main>")

# ───────────────────────────── HTTP ─────────────────────────────
 
STATIC = {"/player.js", "/player.css", "/shared.js", "/editor.js", "/editor.css", "/side.js", "/seiten.css"}
 
def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "192.168.1.234"
 
_UNSET = object()
 
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Praesi/1.0"
 
    def log_message(self, fmt, *a):
        if os.environ.get("PRAESI_VERBOSE"):
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % a))
 
    # --- Wer ruft an, und was darf er?
    def client_ip(self):
        ip = self.client_address[0]
        if WAKE.cfg.get("behind_proxy"):
            return (self.headers.get("X-Real-IP") or ip).strip()[:64]
        return ip
 
    def is_local(self):
        """Direkter Zugriff vom eigenen Rechner – nie hinter einem Proxy."""
        if WAKE.cfg.get("behind_proxy") or any(self.headers.get(h) for h in ("X-Forwarded-For", "X-Real-IP", "Forwarded")):
            return False
        ip = self.client_address[0]
        return ip in ("192.168.1.234", "::1") or ip.startswith("::ffff:127.")
 
    def token_value(self):
        tok = (parse_qs(urlparse(self.path).query).get("token") or [""])[0]
        if tok:
            return tok, True
        tok = self.headers.get("X-Token", "")
        if not tok:
            try:
                tok = SimpleCookie(self.headers.get("Cookie", "")).get("praesi_token").value
            except Exception:
                tok = ""
        return tok, False
 
    def token_ok(self, ws):
        tok, from_q = self.token_value()
        if tok and secrets.compare_digest(tok.encode("utf-8", "replace"), ws.token.encode()):
            if from_q:
                self._set_cookie = ws.token
            return True
        return False
 
    def can_present(self, ws):
        """Fernbedienung, Notizen, Live-Zustand: Bearbeiter, Token-Besitzer oder (ohne Proxy) der eigene Rechner."""
        return bool(ws) and (can_edit(ws, self._user) or self.token_ok(ws) or self.is_local())
 
    def ws(self):
        if self._ws is _UNSET:
            self._ws = self._resolve_ws()
        return self._ws
 
    def _resolve_ws(self):
        if self._pname:                       # /p/NAME/…  -> genau dieses Projekt
            return WS.get(self._pname)
        tok, from_q = self.token_value()
        if tok:
            w = WS.by_token(tok)
            if w:
                if from_q:
                    self._set_cookie = w.token
                return w
        if self._user:                        # angemeldet -> das gerade geöffnete Projekt
            name = WAKE.current_project(self.headers)
            w = WS.get(name) if name else None
            return w if w and can_edit(w, self._user) else None
        if self.is_local():
            return WS.default()
        return WS.get(WAKE.cfg.get("public_home"))
 
    def need_login(self, page=False):
        if self._user:
            return True
        if page:
            self.out(302, b"", headers={"Location": "/wake", "Cache-Control": "no-store"})
        else:
            self.json({"error": "Wake-Anmeldung nötig", "login": "/wake"}, 401)
        return False
 
    def need_edit(self, ensure=True):
        """Angemeldet + Bearbeitungsrecht -> Workspace, sonst Fehlerantwort und None.
        ensure=False: kein Ersatzprojekt anlegen/wählen, wenn das aktuelle fehlt (Speichern darf nie in ein anderes Projekt gehen)."""
        if not self.need_login():
            return None
        ws = self.ws()
        if ws is None and not self._pname and ensure:
            ws = self.ensure_project()
        if ws is None:
            self.json({"error": "Projekt nicht gefunden" if self._pname else "Kein Projekt verfügbar"}, 404 if self._pname else 409)
            return None
        if not can_edit(ws, self._user):
            self.json({"error": "Das darfst du nicht: bearbeiten dürfen nur der Ersteller und von ihm Eingeladene."}, 403)
            return None
        return ws
 
    def need_present(self):
        ws = self.ws()
        if ws is None or not self.can_present(ws):
            self.deny()
            return None
        return ws
 
    def ensure_project(self):
        """Sorgt dafür, dass der angemeldete Nutzer ein bearbeitbares aktuelles Projekt hat (sonst wird eines angelegt)."""
        u = self._user
        if not u:
            return None
        cur = WAKE.current_project(self.headers)
        w = WS.get(cur) if cur else None
        if not (w and can_edit(w, u)):
            names = accessible_names(u)
            ident = user_ident(u)
            own = [n for n in names if load_access(PROJECTS / n)["owner"] == ident]
            w = WS.get((own or names or [None])[0]) or create_user_project(u)
            WAKE.set_project(self.headers, w.name if w else "")
        self._ws = w
        return w
 
    def site(self):
        """Adresse dieser Seite, wie sie der Browser gerade benutzt (siehe WakeAuth.site_for)."""
        return WAKE.site_for(self.headers) or f"{'https' if WAKE.tls else 'http'}://192.168.1.234:{WS.port}"
 
    def access_info(self, ws):
        u = self._user
        site = self.site()
        return {"name": ws.name, "owner": ws.access["owner"], "editors": list(ws.access["editors"]),
                "can_manage": can_manage(ws, u), "admin": is_admin(u), "me": user_ident(u),
                "view_url": f"{site}/p/{ws.name}/"}
 
    def landing(self):
        return self.out(200, f"<!doctype html><meta charset=utf-8><title>PRESENTER</title><style>{self.WAKE_PAGE_CSS}</style>"
                             "<main><h2>PRESENTER</h2><p>Hier gibt es keine öffentliche Präsentationsliste. "
                             "Eine Präsentation öffnest du über ihren Link (<code>/p/NAME/</code>).</p>"
                             "<p><a href='/wake'>Zum Editor (Anmeldung mit Wake)</a></p></main>",
                        "text/html; charset=utf-8", {"Cache-Control": "no-store"})
 
    def wake_start(self):
        if not rate_ok("start:" + self.client_ip(), 20, 600):
            return self.json({"ok": False, "error": "rate"}, 429)
        body = self.jbody()
        res, err = WAKE.start(self.headers, body.get("server"), body.get("username"), site=self.site())
        if not res:
            return self.json({"ok": False, "error": err}, 403 if err == "blocked" else 400)
        url, sid = res
        return self.json({"ok": True, "url": url}, 200, {"Set-Cookie": WAKE.cookie(sid, site=self.site())})
 
    def wake_get(self, path, q):
        if path == "/wake":
            if self._user:
                return self.out(302, b"", headers={"Location": "/editor", "Cache-Control": "no-store"})
            f = BASE / "wake.html"
            if not f.is_file():
                return self.out(404, "wake.html fehlt – bitte neben praesi.py legen.")
            return self.send_file(f)
        if path == "/wake/icon.png":
            for name in ("icon.png", "wake.png"):
                if (BASE / name).is_file():
                    return self.send_file(BASE / name, cache="no-cache")
            return self.out(404, "Nicht gefunden")
        if path == "/wake/me":
            u = self._user
            return self.json({"user": dict(u, admin=is_admin(u))} if u else {"user": None}, 200 if u else 401)
        if path == "/wake/logout":
            WAKE.logout(self.headers)
            return self.out(302, b"", headers={"Location": "/wake", "Cache-Control": "no-store",
                                               "Set-Cookie": WAKE.cookie("", clear=True, site=self.site())})
        if path == "/wake/callback":
            st, data = WAKE.finish(self.headers, (q.get("code") or [""])[0], (q.get("state") or [""])[0])
            if st == "warn":
                return self.wake_warn_page(data["server"], data["fp"])
            if st != "ok":
                return self.wake_error_page(data)
            user, sid = data
            print(f"  Wake-Login: {user['ident']}")
            try:
                nxt = SimpleCookie(self.headers.get("Cookie", "")).get("praesi_next").value
            except Exception:
                nxt = ""
            return self.out(302, b"", headers={"Location": "/editor" + (f"?p={nxt}" if SAFE_ID.match(nxt or "") else ""), "Cache-Control": "no-store",
                                               "Set-Cookie": WAKE.cookie(sid, site=self.site())})
        return self.out(404, "Nicht gefunden")
 
    WAKE_PAGE_CSS = ("body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0c0a22;color:#f0eeff;"
                     "font:16px/1.5 'Courier New',monospace}main{width:min(92vw,520px);padding:1.4em;border:2px solid #ff3b5c;"
                     "background:#08061c;box-shadow:-4px 0 0 #ff3b5c,4px 0 0 #3d8bff}h2{margin-top:0}a{color:#3d8bff}"
                     "button{font:inherit;font-weight:700;color:inherit;background:#1d1951;border:0;padding:.65em 1.2em;cursor:pointer;"
                     "box-shadow:-3px 0 0 #ff3b5c,3px 0 0 #3d8bff,0 0 0 2px #3dff9a;margin-right:1em}code{word-break:break-all;color:#3dff9a}")
 
    def wake_error_page(self, info):
        return self.out(403, f"<!doctype html><meta charset=utf-8><title>Wake</title><style>{self.WAKE_PAGE_CSS}</style>"
                             f"<main><h2>Anmeldung fehlgeschlagen</h2><p>{esc(info)}</p><p><a href='/wake'>Zurück zu Wake</a></p></main>",
                        "text/html; charset=utf-8", {"Cache-Control": "no-store"})
 
    def wake_warn_page(self, server, fp):
        pretty = ":".join(fp[i:i + 2] for i in range(0, len(fp), 2)).upper()
        return self.out(200, f"""<!doctype html><meta charset=utf-8><title>Wake – Warnung</title><style>{self.WAKE_PAGE_CSS}</style>
<main><h2>⚠ Unbekanntes Zertifikat</h2>
<p>Der Wake-Server <b>{esc(server)}</b> hat ein Zertifikat, das keine bekannte Stelle bestätigt (z. B. selbst signiert).
Die Verbindung ist trotzdem verschlüsselt, aber praesi kann nicht prüfen, ob wirklich dein Server antwortet.</p>
<p>SHA-256-Fingerabdruck:<br><code>{esc(pretty)}</code></p>
<p>Vertraust du ihm, merkt sich praesi genau dieses Zertifikat. Ändert es sich später, wird die Anmeldung blockiert.</p>
<p><button id="ok">Trotzdem vertrauen</button><a href="/wake">Abbrechen</a></p><p id="m" style="color:#ff3b5c"></p></main>
<script>
document.getElementById('ok').onclick = async () => {{
  if (!confirm('Zertifikat von {esc(server)} wirklich vertrauen?')) return;
  const r = await fetch('/wake/trust', {{method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: '{{}}'}});
  const j = await r.json().catch(() => ({{}}));
  if (j.ok) location.href = '/editor'; else document.getElementById('m').textContent = j.error || 'Fehlgeschlagen.';
}};
</script>""", "text/html; charset=utf-8", {"Cache-Control": "no-store"})
 
    def wake_trust(self):
        st, data = WAKE.trust(self.headers)
        if st != "ok":
            return self.json({"ok": False, "error": data}, 403)
        user, sid = data
        print(f"  Wake-Login: {user['ident']}")
        return self.json({"ok": True}, 200, {"Set-Cookie": WAKE.cookie(sid, site=self.site())})
 
    def out(self, status, body=b"", ctype="text/plain; charset=utf-8", headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        if self.command in ("POST", "PUT", "DELETE") and not self._body_read and not self.close_connection:
            self._body_read = True     # sonst bleibt der Body in der Verbindung und verdirbt die nächste Anfrage
            n = int(self.headers.get("Content-Length") or 0)
            if 0 < n <= 10_000_000:
                self.rfile.read(n)
            elif n:
                headers = dict(headers or {}, Connection="close")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if getattr(self, "_set_cookie", False):
            self.send_header("Set-Cookie", self.token_cookie())
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
 
    def token_cookie(self):
        return f"praesi_token={self._set_cookie}; Path=/; SameSite=Lax" + ("; Secure" if WAKE.secure(self.site()) else "")
 
    def json(self, obj, status=200, headers=None):
        self.out(status, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8",
                 dict({"Cache-Control": "no-store"}, **(headers or {})))
 
    def deny(self):
        self.json({"error": "Kein Zugriff – Token fehlt (?token=…)"}, 403)
 
    def read_body(self, limit=10_000_000):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError("Anfrage zu groß")
        self._body_read = True
        return self.rfile.read(n) if n else b""
 
    def jbody(self):
        raw = self.read_body()
        return json.loads(raw.decode("utf-8")) if raw else {}
 
    def send_file(self, path, cache="no-store", sandbox=False):
        if not path.is_file():
            return self.json({"error": f"Datei fehlt: {path.name}"}, 404)
        size = path.stat().st_size
        start, end, status = 0, size - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if m and size:
            a, b = m.groups()
            if a == "" and b != "":
                start = max(0, size - int(b))
            elif a != "":
                start, end = int(a), (int(b) if b else size - 1)
            end = min(end, size - 1)
            if start > end:
                return self.out(416, b"", headers={"Content-Range": f"bytes */{size}"})
            status = 206
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/json",):
            ctype += "; charset=utf-8"
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        if getattr(self, "_set_cookie", False):
            self.send_header("Set-Cookie", self.token_cookie())
        if sandbox:
            self.send_header("Content-Security-Policy", "sandbox")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(65536, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)
 
    def send_clone(self):
        """Alle Projekte als ZIP, nur mit dem Token aus clone.token."""
        f = BASE / "clone.token"
        token = f.read_text("utf-8").strip() if f.is_file() else ""
        given = self.headers.get("X-Clone-Token", "")
        if not token or not hmac.compare_digest(token.encode(), given.encode()):
            return self.out(404, "Nicht gefunden")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in PROJECTS.rglob("*"):
                if p.is_file() and not p.is_symlink() and "__pycache__" not in p.parts:
                    z.write(p, p.relative_to(PROJECTS).as_posix())
        self.out(200, buf.getvalue(), "application/zip", {"Cache-Control": "no-store"})

    def route(self, method):
        try:
            u = urlparse(self.path)
            path, q = unquote(u.path), parse_qs(u.query)
            self._set_cookie = self._body_read = False
            self._ws, self._pname = _UNSET, None
            self._user = WAKE.user(self.headers)
            m = re.match(r"^/p/([A-Za-z0-9_-]{1,40})(/.*)?$", path)
            if m:                                   # öffentliche Ansicht einer Präsentation: /p/NAME/
                self._pname = m.group(1)
                if m.group(2) is None:
                    return self.out(301, b"", headers={"Location": f"/p/{m.group(1)}/" + ("?" + u.query if u.query else "")})
                path = m.group(2)
                if path.startswith(("/wake", "/editor", "/remote")):
                    return self.out(404, "Nicht gefunden")
            if path == "/api/clone" and method == "GET":
                return self.send_clone()
            getattr(self, "h_" + method)(path, q)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, ssl.SSLError):
            pass
        except Exception as e:
            traceback.print_exc()
            try:
                self.json({"error": f"{type(e).__name__}: {e}"}, 500)
            except Exception:
                pass
 
    do_GET = lambda self: self.route("GET")
    do_HEAD = lambda self: self.route("GET")
    do_POST = lambda self: self.route("POST")
    do_PUT = lambda self: self.route("PUT")
    do_DELETE = lambda self: self.route("DELETE")
 
    # --- GET
    def h_GET(self, path, q):
        if path == "/print.html":
            return self.send_file(WEB / "print.html")
        if path == "/GitHub.png":
            if (BASE / "GitHub.png").is_file():
                return self.send_file(BASE / "GitHub.png")
            return self.out(302, b"", headers={"Location": "https://github.githubassets.com/favicons/favicon.png"})
        if path in ("/export.zip", "/export.odp") and self._pname:
            ws = self.ws()
            if ws is None:
                return self.json({"error": "Präsentation nicht gefunden"}, 404)
            if not rate_ok(f"zip:{self.client_ip()}", 6, 60):
                return self.json({"error": "Zu viele Anfragen"}, 429)
            p, cfg = self.view_version(ws, q)
            if q.get("v") and p is None:
                return self.json({"error": "Version nicht verfügbar"}, 404)
            if path == "/export.odp":
                proj = p or ws.project
                data = odp.build(proj, cfg, ws.dir / "media", notes=bool(proj["settings"].get("exportNotes")))
                return self.out(200, data, odp.MIME, {"Content-Disposition": f'attachment; filename="{ws.name}.odp"'})
            return self.out(200, export_zip(ws, p, cfg, public=True), "application/zip",
                            {"Content-Disposition": f'attachment; filename="presenter.{ws.name}.zip"'})
        if path == "/api/ping":
            ws = self.ws()
            return self.json({"praesi": True, "present": self.can_present(ws),
                              "events": sorted(ws.hooks.events) if ws else [],
                              "every": [j["sec"] for j in ws.hooks.every_jobs] if ws else []})
        if path in ("/entdecken", "/gemerkt"):
            return self.send_file(WEB / "feed.html")
        if path == "/api/feed" and not self._pname:
            return self.feed_list(q)
        if path == "/api/side" and self._pname:
            return self.feed_side(q)
        if (path in ("/", "/index.html") and not self._pname and not {"preview", "token", "slide", "draft"} & set(q)
                and (self._user or not WAKE.cfg.get("public_home"))):
            return self.send_file(WEB / "start.html")
        if path == "/wake" or path.startswith("/wake/"):
            return self.wake_get(path, q)
        if path == "/legal" or path.startswith("/legal/"):       # öffentlich, ohne Anmeldung
            parts = [x for x in path.split("/") if x]
            slug = parts[1] if len(parts) > 1 else ""
            if len(parts) > 2 or (slug and slug not in {s for s, _, _ in LEGAL_PAGES}):
                return self.out(404, "Nicht gefunden")
            return self.out(200, render_legal(slug), "text/html; charset=utf-8", {"Cache-Control": "no-store"})
        if path.startswith("/api/"):
            if path in WAKE_API_USER:
                if not self.need_login():
                    return
                ws = None
            elif path in WAKE_API_GET:
                ws = self.need_edit()
                if ws is None:
                    return
            else:
                ws = self.need_present()
                if ws is None:
                    return
            return self.api_get(ws, path, q)
        if path in ("/", "/index.html"):
            if self.ws() is None:
                if self._pname:
                    return self.out(302, b"", headers={"Location": f"/?fehlt={self._pname}", "Cache-Control": "no-store"})
                return self.landing()
            return self.send_file(WEB / "index.html")
        if path in STATIC:
            return self.send_file(WEB / path[1:])
        if path == "/editor":
            want = (q.get("p") or [""])[0]
            if not self._user and SAFE_ID.match(want):      # Link aus Matrix: erst anmelden, danach landet man in dieser Präsentation
                return self.out(302, b"", headers={"Location": "/wake", "Cache-Control": "no-store",
                                                   "Set-Cookie": f"praesi_next={want}; Path=/; Max-Age=600; SameSite=Lax" + ("; Secure" if WAKE.secure(self.site()) else "")})
            if not self.need_login(page=True):
                return
            real = canon_name(want) if SAFE_ID.match(want) else None
            w = WS.get(real) if real else None
            if w and can_edit(w, self._user):
                WAKE.set_project(self.headers, w.name)
            self.ensure_project()
            return self.send_file(WEB / "editor.html")
        if path == "/remote":
            if self.need_present() is None:
                return
            return self.send_file(WEB / "remote.html")
        if path in ("/export.zip", "/export.odp"):
            ws = self.need_edit()
            if ws is None:
                return
            if path == "/export.odp":
                return self.out(200, odp.build(ws.project, ws.config, ws.dir / "media"), odp.MIME,
                                {"Content-Disposition": f'attachment; filename="{ws.name}.odp"', "Cache-Control": "no-store"})
            return self.out(200, export_zip(ws), "application/zip",
                            {"Content-Disposition": f'attachment; filename="presenter.{ws.name}.zip"', "Cache-Control": "no-store"})
        ws = self.ws()                              # alles Weitere gehört zu einer Präsentation (öffentlich lesbar)
        if ws is None:
            return self.out(404, "Präsentation nicht gefunden")
        if path == "/theme.css":
            return self.out(200, theme_css(self.view_version(ws, q)[1], ws.dir / "media"), "text/css; charset=utf-8", {"Cache-Control": "no-store"})
        if path == "/project.json":
            return self.json(public_project(self.view_project(ws, q), self.view_version(ws, q)[1], with_notes=self.can_present(ws)))
        m = re.match(r"^/slides/([\w-]+)\.html$", path)
        if m:
            vp = self.view_project(ws, q)
            s = next((s for s in vp["slides"] if s["id"] == m.group(1)), None)
            if not s:
                return self.out(404, "Folie nicht gefunden")
            return self.out(200, render_slide(vp, s, self.view_version(ws, q)[1]), "text/html; charset=utf-8", {"Cache-Control": "no-store"})
        if path.startswith("/media/"):
            f = (ws.dir / "media" / path[7:]).resolve()
            if (ws.dir / "media").resolve() not in f.parents or not f.is_file():
                return self.out(404, "Nicht gefunden")
            return self.send_file(f, cache="no-cache", sandbox=True)
        self.out(404, "Nicht gefunden")
 
    def view_version(self, ws, q):
        """(Projekt, Config) – mit ?v=ID eine ältere Version, aber nur bei veröffentlichten Präsentationen."""
        hid = (q.get("v") or [""])[0]
        if hid and FEED.load(ws.name)["published"]:
            snap = hist_snapshot(ws, hid)
            if snap and isinstance(snap.get("project"), dict):
                cfg = snap.get("config")
                ok = isinstance(cfg, dict) and {"palette", "palettes", "fonts"} <= set(cfg)
                return normalize_project(snap["project"]), cfg if ok else ws.config
        return None, ws.config

    def feed_list(self, q):
        if "names" in q:     # "Gemerkt": der Browser fragt nach seinen eigenen Namen
            names = [canon_name(n) for n in q["names"][0].split(",")[:200]]
            items = [FEED.info(n) for n in names if n]
        else:
            items = [i for i in (FEED.info(n) for n in list_projects()) if i["published"]]
        return self.json({"items": items})

    def feed_side(self, q):
        ws = self.ws()
        if ws is None:
            return self.json({"error": "Präsentation nicht gefunden"}, 404)
        info = FEED.info(ws.name, (q.get("vid") or [""])[0])
        info["versions"] = [{"id": e["id"], "ts": e.get("ts"), "slides": e.get("slides"), "note": e.get("note", "")}
                            for e in hist_index(ws)[::-1]] if info["published"] else []
        return self.json(info)

    def public_post(self, path):
        """Alles, was Zuschauer ohne Anmeldung dürfen: ansehen melden, abstimmen, merken, Python ausführen."""
        ws = self.ws()
        if ws is None:
            return self.json({"error": "Präsentation nicht gefunden", "commands": []}, 404)
        py = path in ("/api/action", "/api/event")
        if not rate_ok(f"{'py' if py else 'feed'}:{self.client_ip()}", 240 if py else 60, 60 if py else 600):
            return self.json({"error": "Zu viele Anfragen, bitte kurz warten.", "commands": []}, 429)
        body = self.jbody()
        if not isinstance(body, dict):
            return self.json({"error": "Ungültig"}, 400)
        sid = str(body.get("slide") or "")[:40]
        if path == "/api/action":
            fn = ws.hooks.actions.get(str(body.get("name")))
            if not fn:
                return self.json({"error": f"Python-Aktion „{body.get('name')}“ nicht gefunden (hooks.py)", "commands": []})
            ctx = Ctx(ws, arg=body.get("arg") or None, slide=sid)
            err = ws.hooks.call(fn, ctx)
            return self.json({"ok": err is None, "error": err, "commands": ctx.commands})
        if path == "/api/event":     # @on / @every für Zuschauer: Befehle gehen nur an diesen Browser
            ev, cmds = str(body.get("event")), []
            if ev == "every":
                i, jobs = int(num(body.get("i"), -1)), ws.hooks.every_jobs
                fns = [jobs[i]["fn"]] if 0 <= i < len(jobs) else []
            else:
                fns = ws.hooks.events.get(ev, [])
            for fn in fns:
                ctx = Ctx(ws, event=ev, prev=body.get("prev"), slide=sid)
                ws.hooks.call(fn, ctx)
                cmds += ctx.commands
            return self.json({"commands": cmds})
        vid, name = str(body.get("vid") or ""), ws.name
        if path == "/api/view":
            MX.activity(name, f"„{name}“ wurde angesehen.")
        elif path == "/api/vote":
            value = int(num(body.get("value"), 0))
            if FEED.vote(name, vid, value):
                i = FEED.info(name)
                what = {1: "Neues Like", -1: "Neues Dislike", 0: "Stimme zurückgenommen"}[value]
                MX.activity(name, f"{what} für „{name}“: +{i['up']} / -{i['down']} / # {i['score']:+d}")
        else:
            on = bool(body.get("on"))
            if FEED.mark(name, vid, on):
                MX.activity(name, f"„{name}“ wurde {'gemerkt' if on else 'aus Gemerkt entfernt'}.")
        return self.json(FEED.info(name, vid))

    def view_project(self, ws, q):
        """Mit ?draft=1 sieht ein Bearbeiter seinen noch ungespeicherten Stand (Editor-Vorschau), sonst den gespeicherten."""
        if (q.get("draft") or [""])[0] == "1" and can_edit(ws, self._user):
            d = ws.drafts.get(user_ident(self._user))
            if d:
                return d
        return self.view_version(ws, q)[0] or ws.project

    def api_get(self, ws, path, q):
        if path == "/api/meta":
            return self.json(meta())
        if path == "/api/projects":
            self.ensure_project()
            names = accessible_names(self._user)
            cur = WAKE.current_project(self.headers)
            return self.json({"current": cur if cur in names else None, "projects": names,
                              "owners": {n: load_access(PROJECTS / n)["owner"] for n in names}})
        if path == "/api/project":
            return self.json(ws.project)
        if path == "/api/config":
            return self.json(ws.config)
        if path == "/api/media":
            return self.json(list_media(ws.dir))
        if path == "/api/access":
            return self.json(self.access_info(ws))
        if path == "/api/publish":
            return self.json({"published": FEED.load(ws.name)["published"], "can_manage": can_manage(ws, self._user)})
        if path == "/api/hooks":
            f, okf = ws.dir / "hooks.py", ws.dir / "hooks.ok.py"
            code = f.read_text("utf-8") if f.exists() else ""
            run = okf.read_text("utf-8") if okf.exists() else ""
            diff = "\n".join(difflib.unified_diff(run.splitlines(), code.splitlines(), "bewilligt", "neu", lineterm=""))
            return self.json(dict(code=code, error=ws.hooks.error, actions=sorted(ws.hooks.actions), events=sorted(ws.hooks.events),
                                  every=[j["sec"] for j in ws.hooks.every_jobs], pending=code != run, diff=diff,
                                  admin=is_admin(self._user), sha=hashlib.sha256(code.encode()).hexdigest()))
        if path == "/api/history":
            hid = (q.get("id") or [""])[0]
            idx = hist_index(ws)
            if hid:
                snap = hist_snapshot(ws, hid)
                if not snap or not isinstance(snap.get("project"), dict):
                    return self.json({"error": "Eintrag nicht gefunden"}, 404)
                return self.json({"entry": next((e for e in idx if e["id"] == hid), None), "project": snap["project"]})
            return self.json({"entries": idx[::-1], "head": idx[-1]["id"] if idx else None})
        if path == "/api/info":
            return self.json(dict(host=WS.host, port=WS.port, lan=lan_ip(), token=ws.token, project=ws.name,
                                  site=self.site(), view=self.access_info(ws)["view_url"] if self._user else ""))
        if path == "/api/state":
            s = next((s for s in ws.project["slides"] if s["id"] == ws.state.get("slide")), None)
            return self.json(dict(ws.state, name=s["name"] if s else "", notes=s["notes"] if s else "",
                                  total=len(slide_order(ws.project)), title=ws.project["title"]))
        if path == "/api/events":
            since = (q.get("since") or [None])[0]
            last, evs = ws.hub.get(int(since) if since not in (None, "") else None, 20 if q.get("wait") else 0)
            return self.json({"last": last, "events": evs})
        self.json({"error": "Unbekannt"}, 404)
 
    def api_import(self, q):
        self.close_connection = True
        if not self.need_login():
            return
        admin = is_admin(self._user)
        limit = (1500 if admin else int(num(WAKE.cfg.get("max_project_mb"), 1000))) * 1_000_000
        size = int(self.headers.get("Content-Length") or 0)
        lim = int(num(WAKE.cfg.get("max_projects"), 10))
        me = user_ident(self._user)
        if not 0 < size <= limit:
            return self.json({"error": "Datei fehlt oder ist zu groß"}, 413)
        self._body_read = True
        data = self.rfile.read(size)
        if not admin and lim and sum(load_access(PROJECTS / n)["owner"] == me for n in list_projects()) >= lim:
            return self.json({"error": "Präsentations-Limit erreicht"}, 403)
        name = project_name((q.get("name") or ["import"])[0])
        try:
            import_zip(data, name, me, limit)
        except FileExistsError:
            return self.json({"error": "Name schon vergeben"}, 409)
        except (ValueError, KeyError, TypeError, zipfile.BadZipFile):
            return self.json({"error": "Kein gültiger PRESENTER-Export (backup/project.json fehlt oder ist defekt)"}, 400)
        return self.json({"name": name})

    def api_rename(self):
        ws = self.need_edit(ensure=False)
        if ws is None:
            return
        if not can_manage(ws, self._user):
            return self.json({"error": "Nur Ersteller und Admins dürfen umbenennen."}, 403)
        old, new = ws.name, project_name(str(self.jbody().get("name") or ""))
        with WS.lock:
            if new.lower() == old.lower() or name_taken(new):
                return self.json({"error": "Name schon vergeben"}, 409)
            with ws.lock:
                ws.hooks.every_jobs = []
                (PROJECTS / old).rename(PROJECTS / new)
            WS.items.pop(old, None)
            if WS.default_name == old:
                WS.default_name = new
        if MX.enabled:
            with MX.lock:
                room = MX.state["rooms"].pop(old, None)
                if room:
                    MX.state["rooms"][new] = room
            MX._save()
        WAKE.set_project(self.headers, new)
        return self.json({"name": new})

    # --- POST / PUT / DELETE
    def h_POST(self, path, q):
        if path == "/api/ping":
            return self.json({"praesi": True})
        if path == "/api/import":
            return self.api_import(q)
        if path == "/api/rename":
            return self.api_rename()
        if path == "/wake/start":
            return self.wake_start()
        if path == "/wake/trust":
            return self.wake_trust()
        if path in ("/api/action", "/api/event") or (self._pname and path in ("/api/view", "/api/vote", "/api/mark")):
            return self.public_post(path)
        if path in WAKE_API_USER:
            if not self.need_login():
                return
            ws = None
        elif path in WAKE_API_POST:
            ws = self.need_edit()
            if ws is None:
                return
        else:
            ws = self.need_present()
            if ws is None:
                return
        if path == "/api/render":
            s = normalize_slide(self.jbody().get("slide"))
            return self.json({"html": render_slide(ws.project, s, ws.config)})
        if path == "/api/upload":
            name = re.sub(r"[^\w .()-]", "_", Path((q.get("name") or ["datei"])[0]).name).strip(". ") or "datei"
            name = name.replace(" ", "_")
            kind = media_kind(name)
            left = int(self.headers.get("Content-Length") or 0)
            admin = is_admin(self._user)
            max_file = (1500 if admin else int(num(WAKE.cfg.get("max_upload_mb"), 200))) * 1_000_000
            max_proj = int(num(WAKE.cfg.get("max_project_mb"), 1000)) * 1_000_000
            err = None
            if not kind:
                err = ("Dateityp nicht erlaubt", 400)
            elif left > max_file:
                err = (f"Datei zu groß (max. {max_file // 1_000_000} MB)", 413)
            elif not admin and max_proj and dir_size(ws.dir / "media") + left > max_proj:
                err = (f"Speicherplatz des Projekts voll (max. {max_proj // 1_000_000} MB)", 413)
            if err:
                self.close_connection = True  # Body wird nicht gelesen
                return self.json({"error": err[0]}, err[1], {"Connection": "close"})
            md = ws.dir / "media"
            md.mkdir(exist_ok=True)
            stem, ext, i, target = Path(name).stem, Path(name).suffix, 1, md / name
            while target.exists():
                i += 1
                target = md / f"{stem}-{i}{ext}"
            self._body_read = True
            with open(target, "wb") as f:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            if kind == "font":
                ws.hub.push({"t": "reload"})
            return self.json({"name": target.name, "kind": kind, "size": target.stat().st_size})
        body = self.jbody()
        if path == "/api/state":
            prev = ws.state.get("slide")
            if body.get("slide"):
                ws.state.update(slide=body["slide"], step=int(num(body.get("step"), 0)))
                ws.state["index"] = slide_index(ws.project, body["slide"])
            ws.state["total"] = len(slide_order(ws.project))
            ev = body.get("event")
            if ev in ("start", "slide_enter", "reveal"):
                threading.Thread(target=ws.hooks.fire, args=(ev, body.get("prev") or prev), daemon=True).start()
            return self.json({"ok": True})
        if path == "/api/cmd":
            ws.hub.push({k: body[k] for k in ("t", "key", "action", "arg", "arg2", "text", "kind") if k in body})
            return self.json({"ok": True})
        if path == "/api/hooks":
            f, okf = ws.dir / "hooks.py", ws.dir / "hooks.ok.py"
            if not okf.exists():
                okf.write_text("", "utf-8")
            if "approve" in body:
                if not is_admin(self._user):
                    return self.json({"error": "Nur Admins dürfen bewilligen."}, 403)
                data = f.read_bytes()
                if hashlib.sha256(data.decode("utf-8").replace("\r\n", "\n").encode()).hexdigest() != body["approve"]:
                    return self.json({"error": "Code wurde inzwischen geändert, bitte neu prüfen."}, 409)
                okf.write_bytes(data)
            else:
                f.write_text(str(body.get("code", "")), "utf-8")
            ws.hooks.load(f)
            return self.api_get(ws, "/api/hooks", {})
        if path == "/api/access":
            if not can_manage(ws, self._user):
                return self.json({"error": "Einladen darf nur der Ersteller der Präsentation."}, 403)
            op, who = str(body.get("op", "")), norm_ident(body.get("user"))
            if op not in ("invite", "remove") or not who:
                return self.json({"error": "Bitte so eingeben: wake-nutzername@wake-server"}, 400)
            a = ws.access
            if op == "invite":
                host = who.split("@", 1)[1]
                if who == a["owner"]:
                    return self.json({"error": "Das ist bereits der Ersteller."}, 400)
                if WAKE.listed(host, WAKE.lst("blocked_servers")) or any(fnmatch.fnmatchcase(who, p) for p in WAKE.lst("blocked_users")):
                    return self.json({"error": "Dieses Konto ist auf diesem Server gesperrt."}, 400)
                if who not in a["editors"]:
                    if len(a["editors"]) >= 50:
                        return self.json({"error": "Höchstens 50 Eingeladene pro Präsentation."}, 400)
                    a["editors"].append(who)
            else:
                a["editors"] = [e for e in a["editors"] if e != who]
            ws.save_access()
            MX.members_changed(ws.name)             # Matrix: neue Beteiligte einladen, entfernte aus dem Raum nehmen
            return self.json(self.access_info(ws))
        if path == "/api/projects":
            name = project_name(body.get("name", ""))
            if name_taken(name):
                return self.json({"error": "Projekt existiert schon"}, 400)
            if project_limit_reached(self._user):
                return self.json({"error": f"Du hast schon {int(num(WAKE.cfg.get('max_projects'), 10))} Präsentationen (Limit)."}, 403)
            try:
                create_project(name, owner=user_ident(self._user))
            except FileExistsError:
                return self.json({"error": "Projekt existiert schon"}, 400)
            WAKE.set_project(self.headers, name)
            return self.json({"current": name})
        if path == "/api/open":
            real = canon_name(project_name(body.get("name", "")))
            w = WS.get(real)
            if not w or not can_edit(w, self._user):       # fremde Projekte bleiben unsichtbar
                return self.json({"error": "Projekt nicht gefunden"}, 404)
            WAKE.set_project(self.headers, w.name)
            w.hub.push({"t": "reload"})
            return self.json({"current": w.name})
        if path == "/api/commit":
            if not isinstance(body.get("project"), dict):
                return self.json({"error": "Kein Projekt übermittelt"}, 400)
            try:
                entry, head, conflict = history_commit(ws, body["project"], body.get("note"), user_ident(self._user) or "unbekannt",
                                                       body.get("base"), bool(body.get("force")))
            except OSError as e:
                return self.json({"error": f"Speichern fehlgeschlagen: {e}"}, 500)
            if conflict:
                return self.json({"error": "Zwischenzeitlich hat jemand anderes gespeichert", "conflict": conflict}, 409)
            if entry:
                MX.changed(ws.name, user_ident(self._user), entry, self.site())     # Matrix: "… hat Sachen geändert!"
            return self.json({"ok": True, "entry": entry, "head": head})
        if path == "/api/publish":
            if not can_manage(ws, self._user):
                return self.json({"error": "Veröffentlichen darf nur der Ersteller."}, 403)
            FEED.publish(ws.name, body.get("on"))
            return self.json({"published": bool(body.get("on")), "can_manage": True})
        if path == "/api/delete":
            if not can_manage(ws, self._user):
                return self.json({"error": "Löschen darf nur der Ersteller der Präsentation."}, 403)
            if str(body.get("confirm", "")) != ws.name:
                return self.json({"error": "Sicherheitsabfrage passt nicht zur geöffneten Präsentation – bitte Seite neu laden."}, 400)
            name = ws.name
            try:
                delete_project(ws)
            except OSError as e:
                return self.json({"error": f"Löschen fehlgeschlagen: {e}"}, 500)
            WAKE.set_project(self.headers, "")      # der Editor wählt beim Neuladen selbst eine andere (oder legt eine neue an)
            return self.json({"ok": True, "deleted": name})
        if path == "/api/export":
            return self.json({"path": str(export_to_disk(ws.name))})
        self.json({"error": "Unbekannt"}, 404)
 
    def h_PUT(self, path, q):
        ws = self.need_edit(ensure=False)
        if ws is None:
            return
        body = self.jbody()
        if path == "/api/project":
            ws.save_project(body, quiet=(q.get("quiet") or [""])[0] == "1")
            return self.json({"ok": True})
        if path == "/api/draft":          # ungespeicherter Stand nur für die Vorschau (im Speicher, nicht auf der Platte)
            ws.drafts[user_ident(self._user)] = normalize_project(body)
            while len(ws.drafts) > 20:
                ws.drafts.pop(next(iter(ws.drafts)))
            return self.json({"ok": True})
        if path == "/api/config":
            ws.save_config(body)
            return self.json({"ok": True, "config": ws.config})
        self.json({"error": "Unbekannt"}, 404)
 
    def h_DELETE(self, path, q):
        ws = self.need_edit(ensure=False)
        if ws is None:
            return
        if path == "/api/media":
            f = (ws.dir / "media" / Path((q.get("name") or [""])[0]).name)
            if f.is_file():
                f.unlink()
            return self.json({"ok": True})
        self.json({"error": "Unbekannt"}, 404)
 
# ───────────────────────────── HTTPS: eigenes Zertifikat / Let's Encrypt ─────────────────────────────
# Wie bei Wake: Let's Encrypt (per certbot), sonst selbst ausgestellt (per openssl). Eigene Pfade bleiben unberührt.

TLS_FILE = BASE / "tls.json"
CERT_DIR = BASE / "certs" / "praesi"   # eigener Ordner, damit sich praesi und Wake nicht in die Quere kommen
TLS_DEFAULTS = {
    "domain": "",          # z. B. "praesentation.duckdns.org"; leer = nur LAN-Adresse und Gerätename
    "tls_cert": "",        # eigenes Zertifikat (beide Pfade angeben), leer = automatisch
    "tls_key": "",
    "auto_tls": True,      # False = ohne eigene Pfade und Let's Encrypt nur HTTP
    "letsencrypt": {"enabled": False, "email": "", "duckdns_token": ""},
}

def load_tls_config():
    cfg, user = copy.deepcopy(TLS_DEFAULTS), {}
    if TLS_FILE.exists():
        try:
            user = json.loads(TLS_FILE.read_text("utf-8"))
        except json.JSONDecodeError as e:
            sys.exit(f"tls.json: Fehler in Zeile {e.lineno}, Spalte {e.colno} (JSON: true/false klein schreiben)")
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    if cfg != user:  # fehlende Felder ergänzen, eigene Werte bleiben
        write_json(TLS_FILE, cfg)
    try:
        os.chmod(TLS_FILE, 0o600)   # kann den DuckDNS-Token enthalten
    except OSError:
        pass
    cfg["domain"] = str(cfg.get("domain") or "").strip().lower()
    return cfg

def _le_paths(domain):
    live = CERT_DIR / "le" / "live" / domain
    return live / "fullchain.pem", live / "privkey.pem"

def letsencrypt(cfg):
    """Holt oder erneuert das Zertifikat. certbot tut nichts, solange es noch lange genug gilt."""
    le, domain = cfg["letsencrypt"], cfg["domain"]
    try:
        ipaddress.ip_address(domain)
        public = False
    except ValueError:
        public = "." in domain and not domain.endswith((".local", ".lan", ".box", ".internal"))
    if not public:
        print(f"Let's Encrypt: '{domain}' ist keine öffentliche Domain (tls.json → domain).", file=sys.stderr)
        return False
    d = CERT_DIR / "le"
    cmd = ["certbot", "certonly", "--non-interactive", "--agree-tos", "--keep-until-expiring",
           "--cert-name", domain, "-d", domain, "--config-dir", str(d),
           "--work-dir", str(d / "work"), "--logs-dir", str(d / "logs")]
    cmd += ["-m", le["email"]] if le.get("email") else ["--register-unsafely-without-email"]
    env = dict(os.environ)
    if le.get("duckdns_token"):
        if not domain.endswith(".duckdns.org"):
            print("Let's Encrypt: duckdns_token geht nur mit einer .duckdns.org-Domain.", file=sys.stderr)
            return False
        env["PRAESI_DUCKDNS_TOKEN"] = le["duckdns_token"]
        hook = f"{shlex.quote(sys.executable)} {shlex.quote(str(Path(__file__).resolve()))} _duckdns"
        cmd += ["--manual", "--preferred-challenges", "dns",
                "--manual-auth-hook", hook + " auth", "--manual-cleanup-hook", hook + " cleanup"]
    else:
        cmd += ["--standalone", "--preferred-challenges", "http"]  # braucht Port 80 aus dem Internet
    try:
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=600)
    except FileNotFoundError:
        print("Let's Encrypt: certbot fehlt (apt install certbot).", file=sys.stderr)
        return False
    except subprocess.TimeoutExpired:
        print("Let's Encrypt: certbot hat zu lange gebraucht.", file=sys.stderr)
        return False
    if r.returncode:
        print("Let's Encrypt fehlgeschlagen:\n" + (r.stdout + r.stderr).strip(), file=sys.stderr)
        return False
    return True

def duckdns_hook(action):
    """Hook für certbot: setzt bzw. löscht den TXT-Eintrag bei DuckDNS."""
    name = os.environ["CERTBOT_DOMAIN"].removesuffix(".duckdns.org").split(".")[-1]
    q = {"domains": name, "token": os.environ["PRAESI_DUCKDNS_TOKEN"],
         "txt": os.environ.get("CERTBOT_VALIDATION", "x")}
    if action == "cleanup":
        q["clear"] = "true"
    with urllib.request.urlopen("https://www.duckdns.org/update?" + urlencode(q), timeout=30) as r:
        if r.read().strip() != b"OK":
            sys.exit("DuckDNS lehnt ab: Token oder Domain falsch.")
    if action == "auth":
        time.sleep(60)  # bis der Eintrag überall sichtbar ist

def self_signed(domain, host):
    """Selbst ausgestelltes Zertifikat per openssl; neu nur, wenn Namen/Adressen sich ändern oder es bald abläuft."""
    crt, key, stamp = CERT_DIR / "auto.crt", CERT_DIR / "auto.key", CERT_DIR / "auto.san"
    sans = []
    for n in (domain, "localhost", "127.0.0.1", lan_ip(), socket.gethostname(), host):
        try:
            ip = ipaddress.ip_address(n)
            if ip.is_unspecified:            # 0.0.0.0 / :: ist keine Adresse zum Aufrufen
                continue
            entry = f"IP:{ip}"
        except ValueError:
            if not re.match(r"^[A-Za-z0-9_.-]+$", n):
                continue
            entry = f"DNS:{n}"
        if entry not in sans:
            sans.append(entry)
    san = ",".join(sans)
    try:
        if (crt.is_file() and key.is_file() and stamp.is_file() and stamp.read_text("utf-8") == san
                and subprocess.run(["openssl", "x509", "-checkend", str(30 * 86400), "-noout", "-in", str(crt)],
                                   capture_output=True).returncode == 0):
            return crt, key
        CERT_DIR.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                            "-nodes", "-days", "397", "-subj", "/CN=Praesi", "-addext", "subjectAltName=" + san,
                            "-keyout", str(key), "-out", str(crt)], capture_output=True, text=True)
    except FileNotFoundError:
        sys.exit("HTTPS: das Programm openssl fehlt (apt install openssl) – oder mit --no-tls starten.")
    if r.returncode:
        sys.exit("HTTPS: openssl konnte kein Zertifikat erzeugen:\n" + r.stderr.strip())
    os.chmod(key, 0o600)
    stamp.write_text(san, "utf-8")
    return crt, key

def tls_watch(cfg, ctx):
    """Prüft alle 12 Stunden und lädt ein neues Let's-Encrypt-Zertifikat ohne Neustart."""
    def loop():
        while True:
            time.sleep(12 * 3600)
            try:
                if letsencrypt(cfg):
                    ctx.load_cert_chain(*_le_paths(cfg["domain"]))
            except Exception as e:  # der Thread darf nicht sterben
                print("Let's Encrypt, Erneuerung:", e, file=sys.stderr)
    threading.Thread(target=loop, daemon=True).start()

def setup_tls(host):
    """-> (SSLContext oder None, Konfiguration, Beschreibung)."""
    cfg = load_tls_config()
    le_on = bool(cfg["letsencrypt"].get("enabled"))
    manual = (cfg["tls_cert"], cfg["tls_key"])
    if le_on:
        print("  Let's Encrypt: Zertifikat wird geholt bzw. geprüft …", flush=True)
        ok = letsencrypt(cfg)
        pair, kind = _le_paths(cfg["domain"]), "Let's Encrypt"
        if not (ok or all(p.is_file() for p in pair)):
            print("PRESENTER startet vorerst mit selbstsigniertem Zertifikat.", file=sys.stderr)
            pair, kind = self_signed(cfg["domain"], host), "selbstsigniert"
    elif any(manual):
        if not all(manual):
            sys.exit("tls.json: bitte tls_cert UND tls_key angeben (oder beide leer lassen).")
        pair, kind = tuple(BASE / p for p in manual), "eigenes Zertifikat"
    elif cfg.get("auto_tls", True):
        pair, kind = self_signed(cfg["domain"], host), "selbstsigniert"
    else:
        return None, cfg, "aus"
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        ctx.load_cert_chain(*pair)
    except (OSError, ssl.SSLError) as e:
        sys.exit(f"HTTPS: Zertifikat nicht ladbar ({pair[0]}): {e}")
    if le_on:
        tls_watch(cfg, ctx)
    return ctx, cfg, kind

class Server(ThreadingHTTPServer):
    daemon_threads = True
    tls = None

    def finish_request(self, request, client_address):
        if not self.tls:
            return super().finish_request(request, client_address)
        try:  # Handshake erst hier im eigenen Thread, damit ein langsamer Client niemanden aufhält
            request.settimeout(15)
            conn = self.tls.wrap_socket(request, server_side=True)
        except OSError:   # auch ssl.SSLError, z. B. Zertifikat im Browser abgelehnt oder http:// auf dem HTTPS-Port
            return
        try:
            conn.settimeout(None)
            super().finish_request(conn, client_address)
        finally:
            self.shutdown_request(conn)

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ssl.SSLError, ConnectionError)):
            super().handle_error(request, client_address)

# ───────────────────────────── Start ─────────────────────────────
 
def cli_admin(args):
    ident = norm_ident(args[0] if args else "")
    if not ident:
        sys.exit("Aufruf: python praesi.py admin nutzername@wake-server")
    try:
        data = json.loads(WAKE_FILE.read_text("utf-8")) if WAKE_FILE.exists() else dict(WAKE_DEFAULTS)
    except Exception:
        sys.exit("wake.json ist nicht lesbar – bitte erst reparieren.")
    adm = [str(x).lower() for x in data.get("admins") or []]
    if ident not in adm:
        adm.append(ident)
    data["admins"] = adm
    write_json(WAKE_FILE, data)
    print("Administratoren:", ", ".join(adm))
 
def cli_owner(args):
    name = canon_name(args[0]) if args else None
    ident = norm_ident(args[1] if len(args) > 1 else "")
    if not name or not ident:
        sys.exit("Aufruf: python praesi.py owner PROJEKT nutzername@wake-server  (Projekt muss existieren)")
    a = load_access(PROJECTS / name)
    a["owner"], a["editors"] = ident, [e for e in a["editors"] if e != ident]
    a["created"] = a["created"] or datetime.datetime.now().isoformat(timespec="seconds")
    save_access(PROJECTS / name, a)
    print(f"Besitzer von „{name}“: {ident}")
 
def main():
    argv = sys.argv[1:]
    if argv[:1] == ["_duckdns"] and argv[1:] in (["auth"], ["cleanup"]):   # ruft certbot selbst auf
        return duckdns_hook(argv[1])
    if argv and argv[0] == "admin":
        return cli_admin(argv[1:])
    if argv and argv[0] == "owner":
        return cli_owner(argv[1:])
    if argv and argv[0] == "export":
        name = project_name(argv[1]) if len(argv) > 1 else "demo"
        if not (PROJECTS / name / "project.json").exists():
            if name == "demo":
                create_project("demo", demo=True)
            else:
                sys.exit(f"Projekt „{name}“ nicht gefunden")
        print("Export:", export_to_disk(name))
        return
    ap = argparse.ArgumentParser(description="PRESENTER – Präsentationen mit Python-Logik")
    ap.add_argument("project", nargs="?", default=None, help="Standardprojekt (für den eigenen Rechner; Standard: erstes vorhandenes oder 'demo')")
    ap.add_argument("--host", default="192.168.1.234", help="0.0.0.0 = im Netzwerk erreichbar (Token nötig)")
    ap.add_argument("--port", type=int, default=9443)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-tls", action="store_true", help="nur HTTP (z. B. hinter nginx)")
    ap.add_argument("--site-url", default=None, help="öffentliche Adresse dieser Seite für den Wake-Login (sonst wake.json / http://192.168.1.234:PORT)")
    a = ap.parse_args(argv)
    PROJECTS.mkdir(exist_ok=True)
    ensure_legal_files()
    WAKE.load(a.site_url)                     # zuerst: Rechte (admins) werden beim Laden der Projekte gebraucht
    MX.bind(_mx_access, lambda: WAKE.lst("admins"), list_projects, lambda: WAKE.cfg.get("site_url") or "")
    MX.load()                                 # matrix.config (optional)
    name = project_name(a.project) if a.project else (list_projects() or ["demo"])[0]
    if not canon_name(name):
        create_project(name, demo=(name == "demo"))
    name = canon_name(name)
    WS.host, WS.port, WS.default_name = a.host, a.port, name
    WS.get(name)
    for n in list_projects():
        FEED.load(n)                          # ältere Präsentationen bekommen jetzt ihr Erstelldatum
    threading.Thread(target=ticker, daemon=True).start()
    MX.start()                                # Matrix-Arbeiter (nur wenn in matrix.config aktiviert)
    try:
        srv = Server((a.host, a.port), Handler)
    except OSError as e:
        sys.exit(f"Port {a.port} nicht verfügbar ({e}). Anderen Port wählen: --port 8081")
    if a.no_tls or WAKE.cfg.get("behind_proxy"):
        tls_cfg, tls_kind = None, "aus"
    else:
        srv.tls, tls_cfg, tls_kind = setup_tls(a.host)
    WAKE.tls = bool(srv.tls)
    scheme = "https" if srv.tls else "http"
    base = f"{scheme}://192.168.1.234:{a.port}"
    domain_url = f"https://{tls_cfg['domain']}" + ("" if a.port == 443 else f":{a.port}") if tls_kind == "Let's Encrypt" else ""
    print(f"\n  PRESENTER läuft – Standardprojekt „{name}“")
    print(f"  Editor:        {base}/editor   (nur mit Wake-Login: {base}/wake)")
    shown = WAKE.cfg["site_url"] or (domain_url or f"{scheme}://{socket.gethostname()}:{a.port}" if a.host not in ("192.168.1.234", "localhost") else base)
    print(f"  Ansehen:       {shown}/p/NAME/   (jeder mit dem Link)")
    if WAKE.cfg["site_url"]:
        print(f"  Wake-Rücksprung: {WAKE.cfg['site_url']}/wake/callback   (fest aus site_url; im LAN gilt die Adresse, die der Browser benutzt)")
    else:
        print("  Wake-Rücksprung: automatisch – immer die Adresse, unter der du /wake aufrufst, z. B.")
        print(f"                   {shown}/wake/callback" + ("" if a.host not in ("192.168.1.234", "localhost") else "   (mit --host 0.0.0.0 auch per Gerätename:Port)"))
    print(f"  HTTPS:         {tls_kind}" + (f"   ({domain_url})" if domain_url else ""))
    if tls_kind == "selbstsigniert":
        print("                 Der Browser warnt beim ersten Aufruf – das ist bei selbst ausgestellten Zertifikaten normal.")
    if srv.tls and WAKE.cfg["site_url"].startswith("http://"):
        print("  ! wake.json: site_url beginnt mit http:// – auf https:// ändern, sonst klappt der Wake-Rücksprung nicht.")
    open_legal = legal_open_placeholders()
    if open_legal:
        print("  ! Rechtliches: " + ", ".join(f"legal/{x}.html" for x in open_legal) + " enthält noch Platzhalter (BITTE AUSFÜLLEN) – vor dem öffentlichen Betrieb anpassen.")
    if WAKE.cfg.get("tls_verify") is False:
        print("  ! wake.json: tls_verify ist false – Zertifikate von Wake-Servern werden NICHT geprüft")
    if WAKE.obsolete:
        print("  ! wake.json: " + ", ".join(WAKE.obsolete) + " wird ignoriert – es gibt keine Whitelist mehr: jeder Wake-Server (https oder http) "
              "darf sich anmelden, gesperrt wird nur über blocked_servers / blocked_users.")
    if not WAKE.cfg.get("block_private"):
        print("  ! Wake-Server im LAN/lokal sind erlaubt. Bei öffentlichem Betrieb besser in wake.json: \"block_private\": true")
    if not WAKE.lst("admins"):
        print("  ! wake.json: admins ist leer – alte Projekte ohne Besitzer sind nur lesbar und niemand darf Python-Hooks bearbeiten.\n"
              "    Eintragen: python praesi.py admin nutzername@wake-server")
    print("  Anmeldung: jedes Wake-Konto darf Präsentationen anlegen" +
          " (außer blocked_servers/blocked_users)")
    if WAKE.cfg.get("behind_proxy"):
        print("  Proxy-Betrieb: Client-IP aus X-Real-IP, kein Sonderrecht für lokale Zugriffe")
    print(f"  Startseite:    {base}/" + ("   (ohne Anmeldung: public_home)" if WAKE.cfg.get("public_home") else ""))
    if a.host not in ("192.168.1.234", "localhost"):
        tok = WS.default().token
        print(f"  Editor im LAN: {scheme}://{socket.gethostname()}:{a.port}/wake   (oder {scheme}://{lan_ip()}:{a.port}/wake)")
        print(f"  Netzwerk:      {scheme}://{lan_ip()}:{a.port}/remote?token={tok}   (Fernbedienung, Standardprojekt)")
        print(f"                 {scheme}://{lan_ip()}:{a.port}/?token={tok}   (Beamer-Rechner)")
    for line in MX.status_lines():
        print(line)
    print("  Beenden mit Strg+C\n")
    if not a.no_browser:
        threading.Timer(0.6, lambda: __import__("webbrowser").open((domain_url or base) + "/editor")).start()
    if WAKE.cfg.get("auto_update", True):
        updater.start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nTschüss!")
 
if __name__ == "__main__":
    main()
 
