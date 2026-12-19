"""Bulgarian shops for medicalmedium.com's products: research output → links/shops-bg.json.

    python -m links.shops_bg merge OUT.jsonl... [--products products.json]   # add exact matches
    python -m links.shops_bg check                                          # reopen every shop page

The research (an agent per category, see the PR) writes one JSON line per product: id, brand, product,
status, matches [{kind, shop, url, title_at_shop, size, price, in_stock, differs, checked}]. A match's
kind is "exact" (the same product; a regional twin such as an EU model code counts), "variant" (same
brand, another size or variant) or "alternative" (another brand's equivalent); without a kind, a match
counts only when the line's status is "exact". Every product whose brand the research named gets an
entry, so the site can show the brand.
shops-bg.json is keyed by the product's medicalmedium.com shop link, which names the exact
product better than the tile, and is edited by hand after review: a removed match stays removed
because `merge` skips the URLs listed in "rejected". Shape: {"products": {link: {product, brand,
matches: [{shop, url, title, size, price, checked, kind?, differs?}], amazon_title?}}, "rejected": [url, ...]}.
amazon_title names the product of a link whose Amazon page is gone (found from its ASIN); a line's "drop"
lists match URLs to reject.
A match without a kind is exact; matches are kept in the order exact, variant, alternative.
"""
import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request

from pipeline import mmsite, records

UA = mmsite.USER_AGENT
KINDS = ("exact", "variant", "alternative")


def load() -> dict:
    return records.load_shops_bg()


def save(data: dict):
    with open(records.SHOPS_BG, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")


def clean_brand(brand: str | None) -> str | None:
    """"Crystal (French Transit)" → "Crystal"; a brand the research marked uncertain → None."""
    if not brand or "uncertain" in brand.lower():
        return None
    return re.sub(r"\s*\(.*\)$", "", brand).strip() or None


def ascii_url(url: str) -> str:
    """Percent-encode a shop URL's non-ASCII path ("/products/спирулина" as browsers send it)."""
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit(parts._replace(path=urllib.parse.quote(parts.path, safe="/%"),
                                                  query=urllib.parse.quote(parts.query, safe="=&%")))


def euros(price: str | None) -> str | None:
    """"11,39 EUR", "45.50 EUR (88.99 лв)" → "€11.39", "€45.50"; the first amount is the euro price."""
    m = re.search(r"\d+(?:[.,]\d{1,2})?", price or "")
    return f"€{float(m.group(0).replace(',', '.')):.2f}" if m else None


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
                r["brand"] = clean_brand(r.get("brand"))
                p = by_id.get(r["id"])
                ms = [m for m in r.get("matches") or [] if m.get("kind", "exact" if r.get("status") == "exact" else None) in KINDS]
                if not p or not (r.get("brand") or ms):
                    continue
                entry = data.setdefault(p["shop"], {"product": p["title"], "brand": r.get("brand"), "matches": []})
                entry["brand"] = entry.get("brand") or r.get("brand")
                if r.get("amazon_title"):  # identified from the ASIN of an Amazon page that is gone
                    entry["amazon_title"] = r["amazon_title"]
                for url in r.get("drop") or []:
                    rejected.add(ascii_url(url))
                    full["rejected"] = sorted(rejected)
                entry["matches"] = [m for m in entry["matches"] if m["url"] not in rejected]
                have = {m["url"] for m in entry["matches"]}
                for m in ms:
                    if ascii_url(m["url"]) in have or ascii_url(m["url"]) in rejected or m.get("in_stock") is False:
                        continue
                    new = {"shop": m["shop"], "url": ascii_url(m["url"]), "title": m["title_at_shop"],
                           "size": m.get("size"), "price": euros(m.get("price")), "checked": m["checked"]}
                    if m.get("kind", "exact") != "exact":
                        new["kind"] = m["kind"]
                    if m.get("differs"):
                        new["differs"] = m["differs"]
                    entry["matches"].append(new)
                    have.add(new["url"])
                    added += 1
                entry["matches"].sort(key=lambda m: KINDS.index(m.get("kind", "exact")))
    save(full)
    print(f"added {added} matches; {sum(bool(e['matches']) for e in data.values())} products have one")


def page(url: str, tries: int = 4) -> tuple[int, str]:
    """GET a shop page; a 429 waits a minute and tries again."""
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except Exception as ex:
            if getattr(ex, "code", 0) != 429:
                return getattr(ex, "code", 0), ""
            time.sleep(60)
    return 429, ""


def expected_words(entry: dict, m: dict) -> list[str]:
    """Words the page must contain: MM's brand for the same brand, else the longest word of the shop's own title."""
    if m.get("kind") != "alternative":
        return re.findall(r"\w{3,}", (entry.get("brand") or "").lower())
    words = re.findall(r"\w{4,}", m["title"].lower())
    return [max(words, key=len)] if words else []


def check(gap_s: float = 3):
    """Reopen every shop page: report pages that fail or no longer name what was matched."""
    bad = 0
    for link, e in sorted(load().get("products", {}).items()):
        for m in e.get("matches") or []:
            status, html = page(m["url"])
            words = expected_words(e, m)
            named = all(w in html.lower() for w in words)
            if status != 200 or not named:
                bad += 1
                print(f"{status} {'named' if named else 'NOT NAMED ' + ' '.join(words)} {e['product']} · {m['shop']} {m['url']}", flush=True)
            time.sleep(gap_s)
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
