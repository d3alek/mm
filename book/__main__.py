"""Bulgarian recipe book for a tablet: python -m book translate | images | pdf | publish.

MM_SITE: the medicalmedium.com page store (make site-fetch). MM_BOOK: translations, photos, fonts and the PDF.
"""
import argparse
import os

from pipeline import mmsite


def main():
    ap = argparse.ArgumentParser(prog="book")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("translate", help="Opus translations of new or changed recipes")
    t.add_argument("--parallel", type=int, default=4)
    t.add_argument("--limit", type=int)
    sub.add_parser("images", help="download and shrink the recipe photos")
    p = sub.add_parser("pdf", help="render the book")
    p.add_argument("--out")
    p.add_argument("--limit", type=int, help="first N recipes only, for a quick look")
    sub.add_parser("publish", help="upload translations, small photos and the PDF as the recipes-bg release")
    a = ap.parse_args()
    store = mmsite.default_store()
    book = os.environ.get("MM_BOOK", "data/book")
    if a.cmd == "translate":
        from book import translate
        translate.run(store, book, a.parallel, a.limit)
    elif a.cmd == "images":
        from book import render
        render.fetch_images(store, book)
    elif a.cmd == "publish":
        from book import publish
        publish.run(book)
    else:
        from book import render
        render.pdf(store, book, a.out or os.path.join(book, "recepti-medicinskiyat-medium.pdf"), a.limit)


main()
