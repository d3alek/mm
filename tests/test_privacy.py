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
        self.assertIn('data-w="bg"', html)

    def test_doubtful_match_waits_and_type_is_described(self):
        doubtful = dict(ProductPhotos.PRODUCT["bg"][0], doubt="The shop gives no mg per capsule.")
        r = dict(ProductPhotos.PRODUCT, bg=[doubtful], look_for="Spirulina powder grown in Hawaii, nothing added.",
                 bg_terms=["спирулина на прах"])
        card = build_site.products_page([r], "/", "")
        self.assertIn('data-w=""', card)
        self.assertNotIn("shop.bg", card)
        page = build_site.doc_page(r, "/", "")
        self.assertNotIn("In Bulgarian shops</h2>", page)
        self.assertIn("What to look for", page)
        self.assertIn("спирулина на прах", page)


class InHisWords(unittest.TestCase):
    def test_quote_comes_from_the_talk_record_and_links_to_its_moment(self):
        import tempfile, json as j
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "records"))
            cues = [{"t": 60.0, "e": 64.0, "text": "intro"}, {"t": 95.5, "e": 99.0, "text": "No oil in nut butter."},
                    {"t": 99.0, "e": 102.0, "text": "Check the jar."}]
            with open(os.path.join(d, "records", "talk1.json"), "w") as f:
                j.dump({"id": "talk1", "title": "Nut Butters", "date": "2022-12-02", "cues": cues}, f)
            r = dict(ProductPhotos.PRODUCT, said=[{"talk": "talk1", "cue_from": 1, "cue_to": 2, "point": "No added oil."},
                                                  {"talk": "gone", "cue_from": 0, "cue_to": 0, "point": "x"}])
            build_site.resolve_said(r, d, {"talk1"}, {})
            html = build_site.in_his_words(r, "/")
        self.assertIn("No oil in nut butter. Check the jar.", html)
        self.assertIn('href="/t/talk1/#t90"', html)
        self.assertEqual(len(r["said_text"]), 1)
