#!/usr/bin/env bash
# build-explore-agent.sh [--check]
#
# Regenerates the Claude Code subagent files in claude/agents/ from the
# OpenCode prompts. Each prompt body has ONE source of truth in shared/prompts/;
# this script wraps it in Claude Code subagent frontmatter:
#
#   shared/prompts/explore.md       ->  claude/agents/Explore.md
#   shared/prompts/lean-checker.md  ->  claude/agents/lean-checker.md
#
# Run it after editing either prompt; `--check` exits non-zero if a copy has
# drifted (use it before committing). (The script keeps its original name
# because install-global.sh calls it.)
#
# Why a copy at all: Claude Code subagents are files with frontmatter, and an
# OpenCode prompt file has none. Why `Explore` is named `Explore`: a user
# subagent with the built-in's name replaces it, which is how the model gets
# pinned to Haiku — the built-in runs on the Opus alias for subscription users.
#
# lean-checker runs on Haiku at high effort (`effort: high` — ⚠ if your Claude
# Code version ignores that key, set effort in the session instead).

set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"

render_explore() {
  cat <<'FM'
---
name: Explore
description: Read-only lookup. Answers one specific question about the codebase in prose with path:line citations, so the main session does not have to read the files itself. Use for searches that would otherwise pull many files into context.
tools: Read, Grep, Glob
model: haiku
maxTurns: 10
---

FM
  cat "$REPO_DIR/shared/prompts/explore.md"
}

render_lean_checker() {
  cat <<'FM'
---
name: lean-checker
description: Proves or refutes ONE property of a small pure function over fixed-width unsigned integers (packing/unpacking, length/offset/index math, masks, shifts, truncating casts) by modelling it in Lean 4 with bv_decide. Call it when a spec or build contains such arithmetic that is new and untested. Give it the function (path:line), the property in one sentence, any preconditions, and the slice stem. Not for state machines, signed or floating-point maths, pointers, loops, concurrency, or general code review — it will answer OUT OF SCOPE.
tools: Read, Grep, Glob, Write, Bash
model: haiku
effort: high
maxTurns: 14
---

FM
  cat "$REPO_DIR/shared/prompts/lean-checker.md"
}

check_one() {  # <label> <render-fn> <dst>
  if "$2" | diff -q - "$3" >/dev/null 2>&1; then
    echo "$1 is in sync with its shared prompt"
  else
    echo "$3 has drifted from its shared prompt — run scripts/build-explore-agent.sh" >&2
    return 1
  fi
}

EXPLORE_DST="$REPO_DIR/claude/agents/Explore.md"
LEAN_DST="$REPO_DIR/claude/agents/lean-checker.md"

if [ "${1:-}" = "--check" ]; then
  rc=0
  check_one "Explore.md"      render_explore      "$EXPLORE_DST" || rc=1
  check_one "lean-checker.md" render_lean_checker "$LEAN_DST"    || rc=1
  exit "$rc"
else
  render_explore      > "$EXPLORE_DST"
  render_lean_checker > "$LEAN_DST"
  echo "wrote $EXPLORE_DST"
  echo "wrote $LEAN_DST"
fi
