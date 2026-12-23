"""build/records → dist/: talk pages, browse page, search page (Pagefind runs after)."""

import json
import os
import shutil
from html import escape
from urllib.parse import quote

from . import mmsite

SECTION_S = 30
SITE_NAME = "MM Transcripts"
STATIC = os.path.join(os.path.dirname(__file__), "..", "site")


def clock(sec: float) -> str:
    sec = int(sec)
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def platform_name(r: dict) -> str:
    return r["path"].split("/", 1)[0]


def series_labels(r: dict) -> list[str]:
    """A recipe outside the blog has two: Recipes and its section (MM101, Liver Rescue, ...)."""
    return [r["series"]] + ([r["section"]] if r.get("section") else [])


def year(r: dict) -> str:
    return r["date"][:4] if r["date"] else "Undated"


AT_TIME = {
    "youtube": lambda url, s: f"{url}&t={s}s",
    "rumble": lambda url, s: f"{url}?start={s}",
    "podcast": lambda url, s: f"{url}#t={s // 60}:{s % 60:02d}",
}


def video_url(video: dict | None, sec: int | None = None) -> str | None:
    if not video:
        return None
    url = video.get("url") or (video.get("provider") == "youtube" and f"https://www.youtube.com/watch?v={video['id']}")
    if not url:
        return None
    at = AT_TIME.get(video["provider"])
    if sec is not None and at and video.get("timestamps", True):
        return at(url, sec)
    return None if sec is not None else url


def header(base: str) -> str:
    """The menu bar of every page, the Bulgarian ones too."""
    return (f'<header class="top" data-pagefind-ignore="all"><a class="brand" href="{base}">{SITE_NAME}</a><nav>'
            f'<a href="{base}">Search</a><a href="{base}browse/">Talks</a><a href="{base}articles/">Articles</a>'
            f'<a href="{base}en/recipes/">Recipes</a><a href="{base}products/">Products</a>'
            f'<a href="{base}bg/recepti/" lang="bg">Рецепти</a></nav></header>')


def page(base: str, title: str, body: str, beacon: str, head: str = "") -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{escape(title)}</title>
<link rel="stylesheet" href="{base}assets/style.css">
{head}</head>
<body>
{header(base)}
{body}
{beacon}</body>
</html>
"""


def talk_page(r: dict, base: str, beacon: str) -> str:
    sections: dict[int, list[str]] = {}
    for c in r["cues"]:
        sections.setdefault(int(c["t"]) // SECTION_S * SECTION_S, []).append(c["text"])
    parts = []
    for sec, texts in sections.items():
        href = video_url(r["video"], sec)
        link = (
            f'<a class="ts" href="{escape(href)}" target="_blank" rel="noopener">{clock(sec)} ▶</a>'
            if href
            else f'<a class="ts" href="#t{sec}">{clock(sec)}</a>'
        )
        parts.append(f'<h3 id="t{sec}">{link}</h3>\n<p>{escape(" ".join(texts))}</p>')

    meta = [r["date"] or "Undated", f"{platform_name(r)} · {r['series']}" if r["series"] != platform_name(r) else platform_name(r)]
    if r["episode"] is not None:
        meta.append(f"Episode {r['episode']}")
    if r["duration_s"]:
        meta.append(clock(r["duration_s"]))
    watch = video_url(r["video"])
    filters = [("platform", platform_name(r)), ("series", r["series"]), ("year", year(r))]
    aliases = "".join(f"<li>{escape(a)}</li>" for a in r["aliases"])
    body = f"""<main class="talk" data-pagefind-body>
<h1>{escape(r["title"])}</h1>
<div hidden data-pagefind-ignore>{"".join(f'<span data-pagefind-filter="{k}">{escape(v)}</span>' for k, v in filters)}<span data-pagefind-meta="date">{escape(r["date"] or "")}</span><span data-pagefind-sort="date">{escape(r["date"] or "0000")}</span></div>
<p class="meta" data-pagefind-ignore>{" · ".join(escape(m) for m in meta)}{f' · <a href="{escape(watch)}" target="_blank" rel="noopener">Watch</a>' if watch else ""}</p>
{f'<details class="aliases" data-pagefind-ignore><summary>Also published as</summary><ul>{aliases}</ul></details>' if aliases else ""}
<p class="source" data-pagefind-ignore>{"Our own transcript of the YouTube video; not in Miguel's zip yet." if "ours" in r["flags"] else "Source file: " + escape(r["path"])}</p>
{"".join(parts) or "<p><em>Empty transcript.</em></p>"}
</main>"""
    return page(base, f"{r['title']} · {SITE_NAME}", body, beacon)


def select(id_: str, key: str, param: str, label: str, values, parent: str | None = None) -> str:
    """A filter <select>; browse.js matches option values against each row's data-<key> ("|"-separated)."""
    opts = []
    for v in values:
        value, text, p = (v, v, None) if isinstance(v, str) else v
        dp = f' data-p="{escape(p)}"' if p else ""
        opts.append(f'<option value="{escape(value)}"{dp}>{escape(text)}</option>')
    dparent = f' data-parent="{parent}"' if parent else ""
    return (f'<select id="{id_}" data-key="{key}" data-param="{param}"{dparent} aria-label="{escape(label)}">'
            f'<option value="">All {escape(label.lower())}</option>{"".join(opts)}</select>')


def filter_selects(talks: list[dict]) -> str:
    platforms = sorted({platform_name(r) for r in talks})
    series = sorted({(platform_name(r), s) for r in talks for s in series_labels(r)})
    years = sorted({year(r) for r in talks}, reverse=True)
    series_opts = [(s, s if s == p else f"{p} · {s}", p) for p, s in series]
    return "\n".join([
        select("fp", "p", "platform", "Sources", platforms),
        select("fs", "s", "series", "Series", series_opts, parent="fp"),
        select("fy", "y", "year", "Years", years),
    ])


def browse_page(talks: list[dict], base: str, beacon: str) -> str:
    talks = sorted(talks, key=lambda r: r["title"])
    talks.sort(key=lambda r: r["date"] or "", reverse=True)  # newest first, undated last
    rows = []
    for r in talks:
        bits = [r["date"] or "Undated", r["series"]]
        if r["duration_s"]:
            bits.append(clock(r["duration_s"]))
        rows.append(
            f'<li data-p="{escape(platform_name(r))}" data-s="{escape(r["series"])}" data-y="{year(r)}">'
            f'<a href="{base}t/{r["id"]}/">{escape(r["title"])}</a><small>{escape(" · ".join(bits))}</small></li>'
        )
    return list_page(base, beacon, f"Browse {len(talks)} talks", "Talks", "talks", "Filter titles",
                     filter_selects(talks), rows)


def list_page(base: str, beacon: str, heading: str, title: str, noun: str, placeholder: str, selects: str,
              rows: list[str], intro: str = "", gate: str = "", list_class: str = "list") -> str:
    """gate: shown instead of the rows until something is typed or picked (data-gate in browse.js)."""
    body = f"""<main class="browse">
<h1>{escape(heading)}</h1>
{intro}<form class="filters" onsubmit="return false">
<input id="q" type="search" placeholder="{escape(placeholder)}" aria-label="{escape(placeholder)}">
{selects}
</form>
<p id="count" class="count" data-noun="{escape(noun)}"{' data-gate="cats"' if gate else ""}></p>
<ul id="list" class="{list_class}">
{chr(10).join(rows)}
</ul>
{f'<div id="cats" class="cats-index">{gate}</div>' if gate else ""}
</main>
<script src="{base}assets/browse.js" defer></script>"""
    return page(base, f"{title} · {SITE_NAME}", body, beacon)


# ---------- medicalmedium.com pages ----------

def doc_href(base: str, r: dict) -> str:
    return f"{base}w/{r['id']}/"


def doc_blocks(cues: list[dict]) -> str:
    out, in_list = [], False
    for c in cues:
        k, text, i = c["k"], escape(c["text"]), c["t"]
        if k == "li" and not in_list:
            out.append("<ul>")
            in_list = True
        elif k != "li" and in_list:
            out.append("</ul>")
            in_list = False
        if k == "li":
            out.append(f'<li id="p{i}">{text}</li>')
        elif k == "h" or mmsite.ING.match(c["text"]) or mmsite.DIR.match(c["text"]):
            out.append(f'<h2 id="p{i}">{text}</h2>')
        else:
            out.append(f'<p id="p{i}">{text}</p>')
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def copy_photo(r: dict, dist: str):
    """A product's photo from the site-fetch store into the site; a missing one leaves the product without a photo."""
    if not r.get("photo"):
        return
    out = os.path.join(dist, "products", "img", r["photo"])
    try:
        if not os.path.exists(out):
            os.makedirs(os.path.dirname(out), exist_ok=True)
            shutil.copyfile(os.path.join(mmsite.photo_dir(mmsite.default_store()), r["photo"]), out)
    except FileNotFoundError:
        r["photo"] = None


def doc_page(r: dict, base: str, beacon: str) -> str:
    filters = [("platform", platform_name(r)), ("year", year(r))]
    filters += [("series", s) for s in series_labels(r)] + [("category", c) for c in r["categories"]]
    meta = series_labels(r) + ([r["date"]] if r["date"] else [])
    if r["kind"] == "recipe" and r["categories"]:
        meta.append(", ".join(r["categories"]))
    source = f'<a href="{escape(r["url"])}" target="_blank" rel="noopener">medicalmedium.com</a>'
    if r["kind"] == "product":
        meta = [r["category"]] + ([f"Brand: {r['brand']}"] if r.get("brand") else [])
        note = (f'{where_to_buy(r)}'
                f'<p class="source" data-pagefind-ignore>Listed on {source} ({escape(r["category"])}) as of {escape(r["checked"])}. '
                f'Product lists change often: check the live list before buying.</p>')
    else:
        note = f'<p class="source" data-pagefind-ignore>From {source}, fetched {escape(r["checked"])}.</p>'
    if r["kind"] == "product":  # our own copy only: a visitor's browser never asks a shop for a product photo
        img = f'<img class="lead product" src="{photo_src(base, r)}" alt="">' if r.get("photo") else ""
    else:
        img = (f'<img class="lead" src="{escape(r["image"])}" alt="" loading="lazy" referrerpolicy="no-referrer">'
               if r.get("image") else "")
    body = f"""<main class="doc" data-pagefind-body>
<h1>{escape(r["title"])}</h1>
<div hidden data-pagefind-ignore>{"".join(f'<span data-pagefind-filter="{k}">{escape(v)}</span>' for k, v in filters)}<span data-pagefind-meta="date">{escape(r["date"] or "")}</span><span data-pagefind-sort="date">{escape(r["date"] or "0000")}</span></div>
<p class="meta"{"" if r["kind"] == "product" else " data-pagefind-ignore"}>{" · ".join(escape(m) for m in meta)}</p>
{img}
{doc_blocks(r["cues"]) if r["kind"] != "product" else ""}
{note}
</main>"""
    return page(base, f"{r['title']} · {SITE_NAME}", body, beacon)


def recipes_page(recipes: list[dict], base: str, beacon: str, thumbs: set[str]) -> str:
    rows = []
    for r in sorted(recipes, key=lambda r: r["title"].lower()):
        labels = sorted({c.split(" › ")[-1] for c in r["categories"]})
        bits = ([", ".join(labels)] if labels else []) + ([r["date"]] if r["date"] else [])
        ings = escape(" ".join(r.get("ingredients") or []))
        rows.append(
            f'<li data-c="{escape("|".join(r["categories"]))}" data-y="{year(r)}">'
            f'<a href="{doc_href(base, r)}">{escape(r["title"])}</a><small>{escape(" · ".join(bits))}</small>'
            f'<span hidden>{ings}</span></li>')
    groups: dict[str, list[str]] = {}
    for c in sorted({c for r in recipes for c in r["categories"]}):
        group, _, label = c.rpartition(" › ")
        groups.setdefault(group, []).append(c)
    opts = []
    for group, cats in sorted(groups.items(), key=lambda g: (g[0] == "", g[0])):
        inner = "".join(f'<option value="{escape(c)}">{escape(c.split(" › ")[-1])}</option>' for c in cats)
        opts.append(f'<optgroup label="{escape(group or "More")}">{inner}</optgroup>')
    cat_select = (f'<select id="fc" data-key="c" data-param="category" aria-label="Category">'
                  f'<option value="">All categories</option>{"".join(opts)}</select>')
    years = sorted({year(r) for r in recipes}, reverse=True)
    selects = cat_select + "\n" + select("fy", "y", "year", "Years", years)
    return list_page(base, beacon, f"{len(recipes)} recipes", "Recipes", "recipes", "Title or ingredients, e.g. potato garlic",
                     selects, rows, gate=category_tiles(recipes, base, thumbs))


def category_tiles(recipes: list[dict], base: str, thumbs: set[str]) -> str:
    """The site's recipe categories as photo tiles, as on /bg/recepti/; shown until a search or filter starts."""
    from book import web
    here = f"{base}en/recipes/"
    photo = web.photo_picker(base, thumbs)
    by_cat: dict[str, list[dict]] = {}
    for r in sorted(recipes, key=lambda r: r["title"].lower()):
        for c in r["categories"]:
            by_cat.setdefault(c, []).append(r)
    newest = sorted(recipes, key=lambda r: r["date"] or "", reverse=True)
    sections = []
    for group, cs in web.grouped(by_cat, lambda c: c.split(" › ")[-1]):
        rs = lambda c: sorted(by_cat[c], key=lambda r: r["date"] or "", reverse=True) if c in web.NEWEST_FIRST else by_cat[c]
        tiles = [web.tile(f"{here}?category={quote(c)}", c.split(" › ")[-1], f"{len(by_cat[c])} recipes",
                          photo([r["id"] for r in rs(c)])) for c in cs]
        if group == "":
            tiles.append(web.tile(f"{here}?all=1", "All recipes", f"{len(recipes)} recipes", photo([r["id"] for r in newest])))
        heading = f"<h2>{escape(group)}</h2>" if group else ""
        sections.append(f'<section>{heading}<ul class="tiles">{"".join(tiles)}</ul></section>')
    return "\n".join(sections)


def articles_page(articles: list[dict], base: str, beacon: str) -> str:
    articles = sorted(articles, key=lambda r: r["title"].lower())
    articles.sort(key=lambda r: r["date"] or "", reverse=True)
    rows = [
        f'<li data-s="{escape(r["series"])}" data-y="{year(r)}"><a href="{doc_href(base, r)}">{escape(r["title"])}</a>'
        f'<small>{escape(" · ".join([r["series"]] + ([r["date"]] if r["date"] else [])))}</small></li>'
        for r in articles
    ]
    series = sorted({r["series"] for r in articles})
    years = sorted({year(r) for r in articles}, reverse=True)
    selects = select("fs", "s", "series", "Sections", series) + "\n" + select("fy", "y", "year", "Years", years)
    return list_page(base, beacon, f"{len(articles)} articles", "Articles", "articles", "Filter titles", selects, rows)


def photo_src(base: str, r: dict) -> str:
    return f"{base}products/img/{r['photo']}"


def sure_matches(r: dict) -> list[dict]:
    """Bulgarian shops selling the same product (a regional twin counts); a match still marked doubtful waits for review."""
    return [m for m in r.get("bg") or [] if not m.get("doubt")]


def shop_item(m: dict) -> str:
    differs = f'<span class="differs">{escape(m["differs"])}</span>' if m.get("differs") else ""
    meta = " · ".join(x for x in (m.get("size"), m.get("price"), "checked " + m["checked"]) if x)
    return (f'<li><a href="{escape(m["url"])}" target="_blank" rel="noopener">{escape(m["shop"])}</a>'
            f'<span>{escape(m["title"])}</span>{differs}<small>{escape(meta)}</small></li>')


def look_for(r: dict) -> str:
    """What kind of product Medical Medium recommends, so it can be found in any shop."""
    if not r.get("look_for"):
        return ""
    terms = "".join(f'<span lang="bg">{escape(t)}</span>' for t in r.get("bg_terms") or [])
    terms = f'<p class="terms">In Bulgarian shops, search for: {terms}</p>' if terms else ""
    return f'<h2>What to look for</h2><p class="lookfor">{escape(r["look_for"])}</p>{terms}'


def in_his_words(r: dict, base: str) -> str:
    """Anthony's own words on this kind of product, each linked to its moment in the talk."""
    items = []
    for q in r.get("said_text") or []:
        sec = int(q["t"]) // SECTION_S * SECTION_S
        when = f', {escape(q["date"])}' if q.get("date") else ""
        items.append(f'<li><p class="point">{escape(q["point"])}</p><blockquote>“{escape(q["text"])}”</blockquote>'
                     f'<p class="src"><a href="{base}t/{q["talk"]}/#t{sec}">{escape(q["title"])}</a>{when}</p></li>')
    return f'<h2>In his words</h2><ul class="said">{"".join(items)}</ul>' if items else ""


def resolve_said(r: dict, build_dir: str, talk_ids: set, cache: dict) -> None:
    """Fill in the transcript text behind a product's references (the text itself is never committed)."""
    out = []
    for q in r.get("said") or []:
        if q["talk"] not in talk_ids:
            continue
        if q["talk"] not in cache:
            with open(os.path.join(build_dir, "records", q["talk"] + ".json"), encoding="utf-8") as f:
                cache[q["talk"]] = json.load(f)
        t = cache[q["talk"]]
        cues = t["cues"][q["cue_from"]:q["cue_to"] + 1]
        if cues:
            out.append({"talk": q["talk"], "t": cues[0]["t"], "text": " ".join(c["text"].strip() for c in cues),
                        "point": q["point"], "title": t["title"], "date": t.get("date")})
    r["said_text"] = out


def where_to_buy(r: dict) -> str:
    """The product page: what kind of product it is, medicalmedium.com's own link, then Bulgarian shops with the same product."""
    found = ""
    if r.get("shop_title"):
        label = {"search": "Medical Medium's link searches the shop for",
                 "gone": "Medical Medium's link pointed to a product the shop no longer lists"}.get(r.get("shop_via"), "Medical Medium's link opens")
        found = f'<p class="found">{label}: {escape(r["shop_title"])}</p>'
    sure = sure_matches(r)
    bg = ""
    if sure:
        bg = (f'<h2>In Bulgarian shops</h2><ul class="bgshops">{"".join(map(shop_item, sure))}</ul>'
              f'<p class="hint">The same brand and product, found in shops based in Bulgaria; the pack size can differ. '
              f'Prices and stock change: check the shop.</p>')
    return (f'{look_for(r)}{r.get("said_html", "")}<h2>Where to buy</h2>{found}'
            f'<p class="shop"><a href="{escape(r["shop"])}" target="_blank" rel="noopener sponsored">Medical Medium\'s shop link</a></p>'
            f'{bg}')


def product_card(r: dict, base: str) -> str:
    img = (f'<img src="{photo_src(base, r)}" alt="" loading="lazy" width="160" height="160">'
           if r.get("photo") else '<span class="noimg"></span>')
    brand = f'<small>{escape(r["brand"])}</small>' if r.get("brand") else ""
    shops = "".join(f'<span>{escape(s)}</span>' for s in dict.fromkeys(m["shop"] for m in sure_matches(r)))
    bg = f'<span class="bgtags" aria-label="In Bulgarian shops">{shops}</span>' if shops else ""
    words = " ".join([r.get("shop_title") or "", r.get("look_for") or "", *(r.get("bg_terms") or []),
                      *(q["point"] for q in r.get("said") or [])])
    return (f'<li data-c="{escape(r["category"])}" data-w="{"bg" if shops else ""}">'
            f'<a href="{doc_href(base, r)}">{img}<b>{escape(r["title"])}</b>{brand}</a>{bg}'
            f'<span hidden>{escape(words)}</span></li>')


def products_page(products: list[dict], base: str, beacon: str) -> str:
    rows = [product_card(r, base) for r in sorted(products, key=lambda r: (r["title"].lower(), r["category"]))]
    checked = max((r["checked"] for r in products), default="")
    n_bg = sum(bool(sure_matches(r)) for r in products)
    intro = (f'<p class="hint">Medical Medium\'s preferred products, from the lists on medicalmedium.com as of {escape(checked)}. '
             f'Each page says what kind of product it is, so you can find one in any shop, and has medicalmedium.com\'s '
             f'shop link. {n_bg} are sold in Bulgarian shops.</p>\n')
    selects = (select("fc", "c", "category", "Categories", sorted({r["category"] for r in products})) + "\n"
               + select("fw", "w", "where", "Shops", [("bg", "Sold in Bulgarian shops", None)]))
    return list_page(base, beacon, f"{len(products)} products", "Products", "products", "Product or brand, e.g. spirulina",
                     selects, rows, intro, list_class="list products")


def search_page(talks: list[dict], docs: list[dict], base: str, beacon: str) -> str:
    n = {k: sum(d["kind"] == k for d in docs) for k in ("article", "recipe", "product")}
    what = f"{len(talks)} talks" + (f", {n['article']} articles, {n['recipe']} recipes and {n['product']} products" if docs else "")
    body = f"""<main class="search">
<h1>Search {what}</h1>
<form class="filters" role="search" onsubmit="return false">
<input id="q" type="search" placeholder="Ask a question or type words" aria-label="Search" autocomplete="off">
<div class="modes" role="group" aria-label="Search mode"><button type="button" data-mode="meaning" aria-pressed="true">Meaning</button><button type="button" data-mode="words" aria-pressed="false">Words</button></div>
{filter_selects(talks + docs)}
</form>
<p class="hint" id="hint"></p>
<p class="count" id="status" aria-live="polite"></p>
<ol class="results" id="results"></ol>
<button type="button" class="more" id="more" hidden>More results</button>
</main>
<script type="module" src="{base}assets/search.js"></script>"""
    return page(base, SITE_NAME, body, beacon)


def beacon_tag(code: str, base: str) -> str:
    """assets/track.js: GoatCounter page views and click events, never search words (CLAUDE.md)."""
    if not code:
        return ""
    endpoint = escape(f"https://{code}.goatcounter.com/count", quote=True)
    return f'<script src="{base}assets/track.js" data-goatcounter="{endpoint}" defer></script>\n'


# Old paths keep working: the site is linked as d3alek.github.io/mm/... (GitHub redirects those to the
# custom domain), and /en/recepies/ is how it was first written down.
REDIRECTS = {"recipes/": "en/recipes/", "en/recepies/": "en/recipes/", "bg/": "bg/recepti/"}


def redirect_page(to: str) -> str:
    to = escape(to, quote=True)
    return f"""<!doctype html>
<meta charset="utf-8">
<meta name="robots" content="noindex, nofollow">
<title>MM</title>
<link rel="canonical" href="{to}">
<meta http-equiv="refresh" content="0; url={to}">
<script>location.replace("{to}" + location.search + location.hash)</script>
<a href="{to}">{to}</a>
"""


def write(path: str, text: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def build(build_dir: str, dist: str, base: str, goatcounter: str) -> int:
    """Writes the site; returns the number of talk pages."""
    base = "/" + base.strip("/") + "/" if base.strip("/") else "/"
    beacon = beacon_tag(goatcounter, base)
    with open(os.path.join(build_dir, "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    shutil.rmtree(dist, ignore_errors=True)
    shutil.copytree(STATIC, os.path.join(dist, "assets"))
    talks = [t for t in manifest["talks"] if "empty" not in t["flags"]]
    for t in talks:
        with open(os.path.join(build_dir, "records", t["id"] + ".json"), encoding="utf-8") as f:
            write(os.path.join(dist, "t", t["id"], "index.html"), talk_page(json.load(f), base, beacon))
    docs, talk_ids, cache = [], {t["id"] for t in talks}, {}
    for d in manifest.get("pages", []):
        with open(os.path.join(build_dir, "pages", d["id"] + ".json"), encoding="utf-8") as f:
            r = json.load(f)
        copy_photo(r, dist)
        if r["kind"] == "product":
            resolve_said(r, build_dir, talk_ids, cache)
            r["said_html"] = in_his_words(r, base)
        write(os.path.join(dist, "w", r["id"], "index.html"), doc_page(r, base, beacon))
        docs.append(r)
    write(os.path.join(dist, "browse", "index.html"), browse_page(talks, base, beacon))
    write(os.path.join(dist, "articles", "index.html"), articles_page([d for d in docs if d["kind"] == "article"], base, beacon))
    write(os.path.join(dist, "products", "index.html"), products_page([d for d in docs if d["kind"] == "product"], base, beacon))
    write(os.path.join(dist, "index.html"), search_page(talks, docs, base, beacon))
    bg_zip = os.path.join(os.environ.get("MM_RAW", "data/raw"), "recipes-bg.zip")
    if os.path.exists(bg_zip):
        from book import web
        manifest["source"]["recipes_bg"] = web.build(mmsite.default_store(), bg_zip, dist, base, beacon, write)
    img = os.path.join(dist, "bg", "img")
    thumbs = {f[:-4] for f in os.listdir(img)} if os.path.isdir(img) else set()
    write(os.path.join(dist, "en", "recipes", "index.html"),
          recipes_page([d for d in docs if d["kind"] == "recipe"], base, beacon, thumbs))
    for path, to in REDIRECTS.items():
        write(os.path.join(dist, path, "index.html"), redirect_page(base + to))
    write(os.path.join(dist, "robots.txt"), "User-agent: *\nDisallow: /\n")
    write(os.path.join(dist, "source.json"), json.dumps(manifest["source"], sort_keys=True) + "\n")
    return len(talks)
