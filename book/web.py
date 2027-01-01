"""The Bulgarian recipes as a section of the site.

/bg/recepti/    a search bar over every recipe (title, ingredients, tags) and the site's recipe categories
/bg/c/<slug>/   one category: its recipes as photo cards, with a filter
/bg/r/<id>/     one recipe

The categories are medicalmedium.com's own, so a recipe sits in as many as the site puts it in (the PDF's
chapters give each recipe exactly one place instead).
"""
import hashlib
import os
import re
import zipfile
from html import escape as E

from book import source, translate
from book.blocks import recipe_body, sort_key
from book.publish import PDF_URL
from pipeline.build_site import header

# Site category groups, in the order the index shows them; "" holds the site's ungrouped categories.
GROUPS = [
    ("", ""),
    ("Breakfast", "Закуска"),
    ("Lunch and Dinner", "Обяд и вечеря"),
    ("Snacks", "Хапки"),
    ("Desserts", "Десерти"),
    ("Drinks", "Напитки"),
    ("Courses", "По вид ястие"),
    ("Diet", "Според диетата"),
    ("Cleanse Friendly", "За прочистване"),
    ("Holiday Recipes", "Празнични рецепти"),
    ("International", "Международна кухня"),
]
LABELS = {
    "New Recipes": "Нови рецепти",
    "Healing Tools": "Лечебни средства",
    "Smoothies": "Смутита",
    "Kid Friendly": "За деца",
    "Bagels": "Гевречета (бейгъли)",
    "Bakes": "Запеканки",
    "Breads": "Хлябове",
    "Breakfast - Fruit": "Плодове",
    "Cereal and Porridge": "Мюсли и каши",
    "Eggs": "Като с яйца (без яйца)",
    "Juices": "Сокове",
    "Muffins": "Мъфини",
    "Pancakes": "Палачинки",
    "Potatoes": "Картофи",
    "Skillets": "В тиган",
    "Toast": "Тостове",
    "Waffles": "Гофрети",
    "Bowls": "Купички",
    "Burgers & Fries": "Бургери и картофки",
    "Casserole": "Гювечи и запеканки",
    "Hot Pockets": "Пълнени питки",
    "Pasta": "Паста",
    "Pizza": "Пица",
    "Salads": "Салати",
    "Sandwiches": "Сандвичи",
    "Sauces, Dips and Condiments": "Сосове, дипове и подправки",
    "Soups & Stews": "Супи и яхнии",
    "Tacos & Nachos": "Тако и начос",
    "Wraps": "Рулца",
    "Adrenal Snacks": "Хапки за надбъбречните жлези",
    "Fruit": "Плодове",
    "Hummus": "Хумус",
    "Cakes and Cupcakes": "Торти и кексчета",
    "Donuts": "Понички",
    "Candy": "Бонбони",
    "Cookies": "Бисквитки",
    "Ice cream": "Сладолед",
    "Pies and Pastries": "Пайове и сладкиши",
    "Popsicles": "Ледени близалки",
    "Healing Water": "Лечебни води",
    "Hot Drinks": "Топли напитки",
    "Milk": "Растителни млека",
    "Mocktails": "Безалкохолни коктейли",
    "Slushies": "Ледени напитки",
    "Teas": "Чайове",
    "Appetizer": "Предястия",
    "Baking": "Печива",
    "Main Dishes": "Основни ястия",
    "Sauces and Dips": "Сосове и дипове",
    "Side Dishes": "Гарнитури",
    "Snacks": "Хапки",
    "Fat Free": "Без мазнини",
    "Low Fat": "С малко мазнини",
    "Grain Free": "Без зърнени",
    "Nut & Seed Free": "Без ядки и семена",
    "Raw": "Сурово",
    "28 Day Cleanse": "28-дневно прочистване",
    "369 Advanced Cleanse": "Прочистване 3:6:9 (напреднало)",
    "369 Original Cleanse": "Прочистване 3:6:9 (оригинално)",
    "369 Simplified Cleanse": "Прочистване 3:6:9 (опростено)",
    "Heavy Metal Detox Cleanse": "Прочистване от тежки метали",
    "Mono Eating Cleanse": "Моно хранене",
    "Morning Cleanse": "Сутрешно прочистване",
    "4th of July": "4 юли",
    "Celebrations": "Тържества",
    "Christmas": "Коледа",
    "Easter": "Великден",
    "Game Day": "За гледане на мач",
    "Holiday Drinks": "Празнични напитки",
    "Potluck": "За споделена трапеза",
    "St. Patricks Day": "Денят на Свети Патрик",
    "Thanksgiving": "Денят на благодарността",
    "Valentine's Day Recipes": "Свети Валентин",
    "Asian": "Азиатска",
    "Indian": "Индийска",
    "International - American": "Американска",
    "International - Middle Eastern": "Близкоизточна",
    "Italian": "Италианска",
    "Mexican": "Мексиканска",
}
NEWEST_FIRST = {"New Recipes"}
OTHER = "Други рецепти"  # recipes the site puts in no category
ALL = "Всички рецепти"


def split(category: str) -> tuple[str, str]:
    group, _, label = category.rpartition(" › ")
    return group, label


def label_bg(category: str) -> str:
    """A new site category nobody has translated yet shows in English rather than breaking the build."""
    return LABELS.get(split(category)[1], split(category)[1])


def slug(category: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", category.lower()).strip("-")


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
{header(base)}
{body}
{scripts}{beacon}</body>
</html>
"""


def recipe_page(r: dict, t: dict, base: str, beacon: str) -> str:
    img = f'<img class="lead" src="{E(r["image"])}" alt="" referrerpolicy="no-referrer">' if r["image"] else ""
    cats = [c for c in r["categories"] if c not in source.TAGS]
    links = " · ".join(f'<a href="{base}bg/c/{slug(c)}/">{E(label_bg(c))}</a>' for c in cats)
    body = f"""<main class="doc recipe-bg">
<p class="crumb"><a href="{base}bg/recepti/">↑ Рецепти</a></p>
{img}
<h1>{E(t["title"])}</h1>
{recipe_body(r, t)}
{f'<p class="cats">Категории: {links}</p>' if links else ""}
<p class="source">Оригинал на английски: <a href="{E(r["url"])}" target="_blank" rel="noopener">medicalmedium.com</a>
· <a href="{base}w/{r["id"]}/" lang="en">{E(r["title"])}</a></p>
</main>"""
    return shell(base, f"{t['title']} · Рецепти", body, beacon)


def card(r: dict, t: dict, base: str, thumbs: set[str]) -> str:
    tags = [source.TAGS[c] for c in r["categories"] if c in source.TAGS]
    ings = " ".join(b for (role, _), b in zip([x for x in r["roles"] if x[1]], t["blocks"]) if role == "ing")
    img = (f'<img src="{base}bg/img/{r["id"]}.jpg" alt="" loading="lazy" width="120" height="80">'
           if r["id"] in thumbs else '<span class="noimg"></span>')
    return (f'<li data-t="{E("|".join(tags))}"><a href="{base}bg/r/{r["id"]}/">{img}'
            f'<span><b>{E(t["title"])}</b><small>{E(" · ".join(tags))}</small></span></a>'
            f'<span hidden>{E(ings)}</span></li>')


def search_form(placeholder: str, tag_select: bool) -> str:
    tags = "".join(f'<option value="{E(v)}">{E(v)}</option>' for v in dict.fromkeys(source.TAGS.values()))
    select = (f'<select id="ft" data-key="t" data-param="t" aria-label="Етикет"><option value="">Всички етикети</option>'
              f'{tags}</select>') if tag_select else ""
    return (f'<form class="filters" role="search" onsubmit="return false">'
            f'<input id="q" type="search" placeholder="{E(placeholder)}" aria-label="Търсене" autocomplete="off">'
            f'{select}</form>')


def recipe_list(cards: list[str], gated: bool = False) -> str:
    """The cards and their count; gated lists (the index) stay hidden until something is typed."""
    gate = ' data-gate="cats"' if gated else ""
    return (f'<p id="count" class="count" data-noun="рецепти" data-of="от" data-stem="bg"{gate}></p>\n'
            f'<ul id="list" class="list cards">\n{chr(10).join(cards)}\n</ul>')


def tile(href: str, name: str, count: str, thumb: str | None) -> str:
    img = f'<img src="{thumb}" alt="" loading="lazy" width="360" height="240">' if thumb else '<span class="noimg"></span>'
    return f'<li><a href="{href}">{img}<b>{E(name)}</b><small>{E(count)}</small></a></li>'


def grouped(categories, label) -> list[tuple[str, list[str]]]:
    """Site categories by group, groups in GROUPS order, each group sorted by label with New Recipes first."""
    by_group: dict[str, list[str]] = {}
    for c in categories:
        by_group.setdefault(split(c)[0], []).append(c)
    known = [g for g, _ in GROUPS]
    return [(g, sorted(by_group[g], key=lambda c: (c not in NEWEST_FIRST, sort_key(label(c)))))
            for g in known + sorted(g for g in by_group if g not in known) if g in by_group]


def photo_picker(base: str, thumbs: set[str]):
    """ids -> the first photo among them that no earlier tile shows, so neighbouring tiles differ."""
    used: set[str] = set()

    def pick(ids) -> str | None:
        ids = [i for i in ids if i in thumbs]
        rid = next((i for i in ids if i not in used), ids[0] if ids else None)
        if not rid:
            return None
        used.add(rid)
        return f"{base}bg/img/{rid}.jpg"
    return pick


def ordered(category: str, entries: list[tuple[dict, dict]]) -> list[tuple[dict, dict]]:
    if category in NEWEST_FIRST:
        return sorted(entries, key=lambda rt: (rt[0]["date"] or "", rt[0]["id"]), reverse=True)
    return sorted(entries, key=lambda rt: sort_key(rt[1]["title"]))


def categories(entries: list[tuple[dict, dict]]) -> dict[str, list[tuple[dict, dict]]]:
    """Site category -> its recipes, plus OTHER for recipes in none."""
    out: dict[str, list] = {}
    for r, t in entries:
        for c in r["categories"] or [OTHER]:
            out.setdefault(c, []).append((r, t))
    return {c: ordered(c, rts) for c, rts in out.items()}


def index_page(entries, cats, base, beacon, thumbs) -> str:
    photo = photo_picker(base, thumbs)
    ids = lambda rts: [r["id"] for r, _ in rts]
    sections = []
    for group, cs in grouped([c for c in cats if c != OTHER], label_bg):
        tiles = [tile(f"{base}bg/c/{slug(c)}/", label_bg(c), f"{len(cats[c])} рецепти", photo(ids(cats[c]))) for c in cs]
        if group == "":
            tiles.append(tile(f"{base}bg/c/all/", ALL, f"{len(entries)} рецепти", photo(ids(ordered(ALL, entries)))))
            if OTHER in cats:
                tiles.append(tile(f"{base}bg/c/other/", OTHER, f"{len(cats[OTHER])} рецепти", photo(ids(cats[OTHER]))))
        name = dict(GROUPS).get(group, group)
        heading = f"<h2>{E(name)}</h2>" if name else ""
        sections.append(f'<section>{heading}<ul class="tiles">{"".join(tiles)}</ul></section>')
    cards = [card(r, t, base, thumbs) for r, t in sorted(entries, key=lambda rt: sort_key(rt[1]["title"]))]
    body = f"""<main class="browse bg-index">
<h1>Рецепти на Лечителя медиум</h1>
{search_form("Търсете: име или продукт, напр. картофи чесън", tag_select=False)}
{recipe_list(cards, gated=True)}
<div id="cats">
{chr(10).join(sections)}
<p class="hint">{len(entries)} рецепти от medicalmedium.com, преведени на български автоматично. Чаша = 240 мл, с. л. = 15 мл,
ч. л. = 5 мл. Цялата книга за таблет: <a href="{PDF_URL}">PDF</a>.</p>
</div>
</main>"""
    return shell(base, "Рецепти на Лечителя медиум", body, beacon, f'<script src="{base}assets/browse.js" defer></script>\n')


def category_page(name: str, rts, base, beacon, thumbs, note: str = "") -> str:
    body = f"""<main class="browse">
<p class="crumb"><a href="{base}bg/recepti/">↑ Рецепти</a></p>
<h1>{E(name)}</h1>
{note}{search_form("Търсете в " + name.lower(), tag_select=True)}
{recipe_list([card(r, t, base, thumbs) for r, t in rts])}
</main>"""
    return shell(base, f"{name} · Рецепти", body, beacon, f'<script src="{base}assets/browse.js" defer></script>\n')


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
    cats = categories(entries)
    for c, rts in cats.items():
        page_slug = "other" if c == OTHER else slug(c)
        name = OTHER if c == OTHER else label_bg(c)
        note = '<p class="hint">Най-новите са първи.</p>\n' if c in NEWEST_FIRST else ""
        write(os.path.join(dist, "bg", "c", page_slug, "index.html"), category_page(name, rts, base, beacon, thumbs, note))
    write(os.path.join(dist, "bg", "c", "all", "index.html"),
          category_page(ALL, ordered(ALL, entries), base, beacon, thumbs))
    write(os.path.join(dist, "bg", "recepti", "index.html"), index_page(entries, cats, base, beacon, thumbs))
    return {"recipes": len(entries), "sha256": sha256(bg_zip)}
