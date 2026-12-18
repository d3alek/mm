"""Bulgarian shops for medicalmedium.com's products: research output → links/shops-bg.json.

    python -m links.shops_bg merge OUT.jsonl... [--products products.json]   # add exact matches
    python -m links.shops_bg check                                          # reopen every shop page

The research (an agent per category, see the PR) writes one JSON line per product: id, brand, product,
status, matches [{shop, url, title_at_shop, size, price, in_stock, checked}]. Only status "exact" is
merged. shops-bg.json is keyed by the product's medicalmedium.com shop link, which names the exact
product better than the tile, and is edited by hand after review: a removed match stays removed
because `merge` skips the URLs listed in "rejected". Shape: {"products": {link: {product, brand,
matches: [{shop, url, title, size, price, checked}]}}, "rejected": [url, ...]}.
"""
import argparse
import json
import re
import sys
import time
import urllib.request

from pipeline import mmsite, records

UA = mmsite.USER_AGENT


def load() -> dict:
    return records.load_shops_bg()


def save(data: dict):
    with open(records.SHOPS_BG, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")


def merge(outs: list[str], products_path: str):
    with open(products_path, encoding="utf-8") as f:
        by_id = {p["id"]: p for p in json.load(f)}
    full = load()
    data = full.setdefault("products", {})
    rejected = set(full.setdefault("rejected", []))
    added = 0
    for path in outs:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                p = by_id.get(r["id"])
                if r.get("status") != "exact" or not p:
                    continue
                entry = data.setdefault(p["shop"], {"product": p["title"], "brand": r.get("brand"), "matches": []})
                have = {m["url"] for m in entry["matches"]}
                for m in r.get("matches") or []:
                    if m["url"] in have or m["url"] in rejected or m.get("in_stock") is False:
                        continue
                    entry["matches"].append({"shop": m["shop"], "url": m["url"], "title": m["title_at_shop"],
                                             "size": m.get("size"), "price": m.get("price"), "checked": m["checked"]})
                    added += 1
                if not entry["matches"]:
                    del data[p["shop"]]
    save(full)
    print(f"added {added} matches; {len(data)} products have one")


def check():
    """Reopen every shop page: report pages that fail or no longer name the brand."""
    bad = 0
    for link, e in sorted(load().get("products", {}).items()):
        for m in e["matches"]:
            try:
                req = urllib.request.Request(m["url"], headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=30) as r:
                    html = r.read().decode("utf-8", "replace")
                    status = r.status
            except Exception as ex:
                status, html = getattr(ex, "code", 0), ""
            words = [w for w in re.findall(r"\w{3,}", (e.get("brand") or "").lower())]
            named = all(w in html.lower() for w in words) if words else True
            if status != 200 or not named:
                bad += 1
                print(f"{status} {'brand ok' if named else 'BRAND MISSING'} {e['product']} · {m['shop']} {m['url']}")
            time.sleep(1)
    print(f"{bad} problem pages")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["merge", "check"])
    ap.add_argument("outs", nargs="*")
    ap.add_argument("--products", help="merge: products.json with id, title, shop per product")
    a = ap.parse_args()
    if a.cmd == "merge":
        merge(a.outs, a.products)
    else:
        sys.exit(1 if check() else 0)


if __name__ == "__main__":
    main()
