#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
matrix.py – OPTIONALE Matrix-Anbindung für PRESENTER (nur Python-Standardbibliothek).

PRESENTER ist hier kein Matrix-Server, sondern ein Matrix-CLIENT (Client-Server-API) mit zwei Bot-Konten auf DEINEM Homeserver:

  Change-information  legt pro Präsentation einen Raum an, lädt dort alle Beteiligten ein (Ersteller + Eingeladene, sofern sie in
                      Wake eine Matrix-Adresse für PRESENTER freigegeben haben) und meldet jede gespeicherte Änderung:
                      "@name:domain.top hat Sachen geändert! <Link zum Editor> [Changelogeintrag]"
  Update              meldet neue Versionen von PRESENTER (Text steht in UPDATES.md) in einem eigenen Update-Raum.

Alles wird in matrix.config eingestellt (neben praesi.py). Ist "enabled" dort false oder fehlt die Datei, passiert nichts.
Alle Matrix-Aufrufe laufen in einem Hintergrund-Thread: ein langsamer oder abgestürzter Matrix-Server bremst PRESENTER nie.

Dateien, die dieses Modul anlegt:
  matrix_state.json   Wake-Kennung -> Matrix-Adresse, Raum je Präsentation, Update-Raum, zuletzt gemeldetes Update
Einhängepunkte in praesi.py: MX.bind/load/start, MX.set_mxid (Wake-Login), MX.project_created, MX.members_changed,
MX.changed (Speichern), MX.project_deleted.
"""
import html, json, os, queue, re, secrets, ssl, sys, threading, time
import urllib.error, urllib.parse, urllib.request
from pathlib import Path

CONFIG_NAME = "matrix.config"
STATE_NAME = "matrix_state.json"
API = "/_matrix/client/v3"
MXID_RE = re.compile(r"^@[^\s:@]{1,200}:[A-Za-z0-9.\-]{1,200}(:\d{1,5})?$")

DEFAULTS = {
    "enabled": False,
    "homeserver": "",
    "verify_tls": True,
    "ca_file": "",
    "use_proxy": False,
    "site_url": "",
    "request_delay_ms": 250,
    "sync_on_start": True,
    "accounts": {
        "change_information": {"user_id": "", "password": "", "access_token": ""},
        "update": {"user_id": "", "password": "", "access_token": ""},
    },
    "rooms": {
        "create_empty": True,
        "name": "PRESENTER: {project}",
        "topic": "Änderungen an der Präsentation „{project}“ – Editor: {link}",
        "room_version": "10",
        "history_visibility": "shared",
        "kick_removed_editors": True,
        "on_delete": "notify",
    },
    "invite": {
        "owner": True,
        "editors": True,
        "admins": False,
        "update_user": True,
        "always": [],
        "only_servers": [],
    },
    "power_levels": {
        "manage": "new_only",
        "roles": {"owner": 100, "editor": 50, "admin": 100, "update_user": 0, "everyone_else": 0},
        "users": {},
        "permissions": {
            "write_messages": 0,
            "invite": 50,
            "kick": 100,
            "ban": 100,
            "delete_messages": 50,
            "change_room_name": 100,
            "change_room_topic": 100,
            "change_room_avatar": 100,
            "change_permissions": 100,
            "other_room_settings": 100,
        },
    },
    "messages": {
        "msgtype": "m.text",
        "room_created": "Hier meldet PRESENTER Änderungen an der Präsentation „{project}“. Editor: {link}",
        "change": "{who} hat Sachen geändert! {link} [{note}]",
        "project_deleted": "Die Präsentation „{project}“ wurde gelöscht.",
        "max_note_length": 200,
        "changes_if_no_note": 3,
        "joined": "Hallo {who}, du bist jetzt im Raum der Präsentation „{project}“: {link}",
        "ping_on_change": True,
    },
    "updates": {
        "enabled": True,
        "file": "UPDATES.md",
        "announce_on_first_run": True,
        "room_id": "",
        "room_name": "PRESENTER Updates",
        "invite_everyone": True,
        "users_can_write": False,
        "post_in_project_rooms": False,
        "message": "PRESENTER-Update: {title}\n{notes}",
    },
}

# Standardrechte, die ein Raum von Matrix aus mitbringt – beim Anlegen überschreiben wir "events" komplett, deshalb hier wieder gesetzt
BASE_EVENTS = {"m.room.name": 50, "m.room.power_levels": 100, "m.room.history_visibility": 100, "m.room.canonical_alias": 50,
               "m.room.avatar": 50, "m.room.tombstone": 100, "m.room.server_acl": 100, "m.room.encryption": 100}
# Bezeichnung in matrix.config -> Schlüssel im m.room.power_levels-Ereignis
PERM_TOP = {"write_messages": "events_default", "invite": "invite", "kick": "kick", "ban": "ban",
            "delete_messages": "redact", "other_room_settings": "state_default"}
PERM_EVENT = {"change_room_name": "m.room.name", "change_room_topic": "m.room.topic",
              "change_room_avatar": "m.room.avatar", "change_permissions": "m.room.power_levels"}


def _esc(s):
    return html.escape("" if s is None else str(s), quote=True)


def _q(s):
    return urllib.parse.quote(str(s), safe="")


def _write_json(path, obj):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _merge(default, user, path, warns):
    """Standardwerte + Einstellungen aus der Datei. Unbekannte Schlüssel (meist Tippfehler) werden gemeldet."""
    if not isinstance(default, dict) or not isinstance(user, dict):
        return user if user is not None else default
    out = json.loads(json.dumps(default))
    free = path in ("power_levels.users",)       # hier sind beliebige Schlüssel (Matrix-Adressen) erlaubt
    for k, v in user.items():
        if k not in default and not free:
            warns.append(f"matrix.config: unbekannter Eintrag „{path + '.' if path else ''}{k}“ wird ignoriert")
            continue
        out[k] = _merge(default.get(k), v, f"{path + '.' if path else ''}{k}", warns) if k in default else v
    return out


def _strip_comments(text):
    """Entfernt # …-Kommentare (am Zeilenanfang oder hinter Werten). Innerhalb von "…" bleibt # unverändert."""
    out = []
    for line in text.splitlines():
        buf, in_str, esc_next = [], False, False
        for ch in line:
            if in_str:
                buf.append(ch)
                if esc_next:
                    esc_next = False
                elif ch == "\\":
                    esc_next = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
                buf.append(ch)
            elif ch == "#":
                break
            else:
                buf.append(ch)
        out.append("".join(buf))
    return "\n".join(out)


def _level(v, d):
    try:
        return max(0, min(100, int(v)))
    except (TypeError, ValueError):
        return d


def _render(tpl, vals, htmls=None):
    """Vorlage mit {platzhaltern} -> (Klartext, HTML). htmls: fertige HTML-Stücke für einzelne Platzhalter."""
    htmls, plain, hh, pos = htmls or {}, [], [], 0
    tpl = str(tpl)
    for m in re.finditer(r"\{(\w+)\}", tpl):
        part = tpl[pos:m.start()]
        plain.append(part)
        hh.append(_esc(part).replace("\n", "<br>"))
        key = m.group(1)
        if key in vals:
            plain.append(str(vals[key]))
            hh.append(htmls[key] if key in htmls else _esc(vals[key]).replace("\n", "<br>"))
        else:
            plain.append(m.group(0))
            hh.append(_esc(m.group(0)))
        pos = m.end()
    part = tpl[pos:]
    plain.append(part)
    hh.append(_esc(part).replace("\n", "<br>"))
    return "".join(plain), "".join(hh)


def _notes_html(text):
    """Sehr kleines Markdown für UPDATES.md: Zeilen mit "- " werden zur Liste."""
    out, in_list = [], False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(("- ", "* ")):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_esc(s[2:])}</li>")
        else:
            if in_list:
                out.append("</ul>")
                in_list = False
            if s:
                out.append(f"<p>{_esc(s)}</p>")
    if in_list:
        out.append("</ul>")
    return "".join(out)


PING_SECONDS = 60


class MxError(Exception):
    def __init__(self, status, errcode="", msg="", retry_ms=None):
        super().__init__(f"{status} {errcode} {msg}".strip())
        self.status, self.errcode, self.msg, self.retry_ms = status, errcode, msg, retry_ms


class MxClient:
    """Ein Matrix-Konto (Bot): meldet sich beim ersten Aufruf an und erneuert den Token bei Bedarf selbst."""

    def __init__(self, mx, label, acc):
        self.mx, self.label, self.acc = mx, label, acc
        self.token = str(acc.get("access_token") or "")
        self.user_id = str(acc.get("user_id") or "")
        self.lock = threading.Lock()

    def _raw(self, method, path, body=None, auth=True):
        headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "praesi-matrix/1.0"}
        if auth:
            headers["Authorization"] = "Bearer " + self.token
        req = urllib.request.Request(self.mx.base_url + API + path, headers=headers, method=method,
                                     data=None if body is None else json.dumps(body).encode("utf-8"))
        try:
            with self.mx.opener.open(req, timeout=20) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            try:
                j = json.loads(e.read())
            except Exception:
                j = {}
            raise MxError(e.code, j.get("errcode", ""), j.get("error", ""), j.get("retry_after_ms"))
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise MxError(0, "NETWORK", str(getattr(e, "reason", e)))
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            raise MxError(0, "BAD_RESPONSE", "keine gültige JSON-Antwort – stimmt „homeserver“ in matrix.config?")

    def ensure(self):
        """Angemeldet sein (Token vorhanden und gültig) – sonst per Passwort anmelden."""
        with self.lock:
            if self.token:
                if self.user_id.startswith("@") and getattr(self, "_checked", False):
                    return
                try:
                    me = self._raw("GET", "/account/whoami")
                    self.user_id, self._checked = me.get("user_id") or self.user_id, True
                    return
                except MxError as e:
                    if e.errcode != "M_UNKNOWN_TOKEN" or not self.acc.get("password"):
                        raise
                    self.token = ""
            if not self.acc.get("password"):
                raise MxError(0, "NO_LOGIN", f"Konto „{self.label}“: weder password noch access_token in matrix.config")
            ident = self.acc.get("user_id") or ""
            res = self._raw("POST", "/login", {"type": "m.login.password", "identifier": {"type": "m.id.user", "user": ident},
                                               "password": self.acc["password"], "initial_device_display_name": "PRESENTER"}, auth=False)
            self.token, self.user_id, self._checked = res["access_token"], res.get("user_id") or ident, True

    def call(self, method, path, body=None):
        relogin = False
        for _ in range(5):
            self.ensure()
            try:
                return self._raw(method, path, body)
            except MxError as e:
                if e.errcode == "M_UNKNOWN_TOKEN" and self.acc.get("password") and not relogin:
                    relogin, self.token = True, ""
                    continue
                if e.errcode == "M_LIMIT_EXCEEDED":
                    time.sleep(min(30.0, (e.retry_ms or 2000) / 1000.0))
                    continue
                raise
        raise MxError(429, "M_LIMIT_EXCEEDED", "zu viele Anfragen")


class _Off:
    """Platzhalter, falls matrix.py fehlt: alle Aufrufe tun nichts (praesi.py läuft dann ganz normal)."""
    enabled = False

    def __getattr__(self, name):
        return lambda *a, **k: None

    def status_lines(self):
        return []


class Matrix:
    def __init__(self, base):
        self.base = Path(base)
        self.cfg_file, self.state_file = self.base / CONFIG_NAME, self.base / STATE_NAME
        self.cfg, self.enabled, self.warnings = json.loads(json.dumps(DEFAULTS)), False, []
        self.lock = threading.RLock()
        self.q, self.pending, self.worker = queue.Queue(), set(), None
        self.state = {"ids": {}, "rooms": {}, "update_room": "", "update_invited": [], "announced": None}
        self.change = self.upd = None
        self._denied_logged = set()
        self._access_of = lambda name: None
        self._admins = lambda: []
        self._projects = lambda: []
        self._site = lambda: ""

    # ───────── Einrichtung ─────────
    def bind(self, access_of, admins, projects, site):
        """access_of(name) -> {"owner","editors"} oder None; admins() -> ["name@server"]; projects() -> [Namen]; site() -> Adresse."""
        self._access_of, self._admins, self._projects, self._site = access_of, admins, projects, site

    def load(self):
        self.warnings = []
        if not self.cfg_file.exists():
            return
        try:
            text = _strip_comments(self.cfg_file.read_text("utf-8"))
            data = json.loads(text) if text.strip() else {}
        except ValueError as e:
            self.warnings.append(f"matrix.config ist kein gültiges JSON ({e}) – Matrix bleibt aus. Kommentare beginnen mit #.")
            return
        except OSError as e:
            self.warnings.append(f"matrix.config nicht lesbar ({e}) – Matrix bleibt aus.")
            return
        self.cfg = _merge(DEFAULTS, data if isinstance(data, dict) else {}, "", self.warnings)
        c = self.cfg
        c["homeserver"] = str(c["homeserver"] or "").strip().rstrip("/")
        self.base_url = c["homeserver"]
        if not c["enabled"]:
            return
        ch = c["accounts"]["change_information"]
        if not re.match(r"^https?://", self.base_url):
            self.warnings.append("matrix.config: „homeserver“ fehlt oder beginnt nicht mit https:// (oder http://) – Matrix bleibt aus.")
        elif not (ch.get("password") or ch.get("access_token")) or not ch.get("user_id"):
            self.warnings.append("matrix.config: Konto „change_information“ braucht user_id und password (oder access_token) – Matrix bleibt aus.")
        else:
            self.enabled = True
        if self.enabled:
            handlers = [] if c["use_proxy"] else [urllib.request.ProxyHandler({})]
            if self.base_url.startswith("https://"):
                ctx = ssl.create_default_context(cafile=c["ca_file"] or None) if c["verify_tls"] else ssl._create_unverified_context()
                handlers.append(urllib.request.HTTPSHandler(context=ctx))
            self.opener = urllib.request.build_opener(*handlers)
            self.change = MxClient(self, "Change-information", ch)
            up = c["accounts"]["update"]
            if (up.get("password") or up.get("access_token")) and up.get("user_id"):
                self.upd = MxClient(self, "Update", up)
            elif c["updates"]["enabled"] or c["invite"]["update_user"]:
                self.warnings.append("matrix.config: Konto „update“ ist nicht ausgefüllt – es gibt keine Update-Meldungen.")
            try:
                if self.state_file.exists():
                    self.state.update(json.loads(self.state_file.read_text("utf-8")))
            except (OSError, ValueError):
                self.warnings.append("matrix_state.json nicht lesbar – wird neu aufgebaut.")
            for k in ("ids", "rooms", "known"):
                if not isinstance(self.state.get(k), dict):
                    self.state[k] = {}
            for ident, v in self.state["ids"].items():
                if v.get("mxid"):
                    self.state["known"][v["mxid"]] = ident

    def start(self):
        if not self.enabled or self.worker:
            return
        self.worker = threading.Thread(target=self._run, daemon=True, name="matrix")
        self.worker.start()
        self.submit(self._startup, key="startup")
        threading.Thread(target=self._ping_loop, daemon=True, name="matrix-ping").start()

    def status_lines(self):
        out = ["  ! " + w for w in self.warnings]
        if self.enabled:
            n = len(self.state["ids"])
            out.insert(0, f"  Matrix:        an – {self.cfg['homeserver']}  (Change-information"
                          + (", Update" if self.upd else "") + f"; {n} bekannte Matrix-Adresse{'n' if n != 1 else ''})")
        return out

    # ───────── Hintergrund-Arbeiter ─────────
    def log(self, msg, err=True):
        print(("  ! Matrix: " if err else "  Matrix: ") + msg, file=sys.stderr if err else sys.stdout)

    def submit(self, fn, key=None):
        if not self.enabled:
            return
        with self.lock:
            if key is not None:
                if key in self.pending:
                    return
                self.pending.add(key)
        self.q.put((key, fn))

    def _run(self):
        delay = max(0, int(self.cfg.get("request_delay_ms") or 0)) / 1000.0
        while True:
            key, fn = self.q.get()
            with self.lock:
                self.pending.discard(key)
            try:
                fn()
            except MxError as e:
                self.log(f"{getattr(fn, '__name__', 'Auftrag')}: {e}")
            except Exception as e:      # nie den Arbeiter beenden
                self.log(f"{getattr(fn, '__name__', 'Auftrag')}: {type(e).__name__}: {e}")
            time.sleep(delay)

    def _save(self):
        with self.lock:
            try:
                _write_json(self.state_file, self.state)
            except OSError as e:
                self.log(f"matrix_state.json konnte nicht gespeichert werden: {e}")

    # ───────── Hilfen ─────────
    def site(self, given=""):
        return (self.cfg["site_url"] or given or self._site() or "").rstrip("/")

    def link(self, name, given=""):
        s = self.site(given)
        return f"{s}/editor?p={_q(name)}" if s else f"/editor?p={_q(name)}"

    def mxid_of(self, ident):
        return (self.state["ids"].get(str(ident or "").lower()) or {}).get("mxid", "")

    def _server_ok(self, mxid):
        only = [str(s).strip().lower() for s in self.cfg["invite"]["only_servers"] if str(s).strip()]
        server = mxid.split(":", 1)[1].lower()
        return not only or server in only or server.split(":")[0] in only

    def _members(self, name):
        """Matrix-Adresse -> Powerlevel für alle, die in den Raum eingeladen werden sollen."""
        a = self._access_of(name)
        if a is None:
            return None
        inv, roles = self.cfg["invite"], self.cfg["power_levels"]["roles"]
        out = {}

        def add(ident, level):
            mx = self.mxid_of(ident)
            if mx and self._server_ok(mx):
                out[mx] = max(out.get(mx, 0), level)
        if inv["owner"] and a.get("owner"):
            add(a["owner"], _level(roles["owner"], 100))
        if inv["editors"]:
            for e in a.get("editors") or []:
                add(e, _level(roles["editor"], 50))
        if inv["admins"]:
            for e in self._admins():
                add(e, _level(roles["admin"], 100))
        for mx in inv["always"]:
            if MXID_RE.match(str(mx)):
                out.setdefault(str(mx), _level(roles["everyone_else"], 0))
        return out

    def _lost_access(self, name, mxid):
        """True nur, wenn bekannt ist, wem die Adresse gehört, und diese Person die Adresse nicht mehr braucht.
        Eine gerade unbekannte Matrix-Adresse (Wake hat sie nicht geliefert) ist KEIN Grund zum Entfernen."""
        ident = self.state.get("known", {}).get(mxid)
        a = self._access_of(name)
        if not ident or a is None:
            return False
        allowed = {a.get("owner"), *(a.get("editors") or [])}
        if self.cfg["invite"]["admins"]:
            allowed.update(self._admins())
        if ident not in allowed:
            return True                                  # aus der Präsentation entfernt
        return self.mxid_of(ident) not in ("", mxid)     # Person hat inzwischen eine andere Adresse

    def _power_content(self, cur, members, creating):
        """Gewünschtes m.room.power_levels. cur = bisheriger Stand (oder None beim Anlegen)."""
        pc, roles = self.cfg["power_levels"], self.cfg["power_levels"]["roles"]
        mode = pc["manage"]
        pl = json.loads(json.dumps(cur or {}))
        set_perms = creating or mode == "always"
        if set_perms:
            perm = pc["permissions"]
            ev = dict(BASE_EVENTS if creating else (pl.get("events") or {}))
            for k, target in PERM_TOP.items():
                pl[target] = _level(perm.get(k), DEFAULTS["power_levels"]["permissions"][k])
            for k, target in PERM_EVENT.items():
                ev[target] = _level(perm.get(k), DEFAULTS["power_levels"]["permissions"][k])
            pl["events"] = ev
        if creating:
            pl.setdefault("notifications", {"room": 50})
        pl["users_default"] = _level(roles["everyone_else"], 0) if (creating or mode == "always") else pl.get("users_default", 0)
        users = dict(pl.get("users") or {})
        want = dict(members)
        if self.upd and self.cfg["invite"]["update_user"] and self.upd.user_id:
            want[self.upd.user_id] = _level(roles["update_user"], 0)
        for mx, lv in (pc["users"] or {}).items():
            if MXID_RE.match(str(mx)):
                want[str(mx)] = _level(lv, 0)
        me = self.change.user_id
        try:
            v12 = int(str(self.cfg["rooms"]["room_version"]).strip()) >= 12
        except ValueError:
            v12 = False
        if me and not v12:
            want[me] = 100              # Ersteller (ab Raumversion 12 hat er automatisch unbegrenzte Rechte und darf hier nicht stehen)
        for mx, lv in want.items():
            have = users.get(mx)
            if have is None:
                users[mx] = lv
            elif mode == "always" and have != lv and mx != me and have < 100:   # Konten mit 100 kann der Bot nicht herabstufen
                users[mx] = lv
        if v12:
            users.pop(me, None)
        pl["users"] = users
        return pl

    # ───────── Aufträge ─────────
    def _startup(self):
        try:
            self.change.ensure()
            self.log(f"angemeldet als {self.change.user_id}", err=False)
        except MxError as e:
            self.log(f"Anmeldung von Change-information fehlgeschlagen: {e}")
            return
        if self.upd:
            try:
                self.upd.ensure()
                self.log(f"angemeldet als {self.upd.user_id}", err=False)
            except MxError as e:
                self.log(f"Anmeldung von Update fehlgeschlagen: {e}")
                self.upd = None
        if self.cfg["sync_on_start"]:
            for name in self._projects():
                self.submit(lambda n=name: self._sync(n), key=("sync", name))
        self.submit(self._announce_updates, key="updates")

    def _create_room(self, name, members):
        c = self.cfg
        self.change.ensure()
        vals = {"project": name, "link": self.link(name)}
        invite = list(members)
        if self.upd and c["invite"]["update_user"] and self.upd.user_id:
            invite.append(self.upd.user_id)
        body = {"name": _render(c["rooms"]["name"], vals)[0], "topic": _render(c["rooms"]["topic"], vals)[0],
                "preset": "private_chat", "visibility": "private",
                "invite": [m for m in dict.fromkeys(invite) if m != self.change.user_id],
                "initial_state": [{"type": "m.room.history_visibility", "state_key": "",
                                   "content": {"history_visibility": c["rooms"]["history_visibility"]}}],
                "power_level_content_override": self._power_content(None, members, creating=True)}
        if str(c["rooms"]["room_version"]).strip():
            body["room_version"] = str(c["rooms"]["room_version"]).strip()
        rid = self.change.call("POST", "/createRoom", body)["room_id"]
        with self.lock:
            self.state["rooms"][name] = {"room_id": rid, "invited": sorted(body["invite"]), "update_joined": False}
        self._save()
        self.log(f"Raum für „{name}“ angelegt ({rid})", err=False)
        return rid

    def _update_join(self, name, rid):
        r = self.state["rooms"].get(name) or {}
        if not (self.upd and self.cfg["invite"]["update_user"]) or r.get("update_joined"):
            return
        try:
            self.upd.call("POST", f"/join/{_q(rid)}", {})
            r["update_joined"] = True
            self._save()
        except MxError as e:
            self.log(f"Update konnte dem Raum von „{name}“ nicht beitreten: {e}")

    def _sync(self, name):
        """Raum anlegen (falls nötig), Beteiligte einladen/entfernen, Powerlevel setzen."""
        members = self._members(name)
        if members is None:                      # Präsentation gibt es nicht mehr
            return
        room = self.state["rooms"].get(name)
        if not room:
            if not members and not self.cfg["rooms"]["create_empty"]:
                return
            rid = self._create_room(name, members)
            text, h = _render(self.cfg["messages"]["room_created"], {"project": name, "link": self.link(name)},
                              {"link": self._a(self.link(name))})
            self._send(self.change, rid, text, h)
            self._update_join(name, rid)
            return
        rid = room["room_id"]
        invited = set(room.get("invited") or [])
        bots = {x.user_id for x in (self.change, self.upd) if x and x.user_id}
        keep = set(members) | {m for m in (self.cfg["power_levels"]["users"] or {})} | bots
        if self.upd and self.cfg["invite"]["update_user"] and self.upd.user_id:
            keep.add(self.upd.user_id)
        targets = list(members)
        if self.upd and self.cfg["invite"]["update_user"] and self.upd.user_id:
            targets.append(self.upd.user_id)
        try:
            res = self.change.call("GET", f"/rooms/{_q(rid)}/members")
            now = {e["state_key"]: (e["content"].get("membership"), e.get("sender")) for e in res.get("chunk", [])}
        except MxError as e:
            self.log(f"Mitglieder von „{name}“ nicht lesbar: {e}")
            now = None
        for mx in targets:
            if now is None:
                if mx in invited:
                    continue
            else:
                state, by = now.get(mx, (None, None))
                if state in ("join", "invite"):
                    invited.add(mx)
                    continue
                if state == "ban" or (state == "leave" and by != self.change.user_id):
                    continue                 # selbst gegangen oder von einem Menschen entfernt: nicht nerven
            try:
                self.change.call("POST", f"/rooms/{_q(rid)}/invite", {"user_id": mx})
            except MxError as e:
                if not (e.errcode == "M_FORBIDDEN" and re.search(r"already|joined|in the room", e.msg, re.I)):
                    self.log(f"Einladung von {mx} in „{name}“ fehlgeschlagen: {e}")
                    continue
            invited.add(mx)
            if mx in room.get("pinged", []):
                room["pinged"].remove(mx)    # neu eingeladen -> nach dem Beitritt wieder begrüßen
        if self.cfg["rooms"]["kick_removed_editors"]:
            for mx in sorted(invited - keep):
                if not self._lost_access(name, mx):
                    continue
                try:
                    self.change.call("POST", f"/rooms/{_q(rid)}/kick", {"user_id": mx, "reason": "Kein Zugriff mehr auf die Präsentation"})
                except MxError as e:
                    if e.errcode != "M_FORBIDDEN" and e.errcode != "M_NOT_FOUND":
                        self.log(f"{mx} konnte nicht aus „{name}“ entfernt werden: {e}")
                        continue
                invited.discard(mx)
                if mx in room.get("pinged", []):
                    room["pinged"].remove(mx)
        room["invited"] = sorted(invited)
        self._save()
        self._update_join(name, rid)
        try:
            cur = self.change.call("GET", f"/rooms/{_q(rid)}/state/m.room.power_levels")
            new = self._power_content(cur, members, creating=False)
            if new != cur:
                self.change.call("PUT", f"/rooms/{_q(rid)}/state/m.room.power_levels", new)
        except MxError as e:
            if e.errcode in ("M_NOT_FOUND", "M_FORBIDDEN") and e.status in (403, 404) and "power" not in e.msg.lower():
                self._room_lost(name)      # Raum weg oder Bot nicht mehr drin
            else:
                self.log(f"Powerlevel in „{name}“ nicht gesetzt: {e}")

    def _unpinged(self, name):
        room = self.state["rooms"].get(name) or {}
        return set(self._members(name) or {}) - set(room.get("pinged") or [])

    def _ping_loop(self):
        while True:
            time.sleep(PING_SECONDS)
            try:
                for name in list(self.state["rooms"]):
                    if self._unpinged(name):
                        self.submit(lambda n=name: self._ping_joined(n), key=("ping", name))
            except Exception as e:
                self.log(f"Ping-Prüfung: {type(e).__name__}: {e}")

    def _ping_joined(self, name):
        """Wer die Einladung angenommen hat, wird einmal mit echter Erwähnung begrüßt."""
        open_, room = self._unpinged(name), self.state["rooms"].get(name)
        if not room or not open_:
            return
        joined = self.change.call("GET", f"/rooms/{_q(room['room_id'])}/joined_members").get("joined", {})
        ready = sorted(open_ & set(joined))
        if not ready:
            return
        link = self.link(name)
        plain, htm = _render(self.cfg["messages"]["joined"],
                             {"who": ", ".join(ready), "project": name, "link": link},
                             {"who": ", ".join(self._pill(m) for m in ready), "link": self._a(link)})
        self._send(self.change, room["room_id"], plain, htm, ready)
        room["pinged"] = sorted(set(room.get("pinged") or []) | set(ready))
        self._save()

    @staticmethod
    def _pill(mxid):
        return f'<a href="https://matrix.to/#/{_esc(mxid)}">{_esc(mxid)}</a>'

    def _room_lost(self, name):
        with self.lock:
            self.state["rooms"].pop(name, None)
        self._save()
        self.log(f"Raum von „{name}“ ist nicht mehr erreichbar – wird beim nächsten Abgleich neu angelegt.")

    @staticmethod
    def _a(url):
        return f'<a href="{_esc(url)}">{_esc(url)}</a>'

    def _send(self, client, rid, plain, htm, mentions=()):
        content = {"msgtype": self.cfg["messages"]["msgtype"] if self.cfg["messages"]["msgtype"] in ("m.text", "m.notice") else "m.text",
                   "body": plain, "format": "org.matrix.custom.html", "formatted_body": htm,
                   "m.mentions": {"user_ids": list(mentions)} if mentions else {}}
        client.call("PUT", f"/rooms/{_q(rid)}/send/m.room.message/{secrets.token_hex(10)}", content)

    def _post_project(self, name, plain, htm, mentions=()):
        """Nachricht in den Raum der Präsentation; legt ihn bei Bedarf an und versucht es einmal neu, wenn er verschwunden ist."""
        for attempt in (1, 2):
            if name not in self.state["rooms"]:
                self._sync(name)
            room = self.state["rooms"].get(name)
            if not room:
                return
            try:
                self._send(self.change, room["room_id"], plain, htm, mentions)
                return
            except MxError as e:
                if attempt == 1 and e.status in (403, 404):
                    self._room_lost(name)
                    continue
                raise

    # ───────── Aktivität (Aufrufe, Likes, Gemerkt) in einem angepinnten Thread ─────────
    def activity(self, name, text):
        if not self.enabled or self.q.qsize() > 200:     # bei Ansturm lieber auslassen als alles stauen
            return
        self.submit(lambda: self._thread_post(name, text))

    def _event(self, rid, content):
        r = self.change.call("PUT", f"/rooms/{_q(rid)}/send/m.room.message/{secrets.token_hex(10)}", content)
        return (r or {}).get("event_id", "")

    def _thread_post(self, name, text):
        for attempt in (1, 2):
            if name not in self.state["rooms"]:
                self._sync(name)
            room = self.state["rooms"].get(name)
            if not room:
                return
            rid = room["room_id"]
            try:
                t = self.state.setdefault("threads", {}).get(name)
                if not t or t.get("room_id") != rid:
                    root = self._event(rid, {"msgtype": "m.notice", "body": "Aktivität: Aufrufe, Likes und Gemerkt"})
                    t = self.state["threads"][name] = {"room_id": rid, "event_id": root}
                    self._save()
                    self._pin(rid, root)
                eid = t["event_id"]
                self._event(rid, {"msgtype": "m.notice", "body": text, "m.relates_to": {
                    "rel_type": "m.thread", "event_id": eid, "is_falling_back": True, "m.in_reply_to": {"event_id": eid}}})
                return
            except MxError as e:
                if attempt == 1 and e.status in (403, 404):
                    self._room_lost(name)
                    continue
                raise

    def _pin(self, rid, eid):
        url = f"/rooms/{_q(rid)}/state/m.room.pinned_events"
        try:
            try:
                pinned = (self.change.call("GET", url) or {}).get("pinned", [])
            except MxError as e:
                if e.status != 404:
                    raise
                pinned = []
            self.change.call("PUT", url, {"pinned": pinned + [eid]})
        except MxError as e:
            self.log(f"Anpinnen nicht möglich: {e}")

    # ───────── Aufrufe aus praesi.py ─────────
    def set_mxid(self, ident, mxid, why=None):
        """Nach dem Wake-Login: Matrix-Adresse des Nutzers merken (None = nicht freigegeben/leer -> vergessen)."""
        if not self.enabled:
            return
        ident = str(ident or "").lower()
        mxid = str(mxid or "").strip()
        if mxid and not MXID_RE.match(mxid):
            mxid = ""
            why = "ungültig"
        with self.lock:
            old = (self.state["ids"].get(ident) or {}).get("mxid", "")
            if mxid:
                self.state["ids"][ident] = {"mxid": mxid, "ts": int(time.time())}
                self.state.setdefault("known", {})[mxid] = ident
            else:
                self.state["ids"].pop(ident, None)
        if not mxid and why and ident not in self._denied_logged:
            self._denied_logged.add(ident)
            self.log(f"{ident}: keine Matrix-Adresse ({'in Wake nicht für PRESENTER freigegeben' if why == 'denied' else 'in Wake nicht ausgefüllt' if why == 'empty' else why})", err=False)
        if not mxid and not old:
            return
        if mxid:
            self.log(f"{ident} ist {mxid}", err=False)
        self._save()
        for name in self._projects():
            a = self._access_of(name) or {}
            if ident == a.get("owner") or ident in (a.get("editors") or []) or (self.cfg["invite"]["admins"] and ident in self._admins()):
                self.submit(lambda n=name: self._sync(n), key=("sync", name))
        if mxid:
            self.submit(lambda m=mxid: self._invite_update_room(m), key=("upinv", mxid))

    def project_created(self, name):
        self.submit(lambda: self._sync(name), key=("sync", name))

    def members_changed(self, name):
        self.submit(lambda: self._sync(name), key=("sync", name))

    def changed(self, name, ident, entry, site=""):
        """Nach jedem gespeicherten Verlaufseintrag (entry aus history_commit)."""
        if not self.enabled or not isinstance(entry, dict):
            return
        m = self.cfg["messages"]
        note = " ".join(str(entry.get("note") or "").split())[:max(0, int(m["max_note_length"]))]
        if not note:
            n = max(0, int(m["changes_if_no_note"]))
            note = "; ".join(str(c) for c in (entry.get("changes") or [])[:n]) or "ohne Notiz"
        mx = self.mxid_of(ident)
        who = mx or str(ident or "unbekannt")
        link = self.link(name, site)
        vals = {"who": who, "link": link, "note": note, "project": name}
        pill = f'<a href="https://matrix.to/#/{_esc(mx)}">{_esc(mx)}</a>' if mx else _esc(who)
        plain, htm = _render(m["change"], vals, {"who": pill, "link": self._a(link)})
        ping = sorted(set(self._members(name) or {}) - {mx}) if m["ping_on_change"] else []
        self.submit(lambda: self._post_project(name, plain, htm, ping))

    def project_deleted(self, name):
        if not self.enabled:
            return
        def job():
            with self.lock:
                room = self.state["rooms"].pop(name, None)
            self._save()
            mode = self.cfg["rooms"]["on_delete"]
            if not room or mode == "nothing":
                return
            plain, htm = _render(self.cfg["messages"]["project_deleted"], {"project": name})
            rid = room["room_id"]
            try:
                self._send(self.change, rid, plain, htm)
                if mode == "leave":
                    self.change.call("POST", f"/rooms/{_q(rid)}/leave", {})
                    self.change.call("POST", f"/rooms/{_q(rid)}/forget", {})
            except MxError as e:
                self.log(f"Abschied aus Raum von „{name}“ fehlgeschlagen: {e}")
        self.submit(job)

    # ───────── Update-Meldungen (Konto "Update") ─────────
    def _read_updates(self):
        """UPDATES.md -> [(Überschrift, Text)], neueste zuerst. Jede Überschrift "## …" ist ein Update."""
        f = Path(self.cfg["updates"]["file"])
        f = f if f.is_absolute() else self.base / f
        try:
            lines = f.read_text("utf-8").splitlines()
        except OSError:
            return []
        out, head, body = [], None, []
        for line in lines:
            m = re.match(r"^##\s+(.+?)\s*$", line)
            if m:
                if head is not None:
                    out.append((head, "\n".join(body).strip()))
                head, body = m.group(1), []
            elif head is not None:
                body.append(line)
        if head is not None:
            out.append((head, "\n".join(body).strip()))
        return out

    def _ensure_update_room(self):
        u = self.cfg["updates"]
        rid = u["room_id"] or self.state.get("update_room") or ""
        if rid:
            if u["room_id"] and not self.state.get("update_joined_cfg"):
                try:
                    self.upd.call("POST", f"/join/{_q(rid)}", {})
                    self.state["update_joined_cfg"] = True
                    self._save()
                except MxError as e:
                    self.log(f"Update konnte dem Raum {rid} nicht beitreten: {e}")
            return rid
        self.upd.ensure()
        known = sorted({v["mxid"] for v in self.state["ids"].values() if v.get("mxid") and self._server_ok(v["mxid"])}) if u["invite_everyone"] else []
        body = {"name": u["room_name"], "topic": "Neuigkeiten und Updates von PRESENTER", "preset": "private_chat", "visibility": "private",
                "invite": [m for m in known if m != self.upd.user_id],
                "initial_state": [{"type": "m.room.history_visibility", "state_key": "", "content": {"history_visibility": "shared"}}]}
        ev = dict(BASE_EVENTS)
        pl = {"users": {}, "users_default": 0, "events": ev, "events_default": 0 if u["users_can_write"] else 100,
              "state_default": 100, "invite": 100, "kick": 100, "ban": 100, "redact": 100, "notifications": {"room": 50}}
        if str(self.cfg["rooms"]["room_version"]).strip():
            body["room_version"] = str(self.cfg["rooms"]["room_version"]).strip()
            try:
                if int(body["room_version"]) < 12:
                    pl["users"][self.upd.user_id] = 100
            except ValueError:
                pl["users"][self.upd.user_id] = 100
        else:
            pl["users"][self.upd.user_id] = 100
        body["power_level_content_override"] = pl
        rid = self.upd.call("POST", "/createRoom", body)["room_id"]
        with self.lock:
            self.state["update_room"], self.state["update_invited"] = rid, list(body["invite"])
        self._save()
        self.log(f"Update-Raum angelegt ({rid})", err=False)
        return rid

    def _invite_update_room(self, mxid):
        u = self.cfg["updates"]
        if not (self.upd and u["enabled"] and u["invite_everyone"] and self._server_ok(mxid)):
            return
        rid = self.state.get("update_room") or ""
        if not rid or mxid in self.state.get("update_invited", []) or mxid == self.upd.user_id:
            return
        try:
            self.upd.call("POST", f"/rooms/{_q(rid)}/invite", {"user_id": mxid})
        except MxError as e:
            if not (e.errcode == "M_FORBIDDEN" and re.search(r"already|joined|in the room", e.msg, re.I)):
                self.log(f"Update-Raum: Einladung von {mxid} fehlgeschlagen: {e}")
                return
        with self.lock:
            self.state["update_invited"] = sorted(set(self.state.get("update_invited", [])) | {mxid})
        self._save()

    def _announce_updates(self):
        u = self.cfg["updates"]
        if not (self.upd and u["enabled"]):
            return
        sections = self._read_updates()
        if not sections:
            return
        last, heads = self.state.get("announced"), [h for h, _ in sections]
        if last is None:
            todo = sections[:1] if u["announce_on_first_run"] else []
        elif last in heads:
            todo = sections[:heads.index(last)]
        else:
            todo = sections[:1]
        if not todo:
            if last != heads[0]:
                self.state["announced"] = heads[0]
                self._save()
            return
        todo = list(reversed(todo))[-5:]            # höchstens die 5 neuesten, ältestes zuerst
        rid = self._ensure_update_room()
        for title, notes in todo:
            plain, htm = _render(u["message"], {"title": title, "notes": notes}, {"notes": _notes_html(notes)})
            htm = htm.replace("<br><ul>", "<ul>").replace("<br><p>", "<p>")
            self._send(self.upd, rid, plain, htm)
            if u["post_in_project_rooms"]:
                for name, room in list(self.state["rooms"].items()):
                    if room.get("update_joined"):
                        try:
                            self._send(self.upd, room["room_id"], plain, htm)
                        except MxError as e:
                            self.log(f"Update-Meldung in „{name}“ fehlgeschlagen: {e}")
        with self.lock:
            self.state["announced"] = heads[0]
        self._save()
        self.log(f"Update „{heads[0]}“ gemeldet", err=False)
        for mx in [v["mxid"] for v in self.state["ids"].values() if v.get("mxid")]:
            self.submit(lambda m=mx: self._invite_update_room(m), key=("upinv", mx))
