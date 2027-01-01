"""medicalmedium.com → a local page store → records the site build indexes next to the talks.

fetch   reads the sitemap and downloads, one request at a time, the pages that are new, changed
        (sitemap lastmod) or older than their section's refresh age; pages gone from the sitemap
        or answering 404/410 are dropped. Store: <store>/html/<path>.html.gz + <store>/state.json.
records turns the stored pages into talk-shaped records (build/pages/<id>.json): blog posts are
        articles or recipes, book excerpt sections are articles, and the product category pages
        (/preferred/*) give one record per product. Recipe categories become recipe tags.

Products come from the 8 category pages, not the ~600 /recommendations/* pages (same products,
one page each), so the whole product list is re-read every day for 8 requests.
"""

import datetime as dt
import gzip
import hashlib
import html as htmllib
import json
import os
import re
import http.client
import time
import urllib.parse
from html.parser import HTMLParser

ORIGIN = "https://www.medicalmedium.com"
SITEMAP = ORIGIN + "/sitemap.xml"
PLATFORM = "medicalmedium.com"
USER_AGENT = "Mozilla/5.0 (compatible; mm-search-index/1.0; personal search index)"
MIN_GAP_S = 1.0  # between request starts; requests are sequential
MAX_FAILURES = 10  # consecutive failures that end a fetch run (site down or refusing us)

# First path segment → series label. Anything else in the sitemap is not fetched.
SECTIONS = {
    "blog": "Blog",
    "celery-juice": "Celery Juice",
    "thyroid-healing-medical-medium": "Thyroid Healing",
    "liver-rescue-medical-medium": "Liver Rescue",
    "mm101": "MM101",
    "symptoms-and-conditions-and-causes": "Symptoms & Conditions",
}
# Single pages with their own text (protocols, conditions), indexed as articles.
SINGLES = {
    "epstein-barr-virus": "Conditions",
    "herpes": "Conditions",
    "3-6-9-cleanse": "Cleanses",
    "medical-medium-heavy-metal-detox": "MM101",
    "the-brain-shot-therapies": "Brain Shot Therapy",
    "brain-shot-therapy-what-is-brain-shot-therapy": "Brain Shot Therapy",
    "stabilizers-brain-shot-therapy": "Brain Shot Therapy",
    "shifters-brain-shot-therapy": "Brain Shot Therapy",
    "exposures-brain-shot-therapy": "Brain Shot Therapy",
}
PRODUCTS = "preferred"
CATEGORIES = "medical-medium-categories"
# Refresh even without a sitemap change, in days. Product lists change often and are 8 pages.
MAX_AGE_DAYS = {PRODUCTS: 1, CATEGORIES: 7}
DEFAULT_MAX_AGE_DAYS = 90

RECIPES = "Recipes"
PRODUCTS_SERIES = "Products"
MIN_WORDS = 40  # articles shorter than this are listing or sign-up pages


def default_store() -> str:
    return os.environ.get("MM_SITE", "data/site")


# ---------- sitemap + store ----------

def page_path(url: str) -> str:
    """https://medicalmedium.com/blog/x → blog/x"""
    return re.sub(r"^https?://(www\.)?medicalmedium\.com/", "", url).strip("/")


def wanted(path: str) -> bool:
    head, _, rest = path.partition("/")
    if not rest:
        return head in SINGLES
    return head in SECTIONS or head in (PRODUCTS, CATEGORIES)


def parse_sitemap(xml: str) -> dict[str, str]:
    """path → lastmod (or "") for the pages we index."""
    out = {}
    for block in re.findall(r"<url>(.*?)</url>", xml, re.S):
        loc = re.search(r"<loc>\s*([^<]+?)\s*</loc>", block)
        if not loc:
            continue
        path = page_path(htmllib.unescape(loc.group(1)))
        if path and wanted(path):
            mod = re.search(r"<lastmod>\s*([^<]+?)\s*</lastmod>", block)
            out[path] = mod.group(1) if mod else ""
    return out


def html_file(store: str, path: str) -> str:
    safe = "/".join(re.sub(r"[^A-Za-z0-9._-]", "_", part) for part in path.split("/"))
    return os.path.join(store, "html", safe + ".html.gz")


def load_state(store: str) -> dict:
    try:
        with open(os.path.join(store, "state.json"), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"pages": {}}


def save_state(store: str, state: dict):
    os.makedirs(store, exist_ok=True)
    tmp = os.path.join(store, "state.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=0, sort_keys=True)
    os.replace(tmp, os.path.join(store, "state.json"))


def is_all_list(path: str) -> bool:
    """The "all …" and search lists repeat what the single categories say; recipes get no tag from them."""
    return path.rsplit("/", 1)[-1].startswith(("all-", "search-"))


def is_category(path: str) -> bool:
    return path.split("/", 1)[0] == CATEGORIES and not is_all_list(path)


def more_pages(html: str) -> list[str]:
    """Queries of pages 2..last of a category that shows 52 recipes a page. The site ignores ?page= without
    the module id, so the query comes from the page's own links."""
    links = re.findall(r'href="\?page=(\d+)(&[^"]*)"', html)
    if not links:
        return []
    last = max(int(n) for n, _ in links)
    return [f"?page={n}{htmllib.unescape(links[0][1])}" for n in range(2, last + 1)]


def linked_pages(store: str, state: dict) -> set[str]:
    """Category pages and recipes the stored category pages link to. The sitemap leaves some out
    (the Low Fat category, a recipe or two)."""
    out = set()
    for path in state["pages"]:
        if path.split("/", 1)[0] == CATEGORIES and os.path.exists(html_file(store, path)):
            html = read(store, path)
            out.update(re.findall(r'<a\s[^>]*href="/(' + CATEGORIES + r'/[a-z0-9-]+)"', html))
            out.update(category_posts(html))
    return out


def get_page(getter, path: str) -> tuple[int, bytes]:
    """One page; for a category, all of its pages joined. A later page that fails fails the whole category,
    so the store never swaps a complete list for a partial one."""
    code, html = getter(f"{ORIGIN}/{path}")
    if code != 200 or not is_category(path):
        return code, html
    for query in more_pages(html.decode("utf-8", "replace")):
        time.sleep(MIN_GAP_S)
        code, body = getter(f"{ORIGIN}/{path}{query}")
        if code != 200 or not body:
            return 0, b""
        html += body
    return 200, html


def due(path: str, lastmod: str, entry: dict | None, today: dt.date) -> tuple[int, str] | None:
    """(priority, reason) when the page should be fetched now; lower priority goes first."""
    if not entry:
        return (0, "new")
    if lastmod and lastmod != entry.get("lastmod"):
        return (1, "changed")
    if is_category(path) and not entry.get("all_pages"):
        return (1, "changed")  # stored when only a category's first page was read
    age_days = MAX_AGE_DAYS.get(path.split("/", 1)[0], DEFAULT_MAX_AGE_DAYS)
    fetched = dt.date.fromisoformat(entry["fetched"][:10])
    if (today - fetched).days >= age_days:
        return (2, "stale")
    return None


class Client:
    """GET over one kept-alive HTTPS connection: new connections to the site sometimes take 30 s+."""

    def __init__(self, timeout: int = 30):
        self.timeout = timeout
        self.conn = None
        self.host = None
        self.content_type = ""

    def __call__(self, url: str) -> tuple[int, bytes]:
        status, location, body = self.request(url)
        if status in (301, 302, 303, 307, 308) and location:
            return self(urllib.parse.urljoin(url, location))
        return status, body

    def image(self, url: str) -> tuple[int, bytes, str]:
        """(status, body, content type) after redirects."""
        status, body = self(url)
        return status, body, self.content_type

    def request(self, url: str, user_agent: str = USER_AGENT) -> tuple[int, str | None, bytes]:
        """One GET, redirects not followed: (status, Location, body)."""
        parts = urllib.parse.urlsplit(url)
        target = parts.path + (f"?{parts.query}" if parts.query else "")
        for attempt in (1, 2):
            if self.conn is not None and self.host != parts.netloc:
                self.conn.close()
                self.conn = None
            if self.conn is None:
                self.conn = http.client.HTTPSConnection(parts.netloc, timeout=self.timeout)
                self.host = parts.netloc
            try:
                self.conn.request("GET", target, headers={"User-Agent": user_agent, "Accept-Encoding": "gzip",
                                                          "Accept-Language": "en-US,en;q=0.9"})
                r = self.conn.getresponse()
                body = r.read()
            except (OSError, http.client.HTTPException):
                self.conn.close()
                self.conn = None
                if attempt == 2:
                    raise
                continue
            if r.getheader("Connection", "").lower() == "close":
                self.conn.close()
                self.conn = None
            if r.getheader("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            self.content_type = (r.getheader("Content-Type") or "").split(";")[0].strip().lower()
            return r.status, r.getheader("Location"), body
        raise AssertionError("unreachable")


# ---------- shop links → the shop's product title ----------
# A product tile has only a name ("Spearmint Tea"); the brand is behind its shop link. Most links are
# geni.us redirects to Amazon: either a search whose keywords are the full product title, or a
# product page (/dp/<ASIN>) whose title we read from amazon.com. Amazon answers bots with a captcha
# now and then, so a blocked lookup is retried on a later run.

SHOP_GAP_S = 5  # geni.us answers 429 to a request every second or so
BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
AMAZON = re.compile(r"^https?://(?:www\.|smile\.)?amazon\.[a-z.]+/", re.I)
ASIN = re.compile(r"/(?:dp|gp/product|gp/aw/d)/([A-Z0-9]{10})")


def from_location(location: str) -> tuple[str | None, str | None]:
    """(title, ASIN) a redirect target gives away: Amazon search keywords, or the product id."""
    if not AMAZON.match(location):
        return None, None
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(location).query)
    words = (q.get("field-keywords") or q.get("k") or [""])[0].strip()
    m = ASIN.search(location)
    return (re.sub(r"\s+", " ", words) or None), (m.group(1) if m else None)


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def amazon_title(html: str) -> tuple[str | None, str | None]:
    """(title, brand) from an amazon.com product page; (None, None) for a captcha or other page."""
    t = re.search(r"<title>\s*(?:Amazon\.com\s*:\s*)?(.*?)\s*</title>", html, re.S)
    if not t or "captcha" in html[:20000].lower():
        return None, None
    title = re.sub(r"\s*:\s*[^:]*$", "", _text(t.group(1))).strip()
    brand = None
    row = re.search(r'po-brand".*?</td>\s*<td[^>]*>(.*?)</td>', html, re.S)  # the "Brand" row of the details table
    if row:
        brand = _text(row.group(1))
    else:
        byline = re.search(r'<a[^>]*id="bylineInfo"[^>]*>(.*?)</a>', html, re.S)  # "Visit the X Store" / "Brand: X"
        m = re.match(r"^(?:Visit the (.+) Store|Brand: (.+))$", _text(byline.group(1))) if byline else None
        brand = (m.group(1) or m.group(2)).strip() if m else None
    return (title or None), (brand or None)


def shop_due(entry: dict | None, today: dt.date) -> bool:
    """A link is looked up once, when it first appears on medicalmedium.com. What changes is Anthony's list,
    which site-fetch re-reads daily, not the shop behind a link; only a refused Amazon lookup is retried."""
    if not entry:
        return True
    age = (today - dt.date.fromisoformat(entry["checked"][:10])).days
    retry = not entry.get("title") and bool(entry.get("asin")) and not entry.get("gone")
    return retry and age >= 1


def resolve_shops(state: dict, links: list[str], budget_s: float, client, now: dt.datetime, save=lambda: None) -> dict:
    """Fill state["shops"][link] = {checked, target, title, brand, asin, gone} for due links, within budget_s.
    A link whose redirect is already known and only lacks the Amazon title skips the redirect service."""
    shops = state.setdefault("shops", {})
    for link in [k for k in shops if k not in links]:
        del shops[link]
    due = sorted((shops.get(k, {}).get("checked", ""), k) for k in links if shop_due(shops.get(k), now.date()))
    stats = {"due": len(due), "resolved": 0, "titled": 0, "amazon_gone": 0, "amazon_blocked": False,
             "redirects_limited": None, "stopped": None}
    t0 = time.monotonic()

    def amazon(asin: str) -> tuple[str | None, str | None, bool]:
        """(title, brand, gone); marks Amazon blocked for the rest of the run when it refuses."""
        time.sleep(SHOP_GAP_S)
        try:
            st, _, html = client.request(f"https://www.amazon.com/dp/{asin}", BROWSER_UA)
        except Exception:
            st, html = 0, b""
        if st in (404, 410):
            stats["amazon_gone"] += 1  # no longer sold; the link stays as medicalmedium.com has it
            return None, None, True
        title, brand = amazon_title(html.decode("utf-8", "replace")) if st == 200 else (None, None)
        if not title:
            stats["amazon_blocked"] = True
            print(f"site-fetch: amazon.com refused /dp/{asin} (HTTP {st}); retrying product pages next run")
        return title, brand, False

    for _, link in due:
        if time.monotonic() - t0 > budget_s:
            stats["stopped"] = "budget"
            break
        known = shops.get(link)
        if known and known.get("asin") and not known.get("title") and not known.get("gone") \
                and not shop_due({"checked": known["checked"]}, now.date()):
            entry = dict(known)  # only the Amazon title is missing
        else:
            if stats["redirects_limited"]:
                continue
            time.sleep(SHOP_GAP_S)
            try:
                status, location, body = client.request(link, BROWSER_UA)
            except Exception as e:
                print(f"site-fetch: shop {link}: {e}")
                continue
            if status == 429:
                stats["redirects_limited"] = urllib.parse.urlsplit(link).netloc
                continue
            if not location and status != 200:
                continue  # the link itself failed; try again next run
            target = urllib.parse.urljoin(link, location) if location else link
            title, asin = from_location(target) if location else (None, None)
            if location and not title and not AMAZON.match(target):
                try:  # another shop: its page title
                    st, html = client(target)
                    m = re.search(r"<title>\s*(.*?)\s*</title>", html.decode("utf-8", "replace"), re.S) if st == 200 else None
                    title = _text(m.group(1)) if m else None
                except Exception:
                    pass
            via = "search" if title and AMAZON.match(target) else "page" if title else None
            entry = {"target": target, "title": title, "via": via, "brand": None, "asin": asin, "gone": False}
        if entry["asin"] and not entry["title"]:
            if stats["amazon_blocked"]:
                if known:
                    continue  # keep the old entry and its date: retried next run
            else:
                entry["title"], entry["brand"], entry["gone"] = amazon(entry["asin"])
                entry["via"] = "page" if entry["title"] else None
        entry["checked"] = now.isoformat(timespec="seconds")
        shops[link] = entry
        stats["resolved"] += 1
        stats["titled"] += bool(entry["title"])
        if stats["resolved"] % 25 == 0:
            save()
    return stats


def fetch(store: str, budget_s: float = 3600, limit: int | None = None, getter=None, now=None,
          shop_budget_s: float = 900, shop_client=None, photo_budget_s: float = 900) -> dict:
    """Bring the store up to date within budget_s seconds, then spend up to shop_budget_s on shop links.
    Safe to stop at any point and rerun."""
    now = now or dt.datetime.now(dt.timezone.utc)
    getter = getter or Client()
    state = load_state(store)
    pages = state["pages"]
    try:
        status, body = getter(SITEMAP)
    except Exception as e:
        print(f"site-fetch: sitemap: {e}")
        status, body = 0, b""
    if status != 200:
        print(f"site-fetch: sitemap HTTP {status}; keeping the store as it is")
        return {"sitemap": status, "fetched": 0, "pages": len(pages)}
    listed = parse_sitemap(body.decode("utf-8-sig", "replace"))
    for path in linked_pages(store, state):
        listed.setdefault(path, "")

    removed = 0
    for path in [p for p in pages if p not in listed]:
        try:
            os.remove(html_file(store, path))
        except FileNotFoundError:
            pass
        del pages[path]
        removed += 1

    queue = []
    for path, lastmod in listed.items():
        d = due(path, lastmod, pages.get(path), now.date())
        if d:
            queue.append((d[0], pages.get(path, {}).get("fetched", ""), path, d[1]))
    queue.sort()
    if limit is not None:
        queue = queue[:limit]

    t0 = time.monotonic()
    stats = {"sitemap": 200, "listed": len(listed), "queued": len(queue), "fetched": 0, "gone": 0,
             "failed": 0, "removed_from_sitemap": removed, "new": 0, "changed": 0, "stale": 0}
    failures = 0
    last = 0.0
    for n, (_, _, path, reason) in enumerate(queue):
        if time.monotonic() - t0 > budget_s:
            print(f"site-fetch: time budget used, {len(queue) - n} pages left for the next run")
            break
        wait = MIN_GAP_S - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
        last = time.monotonic()
        try:
            code, html = get_page(getter, path)
        except Exception as e:  # network errors: keep the old copy, retry next run
            code, html = 0, b""
            print(f"site-fetch: {path}: {e}")
        if code in (404, 410):
            try:
                os.remove(html_file(store, path))
            except FileNotFoundError:
                pass
            pages.pop(path, None)
            stats["gone"] += 1
            failures = 0
        elif code == 200 and html:
            f = html_file(store, path)
            os.makedirs(os.path.dirname(f), exist_ok=True)
            with gzip.open(f + ".tmp", "wb", compresslevel=6) as out:
                out.write(html)
            os.replace(f + ".tmp", f)
            pages[path] = {"lastmod": listed[path], "fetched": now.isoformat(timespec="seconds")}
            if is_category(path):
                pages[path]["all_pages"] = True
            stats["fetched"] += 1
            stats[reason] += 1
            failures = 0
        else:
            stats["failed"] += 1
            failures += 1
            print(f"site-fetch: {path}: HTTP {code}")
            if failures >= MAX_FAILURES:
                print(f"site-fetch: {failures} failures in a row; stopping, the next run retries")
                break
        if stats["fetched"] % 50 == 1:
            save_state(store, state)
    save_state(store, state)
    stats["pages"] = len(pages)
    stats["left"] = sum(1 for p, m in listed.items() if due(p, m, pages.get(p), now.date()))
    if photo_budget_s > 0:
        urls = [p["image"] for p in product_tiles(store, state) if p["image"] and p["image"].startswith(ORIGIN + "/")]
        stats["photos"] = fetch_photos(store, urls, getter, photo_budget_s)
    if shop_budget_s > 0:
        stats["shops"] = resolve_shops(state, product_links(store, state), shop_budget_s, shop_client or Client(), now,
                                       save=lambda: save_state(store, state))
        save_state(store, state)
    return stats


def product_tiles(store: str, state: dict) -> list[dict]:
    out = []
    for path in sorted(state["pages"]):
        if path.split("/", 1)[0] == PRODUCTS and os.path.exists(html_file(store, path)):
            out += products(path, read(store, path))
    return out


def product_links(store: str, state: dict) -> list[str]:
    return sorted({p["shop"] for p in product_tiles(store, state)})


# ---------- product photos, served from our own site ----------
# Visitors' browsers never ask medicalmedium.com or a shop for a picture: that would tell them which
# product someone looks at. site-fetch keeps a copy of each tile's photo and the build serves it.

PHOTO_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def photo_name(url: str, ext: str = ".jpg") -> str:
    return hashlib.sha1(url.encode()).hexdigest()[:16] + ext


def photo_dir(store: str) -> str:
    return os.path.join(store, "img")


def stored_photo(store: str, url: str | None) -> str | None:
    """The stored file name for a photo URL, or None while it is not downloaded."""
    if not url:
        return None
    for ext in PHOTO_TYPES.values():
        if os.path.exists(os.path.join(photo_dir(store), photo_name(url, ext))):
            return photo_name(url, ext)
    return None


def fetch_photos(store: str, urls: list[str], getter, budget_s: float) -> dict:
    """Download photos not stored yet (one request per MIN_GAP_S) and delete ones no tile uses any more."""
    d = photo_dir(store)
    os.makedirs(d, exist_ok=True)
    keep = {stored_photo(store, u) for u in urls} - {None}
    removed = 0
    for f in os.listdir(d):
        if f not in keep:
            os.remove(os.path.join(d, f))
            removed += 1
    todo = [u for u in sorted(set(urls)) if not stored_photo(store, u)]
    stats = {"missing": len(todo), "downloaded": 0, "failed": 0, "removed": removed}
    t0 = time.monotonic()
    for u in todo:
        if time.monotonic() - t0 > budget_s:
            break
        time.sleep(MIN_GAP_S)
        try:
            status, body, ctype = getter.image(u)
        except Exception as e:
            print(f"site-fetch: photo {u}: {e}")
            stats["failed"] += 1
            continue
        ext = PHOTO_TYPES.get(ctype)
        if status != 200 or not ext or not body:
            stats["failed"] += 1
            continue
        tmp = os.path.join(d, photo_name(u, ext) + ".tmp")
        with open(tmp, "wb") as f:
            f.write(body)
        os.replace(tmp, os.path.join(d, photo_name(u, ext)))
        stats["downloaded"] += 1
    return stats


# ---------- HTML → blocks ----------

SKIP_TAGS = {"script", "style", "form", "iframe", "noscript", "nav", "button", "select", "svg", "footer",
             "header", "textarea", "head", "title"}
SKIP_CLASS = re.compile(
    r"\b(blogcol|blogdisx|hbar|social\w*|navbar\w*|recent|searchme|g-ytsubscribe|frform|vidnoo|vidno|"
    r"embed-responsive|col-sm-3|recomm-side|amanav\w*|btn|btn-gold|hidden-xs|mblack|awbanner)\b")
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BREAKS = {"p", "li", "div", "td", "th", "tr", "ul", "ol", "table", "section", "article", "blockquote",
          "dt", "dd", "figure", "figcaption"} | HEADINGS
VOID = {"br", "img", "hr", "input", "meta", "link", "source", "wbr", "area", "base", "col", "embed",
        "param", "track"}
JUNK = re.compile(
    r"^(read this post|watch in larger window|watch: .*|< ?back to .*|tweet|share this blog.*|listen now|buy now|"
    r"shop now|order now|download( the free report)?|watch now|thanks for printing this post.*|"
    r"all (thyroid healing|liver rescue|celery juice) articles|medical medium news:|"
    r"subscribe to medical medium on youtube:|medical medium on (twitter|rumble):|"
    r"follow medical medium on instagram:|more recipes from this category:|all categories|"
    r"recipe search|simply enter your name and email below.*|free download:.*)$", re.I)
POSTED = re.compile(r"^This item posted:\s*(\d{1,2})-([A-Za-z]{3})-(\d{4})$")
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


class _Blocks(HTMLParser):
    """Text blocks (kind, text) inside the first element matching `root`, minus page furniture."""

    def __init__(self, root):
        super().__init__(convert_charrefs=True)
        self.root = root
        self.depth = None  # stack length at which the root element opened
        self.done = False
        self.stack: list[tuple[str, bool]] = []
        self.skip = 0
        self.blocks: list[tuple[str, str]] = []
        self.cur: list[str] = []
        self.kind = "p"
        self.lists = 0
        self.images: list[str] = []

    def flush(self):
        text = re.sub(r"\s+", " ", "".join(self.cur)).strip()
        self.cur = []
        if text:
            self.blocks.append((self.kind, text))

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        a = dict(attrs)
        inside = self.depth is not None
        if tag in VOID:
            if inside and not self.skip:
                if tag == "br":
                    self.flush()
                elif tag == "img" and a.get("src"):
                    self.images.append(a["src"])
            return
        cls = a.get("class") or ""
        style = (a.get("style") or "").replace(" ", "").lower()
        skip = inside and (tag in SKIP_TAGS or bool(SKIP_CLASS.search(cls)) or "display:none" in style)
        self.stack.append((tag, skip))
        if not inside and self.root(tag, a):
            self.depth = len(self.stack)
            return
        if skip:
            self.skip += 1
        if inside and not self.skip and tag in BREAKS:
            self.flush()
            if tag in HEADINGS:
                self.kind = "h"
            elif tag == "li":
                self.kind = "li"
            else:
                self.kind = "li" if self.lists and self.kind == "li" else "p"
            if tag in ("ul", "ol"):
                self.lists += 1

    def handle_endtag(self, tag):
        if self.done or tag in VOID:
            return
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                for _, skipped in self.stack[i:]:
                    if skipped:
                        self.skip -= 1
                del self.stack[i:]
                break
        else:
            return
        if self.depth is None:
            return
        if len(self.stack) < self.depth:
            self.flush()
            self.done = True
            return
        if not self.skip and tag in BREAKS:
            self.flush()
            if tag in ("ul", "ol"):
                self.lists = max(0, self.lists - 1)
            self.kind = "p"

    def handle_data(self, data):
        if self.depth is not None and not self.done and not self.skip:
            self.cur.append(data)


def _has_class(name):
    return lambda tag, a: name in (a.get("class") or "").split()


def _has_id(name):
    return lambda tag, a: a.get("id") == name


def blocks(html: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Main text of a page as (kind, text) blocks, kind h | p | li, and the images in it."""
    for root in (_has_class("blogpost"), _has_class("description"), _has_id("article"), lambda tag, a: tag == "body"):
        p = _Blocks(root)
        p.feed(html)
        p.close()
        p.flush()
        if p.depth is not None:
            return p.blocks, p.images
    return [], []


def meta(html: str, prop: str) -> str | None:
    m = re.search(r'<meta[^>]+property="' + re.escape(prop) + r'"[^>]+content="([^"]*)"', html)
    return htmllib.unescape(m.group(1)).strip() if m else None


def ld_json(html: str) -> dict:
    for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            d = json.loads(m)
        except ValueError:
            continue
        if d.get("@type") in ("BlogPosting", "Article", "NewsArticle"):
            return d
    return {}


def absolute(src: str | None) -> str | None:
    if not src:
        return None
    src = src.strip().replace("http://", "https://", 1)
    src = src if src.startswith("https://") else ORIGIN + "/" + src.lstrip("/")
    return re.sub(r"(?<!:)//+", "/", src)


def posted_date(text: str) -> str | None:
    m = POSTED.match(text)
    if not m or m.group(2).lower() not in MONTHS:
        return None
    try:
        return dt.date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))).isoformat()
    except ValueError:
        return None


# ---------- recipes ----------

ING = re.compile(r"^(ingredients?|you will need)\s*:?$|^.{1,40}\singredients?\s*:$", re.I)
DIR = re.compile(r"^(directions?|instructions?|method|preparation|how to make it)\s*:?$", re.I)


def ingredients(bs: list[tuple[str, str]]) -> list[str]:
    """Lines between an Ingredients heading and the next Directions heading, for every recipe in the post."""
    out, on = [], False
    for kind, text in bs:
        if ING.match(text):
            on = True
        elif DIR.match(text):
            on = False
        elif on and (kind == "li" or len(text.split()) <= 30):
            out.append(text)
        elif on:
            on = False
    return out


# ---------- pages → documents ----------

def doc_id(key: str) -> str:
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def article(path: str, html: str, series: str) -> dict | None:
    bs, images = blocks(html)
    date = None
    kept = []
    for kind, text in bs:
        d = posted_date(text)
        if d:
            date = date or d
        elif not JUNK.match(text):
            kept.append((kind, text))
    ld = ld_json(html)
    title = (ld.get("headline") or meta(html, "og:title") or (kept[0][1] if kept else path)).strip()
    if kept and kept[0][0] == "h" and kept[0][1].strip().lower() == title.lower():
        kept = kept[1:]
    if sum(len(t.split()) for _, t in kept) < MIN_WORDS:
        return None
    image = ld.get("image") if isinstance(ld.get("image"), str) else None
    image = absolute(image or meta(html, "og:image") or (images[0] if images else None))
    if image and image.rstrip("/") == ORIGIN:
        image = None
    ings = ingredients(kept) or measured_list(kept)
    return {
        "id": doc_id(path),
        "kind": "recipe" if ings else "article",
        "path": f"{PLATFORM}/{path}",
        "url": f"{ORIGIN}/{path}",
        "title": title,
        "date": date,
        "series": series,
        "section": None,
        "image": image,
        "blocks": kept,
        "ingredients": ings,
        "categories": [],
    }


def first_list(bs: list[tuple[str, str]]) -> list[str]:
    """The first run of 2+ list items: the ingredients of a recipe post without an Ingredients heading."""
    run = []
    for kind, text in bs + [("p", "")]:
        if kind == "li":
            run.append(text)
        elif len(run) >= 2:
            return run
        else:
            run = []
    return []


MEASURE = re.compile(r"^[\d½¼¾⅓⅔⅛]|\b(cups?|tsp|tbsp|teaspoons?|tablespoons?|ounces?|oz|lbs?|pounds?|cloves?|"
                     r"pinch|handful|bunch|stalks?|grams?|ml)\b", re.I)


def measured_list(bs: list[tuple[str, str]]) -> list[str]:
    """A first list that reads like ingredients (3+ lines, most with an amount): food articles ending in a recipe."""
    run = first_list(bs)
    if len(run) >= 3 and sum(bool(MEASURE.search(t)) for t in run) >= 0.6 * len(run):
        return run
    return []


PRODUCT = re.compile(
    r'<div class="ttl">\s*<p>\s*<a href="([^"]*)"[^>]*>(.*?)</a>.*?<div class="aimg">.*?<img src="([^"]*)"', re.S)


def products(path: str, html: str) -> list[dict]:
    """One record per product tile on a /preferred/<category> page."""
    category = re.sub(r"\s+", " ", meta(html, "og:title") or path.rsplit("/", 1)[-1]).strip()
    out, seen = [], set()
    for link, name, img in PRODUCT.findall(html):
        name = re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", "", name))).strip()
        key = f"{path}|{name}|{img}"
        if not name or key in seen:
            continue
        seen.add(key)
        out.append({
            "id": doc_id(key),
            "kind": "product",
            "path": f"{PLATFORM}/{path}",
            "url": f"{ORIGIN}/{path}",
            "title": name,
            "date": None,
            "series": PRODUCTS_SERIES,
            "category": category,
            "shop": htmllib.unescape(link).strip(),
            "image": absolute(img),
            "blocks": [("p", f"{name}. {category}.")],
            "ingredients": [],
            "categories": [category],
        })
    return out


# Category pages whose heading on the site is wrong: the donuts page is headed "Cakes and Cupcakes".
HEADING_FIXES = {CATEGORIES + "/desserts-donuts": "Donuts"}


def category_posts(html: str) -> list[str]:
    return sorted(set(re.findall(r'<a\s+href="/(blog/[^"?#]+)"\s*>\s*<h2', html)))


def category(path: str, html: str) -> tuple[str, str | None, list[str]] | None:
    """(label, group label, blog paths) for a recipe category page; None for the "all …" lists.
    Labels repeat across groups (Breakfast › Potatoes, Lunch and Dinner › Potatoes), so tags carry both."""
    if is_all_list(path):
        return None
    h1 = re.search(r"<h1[^>]*>\s*(?:Medical Medium:\s*)?(.*?)\s*</h1>", html[html.find('id="article"'):], re.S)
    if not h1:
        return None
    label = HEADING_FIXES.get(path) or re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", "", h1.group(1)))).strip()
    parent = re.search(r'<a class="btn-gold[^"]*"[^>]*href="/medical-medium-categories/([^"]+)"[^>]*>(.*?)</a>', html, re.S)
    group = htmllib.unescape(parent.group(2)).strip() if parent else None
    if not group or "<" in group or group.lower() in ("categories", "search the recipes") or group == label:
        group = None
    return label, group, category_posts(html)


def read(store: str, path: str) -> str:
    with gzip.open(html_file(store, path), "rb") as f:
        return f.read().decode("utf-8", "replace")


def documents(store: str) -> tuple[list[dict], dict]:
    """All records from the store, sorted by id, plus counts."""
    state = load_state(store)
    docs, tags = [], {}
    checked = {}
    for path, entry in sorted(state["pages"].items()):
        head = path.split("/", 1)[0]
        if not os.path.exists(html_file(store, path)):
            continue
        html = read(store, path)
        if head == PRODUCTS:
            for p in products(path, html):
                p["checked"] = entry["fetched"][:10]
                p["photo"] = stored_photo(store, p["image"])
                shop = state.get("shops", {}).get(p["shop"]) or {}
                p["shop_title"], p["brand"] = shop.get("title"), shop.get("brand")
                # Search keywords are the title as the link's maker typed it; a page title is what the shop shows.
                p["shop_via"] = shop.get("via") or ("search" if "keywords=" in (shop.get("target") or "") else "page")
                if p["shop_title"]:
                    p["blocks"].append(("p", (f"{p['brand']}: " if p["brand"] else "") + p["shop_title"]))
                docs.append(p)
        elif head == CATEGORIES:
            c = category(path, html)
            if c:
                label, group, posts = c
                for post in posts:
                    tags.setdefault(post, set()).add(f"{group} › {label}" if group else label)
        else:
            d = article(path, html, SECTIONS.get(head) or SINGLES.get(head) or head)
            if d:
                d["checked"] = entry["fetched"][:10]
                docs.append(d)
                checked[path] = d
    for path, labels in tags.items():
        d = checked.get(path)
        if d:
            d["categories"] = sorted(labels)
            d["kind"] = "recipe"
            d["ingredients"] = d["ingredients"] or first_list(d["blocks"])
    for d in docs:
        if d["kind"] == "recipe":
            # The site section stays as a second label; almost every recipe is a blog post, so Blog would say nothing.
            d["section"] = d["series"] if d["series"] != SECTIONS["blog"] else None
            d["series"] = RECIPES
    # Two tiles with the same name, category and picture are one product.
    by_id = {}
    for d in docs:
        by_id.setdefault(d["id"], d)
    docs = sorted(by_id.values(), key=lambda d: d["id"])
    stats = {k: sum(d["kind"] == k for d in docs) for k in ("article", "recipe", "product")}
    stats["recipes_tagged"] = sum(bool(d["categories"]) for d in docs if d["kind"] == "recipe")
    stats["stored_pages"] = len(state["pages"])
    return docs, stats


def digest(docs: list[dict]) -> str:
    """Changes when anything shown changes, but not with the daily check date alone."""
    h = hashlib.sha256()
    for d in docs:
        h.update(json.dumps({k: v for k, v in d.items() if k != "checked"}, ensure_ascii=False, sort_keys=True).encode())
    return h.hexdigest()


def as_record(d: dict) -> dict:
    """A talk-shaped record: blocks become cues numbered by block, so search, filters and embed reuse the talk code."""
    return {
        **{k: v for k, v in d.items() if k != "blocks"},
        "date_precision": "day" if d["date"] else "none",
        "episode": None,
        "duration_s": None,
        "flags": [d["kind"]],
        "aliases": [],
        "video": None,
        "cues": [{"t": i, "e": i + 1, "k": k, "text": t} for i, (k, t) in enumerate(d["blocks"])],
    }
