"""Our own transcripts of YouTube talks newer than Miguel's zip.

The store is a folder on the laptop that runs `python -m pipeline ingest` (default ~/.local/share/mm-ours):
  ledger.json   video id -> entry; every video we looked at and what we decided
  srt/<path>.srt
  ours.zip      what CI downloads: TranscriptsSrt/<path>.srt in Miguel's layout + ours.json (path -> video link)
The zip is a GitHub release asset, so transcript text stays out of git. Paths follow Miguel's naming, so
`normalize.describe` reads them like his and a talk he publishes later lands on the same path and record id.
"""

import datetime
import difflib
import io
import json
import os
import re
import zipfile

from . import normalize, parse

CUTOFF = "2026-09-15"  # Miguel's last YouTube batch (10/10/26) reaches early October; the overlap is deduped
MIN_DURATION_S = 600  # shorts and teasers are clips of lives we transcribe whole
SIMILAR = 0.6  # title similarity that, with a date within a day, makes two talks the same
RELEASE_TAG = "ours"
RELEASE_URL = f"https://github.com/d3alek/mm/releases/download/{RELEASE_TAG}/ours.zip"
LINKS_NAME = "ours.json"
ZIP_TIME = (2026, 1, 1, 0, 0, 0)  # fixed entry times: same transcripts, same bytes, no upload
UNFINISHED = {"is_live", "is_upcoming", "post_live"}


def default_store() -> str:
    return os.environ.get("MM_OURS") or os.path.expanduser("~/.local/share/mm-ours")


# ---------- matching talks across sources ----------
def title_key(title: str) -> str:
    t = re.sub(r"^\d{3} ", "", title.lower())  # podcast episode number
    return " ".join(re.findall(r"[a-z0-9]+", t))


def same_talk(a: dict, b: dict) -> bool:
    """a, b: {"date", "title"}. Same title, or similar titles a day or less apart."""
    ka, kb = title_key(a["title"]), title_key(b["title"])
    if ka and ka == kb:
        return True
    if not (a.get("date") and b.get("date")) or len(a["date"]) != 10 or len(b["date"]) != 10:
        return False
    days = abs((datetime.date.fromisoformat(a["date"]) - datetime.date.fromisoformat(b["date"])).days)
    return days <= 1 and difflib.SequenceMatcher(None, ka, kb).ratio() >= SIMILAR


def miguel_talks(zip_path: str) -> list[dict]:
    talks = []
    for path, _ in parse.iter_srt(zip_path):
        d = normalize.describe(path)
        talks.append({"path": path, "date": d["date"], "title": d["title"]})
    return talks


# ---------- deciding ----------
def safe_name(title: str) -> str:
    """Miguel's filename style: `:?/` become `_` (normalize.clean_title turns them back)."""
    t = re.sub(r'[:?/\\]', "_", title)
    t = re.sub(r'["*<>|]', "", t)
    return re.sub(r"\s+", " ", t).strip(" .")


def path_for(meta: dict) -> str:
    d = datetime.date.fromisoformat(meta["date"])
    folder = "Livestreams" if meta["live_status"] == "was_live" else "Videos"
    return f"Facebook & Youtube/{folder}/{d.year}/transcripts/{d.month}-{d.day}-{d.year % 100} - {safe_name(meta['title'])}"


def decide(meta: dict, miguel: list[dict], cutoff: str = CUTOFF) -> tuple[str, str]:
    """("transcribe", path) | ("skip", reason): final | ("wait", reason): look again next run."""
    if meta["live_status"] in UNFINISHED:
        return "wait", meta["live_status"]
    if meta["date"] < cutoff:
        return "skip", f"before {cutoff}"
    if meta["duration_s"] < MIN_DURATION_S:
        return "skip", f"shorter than {MIN_DURATION_S} s"
    path = path_for(meta)
    talk = {"date": meta["date"], "title": normalize.describe(path)["title"]}
    dup = next((m for m in miguel if m["path"] == path or same_talk(talk, m)), None)
    if dup:
        return "skip", f"in Miguel's zip: {dup['path']}"
    return "transcribe", path


# ---------- the store ----------
class Store:
    def __init__(self, root: str):
        self.root = root
        self.ledger_path = os.path.join(root, "ledger.json")
        self.zip_path = os.path.join(root, "ours.zip")
        self.audio_dir = os.path.join(root, "audio")
        self.ledger = {}
        if os.path.exists(self.ledger_path):
            with open(self.ledger_path, encoding="utf-8") as f:
                self.ledger = json.load(f)

    def srt_path(self, path: str) -> str:
        return os.path.join(self.root, "srt", path + ".srt")

    def save(self):
        os.makedirs(self.root, exist_ok=True)
        tmp = self.ledger_path + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.ledger, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, self.ledger_path)

    def record(self, entry: dict):
        self.ledger[entry["id"]] = entry
        self.save()

    def done(self) -> list[dict]:
        return sorted((e for e in self.ledger.values() if e["status"] == "done"), key=lambda e: e["path"])

    def write_srt(self, path: str, srt: str):
        p = self.srt_path(path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".part", "w", encoding="utf-8") as f:
            f.write(srt)
        os.replace(p + ".part", p)

    def pack(self) -> bytes:
        buf = io.BytesIO()
        links = {}
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for e in self.done():
                with open(self.srt_path(e["path"]), encoding="utf-8") as f:
                    z.writestr(zipfile.ZipInfo(parse.PREFIX + e["path"] + ".srt", ZIP_TIME), f.read().encode())
                links[e["path"]] = {"provider": "youtube", "id": e["id"],
                                    "url": f"https://www.youtube.com/watch?v={e['id']}"}
            z.writestr(zipfile.ZipInfo(LINKS_NAME, ZIP_TIME), json.dumps(links, ensure_ascii=False, indent=1,
                                                                        sort_keys=True).encode())
        return buf.getvalue()

    def write_zip(self) -> bool:
        """True when ours.zip changed."""
        data = self.pack()
        try:
            with open(self.zip_path, "rb") as f:
                if f.read() == data:
                    return False
        except FileNotFoundError:
            pass
        with open(self.zip_path + ".part", "wb") as f:
            f.write(data)
        os.replace(self.zip_path + ".part", self.zip_path)
        return True

    def restore(self, zip_path: str) -> int:
        """Rebuild done entries and SRTs from a downloaded ours.zip (a new laptop, a wiped store)."""
        links = read_links(zip_path)
        n = 0
        for path, text in parse.iter_srt(zip_path):
            link = links.get(path)
            if not link or link["id"] in self.ledger:
                continue
            self.write_srt(path, text)
            d = normalize.describe(path)
            self.ledger[link["id"]] = {"id": link["id"], "status": "done", "path": path, "title": d["title"],
                                       "date": d["date"], "restored": True}
            n += 1
        self.save()
        return n


def read_links(zip_path: str) -> dict[str, dict]:
    with zipfile.ZipFile(zip_path) as z:
        if LINKS_NAME not in z.namelist():
            return {}
        return json.loads(z.read(LINKS_NAME))
