"""Bulgarian translations of the book's recipes by Opus through `claude -p` on the subscription.

One file per recipe in <book>/bg/<id>.json, keyed by a hash of the English text it came from, so a rerun
translates only new or changed recipes. A batch whose answer does not line up block for block is retried
one recipe at a time.
"""
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed

from book import source

MODEL = "claude-opus-5-5"
PROMPT = open(os.path.join(os.path.dirname(__file__), "translate_prompt.txt"), encoding="utf-8").read()
BATCH_WORDS = 2500


def texts(r: dict) -> list[str]:
    return [t for role, t in r["roles"] if t]


def src_hash(r: dict) -> str:
    return hashlib.sha1(json.dumps([MODEL, PROMPT, r["title"], texts(r)], ensure_ascii=False).encode()).hexdigest()[:16]


def cache_path(book: str, rid: str) -> str:
    return os.path.join(book, "bg", f"{rid}.json")


def cached(book: str, r: dict) -> dict | None:
    try:
        with open(cache_path(book, r["id"]), encoding="utf-8") as f:
            t = json.load(f)
    except (OSError, ValueError):
        return None
    return t if t.get("src") == src_hash(r) else None


def from_zip(path: str) -> dict[str, dict]:
    """id -> translation from the published zip (bg/<id>.json files)."""
    out = {}
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if name.startswith("bg/") and name.endswith(".json"):
                t = json.loads(z.read(name))
                out[t["id"]] = t
    return out


def current(r: dict, translations: dict[str, dict]) -> dict | None:
    """The translation of r if it was made from r's current English text."""
    t = translations.get(r["id"])
    return t if t and t.get("src") == src_hash(r) else None


def batches(todo: list[dict], words: int = BATCH_WORDS) -> list[list[dict]]:
    out, cur, n = [], [], 0
    for r in todo:
        w = sum(len(t.split()) for t in texts(r)) + len(r["title"].split())
        if cur and n + w > words:
            out.append(cur)
            cur, n = [], 0
        cur.append(r)
        n += w
    if cur:
        out.append(cur)
    return out


def last_json_array(s: str):
    end = s.rfind("]")
    start = s.find("[")
    if start < 0 or end < start:
        raise ValueError("no JSON array in the answer")
    return json.loads(s[start:end + 1])


def call(payload: list[dict], timeout: int = 1800) -> list[dict]:
    cmd = ["claude", "-p", "--model", MODEL, "--tools", "", "--strict-mcp-config", "--no-session-persistence",
           "--setting-sources", "", "--output-format", "json", "--system-prompt", PROMPT]
    p = subprocess.run(cmd, input=json.dumps(payload, ensure_ascii=False), capture_output=True, text=True,
                       timeout=timeout, cwd=os.path.expanduser("~"))
    try:
        res = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise RuntimeError((p.stdout + p.stderr)[-400:] or f"exit {p.returncode}")
    if res.get("is_error") or p.returncode:
        raise RuntimeError(str(res.get("result", ""))[:400] or f"exit {p.returncode}")
    if res.get("stop_reason") == "max_tokens":
        raise RuntimeError("answer truncated at max_tokens")
    return last_json_array(res["result"])


def translate_batch(book: str, batch: list[dict]) -> list[str]:
    """Writes every recipe of the batch whose answer lines up; returns the ids that did not."""
    payload = []
    for r in batch:
        item = {"id": r["id"], "title": r["title"], "blocks": texts(r)}
        if not r["chapter"]:
            item["categories"] = r["categories"]
        payload.append(item)
    answer = {a.get("id"): a for a in call(payload) if isinstance(a, dict)}
    bad = []
    for r in batch:
        a = answer.get(r["id"])
        ok = (a and isinstance(a.get("title"), str) and isinstance(a.get("blocks"), list)
              and len(a["blocks"]) == len(texts(r)) and all(isinstance(b, str) and b.strip() for b in a["blocks"]))
        if not ok:
            bad.append(r["id"])
            continue
        chapter = r["chapter"] or (a.get("chapter") if a.get("chapter") in source.CHAPTER_KEYS else "other")
        out = {"src": src_hash(r), "id": r["id"], "title": a["title"].strip(),
               "blocks": [b.strip() for b in a["blocks"]], "chapter": chapter}
        path = cache_path(book, r["id"])
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        os.replace(path + ".tmp", path)
    return bad


def run(store: str, book: str, parallel: int = 4, limit: int | None = None):
    os.makedirs(os.path.join(book, "bg"), exist_ok=True)
    rs = source.recipes(store)
    todo = [r for r in rs if not cached(book, r)]
    if limit:
        todo = todo[:limit]
    bs = batches(todo)
    print(f"{len(rs)} recipes, {len(todo)} to translate in {len(bs)} batches", flush=True)
    lock = threading.Lock()
    done = [0]
    failed: list[str] = []
    t0 = time.time()

    def work(batch):
        try:
            bad = translate_batch(book, batch)
        except Exception as e:  # noqa: BLE001 - a failed batch is retried recipe by recipe
            print(f"batch of {len(batch)} failed: {e}", flush=True)
            bad = [r["id"] for r in batch]
        by_id = {r["id"]: r for r in batch}
        for rid in bad if len(batch) > 1 else []:
            try:
                if translate_batch(book, [by_id[rid]]):
                    failed.append(rid)
            except Exception as e:  # noqa: BLE001
                print(f"{rid} failed: {e}", flush=True)
                failed.append(rid)
        if len(batch) == 1 and bad:
            failed.extend(bad)
        with lock:
            done[0] += len(batch)
            print(f"{done[0]}/{len(todo)} recipes, {time.time() - t0:.0f} s", flush=True)

    with ThreadPoolExecutor(parallel) as ex:
        for f in as_completed([ex.submit(work, b) for b in bs]):
            f.result()
    if failed:
        print(f"untranslated: {failed}", flush=True)
        sys.exit(1)
