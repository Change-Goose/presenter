#!/usr/bin/env python3
"""PRESENTER konfigurieren (wake.json und tls.json) in einer Textoberfläche.  Start: python3 configurate.py"""
import curses, json, locale, os, re, textwrap

BASE = os.path.dirname(os.path.abspath(__file__))
FILES = {"w": "wake.json", "t": "tls.json"}
FIELDS = {  # Datei: [(Schlüssel, Standard, Beschriftung, Erklärung)]
    "w": [("site_url", "", "Öffentliche Adresse", "Vollständige Adresse dieser Seite, z. B. https://folien.duckdns.org"),
          ("admins", [], "Administratoren", "name@wake-server, mehrere mit Komma. Admins bewilligen Python-Code."),
          ("public_home", "", "Startpräsentation", "Projektname für Zugriffe ohne Anmeldung. Leer = keine."),
          ("blocked_servers", [], "Gesperrte Wake-Server", "Mehrere mit Komma."),
          ("blocked_users", [], "Gesperrte Nutzer", "name@server, mehrere mit Komma."),
          ("block_private", False, "Private Netze sperren", "Ja: keine Wake-Server im LAN. Empfohlen bei öffentlichem Betrieb."),
          ("behind_proxy", False, "Hinter Proxy", "Ja, wenn nginx o. Ä. TLS übernimmt."),
          ("use_proxy", False, "System-Proxy nutzen", "Für die Abfrage beim Wake-Server."),
          ("max_projects", 10, "Präsentationen je Nutzer", "0 = unbegrenzt. Admins immer unbegrenzt."),
          ("max_upload_mb", 200, "Max. Upload (MB)", "Größte einzelne Datei."),
          ("max_project_mb", 1000, "Max. je Projekt (MB)", "Speicherplatz für Medien. 0 = unbegrenzt."),
          ("tls_verify", "ask", "Wake-Zertifikate prüfen", "ask (nachfragen), true oder false."),
          ("ca_file", "", "CA-Datei", "Eigene Zertifizierungsstelle. Leer = keine."),
          ("auto_update", True, "Auto-Update", "Alle 4 Stunden auf GitHub nach neuer Version suchen und installieren.")],
    "t": [("domain", "", "Domain", "Ohne https://"),
          ("tls_cert", "", "TLS-Zertifikat", "Pfad zur Zertifikatsdatei. Leer = automatisch."),
          ("tls_key", "", "TLS-Schlüssel", "Pfad zum privaten Schlüssel."),
          ("auto_tls", True, "Zertifikat automatisch", "PRESENTER richtet das Zertifikat selbst ein."),
          ("letsencrypt.enabled", True, "Let's Encrypt", "Zertifikat von Let's Encrypt holen."),
          ("letsencrypt.email", "", "Let's-Encrypt-E-Mail", "Kontaktadresse für das Zertifikat."),
          ("letsencrypt.duckdns_token", "", "DuckDNS-Token", "Geheim halten.")]}
RULES = {"site_url": r"https?://\S+", "domain": r"[A-Za-z0-9.-]+", "letsencrypt.email": r"\S+@\S+\.\S+",
         "tls_verify": r"ask|true|false", "admins": r"[^@\s,]+@[^@\s,]+"}
SECRET = {"letsencrypt.duckdns_token"}


def empty(v):
    return v in (None, "", [], [""])


def read(name):
    p = os.path.join(BASE, name)
    if not os.path.exists(p):
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise SystemExit(f"{name}: Fehler in Zeile {e.lineno}, Spalte {e.colno}. Bitte zuerst korrigieren.")


def build(data):
    rows = []
    for fk, name in FILES.items():
        rows.append({"head": name})
        rows += [{"file": fk, "path": tuple(k.split(".")), "default": d, "label": l, "info": i}
                 for k, d, l, i in FIELDS[fk]]
    return rows + [{"action": "save", "label": "[ Speichern ]"}, {"action": "quit", "label": "[ Beenden ]"}]


def get(data, f):
    d = data[f["file"]]
    for k in f["path"]:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def put(data, f, value):
    d = data[f["file"]]
    for k in f["path"][:-1]:
        if not isinstance(d.get(k), dict):
            d[k] = {}
        d = d[k]
    d[f["path"][-1]] = value


def show(f, v):
    if empty(v):
        v = f["default"]
    if isinstance(v, bool):
        return "Ja" if v else "Nein"
    if ".".join(f["path"]) in SECRET and v:
        return "********"
    return ", ".join(map(str, v)) if isinstance(v, list) else str(v)


def parse(f, text):
    """Text -> Wert; ValueError mit Meldung. Leer = Standard."""
    key, default, text = ".".join(f["path"]), f["default"], text.strip()
    if not text:
        return list(default) if isinstance(default, list) else default
    if isinstance(default, int):
        if not text.isdigit():
            raise ValueError("Bitte eine Zahl eingeben.")
        return int(text)
    items = [x.strip() for x in text.split(",") if x.strip()] if isinstance(default, list) else [text]
    if key in RULES and not all(re.fullmatch(RULES[key], x) for x in items):
        raise ValueError("Ungültiges Format, siehe Info.")
    if isinstance(default, list):
        return [x.lower() for x in items]
    return {"true": True, "false": False}.get(text, text) if key == "tls_verify" else text


def write(name, data):
    """atomar, nur für den Besitzer lesbar; Besitzer bleibt auch bei sudo erhalten"""
    p = os.path.join(BASE, name)
    owner = os.stat(p if os.path.exists(p) else BASE)
    fd = os.open(p + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    if os.geteuid() == 0:
        os.chown(p + ".tmp", owner.st_uid, owner.st_gid)
    os.replace(p + ".tmp", p)


def out(scr, y, x, text, attr=0):
    h, w = scr.getmaxyx()
    if 0 <= y < h and x < w - 1:
        try:
            scr.addnstr(y, x, text, w - x - 1, attr)
        except curses.error:
            pass


def cursor(on):
    try:
        curses.curs_set(on)
    except curses.error:
        pass


def edit(scr, y, x, text, secret):
    """Zeileneingabe. Rückgabe (Text oder None bei Esc, Taste: enter/tab/btab)"""
    s, pos = list(text), len(text)
    cursor(1)
    while True:
        width = max(5, scr.getmaxyx()[1] - x - 2)
        off = max(0, pos - width + 1)
        view = "*" * len(s) if secret else "".join(s)
        out(scr, y, x, view[off:off + width].ljust(width), curses.A_UNDERLINE)
        try:
            scr.move(y, x + pos - off)
        except curses.error:
            pass
        k = scr.get_wch()
        if k in ("\n", "\r", curses.KEY_ENTER, "\t", curses.KEY_BTAB, curses.KEY_UP, curses.KEY_DOWN):
            cursor(0)
            nxt = "tab" if k in ("\t", curses.KEY_DOWN) else "btab" if k in (curses.KEY_BTAB, curses.KEY_UP) else "enter"
            return "".join(s), nxt
        if k == "\x1b":
            cursor(0)
            return None, "esc"
        if k in (curses.KEY_BACKSPACE, "\x7f", "\b"):
            if pos:
                pos -= 1
                del s[pos]
        elif k == curses.KEY_DC:
            del s[pos:pos + 1]
        elif k == "\x15":  # Strg+U: Feld leeren
            s, pos = [], 0
        elif k == curses.KEY_LEFT:
            pos = max(0, pos - 1)
        elif k == curses.KEY_RIGHT:
            pos = min(len(s), pos + 1)
        elif k == curses.KEY_HOME:
            pos = 0
        elif k == curses.KEY_END:
            pos = len(s)
        elif isinstance(k, str) and k.isprintable():
            s.insert(pos, k)
            pos += 1


def ui(scr, data):
    rows = build(data)
    start = json.loads(json.dumps(data))
    pick = [i for i, r in enumerate(rows) if "head" not in r]
    blank = [n for n, i in enumerate(pick) if "path" in rows[i] and empty(get(data, rows[i]))]
    cur, top, msg = (blank or [0])[0], 0, "Leere Felder werden der Reihe nach angesprungen." if blank else ""
    cursor(0)
    scr.keypad(True)
    while True:
        h, w = scr.getmaxyx()
        scr.erase()
        sel, space, col = pick[cur], max(1, h - 9), min(30, w // 2)
        if sel < top + 1:
            top = max(0, sel - 1)
        if sel >= top + space:
            top = sel - space + 1
        changed = {f for f in FILES if data[f] != start[f]}
        out(scr, 0, 0, "PRESENTER konfigurieren   * = geändert, abgedunkelt = Standard", curses.A_BOLD)
        for n, i in enumerate(range(top, min(len(rows), top + space))):
            r, y, mark = rows[i], n + 2, curses.A_REVERSE if i == sel else 0
            if "head" in r:
                out(scr, y, 0, r["head"], curses.A_BOLD)
            elif "action" in r:
                out(scr, y, 2, r["label"], mark)
            else:
                v = get(data, r)
                out(scr, y, 0, ("* " if v != get(start, r) else "  ") + r["label"][:col - 3], mark)
                out(scr, y, col, show(r, v), curses.A_DIM if empty(v) else 0)
        r = rows[sel]
        if "info" in r:
            d = show(r, None)
            text = r["info"] + f"  [{'.'.join(r['path'])}" + (f", Standard: {d}]" if d else "]")
            out(scr, h - 7, 0, "─" * w)
            for n, line in enumerate(textwrap.wrap(text, max(20, w - 2))[:4]):
                out(scr, h - 6 + n, 1, line)
        out(scr, h - 2, 1, msg, curses.A_BOLD)
        out(scr, h - 1, 0, "Tab/↓ weiter · Shift+Tab/↑ zurück · Enter ändern · Entf Standard · s speichern · q beenden", curses.A_DIM)
        k, msg = scr.get_wch(), ""
        action = r.get("action")
        if k in ("\t", curses.KEY_DOWN):
            cur = (cur + 1) % len(pick)
        elif k in (curses.KEY_BTAB, curses.KEY_UP):
            cur = (cur - 1) % len(pick)
        elif k == curses.KEY_NPAGE:
            cur = min(len(pick) - 1, cur + space)
        elif k == curses.KEY_PPAGE:
            cur = max(0, cur - space)
        elif k == "s" or (action == "save" and k in ("\n", "\r", curses.KEY_ENTER)):
            for f in changed:
                write(FILES[f], data[f])
            start = json.loads(json.dumps(data))
            msg = "Gespeichert. Neustart nötig: PRESENTER-Dienst neu starten." if changed else "Nichts geändert."
        elif k == "q" or (action == "quit" and k in ("\n", "\r", curses.KEY_ENTER)):
            if not changed:
                return
            out(scr, h - 2, 1, "Ungespeicherte Änderungen verwerfen? (j/n)".ljust(w), curses.A_BOLD)
            if scr.get_wch() in ("j", "J"):
                return
        elif "path" in r and k == curses.KEY_DC:
            if not empty(get(data, r)):
                put(data, r, parse(r, ""))
        elif "path" in r and k in ("\n", "\r", " ", curses.KEY_ENTER):
            v = get(data, r)
            if isinstance(r["default"], bool):
                put(data, r, not (r["default"] if v in (None, "") else v))
                continue
            if v is None:
                v = ""  # nicht gesetzt: leeres Feld, sonst würde man an den Standard anhängen
            text = ", ".join(v) if isinstance(v, list) else str(v).lower() if isinstance(v, bool) else str(v)
            y, bad = sel - top + 2, False
            while True:  # Eingabe bleibt stehen, bis sie passt oder mit Esc verworfen wird
                new, key = edit(scr, y, col, text, ".".join(r["path"]) in SECRET)
                if new is None:
                    break
                if new != text or bad:
                    try:
                        put(data, r, parse(r, new))
                    except ValueError as e:
                        out(scr, h - 2, 1, str(e).ljust(w), curses.A_BOLD)
                        text, bad = new, True
                        continue
                if key == "enter":
                    cur = next((n for n, i in enumerate(pick) if n > cur and "path" in rows[i] and empty(get(data, rows[i]))), (cur + 1) % len(pick))
                else:
                    cur = (cur + {"tab": 1, "btab": -1}[key]) % len(pick)
                break


def main():
    data = {f: read(n) for f, n in FILES.items()}
    locale.setlocale(locale.LC_ALL, "")
    os.environ.setdefault("ESCDELAY", "25")
    try:
        curses.wrapper(ui, data)
    except KeyboardInterrupt:
        print("Abgebrochen, nicht gespeicherte Änderungen verworfen.")


def legal():
    """Fragt alle Angaben für legal/config.json ab (z = zurück, Enter = behalten)."""
    import json, re
    from pathlib import Path
    d = Path(__file__).resolve().parent / "legal"
    keys = list(dict.fromkeys(k for f in sorted(d.glob("*.html"))
                for k in re.findall(r"<mark>BITTE AUSFÜLLEN: (.*?)</mark>", f.read_text("utf-8"))))
    c = d / "config.json"
    cfg = json.loads(c.read_text("utf-8")) if c.exists() else {}
    i = 0
    while i < len(keys):
        v = input(f"[{i+1}/{len(keys)}] {keys[i]} [{cfg.get(keys[i], '')}] (z=zurück): ").strip()
        if v == "z":
            i = max(0, i - 1)
            continue
        if v:
            cfg[keys[i]] = v
        c.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), "utf-8")
        i += 1


def clone_allow():
    """Alter Server: Token erzeugen, mit dem ein neuer Server alles kopieren darf."""
    import os, secrets
    from pathlib import Path
    f = Path(__file__).resolve().parent / "clone.token"
    f.touch(mode=0o600)
    f.write_text(secrets.token_urlsafe(32), "utf-8")
    if hasattr(os, "chown"):
        os.chown(f, f.parent.stat().st_uid, f.parent.stat().st_gid)
    print("Token:", f.read_text("utf-8"), "\nNach dem Umzug die Datei clone.token löschen.")


def clone():
    """Neuer Server: alle Projekte vom alten holen. Vorhandene bleiben unverändert."""
    import io, urllib.request, zipfile
    from pathlib import Path
    url = input("URL des alten Servers (Enter = nicht klonen): ").strip().rstrip("/")
    if not url:
        return
    token = input("Token vom alten Server: ").strip()
    d = Path(__file__).resolve().parent / "projects"
    try:
        req = urllib.request.Request(url + "/api/clone", headers={"X-Clone-Token": token})
        with urllib.request.urlopen(req, timeout=300) as r:
            z = zipfile.ZipFile(io.BytesIO(r.read()))
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        print("Klonen fehlgeschlagen:", e)
        return
    d.mkdir(exist_ok=True)
    old = {p.name for p in d.iterdir()}
    names = [n for n in z.namelist() if n.split("/")[0] not in old]
    z.extractall(d, names)
    print(len({n.split("/")[0] for n in names}), "Projekte kopiert.")


if __name__ == "__main__":
    import sys
    if "--klon-freigeben" in sys.argv:
        sys.exit(clone_allow())
    main()
    clone()
    if input("Rechtliche Angaben ausfüllen? [j/N] ").lower() == "j":
        legal()
