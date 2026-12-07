#!/usr/bin/env bash
# job-link.sh [--dry-run] [--name <name>] [project-dir]
#
# Wires one project into the job directory (<this repo>/job/). Called by
# /work-summary in either tool, and safe to run by hand. Deterministic and
# token-free: no model decides what gets created.
#
#   <pipeline repo>/job/                 contents git-ignored (see .gitignore)
#     Resume/  Portfolio/                you edit these by hand, locally
#     Projects/<name>/                   REAL files live here (summary.md,
#                                        status.md); written by the project's
#                                        own /work-summary
#
#   <project>/.handoff/misc/work-summary  ->  <pipeline>/job/Projects/<name>
#
# The link points from the project INTO the job directory, not the other way:
# Google Drive for desktop does not follow symlinks, so the real files have to
# live where Drive can see them. The link target goes through whichever of
# ~/.claude/pipeline or ~/.config/opencode/pipeline resolves to this repo, so
# moving the repo means re-pointing that one symlink, not every project.
#
# <name> is the project directory's name (--name overrides). Each job project
# carries a .project-path marker so two different repos with the same
# directory name are caught instead of silently sharing one summary.
#
# It never overwrites or repoints anything: a link or directory that already
# exists is reported as kept, or flagged if it looks wrong. Legend:
#   + created   = kept   > adopted   ! needs a human look
# The last line is machine-readable:  job-link: ok <dir>  |  job-link: flagged
#
# --dry-run   print what would happen, change nothing.

set -euo pipefail

DRY=0
NAME=""
PROJECT=""

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --name) shift; NAME="${1:-}"; [ -n "$NAME" ] || { echo "--name needs a value" >&2; exit 2; } ;;
    -h|--help) sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) echo "unknown option: $1" >&2; exit 2 ;;
    *) PROJECT="$1" ;;
  esac
  shift
done

PROJECT="${PROJECT:-$PWD}"
[ -d "$PROJECT" ] || { echo "not a directory: $PROJECT" >&2; exit 2; }
PROJECT="$(cd "$PROJECT" && pwd -P)"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
JOB_DIR="$REPO_DIR/job"

if [ -z "$NAME" ]; then
  NAME="$(basename "$PROJECT")"
fi
NAME="$(printf '%s' "$NAME" | tr -c 'A-Za-z0-9._-' '_')"
NAME="${NAME#.}"
case "$NAME" in ""|"."|"..") echo "job-link: cannot derive a safe project name from '$PROJECT' — pass --name" >&2; exit 2 ;; esac

flagged=0
say_created() { echo "  + $1"; }
say_kept()    { echo "  = $1"; }
say_adopt()   { echo "  > $1"; }
say_flag()    { echo "  ! $1"; flagged=$((flagged + 1)); }
act()         { if [ "$DRY" = 1 ]; then :; else "$@"; fi; }

# Stable path used as the symlink target: prefer an install symlink that
# resolves to this repo, so the repo can move without touching every project.
STABLE="$REPO_DIR"
for c in "$HOME/.claude/pipeline" "${XDG_CONFIG_HOME:-$HOME/.config}/opencode/pipeline"; do
  if [ -d "$c" ] && [ "$(cd "$c" && pwd -P)" = "$REPO_DIR" ]; then STABLE="$c"; break; fi
done

echo "job-link: $PROJECT  ->  job/Projects/$NAME$( [ "$DRY" = 1 ] && echo '  (dry run — nothing will be written)' )"
echo ""

# ----------------------------------------------------------- job directory ---

for d in Resume Portfolio Projects; do
  if [ -d "$JOB_DIR/$d" ]; then say_kept "job/$d/"; else act mkdir -p "$JOB_DIR/$d"; say_created "job/$d/"; fi
done

PJ="$JOB_DIR/Projects/$NAME"
MARK="$PJ/.project-path"

if [ -d "$PJ" ]; then
  if [ -f "$MARK" ]; then
    owner="$(head -n1 "$MARK")"
    if [ "$owner" = "$PROJECT" ]; then
      say_kept "job/Projects/$NAME/"
    else
      say_flag "job/Projects/$NAME/ already belongs to $owner — a different repo with the same name. Re-run with --name <other-name>. Nothing was linked."
    fi
  else
    say_adopt "job/Projects/$NAME/ exists with no owner marker — adopting it for $PROJECT"
    act sh -c 'printf "%s\n" "$1" > "$2"' _ "$PROJECT" "$MARK"
  fi
else
  act mkdir -p "$PJ"
  act sh -c 'printf "%s\n" "$1" > "$2"' _ "$PROJECT" "$MARK"
  say_created "job/Projects/$NAME/"
fi

# ----------------------------------------------------------------- the link ---

LINK="$PROJECT/.handoff/misc/work-summary"
TARGET="$STABLE/job/Projects/$NAME"

if [ "$flagged" -gt 0 ]; then
  : # a collision above already stopped us from linking
elif [ ! -d "$PROJECT/.handoff" ]; then
  say_flag "$PROJECT has no .handoff/ — run /init (or scripts/init-project.sh) first. Nothing was linked."
else
  if [ ! -d "$PROJECT/.handoff/misc" ]; then act mkdir -p "$PROJECT/.handoff/misc"; say_created ".handoff/misc/"; fi

  if [ -L "$LINK" ]; then
    cur="$(readlink "$LINK")"
    if [ "$cur" = "$TARGET" ]; then
      say_kept ".handoff/misc/work-summary -> $cur"
    elif [ -d "$LINK" ] && [ -d "$PJ" ] && [ "$(cd "$LINK" && pwd -P)" = "$(cd "$PJ" && pwd -P)" ]; then
      say_kept ".handoff/misc/work-summary -> $cur (same directory, different spelling)"
    else
      say_flag ".handoff/misc/work-summary already points at $cur, not $TARGET — left alone. Remove it yourself and re-run if that is wrong."
    fi
  elif [ -e "$LINK" ]; then
    say_flag ".handoff/misc/work-summary is a real file or directory, not a link — left alone. Move anything worth keeping into $PJ, remove it, and re-run."
  else
    act ln -s "$TARGET" "$LINK"
    say_created ".handoff/misc/work-summary -> $TARGET"
  fi
fi

echo ""
if [ "$flagged" -gt 0 ]; then
  echo "job-link: flagged"
else
  echo "job-link: ok $PJ"
fi
