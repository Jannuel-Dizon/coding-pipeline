#!/usr/bin/env bash
# job-sync.sh [--dry-run]
#
# One-way, additive mirror of <this repo>/job/ into a folder in your Google
# Drive (My Drive), so the Claude app can read it from your phone or any
# laptop. Local -> Drive only: nothing is ever read back, and nothing is ever
# deleted from Drive (no --delete), so a file you remove locally stays in
# Drive until you remove it there. Drive's own version history and trash are
# the safety net.
#
# Why a copy and not a symlink or a synced folder: Google Drive for desktop
# only puts folders in *My Drive* that live inside its own mount, and it does
# not follow symlinks. job/ lives in this repo, so it is copied across.
#
# Where to: set PIPELINE_JOB_DRIVE to the destination folder, or put its path on
# the first line of  ${XDG_CONFIG_HOME:-~/.config}/pipeline/job-drive
#   e.g.  ~/Library/CloudStorage/GoogleDrive-<account>/My Drive/Job Directory
# The folder's PARENT must already exist (that is Drive's mount); the folder
# itself is created. If nothing is configured the script says so and exits 0.
#
# Not copied: .project-path (holds a local absolute path), .gitkeep, .DS_Store.
# Always exits 0 on a configuration problem so callers can chain it; the last
# line says what happened:  job-sync: copied <n> | up to date | not configured | flagged

set -euo pipefail

DRY=0
case "${1:-}" in
  --dry-run) DRY=1 ;;
  -h|--help) sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  "") ;;
  *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;;
esac

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
JOB_DIR="$REPO_DIR/job"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/pipeline/job-drive"

DEST="${PIPELINE_JOB_DRIVE:-}"
if [ -z "$DEST" ] && [ -f "$CONF" ]; then
  DEST="$(head -n1 "$CONF")"
fi
case "$DEST" in "~"|"~/"*) DEST="$HOME${DEST#\~}" ;; esac

if [ -z "$DEST" ]; then
  echo "job-sync: Drive destination not set — nothing copied."
  echo "  Set PIPELINE_JOB_DRIVE, or write the folder path on one line in:"
  echo "    $CONF"
  echo "  (inside Drive's My Drive, e.g. .../GoogleDrive-<account>/My Drive/Job Directory)"
  echo "job-sync: not configured"
  exit 0
fi

flag() { echo "  ! $1"; echo "job-sync: flagged"; exit 0; }

[ -d "$JOB_DIR" ] || flag "no job/ directory at $JOB_DIR — run /work-summary (or scripts/job-link.sh) first"
command -v rsync >/dev/null 2>&1 || flag "rsync not found"

PARENT="$(dirname "$DEST")"
[ -d "$PARENT" ] || flag "parent folder does not exist: $PARENT — is Google Drive running and signed in?"

# Never copy into the repo itself, and never into something that is not a Drive-like folder.
REAL_PARENT="$(cd "$PARENT" && pwd -P)"
REAL_DEST="$REAL_PARENT/$(basename "$DEST")"
case "$REAL_DEST/" in
  "$REPO_DIR"/*) flag "destination $REAL_DEST is inside the pipeline repo — refusing" ;;
esac
case "$REAL_DEST" in
  "/"|"$HOME") flag "destination $REAL_DEST is too broad — refusing" ;;
esac

if [ "$DRY" = 1 ]; then
  echo "job-sync: dry run, $JOB_DIR/ -> $REAL_DEST/"
else
  mkdir -p "$REAL_DEST"
  echo "job-sync: $JOB_DIR/ -> $REAL_DEST/"
fi

out="$(rsync -rti $( [ "$DRY" = 1 ] && echo --dry-run ) \
        --exclude .DS_Store --exclude .project-path --exclude .gitkeep \
        "$JOB_DIR/" "$REAL_DEST/" )"
n="$(printf '%s\n' "$out" | grep -c '^>f' || true)"
printf '%s\n' "$out" | grep '^>f' | sed 's/^[^ ]* /  copied: /' || true

if [ "$n" -gt 0 ]; then
  echo "job-sync: copied $n$( [ "$DRY" = 1 ] && echo ' (dry run — would copy)' )"
else
  echo "job-sync: up to date"
fi
