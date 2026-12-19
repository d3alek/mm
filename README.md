# mm: searchable Medical Medium talks, articles and recipes

A static search site over Anthony William's (Medical Medium) talks, plus the articles, recipes and product
lists of medicalmedium.com, and all of the recipes translated into Bulgarian.

- Site: https://mm.otselo.eu/ (English recipes: https://mm.otselo.eu/en/recipes/)
- Bulgarian recipes: https://mm.otselo.eu/bg/recepti/ (also as a tablet PDF, linked from that page)

The talk transcripts come from [Miguel's Whisper transcripts](https://blog.miguelhx.com/mm-transcribe.html),
with newer YouTube talks transcribed here. The text of talks, pages and translations is not in this repository:
the build downloads it.

## Run it on your own computer

You need Python 3.11+, Node.js 18+ (for the search index) and `make`. No accounts or keys. About 1 GB of disk.

```sh
git clone https://github.com/d3alek/mm.git
cd mm
make fetch        # about 1 min: the transcripts (60 MB), our newer transcripts, the Bulgarian recipes
make site-fetch   # medicalmedium.com articles, recipes and products (see below)
make site         # about 3 min: builds the whole site into dist/
make serve        # open http://localhost:8000
```

- **`make site-fetch`** reads about 2,200 pages from medicalmedium.com over one connection. The first run takes
  35 to 70 minutes and stops after 60 minutes; run it again and it continues where it stopped. Later runs fetch
  only new and changed pages. Skip it if you want the talks only: the site then has no articles, recipes or
  products.
- **Search by meaning** needs a vector index: install [uv](https://docs.astral.sh/uv/) and run `make embed`
  after `make site` (about an hour on a laptop CPU, cached after that). Without it, search works by words.
- Open the site through `make serve`, not by double-clicking `dist/index.html`: the search loads its index
  files over HTTP.
- To update later: `git pull`, then the same four commands.

## Bulgarian recipes

`/bg/recepti/` has a search bar over all recipes (by name, ingredient or tag) and medicalmedium.com's own recipe
categories in Bulgarian. The translations were made by Claude Opus and are kept as the GitHub release
[`recipes-bg`](https://github.com/d3alek/mm/releases/tag/recipes-bg), which `make fetch` downloads, together
with the PDF.

Maintainers make new translations with `make book` (translates only new or changed recipes; needs the `claude`
CLI and `uv`) and upload them with `make book-publish` (needs `gh` logged in). The next site build picks them up.

## Products

`/products/` shows medicalmedium.com's preferred products as photo cards. `make site-fetch` keeps a copy of each
product photo in `data/site/img/`, and the site serves that copy: a visitor's browser never asks medicalmedium.com
or a shop for a picture, which would tell them which product someone looks at.

Each product page says, in plain words, what kind of product Medical Medium recommends (raw or roasted, the dose
and form, an appliance's size and type), with Bulgarian search terms, so a reader can find one in any shop. Then
come medicalmedium.com's own shop link and, where one exists, Bulgarian shops that sell the same product (same
brand and variant; the pack size can differ; a regional twin such as an EU model code counts). We don't link to
other brands Anthony didn't recommend. The descriptions are in `links/product-types.json`; the shops are kept by
hand in `links/shops-bg.json`, both keyed by the medicalmedium.com shop link:

```bash
python -m links.shops_bg merge research/*.jsonl --products products.json   # add researched shop matches
python -m links.shops_bg check                                             # reopen every shop page (slow: shops rate-limit)
python -m links.shops_bg types research/types/*.jsonl                      # write the product descriptions
```

A match marked `"doubt"` stays off the site until someone checks it. A match you remove by hand stays removed if you add its URL to `"rejected"`.

## How it is built

| Step | What it does |
|---|---|
| `make fetch` | Downloads Miguel's zip (only when it changed), `ours.zip` and `recipes-bg.zip` into `data/raw/` |
| `make site-fetch` | Keeps a copy of medicalmedium.com pages in `data/site/` |
| `make records` | Talks and pages into normalized records in `build/`, with spelling fixes from `pipeline/fixes/` |
| `make site` | Records into static pages in `dist/` and a [Pagefind](https://pagefind.app/) word index |
| `make embed` | A small embedding model's passage vectors in `dist/semantic/` for meaning search |
| `make test` | Unit tests |

GitHub Actions (`.github/workflows/pages.yml`) runs the same steps daily and publishes to GitHub Pages. A laptop
timer (`ingest/`) transcribes new YouTube talks and publishes them as the `ours` release.

## Content

The talks, articles and recipes are Anthony William's and Medical Medium's work. This is a personal research
tool for finding what was said where; every page links to its source.
