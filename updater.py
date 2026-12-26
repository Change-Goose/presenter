"""Alle 4 Stunden: version.txt mit GitHub vergleichen; bei Unterschied install.sh frisch laden und ausführen."""
import os, shutil, subprocess, sys, tempfile, threading, time, urllib.request, zipfile
from pathlib import Path

URL = "https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/"
BASE = Path(__file__).resolve().parent
EVERY = 4 * 3600


def fetch(name):
    with urllib.request.urlopen(URL + name, timeout=30) as r:
        return r.read(2_000_000)


def backup():
    """Code, Configs, Rechtstexte und Projektdaten ohne Medien sichern (nur für den Besitzer lesbar)."""
    target = BASE / "backup_vor_update.zip"
    with open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f, zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        for pat in ("*.py", "*.json", "version.txt", "web/*", "legal/*", "projects/*/*.json", "projects/*/*.py"):
            for p in BASE.glob(pat):
                if p.is_file():
                    z.write(p, p.relative_to(BASE))


def check():
    local = BASE / "version.txt"
    if os.name != "posix" or not local.is_file():
        return False
    new = fetch("version.txt").decode().strip()
    if not new or new == local.read_text("utf-8").strip():
        return False
    script = fetch("install.sh")          # immer frisch von GitHub, nie das lokale
    if not script.startswith(b"#!"):
        raise ValueError("install.sh von GitHub ist kein Skript")
    tmp = Path(tempfile.mkdtemp(prefix="presenter-update-")) / "install.sh"
    tmp.write_bytes(script)
    backup()
    env = {"PRESENTER_UPDATE": "1", "PRESENTER_DIR": str(BASE)}
    cmd = ["bash", str(tmp)]
    if shutil.which("systemd-run"):       # eigene Unit: ein Neustart von PRESENTER beendet das Update nicht
        cmd = ["systemd-run", "--unit=presenter-update", "--collect", *[f"--setenv={k}={v}" for k, v in env.items()], *cmd]
    if os.geteuid() != 0:
        cmd = ["sudo", "-n", *cmd]
    print(f"[update] Version {new} gefunden, starte install.sh")
    subprocess.run(cmd, env={**os.environ, **env}, stdin=subprocess.DEVNULL, check=True, start_new_session=True)
    return True


def _loop():
    time.sleep(60)
    while True:
        try:
            check()
        except Exception as e:
            print(f"[update] fehlgeschlagen: {e}", file=sys.stderr)
        time.sleep(EVERY)


def start():
    threading.Thread(target=_loop, daemon=True).start()
