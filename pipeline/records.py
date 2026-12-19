"""zip → normalized, fixed, deduped records in build/records + build/manifest.json."""

import collections
import csv
import hashlib
import json
import os

from . import fix, mmsite, normalize, ours, parse

LINKS_CSV = "links/links.csv"
# Bulgarian shops selling the exact product behind a medicalmedium.com shop link (links/shops_bg.py).
SHOPS_BG = "links/shops-bg.json"
# What kind of product each medicalmedium.com shop link stands for, in plain words (links/product-types.json).
PRODUCT_TYPES = "links/product-types.json"


def load_shops_bg(path: str = SHOPS_BG) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


def _write_if_changed(path: str, data: str):
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == data:
                return
    except FileNotFoundError:
        pass
    with open(path, "w", encoding="utf-8") as f:
        f.write(data)


def _sha256(path: str | None) -> str | None:
    """Matches the `digest` GitHub reports for the release asset, so the daily check can compare them."""
    if not path or not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def dedupe(recs: list[dict]) -> list[dict]:
    """Merge exact text duplicates; the dated, shortest path wins, the rest become aliases."""
    groups = collections.defaultdict(list)
    out = []
    for r in recs:
        if "empty" in r["flags"]:
            out.append(r)
        else:
            groups[r["content_sha"]].append(r)
    for group in groups.values():
        group.sort(key=lambda r: (r["date_precision"] != "day", len(r["path"]), r["path"]))
        keep = group[0]
        keep["aliases"] = sorted(r["path"] for r in group[1:])
        out.append(keep)
    for r in out:
        r["id"] = hashlib.sha1(r["path"].encode()).hexdigest()[:12]
    return sorted(out, key=lambda r: r["id"])


def load_links(path: str = LINKS_CSV) -> dict[str, dict]:
    """links.csv columns: id or path, provider, video_id, url, match, duration_delta_s."""
    if not os.path.exists(path):
        return {}
    links = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = (row.get("id") or row.get("path") or "").strip().removesuffix(".srt")
            if key and row.get("video_id", "").strip():
                links[key] = {
                    "provider": row.get("provider", "youtube").strip() or "youtube",
                    "id": row["video_id"].strip(),
                    "url": (row.get("url") or "").strip() or None,
                    "match": (row.get("match") or "manual").strip(),
                    # A recording much shorter or longer than the transcript is a different cut, so offsets drift.
                    "timestamps": abs(float(row.get("duration_delta_s") or 0)) <= 60,
                }
    return links


def our_records(ours_zip: str, miguel: list[dict]) -> tuple[list[dict], int]:
    """Records from ours.zip, minus talks Miguel has since published (his copy wins). Returns (records, dropped)."""
    links = ours.read_links(ours_zip)
    out, dropped = [], 0
    for path, text in parse.iter_srt(ours_zip):
        r = normalize.record(path, parse.parse_srt(text))
        if any(m["path"] == path or ours.same_talk(r, m) for m in miguel):
            dropped += 1
            continue
        link = links.get(path)
        if link:
            r["video"] = {**link, "match": "exact", "timestamps": True}
        r["flags"] = sorted(r["flags"] + ["ours"])
        r["id"] = hashlib.sha1(path.encode()).hexdigest()[:12]
        out.append(r)
    return out, dropped


def _sync_dir(path: str, recs: list[dict]):
    """Write one <id>.json per record (only when changed) and delete the rest."""
    os.makedirs(path, exist_ok=True)
    wanted = set()
    for r in recs:
        name = r["id"] + ".json"
        wanted.add(name)
        _write_if_changed(os.path.join(path, name), _dump(r))
    for name in os.listdir(path):
        if name not in wanted:
            os.remove(os.path.join(path, name))


def site_records(site_store: str | None) -> tuple[list[dict], dict, dict]:
    """medicalmedium.com records, their stats, and the source entry whose digest tells the daily check what changed."""
    if not site_store or not os.path.exists(os.path.join(site_store, "state.json")):
        return [], {}, {"url": mmsite.ORIGIN, "pages": 0, "sha256": None}
    docs, stats = mmsite.documents(site_store)
    bg = load_shops_bg().get("products", {})
    types = load_shops_bg(PRODUCT_TYPES)
    for d in docs:
        if d["kind"] == "product":
            known = bg.get(d["shop"]) or {}
            d["bg"] = known.get("matches") or []
            d["brand"] = d.get("brand") or known.get("brand")
            if not d.get("shop_title") and known.get("amazon_title"):  # the Amazon page is gone; identified by its ASIN
                d["shop_title"], d["shop_via"] = known["amazon_title"], "gone"
            t = types.get(d["shop"]) or {}
            d["look_for"], d["bg_terms"] = t.get("look_for"), t.get("bg") or []
            d["said"] = t.get("said") or []  # references into the talks; build_site fills in his words
            d["blocks"] += [("p", d["look_for"])] if d["look_for"] else []
            d["blocks"] += [("p", f"{m['shop']}: {m['title']}") for m in d["bg"] if not m.get("doubt")]
    stats["products_in_bg"] = sum(any(not m.get("doubt") for m in d.get("bg") or []) for d in docs)
    stats["products_described"] = sum(bool(d.get("look_for")) for d in docs)
    recs = [mmsite.as_record(d) for d in docs]
    return recs, stats, {"url": mmsite.ORIGIN, "pages": len(recs), "sha256": mmsite.digest(docs)}


def build(zip_path: str, out_dir: str, etag: str | None, links_path: str = LINKS_CSV,
          ours_zip: str | None = None, site_store: str | None = None) -> dict:
    recs = [normalize.record(p, parse.parse_srt(t)) for p, t in parse.iter_srt(zip_path)]
    n_files = len(recs)
    mine, ours_dropped = our_records(ours_zip, recs) if ours_zip and os.path.exists(ours_zip) else ([], 0)
    recs = sorted(dedupe(recs) + mine, key=lambda r: r["id"])
    rules = fix.load()
    applied = skipped = 0
    for r in recs:
        edits = fix.load_fixes(r["id"])
        n_skipped = fix.apply(r, rules, edits)[1]
        applied += len(edits) - n_skipped
        skipped += n_skipped
    links = load_links(links_path)
    for r in recs:
        r["video"] = next((links[k] for k in (r["id"], r["path"], *r["aliases"]) if k in links), r["video"])

    _sync_dir(os.path.join(out_dir, "records"), recs)
    pages, site_stats, site_source = site_records(site_store)
    _sync_dir(os.path.join(out_dir, "pages"), pages)

    dated = sum(r["date_precision"] == "day" for r in recs)
    stats = {
        "srt_files": n_files,
        "records": len(recs),
        "merged_duplicates": n_files - (len(recs) - len(mine)),
        "duplicate_groups": sum(bool(r["aliases"]) for r in recs),
        "date_day": dated,
        "date_year_only": sum(r["date_precision"] == "year" for r in recs),
        "episode": sum(r["episode"] is not None for r in recs),
        "repeat_collapsed": sum("repeat_collapsed" in r["flags"] for r in recs),
        "empty": sum("empty" in r["flags"] for r in recs),
        "glossary_rules": len(rules),
        "glossary_fixed": sum("glossary_fixed" in r["flags"] for r in recs),
        "opus_edits": applied,
        "opus_edits_skipped": skipped,
        "video_links": sum(r["video"] is not None for r in recs),
        "ours": len(mine),
        "ours_dropped_as_miguels": ours_dropped,
        "site": site_stats,
    }
    manifest = {
        "source": {"url": "https://downloads.miguelhx.com/MMTranscripts.zip", "etag": etag,
                   "ours": {"url": ours.RELEASE_URL, "talks": len(mine), "sha256": _sha256(ours_zip)},
                   "site": site_source},
        "stats": stats,
        "talks": [{k: v for k, v in r.items() if k != "cues"} for r in recs],
        "pages": [{k: v for k, v in r.items() if k not in ("cues", "ingredients")} for r in pages],
    }
    _write_if_changed(os.path.join(out_dir, "manifest.json"), _dump(manifest))
    return stats
