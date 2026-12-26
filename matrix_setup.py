#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
matrix_setup.py – geführte Einrichtung von matrix.config für PRESENTER (nur Python-Standardbibliothek).

  python matrix_setup.py                 # alles Punkt für Punkt durchgehen
  python matrix_setup.py --quick         # nur das Nötigste: Server, Konten, Anmeldetest, einschalten
  python matrix_setup.py --only rooms,power    # nur einzelne Abschnitte (server, accounts, rooms, invite, power, messages, updates)
  python matrix_setup.py --file /pfad/matrix.config

Bedienung: Enter = Vorschlag in [eckigen Klammern] übernehmen · "-" = Eintrag leeren · Strg+C = abbrechen (nichts wird geändert).
Eine vorhandene matrix.config wird eingelesen (Neustart des Assistenten ändert also nur, was du änderst) und vor dem
Überschreiben als matrix.config.bak gesichert. Die Datei enthält Zugangsdaten und bekommt deshalb nur Rechte für dich (chmod 600).
"""
import argparse, getpass, json, os, re, shutil, ssl, sys, urllib.error, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    from matrix import DEFAULTS, MXID_RE, _merge, _strip_comments
except Exception as _e:                       # matrix.py muss im selben Ordner liegen
    sys.exit(f"matrix.py nicht gefunden oder nicht ladbar ({_e}). Bitte matrix_setup.py in den PRESENTER-Ordner legen.")

SECTIONS = ["server", "accounts", "rooms", "invite", "power", "messages", "updates"]

# ───────────────────────────── Kommentare in der geschriebenen Datei ─────────────────────────────
HELP = {
    "enabled": "true = Matrix-Anbindung an. false = PRESENTER verhält sich wie vorher.",
    "homeserver": "Adresse des Matrix-Servers, bei dem die Bot-Konten liegen (bei matrix.org: https://matrix-client.matrix.org)",
    "verify_tls": "false nur für Tests mit selbst ausgestelltem Zertifikat",
    "ca_file": "optional: eigenes Zertifikat (.pem) des Homeservers",
    "use_proxy": "true = System-Proxy für Aufrufe an den Homeserver benutzen",
    "site_url": "Adresse von PRESENTER für die Links in den Nachrichten. Leer = automatisch",
    "request_delay_ms": "Pause zwischen Matrix-Aufrufen in Millisekunden (öffentliche Server wie matrix.org haben strenge Rate-Limits)",
    "sync_on_start": "true = beim Start für ALLE vorhandenen Präsentationen Raum/Einladungen/Powerlevel abgleichen",
    "accounts": "Die zwei Bot-Konten. Entweder password ODER access_token (das andere leer).",
    "accounts.change_information": "legt die Räume an und meldet Änderungen",
    "accounts.update": "meldet neue PRESENTER-Versionen (Text aus UPDATES.md)",
    "rooms": "Räume (einer pro Präsentation)",
    "rooms.create_empty": "true = Raum sofort anlegen, auch wenn noch niemand einladbar ist",
    "rooms.name": "Raumname. {project} = Name der Präsentation, {link} = Editor-Link",
    "rooms.topic": "Raumthema (gleiche Platzhalter)",
    "rooms.room_version": "Matrix-Raumversion. 10 läuft überall",
    "rooms.history_visibility": "shared = Neue sehen den früheren Verlauf | invited | joined",
    "rooms.kick_removed_editors": "true = wer von der Präsentation entfernt wird, fliegt auch aus dem Raum",
    "rooms.on_delete": "Präsentation gelöscht: notify = Abschiedsnachricht | leave = Nachricht + Bot verlässt Raum | nothing",
    "invite": "Wer wird eingeladen? Nur wer in Wake die Matrix-Adresse für PRESENTER freigegeben hat.",
    "invite.owner": "Ersteller der Präsentation",
    "invite.editors": "von ihm Eingeladene (name@wake-server)",
    "invite.admins": "alle PRESENTER-Admins (wake.json → admins) in JEDEN Raum",
    "invite.update_user": "das Konto „Update“ in jeden Raum",
    "invite.always": "feste Matrix-Adressen für JEDEN Raum",
    "invite.only_servers": "leer = jeder Matrix-Server. Sonst nur diese (Schutz vor fremden Adressen)",
    "power_levels": "Powerlevel (0–100): wer was darf",
    "power_levels.manage": "new_only = Rechte nur beim Anlegen und für neue Personen | always = bei jedem Abgleich zurücksetzen",
    "power_levels.roles": "Wer bekommt welches Powerlevel?",
    "power_levels.roles.owner": "Ersteller der Präsentation",
    "power_levels.roles.editor": "eingeladene Bearbeiter",
    "power_levels.roles.admin": "PRESENTER-Admins (nur wenn sie im Raum sind)",
    "power_levels.roles.update_user": "das Konto „Update“",
    "power_levels.roles.everyone_else": "alle anderen im Raum",
    "power_levels.users": "einzelne Personen fest festlegen, z. B. {\"@ich:matrix.org\": 100}",
    "power_levels.permissions": "Welches Powerlevel braucht man mindestens, um …",
    "power_levels.permissions.write_messages": "… Nachrichten zu schreiben",
    "power_levels.permissions.invite": "… Leute einzuladen",
    "power_levels.permissions.kick": "… Leute aus dem Raum zu werfen",
    "power_levels.permissions.ban": "… Leute zu sperren",
    "power_levels.permissions.delete_messages": "… fremde Nachrichten zu löschen",
    "power_levels.permissions.change_room_name": "… den Raumnamen zu ändern",
    "power_levels.permissions.change_room_topic": "… das Raumthema zu ändern",
    "power_levels.permissions.change_room_avatar": "… das Raumbild zu ändern",
    "power_levels.permissions.change_permissions": "… diese Rechte selbst zu ändern",
    "power_levels.permissions.other_room_settings": "… alle übrigen Raumeinstellungen zu ändern",
    "messages": "Nachrichten. Platzhalter: {who} Matrix-Adresse · {link} Editor-Link · {note} Changelogeintrag · {project} Name",
    "messages.msgtype": "m.text = normale Nachricht (löst Benachrichtigung aus) | m.notice = Bot-Nachricht (Element meldet nicht)",
    "messages.change": "Text bei jeder Änderung",
    "messages.room_created": "erste Nachricht im neuen Raum",
    "messages.project_deleted": "Nachricht, wenn die Präsentation gelöscht wird",
    "messages.max_note_length": "Changelogeintrag wird danach abgeschnitten",
    "messages.changes_if_no_note": "ohne Changelogeintrag: so viele automatisch erkannte Änderungen nennen (0 = „ohne Notiz“)",
    "updates": "Update-Meldungen (Konto „Update“). Quelle: UPDATES.md, jede Überschrift „## …“ ist ein Update, neueste oben.",
    "updates.enabled": "Update-Meldungen an/aus",
    "updates.file": "Datei mit den Update-Texten",
    "updates.announce_on_first_run": "true = beim allerersten Start das neueste Update melden, false = nur merken",
    "updates.room_id": "leer = Update legt einen eigenen Raum an. Oder die Raum-ID eines bestehenden (\"!abc:matrix.org\")",
    "updates.room_name": "Name des Update-Raums",
    "updates.invite_everyone": "alle bekannten Matrix-Adressen in den Update-Raum einladen",
    "updates.users_can_write": "false = nur das Konto „Update“ darf im Update-Raum schreiben",
    "updates.post_in_project_rooms": "true = Updates zusätzlich in jedem Präsentations-Raum melden",
    "updates.message": "Text der Update-Meldung. {title} = Überschrift, {notes} = Punkte",
}
FLAT_DICTS = {"power_levels.users"}           # werden in einer Zeile geschrieben
FILE_HEADER = """\
# ════════════════════════════════════════════════════════════════════════════════════════════════
#  matrix.config – Matrix-Anbindung von PRESENTER (optional)   |   erzeugt/aktualisiert mit matrix_setup.py
#  Zeilen mit # sind Kommentare. Rest ist JSON. Du kannst die Datei auch von Hand ändern.
#  ACHTUNG: enthält Zugangsdaten – nicht weitergeben.  Änderungen gelten nach einem Neustart von praesi.py.
# ════════════════════════════════════════════════════════════════════════════════════════════════
"""


def emit(obj, path="", ind="  "):
    lines, items = [], list(obj.items())
    for i, (k, v) in enumerate(items):
        p = f"{path}.{k}" if path else k
        for l in textwrap_comment(HELP.get(p, "")):
            lines.append(f"{ind}# {l}")
        comma = "," if i < len(items) - 1 else ""
        if isinstance(v, dict) and v and p not in FLAT_DICTS:
            lines.append(f'{ind}{json.dumps(k)}: {{')
            lines += emit(v, p, ind + "  ")
            lines.append(f"{ind}}}{comma}")
        else:
            lines.append(f"{ind}{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}{comma}")
        if isinstance(v, dict) and p.count(".") == 0 and i < len(items) - 1:
            lines.append("")
    return lines


def textwrap_comment(text, width=100):
    out, cur = [], ""
    for w in str(text).split():
        if cur and len(cur) + 1 + len(w) > width:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        out.append(cur)
    return out


def render(cfg):
    return FILE_HEADER + "{\n" + "\n".join(emit(cfg)) + "\n}\n"


# ───────────────────────────── Eingabe-Helfer ─────────────────────────────
def say(text="", indent=0):
    print(" " * indent + text)


def head(title):
    print("\n" + "─" * 4 + f" {title} " + "─" * max(4, 70 - len(title)))


def _show(v):
    if v == "" or v is None:
        return "leer"
    if isinstance(v, bool):
        return "ja" if v else "nein"
    if isinstance(v, list):
        return ", ".join(map(str, v)) or "leer"
    if isinstance(v, dict):
        return ", ".join(f"{k}={x}" for k, x in v.items()) or "leer"
    return str(v).replace("\n", "\\n")


def ask(text, default="", help=None):
    if help:
        for l in textwrap_comment(help, 90):
            say(l, 2)
    raw = input(f"  {text} [{_show(default)}]: ").strip()
    return raw


def ask_str(text, default="", help=None, validate=None, escapes=False):
    while True:
        raw = ask(text, default.replace("\n", "\\n") if escapes else default, help)
        if raw == "":
            return default
        val = "" if raw == "-" else (raw.replace("\\n", "\n") if escapes else raw)
        if validate and val:
            err = validate(val)
            if err:
                say("✗ " + err, 4)
                continue
        return val


def ask_bool(text, default, help=None):
    while True:
        raw = ask(text + " (j/n)", default, help).lower()
        if raw == "":
            return bool(default)
        if raw in ("j", "ja", "y", "yes", "true", "1"):
            return True
        if raw in ("n", "nein", "no", "false", "0"):
            return False
        say("✗ Bitte j oder n eingeben.", 4)


def ask_int(text, default, lo, hi, help=None):
    while True:
        raw = ask(f"{text} ({lo}–{hi})", default, help)
        if raw == "":
            return int(default)
        try:
            v = int(raw)
            if lo <= v <= hi:
                return v
        except ValueError:
            pass
        say(f"✗ Bitte eine ganze Zahl von {lo} bis {hi}.", 4)


def ask_choice(text, default, options, help=None):
    """options: [(wert, erklärung)]"""
    if help:
        for l in textwrap_comment(help, 90):
            say(l, 2)
    for i, (val, expl) in enumerate(options, 1):
        say(f"{i}) {val:<10} {expl}", 4)
    while True:
        raw = input(f"  {text} [{default}]: ").strip()
        if raw == "":
            return default
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1][0]
        if raw in [o[0] for o in options]:
            return raw
        say("✗ Bitte Nummer oder Wert aus der Liste.", 4)


def ask_list(text, default, help=None, validate=None):
    while True:
        raw = ask(text + " (mehrere mit Komma trennen)", default, help)
        if raw == "":
            return list(default)
        if raw == "-":
            return []
        items = [x.strip() for x in raw.split(",") if x.strip()]
        bad = [x for x in items if validate and validate(x)]
        if bad:
            say(f"✗ {bad[0]}: {validate(bad[0])}", 4)
            continue
        return items


def mx_validate(s):
    return None if MXID_RE.match(s) else "Matrix-Adresse bitte so: @name:server (komplett klein geschrieben)"


def ask_levels(text, default, help=None):
    while True:
        raw = ask(text + " (Form: @name:server=100, @zweiter:server=50)", default, help)
        if raw == "":
            return dict(default)
        if raw == "-":
            return {}
        out, ok = {}, True
        for part in raw.split(","):
            if not part.strip():
                continue
            mx, _, lv = part.strip().rpartition("=")
            if not MXID_RE.match(mx.strip()) or not lv.strip().isdigit() or not 0 <= int(lv) <= 100:
                say(f"✗ „{part.strip()}“ – erwartet @name:server=Zahl(0–100)", 4)
                ok = False
                break
            out[mx.strip()] = int(lv)
        if ok:
            return out


# ───────────────────────────── Verbindung zum Matrix-Server ─────────────────────────────
def http_json(method, url, body=None, token=None, verify=True, timeout=15):
    hdr = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "praesi-matrix-setup/1.0"}
    if token:
        hdr["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, method=method, headers=hdr, data=None if body is None else json.dumps(body).encode())
    ctx = ssl.create_default_context() if verify else ssl._create_unverified_context()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def discover(server, verify=True):
    """"matrix.org" -> (Client-Server-Adresse, Servername, Meldung). Nutzt /.well-known/matrix/client, wie es Element auch macht."""
    s = server.strip().rstrip("/")
    url = s if "://" in s else "https://" + s
    host = urllib.parse.urlparse(url).netloc
    base, note = url, ""
    try:
        st, j = http_json("GET", url + "/.well-known/matrix/client", verify=verify)
        found = ((j.get("m.homeserver") or {}).get("base_url") or "").rstrip("/") if st == 200 else ""
        if found:
            base, note = found, f"Server-Adresse laut {host}: {found}"
    except (urllib.error.URLError, OSError, ValueError):
        pass
    try:
        st, j = http_json("GET", base + "/_matrix/client/versions", verify=verify)
        if st != 200 or "versions" not in j:
            note += " – ACHTUNG: antwortet nicht wie ein Matrix-Server"
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ConnectionError(getattr(e, "reason", e))
    return base, host, note.strip(" –")


def test_login(base, acc, verify=True):
    """Meldet das Konto testweise an. -> (True, user_id, token) oder (False, Fehlertext, None)"""
    if acc.get("access_token"):
        try:
            st, j = http_json("GET", base + "/_matrix/client/v3/account/whoami", token=acc["access_token"], verify=verify)
        except (urllib.error.URLError, OSError) as e:
            return False, str(getattr(e, "reason", e)), None
        return (True, j.get("user_id", "?"), None) if st == 200 else (False, j.get("error") or f"HTTP {st}", None)
    if not acc.get("password"):
        return False, "weder Passwort noch Token eingetragen", None
    body = {"type": "m.login.password", "identifier": {"type": "m.id.user", "user": acc["user_id"]},
            "password": acc["password"], "initial_device_display_name": "PRESENTER"}
    try:
        st, j = http_json("POST", base + "/_matrix/client/v3/login", body, verify=verify)
    except (urllib.error.URLError, OSError) as e:
        return False, str(getattr(e, "reason", e)), None
    if st == 200 and j.get("access_token"):
        return True, j.get("user_id", acc["user_id"]), j["access_token"]
    hint = {"M_FORBIDDEN": "Benutzername oder Passwort falsch", "M_LIMIT_EXCEEDED": "zu viele Versuche – kurz warten"}.get(j.get("errcode"), "")
    return False, (hint or j.get("error") or f"HTTP {st}"), None


# ───────────────────────────── Abschnitte ─────────────────────────────
class Wizard:
    def __init__(self, cfg, path, quick):
        self.cfg, self.path, self.quick = cfg, path, quick
        self.server_name = ""
        self.tests_ok = {}
        self.expert = False

    # --- Server
    def sec_server(self):
        c = self.cfg
        head("1/7  Matrix-Server")
        say("PRESENTER meldet sich mit zwei Bot-Konten bei einem Matrix-Server an (z. B. matrix.org).")
        cur = c["homeserver"]
        default_server = urllib.parse.urlparse(cur).netloc if cur else "matrix.org"
        while True:
            srv = ask_str("Auf welchem Server liegen die Konten? (Domain hinter dem : in der Matrix-Adresse)",
                          self.server_name or default_server)
            try:
                base, host, note = discover(srv, c["verify_tls"])
            except ConnectionError as e:
                say(f"✗ Nicht erreichbar: {e}", 4)
                if ask_bool("Trotzdem diese Adresse verwenden?", False):
                    base, host, note = (srv if "://" in srv else "https://" + srv).rstrip("/"), urllib.parse.urlparse(srv if "://" in srv else "//" + srv).netloc, ""
                else:
                    continue
            c["homeserver"], self.server_name = base, host
            say(f"✓ Verbindung: {base}" + (f"   ({note})" if note else ""), 2)
            break
        if self.server_name.endswith("matrix.org") and c["request_delay_ms"] < 1000:
            c["request_delay_ms"] = 1000
            say("Hinweis: matrix.org begrenzt die Anfragen streng – Pause zwischen Aufrufen auf 1000 ms gesetzt (änderbar).", 2)
        if self.quick:
            return
        c["site_url"] = ask_str("Adresse von PRESENTER für Links (z. B. https://praesi.domain.top)", c["site_url"], HELP["site_url"],
                                lambda s: None if re.match(r"^https?://\S+$", s) else "bitte mit http:// oder https:// beginnen")
        c["request_delay_ms"] = ask_int("Pause zwischen Matrix-Aufrufen in ms", c["request_delay_ms"], 0, 60000, HELP["request_delay_ms"])
        c["sync_on_start"] = ask_bool("Beim Start alle vorhandenen Präsentationen abgleichen?", c["sync_on_start"], HELP["sync_on_start"])
        if ask_bool("Erweiterte Einstellungen (TLS, Proxy) auch durchgehen?", False):
            self.expert = True
            c["verify_tls"] = ask_bool("Zertifikat des Servers prüfen?", c["verify_tls"], HELP["verify_tls"])
            c["ca_file"] = ask_str("Eigenes Zertifikat (.pem) des Servers", c["ca_file"], HELP["ca_file"])
            c["use_proxy"] = ask_bool("System-Proxy benutzen?", c["use_proxy"], HELP["use_proxy"])

    # --- Konten
    def sec_accounts(self):
        c = self.cfg
        head("2/7  Bot-Konten")
        say("Lege die beiden Konten vorher auf dem Server an (bei matrix.org: app.element.io → Konto erstellen).")
        say("Matrix-Adressen sind komplett klein geschrieben. Namen frei wählbar, z. B. praesi-changes und praesi-update.", 2)
        specs = [("change_information", "Change-information", "legt die Räume an und meldet Änderungen"),
                 ("update", "Update", "meldet neue PRESENTER-Versionen")]
        for key, label, what in specs:
            acc = c["accounts"][key]
            say(f"\n  Konto „{label}“ – {what}")
            local = acc["user_id"].lstrip("@").split(":")[0] if acc["user_id"] else ""
            raw = ask_str("Benutzername (ohne @ und Server – oder die ganze Adresse @name:server)", local,
                          validate=lambda s: None if re.match(r"^(@[^\s:@]+:[A-Za-z0-9.\-:]+|[^\s:@]+)$", s) else "ungültiger Name")
            if raw:
                acc["user_id"] = raw.lower() if raw.startswith("@") else f"@{raw.lower()}:{self.server_name or 'matrix.org'}"
            if not acc["user_id"]:
                say("(leer gelassen – dieses Konto wird nicht benutzt)", 4)
                acc["password"] = acc["access_token"] = ""
                continue
            say(f"→ {acc['user_id']}", 4)
            have = "Passwort/Token gespeichert" if (acc["password"] or acc["access_token"]) else "noch nichts gespeichert"
            say(f"Passwort ({have}); Enter = unverändert", 2)
            pw = getpass.getpass("  Passwort: ")
            if pw:
                acc["password"], acc["access_token"] = pw, ""
            self.test_account(key, label, acc)

    def test_account(self, key, label, acc):
        c = self.cfg
        if not ask_bool(f"Anmeldung von „{label}“ jetzt testen?", True):
            return
        ok, info, token = test_login(c["homeserver"], acc, c["verify_tls"])
        self.tests_ok[key] = ok
        if not ok:
            say(f"✗ Anmeldung fehlgeschlagen: {info}", 4)
            return
        say(f"✓ Angemeldet als {info}", 4)
        if token:
            if ask_bool("Statt des Passworts lieber einen Zugangs-Token speichern? (sicherer: das Passwort steht dann nirgends)", True):
                acc["access_token"], acc["password"] = token, ""
                say("Token gespeichert, Passwort verworfen. Gilt, bis du die Sitzung in Element beendest.", 4)
            else:
                http_json("POST", c["homeserver"] + "/_matrix/client/v3/logout", {}, token=token, verify=c["verify_tls"])

    # --- Räume
    def sec_rooms(self):
        r = self.cfg["rooms"]
        head("3/7  Räume (einer pro Präsentation)")
        r["create_empty"] = ask_bool("Raum sofort anlegen, auch wenn noch niemand einladbar ist?", r["create_empty"], HELP["rooms.create_empty"])
        r["name"] = ask_str("Raumname", r["name"], HELP["rooms.name"], escapes=True)
        r["topic"] = ask_str("Raumthema", r["topic"], HELP["rooms.topic"], escapes=True)
        r["room_version"] = ask_choice("Raumversion", r["room_version"],
                                       [("10", "läuft überall (empfohlen)"), ("11", "neuer"), ("12", "neueste; nur wenn dein Server sie kann")],
                                       HELP["rooms.room_version"])
        r["history_visibility"] = ask_choice("Sichtbarkeit des Verlaufs", r["history_visibility"],
                                             [("shared", "Neue sehen den früheren Verlauf"), ("invited", "ab Einladung"), ("joined", "ab Beitritt")])
        r["kick_removed_editors"] = ask_bool("Entfernte Bearbeiter auch aus dem Raum werfen?", r["kick_removed_editors"], HELP["rooms.kick_removed_editors"])
        r["on_delete"] = ask_choice("Wenn eine Präsentation gelöscht wird", r["on_delete"],
                                    [("notify", "Abschiedsnachricht"), ("leave", "Nachricht + Bot verlässt den Raum"), ("nothing", "nichts tun")])

    # --- Einladungen
    def sec_invite(self):
        i = self.cfg["invite"]
        head("4/7  Wer wird eingeladen?")
        say("Eingeladen wird nur, wer in Wake die Matrix-Adresse für PRESENTER freigegeben hat und sich danach neu angemeldet hat.")
        i["owner"] = ask_bool("Ersteller der Präsentation einladen?", i["owner"], HELP["invite.owner"])
        i["editors"] = ask_bool("Eingeladene Bearbeiter einladen?", i["editors"], HELP["invite.editors"])
        i["admins"] = ask_bool("Alle PRESENTER-Admins in jeden Raum?", i["admins"], HELP["invite.admins"])
        i["update_user"] = ask_bool("Konto „Update“ in jeden Raum?", i["update_user"], HELP["invite.update_user"])
        i["always"] = ask_list("Feste Matrix-Adressen für jeden Raum", i["always"], HELP["invite.always"], mx_validate)
        i["only_servers"] = ask_list("Nur Adressen dieser Server zulassen", i["only_servers"], HELP["invite.only_servers"],
                                     lambda s: None if re.match(r"^[A-Za-z0-9.\-:]+$", s) else "bitte nur den Servernamen, z. B. matrix.org")

    # --- Powerlevel
    def sec_power(self):
        p = self.cfg["power_levels"]
        head("5/7  Powerlevel (0 = Gast … 50 = Moderator … 100 = Admin)")
        p["manage"] = ask_choice("Wann setzt PRESENTER Rechte?", p["manage"],
                                 [("new_only", "nur beim Anlegen und für neue Personen – deine Änderungen in Element bleiben"),
                                  ("always", "bei jedem Abgleich wieder auf diese Werte")], HELP["power_levels.manage"])
        say("\n  Wer bekommt welches Level?")
        for k, label in (("owner", "Ersteller"), ("editor", "Eingeladene Bearbeiter"), ("admin", "PRESENTER-Admins"),
                         ("update_user", "Konto „Update“"), ("everyone_else", "alle anderen im Raum")):
            p["roles"][k] = ask_int(f"Level für {label}", p["roles"][k], 0, 100)
        p["users"] = ask_levels("Einzelne Personen festlegen", p["users"], HELP["power_levels.users"])
        say("\n  Welches Level braucht man mindestens, um …")
        for k, label in (("write_messages", "Nachrichten zu schreiben"), ("invite", "Leute einzuladen"), ("kick", "Leute aus dem Raum zu werfen"),
                         ("ban", "Leute zu sperren"), ("delete_messages", "fremde Nachrichten zu löschen"),
                         ("change_room_name", "den Raumnamen zu ändern"), ("change_room_topic", "das Raumthema zu ändern"),
                         ("change_room_avatar", "das Raumbild zu ändern"), ("change_permissions", "diese Rechte selbst zu ändern"),
                         ("other_room_settings", "alle übrigen Raumeinstellungen zu ändern")):
            p["permissions"][k] = ask_int(f"… {label}", p["permissions"][k], 0, 100)

    # --- Nachrichten
    def sec_messages(self):
        m = self.cfg["messages"]
        head("6/7  Nachrichten")
        say("Platzhalter: {who} Matrix-Adresse · {link} Editor-Link · {note} Changelogeintrag · {project} Name. Zeilenumbruch: \\n")
        m["msgtype"] = ask_choice("Nachrichtenart", m["msgtype"], [("m.text", "normale Nachricht, löst Benachrichtigung aus (empfohlen)"),
                                                                    ("m.notice", "Bot-Nachricht, Element meldet nicht")], HELP["messages.msgtype"])
        m["change"] = ask_str("Text bei jeder Änderung", m["change"], escapes=True)
        m["room_created"] = ask_str("Erste Nachricht im neuen Raum", m["room_created"], escapes=True)
        m["project_deleted"] = ask_str("Nachricht beim Löschen", m["project_deleted"], escapes=True)
        m["max_note_length"] = ask_int("Changelogeintrag kürzen auf höchstens … Zeichen", m["max_note_length"], 20, 2000)
        m["changes_if_no_note"] = ask_int("Ohne Changelogeintrag: so viele automatisch erkannte Änderungen nennen", m["changes_if_no_note"], 0, 20,
                                          HELP["messages.changes_if_no_note"])

    # --- Updates
    def sec_updates(self):
        u = self.cfg["updates"]
        head("7/7  Update-Meldungen (Konto „Update“)")
        say("Quelle ist UPDATES.md: jede Überschrift „## …“ ist ein Update, das neueste steht oben. Gemeldet wird beim Start von PRESENTER.")
        u["enabled"] = ask_bool("Update-Meldungen einschalten?", u["enabled"])
        if not u["enabled"]:
            return
        u["file"] = ask_str("Datei mit den Update-Texten", u["file"])
        u["announce_on_first_run"] = ask_bool("Beim allerersten Start das neueste Update melden?", u["announce_on_first_run"], HELP["updates.announce_on_first_run"])
        u["room_id"] = ask_str("Raum-ID eines bestehenden Update-Raums (leer = automatisch anlegen)", u["room_id"], HELP["updates.room_id"],
                               lambda s: None if re.match(r"^![^\s:]+:[A-Za-z0-9.\-:]+$", s) else "Raum-ID sieht so aus: !abc:matrix.org")
        u["room_name"] = ask_str("Name des Update-Raums", u["room_name"])
        u["invite_everyone"] = ask_bool("Alle bekannten Matrix-Adressen in den Update-Raum einladen?", u["invite_everyone"], HELP["updates.invite_everyone"])
        u["users_can_write"] = ask_bool("Dürfen auch andere im Update-Raum schreiben?", u["users_can_write"])
        u["post_in_project_rooms"] = ask_bool("Updates zusätzlich in jedem Präsentations-Raum melden?", u["post_in_project_rooms"])
        u["message"] = ask_str("Text der Update-Meldung ({title}, {notes})", u["message"], escapes=True)


def summary(cfg):
    safe = json.loads(json.dumps(cfg))
    for acc in safe["accounts"].values():
        acc["password"] = "••••" if acc["password"] else ""
        acc["access_token"] = "••••" if acc["access_token"] else ""
    return json.dumps(safe, ensure_ascii=False, indent=2)


def main():
    ap = argparse.ArgumentParser(description="Geführte Einrichtung von matrix.config")
    ap.add_argument("--file", default=str(HERE / "matrix.config"))
    ap.add_argument("--quick", action="store_true", help="nur Server, Konten, Test, einschalten")
    ap.add_argument("--only", default="", help="Abschnitte, Komma-getrennt: " + ", ".join(SECTIONS))
    a = ap.parse_args()
    path = Path(a.file)
    only = [s.strip() for s in a.only.split(",") if s.strip()]
    bad = [s for s in only if s not in SECTIONS]
    if bad:
        sys.exit(f"Unbekannter Abschnitt: {', '.join(bad)}. Möglich: {', '.join(SECTIONS)}")

    warns, data = [], {}
    if path.exists():
        try:
            data = json.loads(_strip_comments(path.read_text("utf-8")) or "{}")
        except ValueError as e:
            sys.exit(f"{path.name} ist kein gültiges JSON ({e}). Datei reparieren oder umbenennen, dann neu starten.")
    cfg = _merge(DEFAULTS, data, "", warns)
    print("\nPRESENTER – Matrix einrichten" + ("  (vorhandene Einstellungen werden angezeigt und können mit Enter behalten werden)" if data else ""))
    for w in warns:
        print("  ! " + w)
    print("Enter = Vorschlag übernehmen · „-“ = leeren · Strg+C = abbrechen")

    wz = Wizard(cfg, path, a.quick)
    wz.server_name = urllib.parse.urlparse(cfg["homeserver"]).netloc if cfg["homeserver"] else ""
    try:
        todo = only or (["server", "accounts"] if a.quick else SECTIONS)
        if only and "accounts" in only and "server" not in only and not cfg["homeserver"]:
            todo.insert(0, "server")
        for s in todo:
            getattr(wz, "sec_" + s)()
        head("Einschalten")
        ok_all = all(wz.tests_ok.values()) and bool(wz.tests_ok) if wz.tests_ok else bool(cfg["enabled"])
        cfg["enabled"] = ask_bool("Matrix-Anbindung jetzt einschalten?", ok_all or cfg["enabled"], HELP["enabled"])
        head("Zusammenfassung (Zugangsdaten verdeckt)")
        print(summary(cfg))
        if not ask_bool("\nSo in " + path.name + " speichern?", True):
            print("Nichts gespeichert.")
            return
    except (KeyboardInterrupt, EOFError):
        print("\n\nAbgebrochen – nichts wurde geändert.")
        return

    if path.exists():
        shutil.copyfile(path, str(path) + ".bak")
    path.write_text(render(cfg), "utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    print(f"\n✓ {path} gespeichert" + (f" (Sicherung: {path.name}.bak)" if path.with_name(path.name + ".bak").exists() else "") + ".")
    print("Nächste Schritte:")
    print("  1. praesi.py neu starten – in der Startausgabe steht „Matrix: an …“.")
    print("  2. Jede Person gibt in Wake für PRESENTER die „Matrix-Adresse“ frei und meldet sich danach einmal neu an.")


if __name__ == "__main__":
    main()
