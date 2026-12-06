"""The Medical Medium YouTube channel through yt-dlp: list recent uploads, read one video's metadata, fetch its audio.

Runs on a home connection: YouTube asks datacenter IPs (GitHub Actions) to sign in.
"""

import datetime
import json
import os
import shutil
import subprocess
import zoneinfo

CHANNEL = "https://www.youtube.com/channel/UCUORv_qpgmg8N5plVqlYjXg"  # @MedicalMediumAnthonyWilliam
TABS = ("streams", "videos")
LIST_DEPTH = 60  # newest items per tab; the cutoff date makes older ones irrelevant
CHANNEL_TZ = zoneinfo.ZoneInfo("America/Los_Angeles")  # Miguel's file dates are the channel's local day


def _run(args: list[str], timeout: int) -> str:
    return subprocess.run(["yt-dlp", "--ignore-config", "--no-warnings", *args], check=True, capture_output=True,
                          text=True, timeout=timeout).stdout


def list_ids(depth: int = LIST_DEPTH) -> list[str]:
    ids = []
    for tab in TABS:
        out = _run(["--flat-playlist", "--playlist-end", str(depth), "--print", "id", f"{CHANNEL}/{tab}"], 300)
        ids += [line.strip() for line in out.splitlines() if line.strip()]
    return list(dict.fromkeys(ids))


def metadata(video_id: str) -> dict:
    """The fields `ours.decide` reads, from the full video page."""
    j = json.loads(_run(["-J", "--skip-download", f"https://www.youtube.com/watch?v={video_id}"], 300))
    ts = j.get("release_timestamp") or j.get("timestamp")
    if ts:
        day = datetime.datetime.fromtimestamp(ts, CHANNEL_TZ).date()
    else:
        day = datetime.datetime.strptime(j["upload_date"], "%Y%m%d").date()
    return {
        "id": j["id"],
        "title": j["title"],
        "date": day.isoformat(),
        "duration_s": int(j.get("duration") or 0),
        "live_status": j.get("live_status") or "not_live",
    }


def download_audio(video_id: str, out_dir: str) -> str:
    """Best audio stream as-is (~50 MB per hour); the caller deletes it. A killed run leaves its file behind,
    so the folder is emptied first: yt-dlp would take a leftover for a finished download."""
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir)
    template = os.path.join(out_dir, f"{video_id}.%(ext)s")
    out = _run(["-f", "bestaudio", "--no-playlist", "-o", template, "--print", "after_move:filepath",
                f"https://www.youtube.com/watch?v={video_id}"], 3600)
    return out.strip().splitlines()[-1]
