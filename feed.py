"""PRESENTER-Feed: Veröffentlichen, Erkunden, Likes/Dislikes und Merken.
Alles steht in projects/NAME/feed.json. Stimmen hängen an einer Zufalls-ID, die jeder Browser selbst erzeugt."""
import datetime, json, re, threading

VID_RE = re.compile(r"^[a-f0-9]{32}$")
MAX_VOTERS = 100_000


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


class Feed:
    def __init__(self, projects, write_json, access_of):
        self.dir, self._write, self._access = projects, write_json, access_of
        self.lock = threading.RLock()

    def load(self, name):
        with self.lock:
            try:
                d = json.loads((self.dir / name / "feed.json").read_text("utf-8"))
            except (OSError, ValueError):
                d = {}
            new = not d.get("created")
            if new:   # echtes Datum aus access.json behalten, sonst Datum der Update-Installation
                d["created"] = self._access(name).get("created") or _now()
            d.setdefault("published", False)
            d.setdefault("votes", {})
            d.setdefault("saved", [])
            if new:
                self.save(name, d)
            return d

    def save(self, name, d):
        self._write(self.dir / name / "feed.json", d)

    def publish(self, name, on):
        with self.lock:
            d = self.load(name)
            d["published"] = bool(on)
            self.save(name, d)

    def info(self, name, vid=""):
        d = self.load(name)
        try:
            p = json.loads((self.dir / name / "project.json").read_text("utf-8"))
        except (OSError, ValueError):
            p = {}
        votes = list(d["votes"].values())
        up, down = votes.count(1), votes.count(-1)
        return {"name": name, "title": p.get("title") or name, "slides": len(p.get("slides") or []),
                "owner": self._access(name).get("owner") or "Administratoren", "created": d["created"],
                "published": d["published"], "up": up, "down": down, "score": up - down,
                "mine": d["votes"].get(vid, 0), "saved": vid in d["saved"]}

    def vote(self, name, vid, value):
        """value: 1, -1 oder 0 (zurücknehmen). True = es hat sich etwas geändert."""
        with self.lock:
            d = self.load(name)
            if not VID_RE.match(vid) or value not in (1, -1, 0) or d["votes"].get(vid, 0) == value:
                return False
            if value == 0:
                d["votes"].pop(vid, None)
            elif vid in d["votes"] or len(d["votes"]) < MAX_VOTERS:
                d["votes"][vid] = value
            self.save(name, d)
            return True

    def mark(self, name, vid, on):
        with self.lock:
            d = self.load(name)
            if not VID_RE.match(vid) or (vid in d["saved"]) == bool(on):
                return False
            if on and len(d["saved"]) < MAX_VOTERS:
                d["saved"].append(vid)
            elif not on:
                d["saved"].remove(vid)
            self.save(name, d)
            return True
