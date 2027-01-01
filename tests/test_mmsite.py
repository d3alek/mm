import datetime as dt
import gzip
import os
import tempfile
import unittest
import unittest.mock

from pipeline import build_site, mmsite

NAV = '<nav><a href="/">Home</a><a href="/books">Books</a></nav>'
DISCLAIMER = '<div class="blogdisx"><p>The information provided on this Site is general.</p></div>'


def blog(body: str, posted: str = "20-Jan-2019", title: str = "Smashed Potatoes") -> str:
    ld = ('<script type="application/ld+json">{"@type": "BlogPosting", "headline": "%s ", '
          '"image": "https://www.medicalmedium.com/blog-images-optimised/x.jpg"}</script>' % title)
    return f"""<html><head>{ld}</head><body>{NAV}
<div class="container"><div class="col-sm-9 blogs blogdetail"><div class="blogpost"><div id="article">
<div class="vidnoo"><h2>Watch: {title}</h2><iframe src=""></iframe></div>
<h2>{title}</h2>{body}
<p style="text-align: right;"><span>This item posted: {posted}</span></p>
</div>{DISCLAIMER}
<p class="text-center"><a href="/medical-medium-blog" class="btn btn-block">&lt; Back to Essentials</a></p>
</div></div><div class="col-sm-3 blogcol"><div class="recent"><p>Recent posts</p></div></div></div>
<div class="mblack"><h1>For The Light</h1></div></body></html>"""


RECIPE = blog("""<p><p>Lightly crispy, golden potatoes with a touch of rosemary and crushed garlic. Serve them with a big
leafy green salad for a satisfying and tasty meal that the whole family will enjoy on any night of the week.</p></p>
<p><strong>Smashed Potatoes&nbsp;</strong></p>
<p>Ingredients:</p>
<ul><li>2 lb baby potatoes</li><li>1-2 tsp <a href="https://amzn.to/x">olive oil</a></li></ul>
<p>Directions:</p>
<p>Preheat oven to 425F. Steam the potatoes until tender.</p>
<p><em>Serves 2-4</em></p>""")

PRODUCTS = """<html><head><meta property="og:title" content="Kitchen &amp; Home" /></head><body>
<div class="lists">
<div class="col-md-2"><div class="ttl"><p><a href="https://geni.us/a" target="_blank">Air Fryer</a></p></div>
<div class="azrec"><a href="https://geni.us/a"><img alt="" src="/banners/amazonlogo.png" /></a>
<div class="aimg"><span class="helper"></span><a href="https://geni.us/a"><img src="/img/air-fryer.jpg" alt="Air Fryer" /></a></div></div></div>
<div class="col-md-2"><div class="ttl"><p><a href="https://geni.us/b" target="_blank">Air Fryer</a></p></div>
<div class="azrec"><a href="https://geni.us/b"><img alt="" src="/banners/amazonlogo.png" /></a>
<div class="aimg"><span class="helper"></span><a href="https://geni.us/b"><img src="/img/air-fryer-2.jpg" alt="Air Fryer" /></a></div></div></div>
</div></body></html>"""

CATEGORY = """<html><body>{nav}<div id="article"><div id="recipe-category">
<h1 style="font-size:21px;">Medical Medium: Cakes and Cupcakes</h1>
<a class="btn-gold btn btn-lg" href="/medical-medium-categories/desserts">Desserts</a>
<div class="col-sm-3"><a  href="/blog/carrot-cake"><img src="/c.jpg"></a>
 <a  href="/blog/carrot-cake">
        <h2 >Carrot Cake</h2></a></div>
</div></div></body></html>""".format(nav=NAV)


class Extract(unittest.TestCase):
    def test_recipe_post(self):
        d = mmsite.article("blog/smashed-potatoes", RECIPE, "Blog")
        self.assertEqual(d["kind"], "recipe")
        self.assertEqual(d["title"], "Smashed Potatoes")
        self.assertEqual(d["date"], "2019-01-20")
        self.assertEqual(d["ingredients"], ["2 lb baby potatoes", "1-2 tsp olive oil"])
        self.assertEqual(d["image"], "https://www.medicalmedium.com/blog-images-optimised/x.jpg")
        texts = [t for _, t in d["blocks"]]
        self.assertEqual(texts[0][:15], "Lightly crispy,")  # the title heading is not repeated
        self.assertIn("Serves 2-4", texts)
        for furniture in ("Watch: Smashed Potatoes", "The information provided on this Site is general.",
                          "< Back to Essentials", "Recent posts", "For The Light", "Home"):
            self.assertNotIn(furniture, texts)
        self.assertNotIn("This item posted: 20-Jan-2019", texts)

    def test_article_without_ingredients(self):
        d = mmsite.article("blog/dyslexia", blog("<p>" + "Every case of dyslexia is different. " * 12 + "</p>",
                                                  "20-Feb-2023", "Dyslexia"), "Blog")
        self.assertEqual((d["kind"], d["date"], d["ingredients"]), ("article", "2023-02-20", []))

    def test_short_pages_are_dropped(self):
        self.assertIsNone(mmsite.article("free-reports/acne", blog("<p>Enter your email.</p>"), "Blog"))

    def test_line_breaks_split_blocks(self):
        bs, _ = mmsite.blocks('<div class="blogpost"><p>Ingredients:<br>1 cup water<br />2 dates</p></div>')
        self.assertEqual([t for _, t in bs], ["Ingredients:", "1 cup water", "2 dates"])

    def test_products(self):
        ps = mmsite.products("preferred/kitchen", PRODUCTS)
        self.assertEqual([(p["title"], p["shop"], p["category"]) for p in ps],
                         [("Air Fryer", "https://geni.us/a", "Kitchen & Home"), ("Air Fryer", "https://geni.us/b", "Kitchen & Home")])
        self.assertNotEqual(ps[0]["id"], ps[1]["id"])
        self.assertEqual(ps[0]["image"], "https://www.medicalmedium.com/img/air-fryer.jpg")

    def test_product_ids_survive_a_new_shop_link(self):
        a = mmsite.products("preferred/kitchen", PRODUCTS)[0]
        b = mmsite.products("preferred/kitchen", PRODUCTS.replace("geni.us/a", "geni.us/z"))[0]
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(b["shop"], "https://geni.us/z")

    def test_photos_are_stored_once_and_pruned(self):
        class Fake:
            def __init__(self):
                self.calls = []

            def image(self, url):
                self.calls.append(url)
                return (200, b"jpeg", "image/jpeg") if "good" in url else (200, b"<html>", "text/html")

        with tempfile.TemporaryDirectory() as store, unittest.mock.patch.object(mmsite, "MIN_GAP_S", 0):
            os.makedirs(mmsite.photo_dir(store))
            old = os.path.join(mmsite.photo_dir(store), "0123456789abcdef.jpg")
            open(old, "wb").close()
            fake = Fake()
            stats = mmsite.fetch_photos(store, ["https://x/good.jpg", "https://x/bad.jpg"], fake, 60)
            self.assertEqual((stats["downloaded"], stats["failed"], stats["removed"]), (1, 1, 1))
            self.assertFalse(os.path.exists(old))
            self.assertEqual(mmsite.stored_photo(store, "https://x/good.jpg"), mmsite.photo_name("https://x/good.jpg"))
            self.assertIsNone(mmsite.stored_photo(store, "https://x/bad.jpg"))
            mmsite.fetch_photos(store, ["https://x/good.jpg"], fake, 60)
            self.assertEqual(fake.calls.count("https://x/good.jpg"), 1)

    def test_category(self):
        self.assertEqual(mmsite.category("medical-medium-categories/desserts-cakes", CATEGORY),
                         ("Cakes and Cupcakes", "Desserts", ["blog/carrot-cake"]))
        self.assertEqual(mmsite.category("medical-medium-categories/desserts-donuts", CATEGORY)[0], "Donuts")
        top = CATEGORY.replace('href="/medical-medium-categories/desserts">Desserts', 'href="/medical-medium-categories/recipes">Categories')
        self.assertEqual(mmsite.category("medical-medium-categories/kid-friendly-recipes", top)[1], None)

    def test_named_ingredient_sections(self):
        bs = [("p", "Nachos ingredients:"), ("li", "6 potatoes"), ("p", "Aioli ingredients:"), ("li", "1 cup cashews"),
              ("p", "Directions:"), ("p", "Bake.")]
        self.assertEqual(mmsite.ingredients(bs), ["6 potatoes", "1 cup cashews"])

    def test_food_article_with_a_recipe(self):
        body = ("<p>" + "Cherries are healing. " * 14 + "</p><p>CHERRY SMOOTHIE</p>"
                "<ul><li>2 cups cherries</li><li>1 banana</li><li>1/2 cup water</li></ul><p>Blend.</p>")
        d = mmsite.article("blog/cherries", blog(body, title="Cherries"), "Blog")
        self.assertEqual((d["kind"], d["ingredients"]), ("recipe", ["2 cups cherries", "1 banana", "1/2 cup water"]))
        tips = "<ul><li>Eat them fresh.</li><li>Freeze them.</li><li>Share them.</li></ul>"
        self.assertEqual(mmsite.article("blog/c", blog(body.split("<ul>")[0] + tips, title="C"), "Blog")["kind"], "article")

    def test_first_list(self):
        bs = [("p", "Intro"), ("li", "only one"), ("p", "Text"), ("li", "8 onions"), ("li", "8 cups potatoes"), ("p", "Bake.")]
        self.assertEqual(mmsite.first_list(bs), ["8 onions", "8 cups potatoes"])
        self.assertIsNone(mmsite.category("medical-medium-categories/all-drinks", CATEGORY))


SITEMAP = """<?xml version="1.0"?><urlset>
<url><loc>https://medicalmedium.com/blog/a</loc><lastmod>2026-01-01</lastmod></url>
<url><loc>https://medicalmedium.com/blog/b</loc><lastmod>2026-01-01</lastmod></url>
<url><loc>https://medicalmedium.com/preferred/tea</loc><lastmod>2026-01-01</lastmod></url>
<url><loc>https://medicalmedium.com/comments/001</loc><lastmod>2026-01-01</lastmod></url>
<url><loc>https://medicalmedium.com/herpes</loc></url>
</urlset>"""


class Fake:
    def __init__(self, sitemap, pages):
        self.sitemap, self.pages, self.calls = sitemap, pages, []

    def __call__(self, url):
        if url == mmsite.SITEMAP:
            return 200, self.sitemap.encode()
        self.calls.append(mmsite.page_path(url))
        return self.pages.get(mmsite.page_path(url), (200, b"<html>" + url.encode() + b"</html>"))


class Fetch(unittest.TestCase):
    def setUp(self):
        mmsite.MIN_GAP_S, self._gap = 0, mmsite.MIN_GAP_S
        self.tmp = tempfile.TemporaryDirectory()
        self.store = self.tmp.name
        self.day = dt.datetime(2026, 12, 16, 5, tzinfo=dt.timezone.utc)

    def tearDown(self):
        mmsite.MIN_GAP_S = self._gap
        self.tmp.cleanup()

    def run_at(self, days, fake):
        return mmsite.fetch(self.store, getter=fake, now=self.day + dt.timedelta(days=days), shop_budget_s=0)

    def test_sitemap_filter(self):
        self.assertEqual(mmsite.parse_sitemap(SITEMAP),
                         {"blog/a": "2026-01-01", "blog/b": "2026-01-01", "preferred/tea": "2026-01-01", "herpes": ""})

    def test_incremental(self):
        fake = Fake(SITEMAP, {})
        self.assertEqual(self.run_at(0, fake)["fetched"], 4)
        with gzip.open(mmsite.html_file(self.store, "blog/a")) as f:
            self.assertIn(b"blog/a", f.read())
        fake.calls = []
        self.run_at(0, fake)
        self.assertEqual(fake.calls, [])  # nothing due the same day
        self.run_at(1, fake)
        self.assertEqual(fake.calls, ["preferred/tea"])  # product lists every day
        fake.calls = []
        fake.sitemap = SITEMAP.replace("blog/a</loc><lastmod>2026-01-01", "blog/a</loc><lastmod>2026-12-17")
        self.run_at(2, fake)
        self.assertEqual(fake.calls, ["blog/a", "preferred/tea"])  # changed first
        fake.calls = []
        self.run_at(2 + mmsite.DEFAULT_MAX_AGE_DAYS, fake)
        self.assertEqual(sorted(fake.calls), ["blog/a", "blog/b", "herpes", "preferred/tea"])

    def test_gone_pages_leave_the_store(self):
        fake = Fake(SITEMAP, {})
        self.run_at(0, fake)
        fake.sitemap = SITEMAP.replace("https://medicalmedium.com/blog/b", "https://medicalmedium.com/blog/c")
        fake.pages = {"preferred/tea": (404, b"")}
        stats = self.run_at(1, fake)
        self.assertEqual((stats["removed_from_sitemap"], stats["gone"]), (1, 1))
        self.assertEqual(sorted(mmsite.load_state(self.store)["pages"]), ["blog/a", "blog/c", "herpes"])
        self.assertFalse(os.path.exists(mmsite.html_file(self.store, "blog/b")))
        self.assertFalse(os.path.exists(mmsite.html_file(self.store, "preferred/tea")))

    def test_errors_keep_old_copies_and_stop(self):
        fake = Fake(SITEMAP, {})
        self.run_at(0, fake)
        fake.pages = {p: (503, b"") for p in ("blog/a", "blog/b", "preferred/tea", "herpes")}
        stats = self.run_at(200, fake)
        self.assertEqual((stats["fetched"], stats["failed"]), (0, 4))
        self.assertEqual(len(mmsite.load_state(self.store)["pages"]), 4)
        self.assertEqual(mmsite.fetch(self.store, getter=lambda url: (500, b""), now=self.day)["sitemap"], 500)

    def test_category_reads_every_page(self):
        path = "medical-medium-categories/kid-friendly-recipes"
        sitemap = f"<urlset><url><loc>https://medicalmedium.com/{path}</loc></url></urlset>"
        nav = '<div class="pagination"><a href="?page=1&prop_ModuleId=7">1</a><a href="?page=3&prop_ModuleId=7">3</a></div>'
        first = CATEGORY.replace("</body>", nav + "</body>")
        pages = {path: (200, first.encode())}
        for n, slug in ((2, "melon-salad"), (3, "zucchini-soup")):
            pages[f"{path}?page={n}&prop_ModuleId=7"] = (200, CATEGORY.replace("carrot-cake", slug).encode())
        fake = Fake(sitemap, pages)
        self.run_at(0, fake)
        posts = ["blog/carrot-cake", "blog/melon-salad", "blog/zucchini-soup"]
        self.assertEqual(mmsite.category(path, mmsite.read(self.store, path))[2], posts)
        self.run_at(1, fake)  # reads the recipes the category links to, not the category again
        self.assertEqual(fake.calls.count(path), 1)

        fake.pages[f"{path}?page=3&prop_ModuleId=7"] = (503, b"")  # one page failing keeps the full old list
        self.assertEqual(self.run_at(8, fake)["failed"], 1)
        self.assertEqual(mmsite.category(path, mmsite.read(self.store, path))[2], posts)

        state = mmsite.load_state(self.store)  # a store from before pages were followed is read again at once
        del state["pages"][path]["all_pages"]
        mmsite.save_state(self.store, state)
        del fake.pages[f"{path}?page=3&prop_ModuleId=7"]
        self.assertEqual(self.run_at(1, fake)["fetched"], 1)

    def test_pages_missing_from_the_sitemap(self):
        diet, low_fat = "medical-medium-categories/by-diet", "medical-medium-categories/by-diet-low-fat"
        sitemap = f"<urlset><url><loc>https://medicalmedium.com/{diet}</loc></url></urlset>"
        fake = Fake(sitemap, {diet: (200, f'<a class="x" href="/{low_fat}">Low Fat</a>'.encode()),
                              low_fat: (200, CATEGORY.encode())})
        for day in range(4):
            self.run_at(day, fake)
        self.assertEqual(sorted(p for p in mmsite.load_state(self.store)["pages"] if "desserts" not in p),
                         ["blog/carrot-cake", diet, low_fat])


AMAZON_PAGE = """<html><head><title>Amazon.com: Vimergy Glutathione, Vegan, 2 Month Supply : Everything Else</title></head>
<body><a id="bylineInfo" class="a-link-normal" href="/stores/Vimergy">Visit the&nbsp;Vimergy Store</a></body></html>"""
AMAZON_TABLE = """<title>Amazon.com: Dish Soap : Health</title><div id="bylineInfo_feature_div"><span>4.5 out of 5 stars</span></div>
<tr class="a-spacing-small po-brand" role="listitem"> <td class="a-span3"><span class="a-text-bold">Brand</span> </td>
<td class="a-span9"> <span class="a-size-base po-break-word">Biokleen</span> </td> </tr>"""


class ShopClient:
    """geni.us redirects and amazon.com pages, as a fake of Client.request."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def request(self, url, user_agent=None):
        self.calls.append(url)
        return self.routes.get(url, (404, None, b""))


class Shops(unittest.TestCase):
    def setUp(self):
        mmsite.SHOP_GAP_S, self._gap = 0, mmsite.SHOP_GAP_S
        self.now = dt.datetime(2026, 12, 16, 5, tzinfo=dt.timezone.utc)

    def tearDown(self):
        mmsite.SHOP_GAP_S = self._gap

    def test_locations(self):
        self.assertEqual(mmsite.from_location(
            "https://www.amazon.co.uk/s?tag=x-21&field-keywords=traditional medicinals organic echinacea plus elderberry&geniuslink=true"),
            ("traditional medicinals organic echinacea plus elderberry", None))
        self.assertEqual(mmsite.from_location("https://www.amazon.com/dp/B08GP72HJT?tag=x-20&th=1"), (None, "B08GP72HJT"))
        self.assertEqual(mmsite.from_location("https://shop.wymans.com/products/x"), (None, None))

    def test_amazon_page(self):
        self.assertEqual(mmsite.amazon_title(AMAZON_PAGE), ("Vimergy Glutathione, Vegan, 2 Month Supply", "Vimergy"))
        self.assertEqual(mmsite.amazon_title(AMAZON_TABLE), ("Dish Soap", "Biokleen"))
        self.assertEqual(mmsite.amazon_title("<title>Amazon.com</title><form action='/errors/validateCaptcha'>"), (None, None))

    def test_resolve(self):
        client = ShopClient({
            "https://geni.us/a": (302, "https://www.amazon.co.uk/s?field-keywords=kevala raw honey bear", b""),
            "https://geni.us/b": (302, "https://www.amazon.co.uk/dp/B08L9L3KH9?tag=x", b""),
            "https://www.amazon.com/dp/B08L9L3KH9": (200, None, AMAZON_PAGE.encode()),
            "https://geni.us/b2": (302, "https://www.amazon.co.uk/dp/B000000009", b""),
            "https://www.amazon.com/dp/B000000009": (404, None, b""),
            "https://geni.us/c": (302, "https://www.amazon.co.uk/dp/B000000001", b""),
            "https://www.amazon.com/dp/B000000001": (503, None, b"<title>Sorry</title>"),
            "https://geni.us/d": (302, "https://www.amazon.co.uk/dp/B000000002", b""),
        })
        state = {"shops": {"https://geni.us/old": {"checked": "2026-12-01"}}}
        links = ["https://geni.us/a", "https://geni.us/b", "https://geni.us/c", "https://geni.us/d", "https://geni.us/b2"]
        stats = mmsite.resolve_shops(state, links, 60, client, self.now)
        shops = state["shops"]
        self.assertNotIn("https://geni.us/old", shops)
        self.assertTrue(shops["https://geni.us/b2"]["gone"])  # a product Amazon no longer sells is not a refusal
        self.assertEqual(shops["https://geni.us/a"]["title"], "kevala raw honey bear")
        self.assertEqual((shops["https://geni.us/b"]["title"], shops["https://geni.us/b"]["brand"]),
                         ("Vimergy Glutathione, Vegan, 2 Month Supply", "Vimergy"))
        self.assertIsNone(shops["https://geni.us/c"]["title"])
        self.assertTrue(stats["amazon_blocked"])
        self.assertNotIn("https://www.amazon.com/dp/B000000002", client.calls)  # no more Amazon after a refusal
        # Untitled product pages are retried the next day; a titled link is never looked up again.
        later = self.now + dt.timedelta(days=1)
        self.assertEqual([k for k in links if mmsite.shop_due(shops[k], later.date())], ["https://geni.us/c", "https://geni.us/d"])
        much_later = self.now + dt.timedelta(days=400)
        self.assertFalse(mmsite.shop_due(shops["https://geni.us/a"], much_later.date()))

    def test_rate_limit_stops_the_run(self):
        client = ShopClient({"https://geni.us/a": (429, None, b"")})
        known = {"https://geni.us/b": {"checked": "2026-12-15", "target": "https://www.amazon.com/dp/B000000001",
                                       "title": None, "brand": None, "asin": "B000000001", "gone": False}}
        client.routes["https://www.amazon.com/dp/B000000001"] = (200, None, AMAZON_PAGE.encode())
        state = {"shops": known}
        stats = mmsite.resolve_shops(state, ["https://geni.us/a", "https://geni.us/b", "https://geni.us/c"], 60, client, self.now)
        # After the 429 no more redirects, but a known Amazon product still gets its title.
        self.assertEqual(stats["redirects_limited"], "geni.us")
        self.assertEqual(client.calls, ["https://geni.us/a", "https://www.amazon.com/dp/B000000001"])
        self.assertEqual(state["shops"]["https://geni.us/b"]["brand"], "Vimergy")


class Records(unittest.TestCase):
    def test_store_to_records(self):
        with tempfile.TemporaryDirectory() as store:
            pages = {"blog/smashed-potatoes": RECIPE, "mm101/potatoes": RECIPE, "preferred/kitchen": PRODUCTS,
                     "medical-medium-categories/desserts-cakes": CATEGORY.replace("carrot-cake", "smashed-potatoes")}
            state = {"pages": {}}
            for path, html in pages.items():
                f = mmsite.html_file(store, path)
                os.makedirs(os.path.dirname(f), exist_ok=True)
                with gzip.open(f, "wb") as out:
                    out.write(html.encode())
                state["pages"][path] = {"lastmod": "", "fetched": "2026-12-16T05:00:00+00:00"}
            state["shops"] = {"https://geni.us/a": {"checked": "2026-12-16", "title": "Ninja Air Fryer AF101", "brand": "Ninja"}}
            mmsite.save_state(store, state)
            docs, stats = mmsite.documents(store)
            fryer = next(d for d in docs if d.get("shop") == "https://geni.us/a")
            self.assertEqual((fryer["brand"], fryer["blocks"][-1][1]), ("Ninja", "Ninja: Ninja Air Fryer AF101"))
            self.assertEqual((stats["recipe"], stats["product"], stats["recipes_tagged"]), (2, 2, 1))
            recipe, mm101 = (next(d for d in docs if d["path"].endswith(p)) for p in ("blog/smashed-potatoes", "mm101/potatoes"))
            self.assertEqual((recipe["section"], mm101["series"], mm101["section"]), (None, "Recipes", "MM101"))
            page = build_site.doc_page(mmsite.as_record(mm101), "/", "")
            for label in ("Recipes", "MM101"):
                self.assertIn(f'<span data-pagefind-filter="series">{label}</span>', page)
            self.assertEqual((recipe["series"], recipe["categories"]), ("Recipes", ["Desserts › Cakes and Cupcakes"]))
            r = mmsite.as_record(recipe)
            self.assertEqual(r["cues"][0]["t"], 0)
            self.assertEqual(r["path"], "medicalmedium.com/blog/smashed-potatoes")
            before = mmsite.digest(docs)
            for d in docs:
                d["checked"] = "2026-12-17"
            self.assertEqual(mmsite.digest(docs), before)


if __name__ == "__main__":
    unittest.main()
