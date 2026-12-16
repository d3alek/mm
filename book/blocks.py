"""Recipe HTML shared by the PDF and the website: the role-tagged English blocks filled with the Bulgarian text."""
import html
import re

from book import source

E = html.escape
BG_LETTERS = "абвгдежзийклмнопрстуфхцчшщъьюя"


def sort_key(title: str) -> tuple:
    t = re.sub(r"^[^\wа-яА-Я]+", "", title.lower())
    return tuple(BG_LETTERS.index(c) if c in BG_LETTERS else 100 + ord(c) for c in t)


def first_letter(title: str) -> str:
    t = re.sub(r"^[^\wа-яА-Я]+", "", title)
    c = t[:1].upper()
    return c if c.lower() in BG_LETTERS else "#"


def recipe_body(r: dict, t: dict) -> str:
    """Tags, short intro, ingredients, numbered steps, then the rest of the intro under its own heading."""
    bg = iter(t["blocks"])
    parts = []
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
        if role == "intro" and (parts and parts[-1].startswith('<p class="intro">') or later):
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
        parts.extend(f'<p class="intro">{x}</p>' for x in later)
    return "\n".join(parts)
