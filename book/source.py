"""The recipes of the medicalmedium.com store as book entries: which posts are recipes, what role each text
block plays (intro, ingredient, step, ...) and which chapter a recipe belongs to.

Roles come from the English text, so the translation only has to keep the block order.
"""
import re

from pipeline import mmsite

# Fixed headings are drawn by the book in Bulgarian, not translated.
ING_HEAD = re.compile(r"^(ingredients?|you will need)\s*:?$", re.I)
DIR_HEAD = re.compile(r"^(directions?|instructions?|method|preparation|how to make it)\s*:?$", re.I)
CATS_LINE = re.compile(r"^categories?\s*:", re.I)
SERVES = re.compile(r"^(serves|makes|yields?)\b", re.I)
# Pointers to the English books; the book leaves them out.
PROMO = re.compile(
    r"^(get (over )?\d+|find out more|for (more|delicious)|learn (more|how)|you can find|to find out more|discover more|excerpt from|find more)\b"
    r".*\b(book|brain saver|life-changing foods|medical medium|cleanse to heal|liver rescue|thyroid healing|celery juice)", re.I)
TITLE_SUFFIX = re.compile(r"\s*\|\s*Medical Medium 101\s*$|\s+101$", re.I)

# (key, Bulgarian title, category patterns); the first chapter with a matching category takes the recipe.
CHAPTERS = [
    ("healing", "Лечебни напитки и тоници", [r"^Healing Tools$", r"› Healing Water$"]),
    ("smoothies", "Смутита", [r"Smoothies$"]),
    ("drinks", "Сокове, чайове и други напитки", [r"^Drinks ›", r"› Holiday Drinks$", r"› Juices$"]),
    ("breakfast", "Закуска", [r"^Breakfast ›"]),
    ("desserts", "Десерти и печива", [r"^Desserts ›", r"› Desserts$", r"› Baking$", r"› Popsicles$"]),
    ("soups", "Супи и яхнии", [r"Soups & Stews$"]),
    ("salads", "Салати", [r"› Salads$"]),
    ("sauces", "Сосове, дипове и дресинги", [r"Sauces", r"Dips", r"Dressings"]),
    ("snacks", "Леки хапки", [r"^Snacks ›", r"› Snacks$"]),
    ("starters", "Предястия и гарнитури", [r"› Appetizers?$", r"› Side Dishes$"]),
    ("mains", "Основни ястия", [r"^Lunch and Dinner ›", r"› Main Dishes$", r"^International ›"]),
    ("other", "Други рецепти", [r"."]),
]
# Site categories shown on a recipe's page.
TAGS = {
    "Diet › Fat Free": "Без мазнини",
    "Diet › Low Fat": "С малко мазнини",
    "Diet › Grain Free": "Без зърнени",
    "Diet › Raw": "Сурово",
    "Diet › Nut & Seed Free": "Без ядки и семена",
    "Kid Friendly": "За деца",
    "Cleanse Friendly › Morning Cleanse": "Сутрешно прочистване",
    "Cleanse Friendly › 369 Simplified Cleanse": "Прочистване 3:6:9 (опростено)",
    "Cleanse Friendly › 369 Original Cleanse": "Прочистване 3:6:9 (оригинално)",
    "Cleanse Friendly › 369 Advanced Cleanse": "Прочистване 3:6:9 (напреднало)",
    "Cleanse Friendly › 28 Day Cleanse": "28-дневно прочистване",
    "Cleanse Friendly › Heavy Metal Detox Cleanse": "Детокс от тежки метали",
    "Cleanse Friendly › Mono Eating Cleanse": "Моно хранене",
}
CHAPTER_KEYS = [k for k, _, _ in CHAPTERS]


def chapter_of(categories: list[str]) -> str | None:
    for key, _, pats in CHAPTERS[:-1]:
        if any(re.search(p, c) for p in pats for c in categories):
            return key
    return None


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def short_label(text: str) -> bool:
    return text.rstrip().endswith(":") and len(text.split()) <= 8


def roles(blocks: list[tuple[str, str]], title: str) -> list[tuple[str, str]]:
    """(role, text) for the blocks worth printing.

    role: intro | sub (a sub-recipe name or ingredient group) | ing_head | ing | dir_head | step | note.
    ing_head and dir_head carry no text to translate. Posts without an Ingredients heading get both
    headings around their first list.
    """
    out: list[tuple[str, str]] = []
    explicit = any(ING_HEAD.match(t) or mmsite.ING.match(t) for _, t in blocks)
    mode = "intro"
    for i, (kind, text) in enumerate(blocks):
        if CATS_LINE.match(text) or PROMO.match(text) or norm(text) == norm(title):
            continue
        nxt = blocks[i + 1][1] if i + 1 < len(blocks) else ""
        if ING_HEAD.match(text):
            out.append(("ing_head", ""))
            mode = "ing"
        elif mmsite.ING.match(text):  # "Dressing ingredients:" and the like
            if mode != "ing":
                out.append(("ing_head", ""))
            out.append(("sub", text))
            mode = "ing"
        elif DIR_HEAD.match(text):
            out.append(("dir_head", ""))
            mode = "dir"
        elif nxt and (ING_HEAD.match(nxt) or mmsite.ING.match(nxt)) and len(text.split()) <= 10 and mode != "intro":
            out.append(("sub", text))  # the name of the next recipe in a post with several
        elif mode == "intro" and not explicit and kind == "li":
            out.append(("ing_head", ""))
            out.append(("ing", text))
            mode = "ing"
        elif mode == "intro":
            out.append(("intro", text))
        elif mode == "ing":
            if short_label(text):
                out.append(("sub", text))
            elif kind == "li" or len(text.split()) <= 30:
                if not explicit and kind != "li":
                    out.append(("dir_head", ""))
                    out.append(("step", text))
                    mode = "dir"
                else:
                    out.append(("ing", text))
            else:
                out.append(("dir_head", ""))
                out.append(("step", text))
                mode = "dir"
        else:
            if short_label(text):
                out.append(("sub", text))
            elif SERVES.match(text) and len(text.split()) <= 12:
                out.append(("note", text))
            else:
                out.append(("step", text))
    return out


def recipes(store: str) -> list[dict]:
    """Book entries sorted by English title: the site's categorised recipes, plus untagged posts that carry
    both an Ingredients and a Directions heading. Same-title posts with the same ingredients appear once."""
    docs, _ = mmsite.documents(store)
    chosen = []
    for d in docs:
        if d["kind"] != "recipe":
            continue
        texts = [t for _, t in d["blocks"]]
        if not d["categories"] and not (any(mmsite.ING.match(t) for t in texts) and any(DIR_HEAD.match(t) for t in texts)):
            continue
        title = TITLE_SUFFIX.sub("", d["title"]).strip()
        rs = roles([tuple(b) for b in d["blocks"]], title)
        if not any(r == "ing" for r, _ in rs):
            continue
        chosen.append({
            "id": d["id"],
            "title": title,
            "url": d["url"],
            "date": d["date"],
            "image": d["image"],
            "categories": d["categories"],
            "chapter": chapter_of(d["categories"]),
            "roles": rs,
        })
    seen: dict[tuple, dict] = {}
    for r in sorted(chosen, key=lambda r: (-len(r["categories"]), r["id"])):
        key = (norm(r["title"]), tuple(norm(t) for role, t in r["roles"] if role == "ing"))
        seen.setdefault(key, r)
    return sorted(seen.values(), key=lambda r: (norm(r["title"]), r["id"]))
