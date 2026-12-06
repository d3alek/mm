"""Find new YouTube talks, transcribe the ones Miguel's zip lacks, and pack ours.zip. Idempotent: the ledger
records every final decision as soon as it is made, so a crash or a closed lid costs at most one talk."""

import csv
import datetime
import os
import subprocess
import time
import urllib.error
import urllib.request

from . import ours, transcribe, youtube


def linked_ids(links_csv: str) -> set[str]:
    if not os.path.exists(links_csv):
        return set()
    with open(links_csv, newline="", encoding="utf-8") as f:
        return {r["video_id"].strip() for r in csv.DictReader(f) if r.get("provider") == "youtube"}


def restore_if_empty(store: ours.Store) -> int:
    if store.ledger:
        return 0
    tmp = store.zip_path + ".download"
    os.makedirs(store.root, exist_ok=True)
    try:
        urllib.request.urlretrieve(ours.RELEASE_URL, tmp)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return 0
        raise
    try:
        return store.restore(tmp)
    finally:
        os.remove(tmp)


def run(store_dir: str, miguel_zip: str, links_csv: str, limit: int | None, dry_run: bool,
        depth: int = youtube.LIST_DEPTH) -> dict:
    store = ours.Store(store_dir)
    restored = 0 if dry_run else restore_if_empty(store)
    known = set(store.ledger) | linked_ids(links_csv)
    new = [v for v in youtube.list_ids(depth) if v not in known]
    miguel = ours.miguel_talks(miguel_zip)
    print(f"ingest: {len(new)} videos not seen before")

    todo, waiting, errors = [], [], []
    for vid in new:
        try:
            meta = youtube.metadata(vid)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            errors.append(vid)  # removed, members-only or a network blip: look again next run
            print(f"ingest: {vid}: metadata failed: {getattr(e, 'stderr', '') or e}".strip()[:300])
            continue
        action, why = ours.decide(meta, miguel)
        if action == "skip":
            if not dry_run:
                store.record({**meta, "status": "skipped", "reason": why})
        elif action == "wait":
            waiting.append(vid)
        else:
            todo.append((meta, why))
        print(f"ingest: {vid} {meta['date']} {action}: {why} | {meta['title'][:70]}")

    todo.sort(key=lambda x: x[0]["date"])
    if limit is not None:
        todo = todo[:limit]
    transcribed = []
    for meta, path in todo:
        if dry_run:
            continue
        t0 = time.time()
        audio = youtube.download_audio(meta["id"], store.audio_dir)
        try:
            cues = transcribe.transcribe(audio)
        finally:
            os.remove(audio)
        store.write_srt(path, transcribe.to_srt(cues))
        secs = round(time.time() - t0)
        store.record({**meta, "status": "done", "path": path, "model": transcribe.MODEL_TAG, "seconds": secs,
                      "transcribed_at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")})
        transcribed.append(meta["id"])
        print(f"ingest: transcribed {meta['id']} ({meta['duration_s'] / 3600:.1f} h audio) in {secs / 60:.0f} min: {path}")

    changed = False if dry_run else store.write_zip()
    return {"restored": restored, "new": len(new), "to_transcribe": len(todo), "transcribed": transcribed,
            "waiting": waiting, "errors": errors, "ours_total": len(store.done()), "zip_changed": changed,
            "zip": store.zip_path}
