"""Visitors' search words must never leave the browser (CLAUDE.md)."""
import os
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
