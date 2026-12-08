#!/usr/bin/env bash
# Daily on the laptop (ingest/mm-ingest.timer): transcribe new YouTube talks, publish ours.zip as the `ours`
# release, Opus-fix the new talks and push the fixes. The push (or a dispatch when only the zip changed)
# rebuilds the site in CI.
# Wrapped in main so bash has read the whole file before `git pull` can rewrite it.
set -euo pipefail

main() {
  STORE=${MM_OURS:-$HOME/.local/share/mm-ours}
  REPO=$STORE/repo
  LIMIT=${MM_INGEST_LIMIT:-4}  # ~50 min of CPU per 90-minute live; the backlog clears over a few days
  GH_REPO=d3alek/mm
  export MM_OURS=$STORE MM_RAW=$STORE/raw

  mkdir -p "$STORE/log"
  exec 9>"$STORE/lock"
  flock -n 9 || { echo "another ingest run holds $STORE/lock"; exit 0; }
  exec > >(tee -a "$STORE/log/$(date +%F).log") 2>&1
  echo "== $(date -Is) mm ingest"

  # After a sleep the catch-up run starts before Wi-Fi is back (2026-12-08: "Could not resolve host").
  for _ in $(seq 60); do curl -sfI -o /dev/null https://github.com && break; sleep 10; done

  [ -d "$REPO/.git" ] || git clone -q "https://github.com/$GH_REPO.git" "$REPO"
  cd "$REPO"
  git checkout -q main
  git pull -q --rebase  # also carries a fixes commit a failed push left behind

  uv run -q --extra transcribe python -m pipeline fetch
  uv run -q --extra transcribe python -m pipeline ingest --limit "$LIMIT"

  published=''
  opus_failed=''
  if [ -f "$STORE/ours.zip" ] && ! cmp -s "$STORE/ours.zip" "$MM_RAW/ours.zip"; then
    gh release view ours -R "$GH_REPO" >/dev/null 2>&1 ||
      gh release create ours -R "$GH_REPO" --title "Our transcripts" \
        --notes "Transcripts of YouTube talks newer than Miguel's zip, made by ingest/run.sh. The site build downloads ours.zip."
    gh release upload ours "$STORE/ours.zip" --clobber -R "$GH_REPO"
    cp "$STORE/ours.zip" "$MM_RAW/ours.zip"
    published=1
    echo "published ours.zip"
  fi

  uv run -q --extra transcribe python -m pipeline records --ours "$STORE/ours.zip" --build "$STORE/build" >/dev/null
  mapfile -t ids < <(python3 -c 'import json,sys; [print(t["id"]) for t in json.load(open(sys.argv[1]))["talks"] if "ours" in t["flags"]]' "$STORE/build/manifest.json")
  if [ ${#ids[@]} -gt 0 ]; then
    uv run -q --extra transcribe python -m pipeline opus-pass --build "$STORE/build" --ids "${ids[@]}" --parallel 2 ||
      { opus_failed=1; echo "opus-pass failed; committing what it wrote"; }
  fi

  git add pipeline/fixes
  if ! git diff --cached --quiet; then
    git commit -q -m "Opus fixes for our transcripts ($(git diff --cached --name-only | wc -l) talks)"
    git pull -q --rebase origin main  # main may have moved during an hours-long run
    git push -q origin main
    echo "pushed fixes"
  elif [ -n "$published" ]; then
    gh workflow run pages -R "$GH_REPO" --ref main
    echo "dispatched the site build"
  fi
  echo "== $(date -Is) done"
  [ -z "$opus_failed" ]  # a failed unit shows in `systemctl --user --failed`; the next run retries the chunks
}

main "$@"
