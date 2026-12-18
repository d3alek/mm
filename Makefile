# MM_RAW: dir holding MMTranscripts.zip (+ etag.txt). MM_SITE: medicalmedium.com page store. SITE_BASE: URL path prefix.
MM_RAW ?= data/raw
MM_SITE ?= data/site
SITE_BASE ?= /
PAGEFIND ?= npx -y pagefind@1.5.2
PY ?= python3
PORT ?= 8000
PARALLEL ?= 3
export MM_RAW MM_SITE SITE_BASE GOATCOUNTER_CODE

.PHONY: fetch site-fetch records opus-pass data site embed serve clean install-ingest test book book-publish

fetch:
	$(PY) -m pipeline fetch

# New, changed and due pages of medicalmedium.com into MM_SITE (SITE_FETCH_ARGS e.g. --budget-min 70 --limit 50).
site-fetch:
	$(PY) -m pipeline site-fetch $(SITE_FETCH_ARGS)

records:
	$(PY) -m pipeline records

# Opus edits for chunks not yet in pipeline/fixes/ (resumable; OPUS_ARGS e.g. --words 8000 --limit 40 --dry-run).
opus-pass: records
	$(PY) -m pipeline opus-pass --parallel $(PARALLEL) $(OPUS_ARGS)

data: fetch records

site: records
	$(PY) -m pipeline site
	$(PAGEFIND) --site dist

# Semantic index into dist/semantic (run after site, which wipes dist). Per-talk vectors cache in build/embed-cache.
embed:
	uv run --extra embed python -m pipeline embed $(EMBED_ARGS)

# Bulgarian recipe book for a tablet into MM_BOOK (default data/book): Opus translations of new or changed
# recipes (resumable), photos, then the PDF. book-publish uploads them as the recipes-bg release the site's /bg/ is built from.
book:
	uv run python -m book translate --parallel $(PARALLEL)
	uv run --extra book python -m book images
	uv run --extra book python -m book pdf

book-publish:
	uv run --extra book python -m book publish

serve:
	cd dist && $(PY) -m http.server $(PORT)

clean:
	rm -rf build dist

# Laptop only: the daily job that transcribes new YouTube talks (ingest/run.sh). Needs gh auth, yt-dlp, ffmpeg, claude.
MM_OURS ?= $(HOME)/.local/share/mm-ours
install-ingest:
	test -d $(MM_OURS)/repo/.git || git clone -q https://github.com/d3alek/mm.git $(MM_OURS)/repo
	install -Dm644 -t $(HOME)/.config/systemd/user ingest/mm-ingest.service ingest/mm-ingest.timer
	systemctl --user daemon-reload
	systemctl --user enable --now mm-ingest.timer

test:
	$(PY) -m unittest discover -s tests -t .
