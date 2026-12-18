"""python -m pipeline {fetch,site-fetch,site-digest,records,ingest,opus-pass,site,embed} [options]"""

import argparse
import json
import os
import time

from . import build_site, embed, fetch, ingest, mmsite, opus_pass, ours, records


def main():
    ap = argparse.ArgumentParser(prog="pipeline")
    ap.add_argument("step", choices=["fetch", "site-fetch", "site-digest", "records", "ingest", "opus-pass", "site", "embed"])
    ap.add_argument("--raw", default=os.environ.get("MM_RAW", "data/raw"), help="dir holding MMTranscripts.zip")
    ap.add_argument("--ours", help="records: our transcripts zip (default <raw>/ours.zip)")
    ap.add_argument("--store", default=ours.default_store(), help="ingest: our transcripts store")
    ap.add_argument("--site", default=mmsite.default_store(), help="site-fetch, records: medicalmedium.com page store")
    ap.add_argument("--budget-min", type=float, default=60, help="site-fetch: stop fetching after this many minutes")
    ap.add_argument("--shop-budget-min", type=float, default=15,
                    help="site-fetch: minutes for looking up product shop links (0 skips)")
    ap.add_argument("--photo-budget-min", type=float, default=10,
                    help="site-fetch: minutes for downloading new product photos (0 skips)")
    ap.add_argument("--build", default="build")
    ap.add_argument("--dist", default="dist")
    ap.add_argument("--base", default=os.environ.get("SITE_BASE", "/"), help="URL path the site is served under")
    ap.add_argument("--ids", nargs="+", help="opus-pass: only these record ids")
    ap.add_argument("--limit", type=int,
                    help="opus-pass: run at most N pending chunks; ingest: transcribe at most N; site-fetch: fetch at most N")
    ap.add_argument("--words", type=int, default=opus_pass.DEFAULT_WORDS,
                    help="opus-pass: chunk size in words for talks not already complete")
    ap.add_argument("--parallel", type=int, default=3, help="opus-pass: concurrent CLI calls (3 fits 14 GB)")
    ap.add_argument("--timeout", type=int, default=300, help="opus-pass: seconds per CLI call")
    ap.add_argument("--dry-run", action="store_true", help="opus-pass, ingest: report, change nothing")
    ap.add_argument("--threads", type=int, default=os.cpu_count(), help="embed: onnxruntime threads")
    a = ap.parse_args()
    t0 = time.time()
    if a.step == "fetch":
        fetch.fetch(a.raw)
        fetch.fetch_ours(a.raw)
        fetch.fetch_recipes_bg(a.raw)
    elif a.step == "site-fetch":
        print(json.dumps(mmsite.fetch(a.site, a.budget_min * 60, a.limit, shop_budget_s=a.shop_budget_min * 60,
                                           photo_budget_s=a.photo_budget_min * 60), indent=1))
    elif a.step == "site-digest":
        print(records.site_records(a.site)[2]["sha256"] or "")
        return
    elif a.step == "records":
        stats = records.build(os.path.join(a.raw, "MMTranscripts.zip"), a.build, fetch.read_etag(a.raw),
                              ours_zip=a.ours or os.path.join(a.raw, "ours.zip"), site_store=a.site)
        print(json.dumps(stats, indent=1))
    elif a.step == "ingest":
        out = ingest.run(a.store, os.path.join(a.raw, "MMTranscripts.zip"), records.LINKS_CSV, a.limit, a.dry_run)
        print(json.dumps(out, indent=1))
    elif a.step == "opus-pass":
        opus_pass.main(a.build, a.ids, a.limit, a.parallel, a.timeout, a.dry_run, a.words)
    elif a.step == "embed":
        print(json.dumps(embed.build(a.build, a.dist, a.threads), indent=1))
    else:
        n = build_site.build(a.build, a.dist, a.base, os.environ.get("GOATCOUNTER_CODE", "").strip())
        print(f"site: {n} talk pages")
    print(f"{a.step}: {time.time() - t0:.1f}s")


main()
