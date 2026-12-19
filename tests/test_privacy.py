"""Visitors' search words must never leave the browser (CLAUDE.md)."""
import os
import re
import unittest

from pipeline import build_site

SITE = os.path.join(os.path.dirname(__file__), "..", "site")


class Analytics(unittest.TestCase):
    def test_only_our_own_script_loads(self):
        tag = build_site.beacon_tag("mm", "/")
        self.assertEqual(tag.count("<script"), 1)
        self.assertIn('src="/assets/track.js"', tag)

    def test_track_js_never_reads_search_text_or_full_urls(self):
        with open(os.path.join(SITE, "track.js"), encoding="utf-8") as f:
            js = f.read()
        code = "\n".join(line for line in js.splitlines() if not line.lstrip().startswith("//"))
        for leak in ("location.search", "location.href", "r.search", "r.href", ".value", '"input"', "keyup",
                     "keydown", "searchParams", "goatcounter.count", "count.js"):
            self.assertNotIn(leak, code, leak)


class ProductPhotos(unittest.TestCase):
    """A photo loaded from a shop or medicalmedium.com tells them which product a visitor looks at."""
    PRODUCT = {"id": "p1", "kind": "product", "title": "Spirulina", "category": "Supplements", "brand": "Vimergy",
               "shop": "https://geni.us/x", "shop_title": "Vimergy Spirulina", "shop_via": "page",
               "image": "https://www.medicalmedium.com/img/spirulina.jpg", "photo": "abc.jpg", "checked": "2026-12-18",
               "url": "https://www.medicalmedium.com/preferred/supplements", "series": "Products", "date": None,
               "categories": ["Supplements"], "cues": [], "path": "medicalmedium.com/preferred/supplements",
               "bg": [{"shop": "shop.bg", "url": "https://shop.bg/p", "title": "Vimergy Spirulina", "size": "250 g",
                       "price": "20 EUR", "checked": "2026-12-18"}]}

    def assert_own_images_only(self, html):
        import re
        for src in re.findall(r'<img[^>]*src="([^"]*)"', html):
            self.assertTrue(src.startswith("/products/img/"), src)

    def test_product_list_and_page_use_our_copies(self):
        self.assert_own_images_only(build_site.products_page([self.PRODUCT], "/", ""))
        self.assert_own_images_only(build_site.doc_page(self.PRODUCT, "/", ""))

    def test_no_photo_without_our_copy(self):
        r = dict(self.PRODUCT, photo=None)
        self.assertNotIn("<img", build_site.doc_page(r, "/", ""))
        self.assertNotIn("<img", build_site.products_page([r], "/", ""))


class ProductList(unittest.TestCase):
    def test_one_list_row_per_product(self):
        """browse.js counts and filters every li in #list, so a card must not nest list items."""
        html = build_site.products_page([ProductPhotos.PRODUCT, dict(ProductPhotos.PRODUCT, id="p2", bg=[])], "/", "")
        self.assertEqual(len(re.findall(r"<li[ >]", html)), 2)
        self.assertIn('data-w="bg|near"', html)

    def test_near_matches_are_labelled(self):
        near = {"shop": "prirodnik.com", "url": "https://prirodnik.com/p", "title": "Vimergy Spirulina 500 g", "size": "500 g",
                "price": "€30.00", "checked": "2026-12-19", "kind": "variant", "differs": "500 g instead of 250 g."}
        r = dict(ProductPhotos.PRODUCT, bg=[near])
        card = build_site.products_page([r], "/", "")
        self.assertIn('data-w="near"', card)
        self.assertIn("≈ prirodnik.com", card)
        page = build_site.doc_page(r, "/", "")
        self.assertNotIn("<h2>In Bulgarian shops</h2>", page)
        self.assertIn("Similar, in Bulgarian shops", page)
        self.assertIn("Same brand, other variant", page)
        self.assertIn("500 g instead of 250 g.", page)
