"""Recipe photos and the PDF: an iPad-shaped page (150 × 210 mm, about the 1.43 of current iPads), one recipe
per page, chapter lists and an alphabetical index with page numbers that link, and PDF bookmarks for the
reader's contents panel.
"""
import datetime as dt
import html
import io
import json
import os
import re
import time

from book import source, translate
from pipeline import mmsite

IMG_W, IMG_H = 900, 600


def image_path(book: str, rid: str) -> str:
    return os.path.join(book, "img", f"{rid}.jpg")


def shrink(data: bytes) -> bytes:
    """Centre crop to 3:2 and scale to IMG_W × IMG_H."""
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = im.size
    if w / h > IMG_W / IMG_H:
        cw = round(h * IMG_W / IMG_H)
        im = im.crop(((w - cw) // 2, 0, (w - cw) // 2 + cw, h))
    else:
        ch = round(w * IMG_H / IMG_W)
        im = im.crop((0, (h - ch) // 2, w, (h - ch) // 2 + ch))
    im = im.resize((IMG_W, IMG_H), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=70, optimize=True, progressive=True)
    return out.getvalue()


def fetch_images(store: str, book: str, pause_s: float = 0.5):
    os.makedirs(os.path.join(book, "img"), exist_ok=True)
    get = mmsite.Client()
    rs = [r for r in source.recipes(store) if r["image"] and not os.path.exists(image_path(book, r["id"]))]
    print(f"{len(rs)} photos to fetch", flush=True)
    failed = []
    for i, r in enumerate(rs, 1):
        try:
            status, body = get(r["image"])
            if status != 200:
                raise RuntimeError(f"HTTP {status}")
            data = shrink(body)
        except Exception as e:  # noqa: BLE001 - a recipe without a photo still prints
            failed.append((r["id"], r["image"], str(e)[:100]))
            continue
        with open(image_path(book, r["id"]), "wb") as f:
            f.write(data)
        if i % 50 == 0:
            print(f"{i}/{len(rs)}", flush=True)
        time.sleep(pause_s)
    for f in failed:
        print("no photo:", *f, flush=True)


# ---------- HTML ----------

E = html.escape
BG_LETTERS = "абвгдежзийклмнопрстуфхцчшщъьюя"


def sort_key(title: str) -> tuple:
    t = re.sub(r"^[^\wа-яА-Я]+", "", title.lower())
    return tuple(BG_LETTERS.index(c) if c in BG_LETTERS else 100 + ord(c) for c in t)


def first_letter(title: str) -> str:
    t = re.sub(r"^[^\wа-яА-Я]+", "", title)
    c = t[:1].upper()
    return c if c.lower() in BG_LETTERS else "#"


def recipe_html(r: dict, t: dict, book: str, chapter_title: str) -> str:
    bg = iter(t["blocks"])
    parts = [f'<section class="recipe" id="r-{r["id"]}">']
    parts.append(f'<div class="crumb"><a href="#ch-{t["chapter"]}">{E(chapter_title)}</a></div>')
    img = image_path(book, r["id"])
    if os.path.exists(img):
        parts.append(f'<img class="photo" src="file://{E(os.path.abspath(img))}" alt="">')
    parts.append(f'<h2>{E(t["title"])}</h2>')
    tags = [source.TAGS[c] for c in r["categories"] if c in source.TAGS]
    if tags:
        parts.append('<div class="tags">' + "".join(f"<span>{E(x)}</span>" for x in tags) + "</div>")
    open_list = None  # "ul" | "ol"

    def close():
        nonlocal open_list
        if open_list:
            parts.append(f"</{open_list}>")
            open_list = None

    def want(kind):
        nonlocal open_list
        if open_list != kind:
            close()
            parts.append(f'<{kind} class="{"ings" if kind == "ul" else "steps"}">')
            open_list = kind

    later: list[str] = []
    for role, _ in r["roles"]:
        if role == "intro" and (parts[-1].startswith('<p class="intro">') or later):
            later.append(E(next(bg)))
            continue
        if role == "ing_head":
            close()
            parts.append('<h3 class="ing-head">Продукти</h3>')
            continue
        if role == "dir_head":
            close()
            parts.append('<h3 class="dir-head">Приготвяне</h3>')
            continue
        text = E(next(bg))
        if role == "intro":
            close()
            parts.append(f'<p class="intro">{text}</p>')
        elif role == "sub":
            close()
            parts.append(f'<h4>{text}</h4>')
        elif role == "ing":
            want("ul")
            parts.append(f"<li>{text}</li>")
        elif role == "step":
            want("ol")
            parts.append(f"<li>{text}</li>")
        else:
            close()
            parts.append(f'<p class="note">{text}</p>')
    close()
    if later:
        parts.append('<h3 class="more">Още за рецептата</h3>')
        parts.extend(f'<p class="intro">{t}</p>' for t in later)
    parts.append(f'<p class="source">Оригинал: <a href="{E(r["url"])}">{E(r["url"].removeprefix("https://www."))}</a></p>')
    parts.append("</section>")
    return "\n".join(parts)


def toc_line(href: str, title: str, cls: str = "") -> str:
    return f'<li class="{cls}"><a href="#{href}">{E(title)}</a></li>'


def document(store: str, book: str, limit: int | None = None) -> str:
    rs = source.recipes(store)
    entries = []
    for r in rs:
        t = translate.cached(book, r)
        if t:
            entries.append((r, t))
    missing = len(rs) - len(entries)
    if limit:
        entries = entries[:limit]
    titles = {k: name for k, name, _ in source.CHAPTERS}
    chapters = {k: [] for k in source.CHAPTER_KEYS}
    for r, t in entries:
        chapters[t["chapter"]].append((r, t))
    for k in chapters:
        chapters[k].sort(key=lambda rt: sort_key(rt[1]["title"]))
    used = [k for k in source.CHAPTER_KEYS if chapters[k]]
    today = dt.date.today()

    css = open(os.path.join(os.path.dirname(__file__), "book.css"), encoding="utf-8").read()
    fonts = os.path.abspath(os.path.join(book, "fonts"))
    css = css.replace("FONTS", "file://" + fonts)
    out = [f'<!DOCTYPE html><html lang="bg"><head><meta charset="utf-8"><title>Рецепти на Медицинския медиум</title>'
           f'<meta name="author" content="medicalmedium.com, превод на български"><style>{css}</style></head><body>']

    cover_imgs = [image_path(book, r["id"]) for r, _ in entries if os.path.exists(image_path(book, r["id"]))]
    picks = [cover_imgs[i * len(cover_imgs) // 6] for i in range(6)] if len(cover_imgs) >= 6 else []
    out.append('<section class="cover">')
    if picks:
        out.append('<div class="mosaic">' + "".join(f'<img src="file://{E(os.path.abspath(p))}" alt="">' for p in picks) + "</div>")
    out.append(f'<h1 class="title">Рецепти на Медицинския медиум</h1>'
               f'<p class="sub">{len(entries)} рецепти от medicalmedium.com, преведени на български</p>'
               f'<p class="date">{today.day}.{today.month:02d}.{today.year}</p></section>')

    out.append('<section class="front"><h1 class="plain">Как да четете книгата</h1>'
               '<p>Рецептите са от сайта на Медицинския медиум (Anthony William), medicalmedium.com. '
               'Преведени са на български автоматично, с изкуствен интелект, затова някои думи може да звучат '
               'необичайно. Под всяка рецепта има връзка към оригинала на английски.</p>'
               '<p>Докоснете име в съдържанието или в азбучния указател, за да отидете на рецептата. '
               'Името на раздела над всяка рецепта ви връща към списъка на раздела.</p>'
               '<h3>Мерки</h3><table class="measures">'
               '<tr><td>1 чаша</td><td>240 мл</td></tr>'
               '<tr><td>½ чаша</td><td>120 мл</td></tr>'
               '<tr><td>¼ чаша</td><td>60 мл</td></tr>'
               '<tr><td>1 с. л. (супена лъжица)</td><td>15 мл</td></tr>'
               '<tr><td>1 ч. л. (чаена лъжица)</td><td>5 мл</td></tr>'
               '</table><p class="small">Чашата в рецептите е американската мерна чаша, 240 мл: малко повече от '
               'обикновена водна чаша.</p>'
               '<h3>Етикети</h3><p class="tags">' + "".join(f"<span>{E(x)}</span> " for x in dict.fromkeys(source.TAGS.values()))
               + '</p><p class="small">Етикетите идват от категориите на сайта.</p></section>')

    out.append('<section class="contents"><h1 class="plain">Съдържание</h1><ul class="toc">')
    for k in used:
        out.append(toc_line(f"ch-{k}", f"{titles[k]} ({len(chapters[k])})", "big"))
    out.append(toc_line("index", "Азбучен указател", "big"))
    out.append("</ul></section>")

    for k in used:
        out.append(f'<section class="chapter" id="ch-{k}"><h1>{E(titles[k])}</h1><ul class="toc">')
        out.extend(toc_line(f'r-{r["id"]}', t["title"]) for r, t in chapters[k])
        out.append("</ul></section>")
        for r, t in chapters[k]:
            out.append(recipe_html(r, t, book, titles[k]))

    out.append('<section class="index" id="index"><h1>Азбучен указател</h1>')
    letter = None
    for r, t in sorted(entries, key=lambda rt: sort_key(rt[1]["title"])):
        fl = first_letter(t["title"])
        if fl != letter:
            if letter is not None:
                out.append("</ul>")
            out.append(f'<h3 class="letter">{E(fl)}</h3><ul class="toc">')
            letter = fl
        out.append(toc_line(f'r-{r["id"]}', t["title"]))
    out.append("</ul></section></body></html>")
    if missing:
        print(f"{missing} recipes have no translation yet and are left out", flush=True)
    return "\n".join(out)


def pdf(store: str, book: str, out_path: str, limit: int | None = None):
    import weasyprint
    doc = document(store, book, limit)
    with open(out_path.removesuffix(".pdf") + ".html", "w", encoding="utf-8") as f:
        f.write(doc)
    t0 = time.time()
    weasyprint.HTML(string=doc, base_url=os.path.abspath(book)).write_pdf(
        out_path, jpeg_quality=70, optimize_images=False, pdf_variant=None)
    print(f"{out_path}: {os.path.getsize(out_path) / 1e6:.1f} MB in {time.time() - t0:.0f} s", flush=True)
