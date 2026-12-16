"""The Bulgarian recipes as a section of the site: /bg/ lists every recipe with a photo and filters by words
(title, ingredients, tags), chapter and tag as you type; /bg/r/<id>/ is one recipe."""
import hashlib
import os
import zipfile
from html import escape as E

from book import source, translate
from book.blocks import recipe_body, sort_key
from book.publish import PDF_URL

CHAPTERS = {k: name for k, name, _ in source.CHAPTERS}


def shell(base: str, title: str, body: str, beacon: str, scripts: str = "") -> str:
    return f"""<!doctype html>
<html lang="bg">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{E(title)}</title>
<link rel="stylesheet" href="{base}assets/style.css">
<link rel="stylesheet" href="{base}assets/bg.css">
</head>
<body class="bg">
<header class="top"><a class="brand" href="{base}bg/">Рецепти</a><nav><a href="{PDF_URL}">PDF</a><a href="{base}recipes/" lang="en">English</a></nav></header>
{body}
{scripts}{beacon}</body>
</html>
"""


def recipe_page(r: dict, t: dict, base: str, beacon: str) -> str:
    chapter = CHAPTERS[t["chapter"]]
    img = (f'<img class="lead" src="{E(r["image"])}" alt="" referrerpolicy="no-referrer">' if r["image"] else "")
    body = f"""<main class="doc recipe-bg">
<p class="crumb"><a href="{base}bg/?c={t["chapter"]}">↑ {E(chapter)}</a></p>
{img}
<h1>{E(t["title"])}</h1>
{recipe_body(r, t)}
<p class="source">Оригинал на английски: <a href="{E(r["url"])}" target="_blank" rel="noopener">medicalmedium.com</a>
· <a href="{base}w/{r["id"]}/" lang="en">{E(r["title"])}</a></p>
</main>"""
    return shell(base, f"{t['title']} · Рецепти", body, beacon)


def list_page(entries: list[tuple[dict, dict]], base: str, beacon: str, thumbs: set[str]) -> str:
    rows = []
    for r, t in sorted(entries, key=lambda rt: sort_key(rt[1]["title"])):
        tags = [source.TAGS[c] for c in r["categories"] if c in source.TAGS]
        ings = " ".join(b for (role, _), b in zip([x for x in r["roles"] if x[1]], t["blocks"]) if role == "ing")
        img = (f'<img src="{base}bg/img/{r["id"]}.jpg" alt="" loading="lazy" width="120" height="80">'
               if r["id"] in thumbs else '<span class="noimg"></span>')
        rows.append(
            f'<li data-c="{t["chapter"]}" data-t="{E("|".join(tags))}"><a href="{base}bg/r/{r["id"]}/">{img}'
            f'<span><b>{E(t["title"])}</b><small>{E(" · ".join([CHAPTERS[t["chapter"]]] + tags))}</small></span></a>'
            f'<span hidden>{E(ings)}</span></li>')
    used = [k for k in source.CHAPTER_KEYS if any(t["chapter"] == k for _, t in entries)]
    ch_opts = "".join(f'<option value="{k}">{E(CHAPTERS[k])}</option>' for k in used)
    tag_opts = "".join(f'<option value="{E(v)}">{E(v)}</option>' for v in dict.fromkeys(source.TAGS.values()))
    body = f"""<main class="browse">
<h1>{len(entries)} рецепти</h1>
<form class="filters" onsubmit="return false">
<input id="q" type="search" placeholder="Търсете: име или продукт, напр. картофи чесън" aria-label="Търсене" autocomplete="off">
<select id="fc" data-key="c" data-param="c" aria-label="Раздел"><option value="">Всички раздели</option>{ch_opts}</select>
<select id="ft" data-key="t" data-param="t" aria-label="Етикет"><option value="">Всички етикети</option>{tag_opts}</select>
</form>
<p id="count" class="count" data-noun="рецепти" data-of="от" data-stem="bg"></p>
<ul id="list" class="list cards">
{chr(10).join(rows)}
</ul>
<p class="hint">Рецептите са от medicalmedium.com, преведени на български автоматично. Чаша = 240 мл, с. л. = 15 мл, ч. л. = 5 мл.
Цялата книга за таблет: <a href="{PDF_URL}">PDF</a>.</p>
</main>"""
    return shell(base, "Рецепти на Медицинския медиум", body, beacon, f'<script src="{base}assets/browse.js" defer></script>\n')


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def build(store: str, bg_zip: str, dist: str, base: str, beacon: str, write) -> dict:
    """Writes dist/bg/; returns {"recipes": n, "sha256": zip digest} for source.json."""
    translations = translate.from_zip(bg_zip)
    entries = [(r, t) for r in source.recipes(store) if (t := translate.current(r, translations))]
    thumbs = set()
    with zipfile.ZipFile(bg_zip) as z:
        for name in z.namelist():
            if name.startswith("thumbs/") and name.endswith(".jpg"):
                rid = os.path.basename(name)[:-4]
                out = os.path.join(dist, "bg", "img", rid + ".jpg")
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with open(out, "wb") as f:
                    f.write(z.read(name))
                thumbs.add(rid)
    for r, t in entries:
        write(os.path.join(dist, "bg", "r", r["id"], "index.html"), recipe_page(r, t, base, beacon))
    write(os.path.join(dist, "bg", "index.html"), list_page(entries, base, beacon, thumbs))
    return {"recipes": len(entries), "sha256": sha256(bg_zip)}
