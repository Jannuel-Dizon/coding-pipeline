#!/usr/bin/env bash
# install-global.sh [--opencode] [--claude] [--rtk]
#
# --rtk also turns on RTK (https://github.com/rtk-ai/rtk) for Claude Code only:
# the Bash hook and ask rule in claude/settings.rtk.json. Install the binary
# yourself first (brew install rtk). The OpenCode plugin is not installed: rtk
# cannot read our commented opencode.jsonc, so it cannot honour its deny rules.
#
# Run once per device (default: both tools). Everything is a symlink into this
# cloned repo, so updating a device afterwards is just:
#
#   cd <this repo> && git pull
#
# OpenCode  (~/.config/opencode): opencode/{opencode.jsonc,commands} and
#           shared/{AGENTS.md,prompts,templates}, plus `pipeline` -> this repo (scripts and VERSION).
# Claude    (~/.claude): `pipeline` -> this repo, rules/pipeline.md (the shared
#           rules), skills/<name> for each pipeline skill, agents/{Explore,lean-checker}.md,
#           and the PreToolUse handoff guard merged into settings.json.
#
# Personal per-device OpenCode tweaks go in local-overrides.jsonc, which this
# script creates once and NEVER touches again (loaded via OPENCODE_CONFIG).
# Claude settings.json is only ever merged into, with a timestamped backup.

set -euo pipefail

usage() { echo "usage: $0 [--opencode | --claude] [--rtk]" >&2; exit 2; }

DO_OPENCODE=1; DO_CLAUDE=1; DO_RTK=0; ONLY=""
for arg in "$@"; do
  case "$arg" in
    --opencode) [ "$ONLY" != claude ] || usage; ONLY=opencode; DO_CLAUDE=0 ;;
    --claude)   [ "$ONLY" != opencode ] || usage; ONLY=claude; DO_OPENCODE=0 ;;
    --rtk)      DO_RTK=1 ;;
    *)          usage ;;
  esac
done

if [ "$DO_RTK" = 1 ] && [ "$DO_CLAUDE" = 0 ]; then
  echo "--rtk supports Claude Code only for now. Nothing was changed." >&2
  exit 2
fi

# Check before anything changes. `rtk gain` tells this rtk apart from the
# unrelated "Rust Type Kit" binary of the same name.
if [ "$DO_RTK" = 1 ]; then
  if ! command -v rtk >/dev/null 2>&1 || ! rtk gain >/dev/null 2>&1; then
    echo "--rtk needs the rtk-ai/rtk binary on PATH (brew install rtk)." >&2
    echo "Check with: rtk gain. Nothing was changed." >&2
    exit 1
  fi
fi

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
OVERRIDE_FILE="$CONFIG_DIR/local-overrides.jsonc"


link_to() {  # <src> <dst>
  local src="$1" dst="$2"
  mkdir -p "$(dirname "$dst")"

  if [ -L "$dst" ]; then
    echo "already symlinked: $dst -> $(readlink "$dst")"
    ln -sfn "$src" "$dst"
    return
  fi

  if [ -e "$dst" ]; then
    local backup="$dst.bak.$(date +%Y%m%d%H%M%S)"
    echo "backing up existing $dst -> $backup"
    mv "$dst" "$backup"
  fi

  ln -s "$src" "$dst"
  echo "linked: $dst -> $src"
}

if [ "$DO_OPENCODE" = 1 ]; then
echo "== OpenCode =="
link_to "$REPO_DIR/opencode/opencode.jsonc" "$CONFIG_DIR/opencode.jsonc"
link_to "$REPO_DIR/opencode/commands"       "$CONFIG_DIR/commands"
for f in AGENTS.md prompts templates; do
  link_to "$REPO_DIR/shared/$f" "$CONFIG_DIR/$f"
done
link_to "$REPO_DIR" "$CONFIG_DIR/pipeline"
mkdir -p "$CONFIG_DIR"
if [ ! -e "$OVERRIDE_FILE" ]; then
  cat > "$OVERRIDE_FILE" << 'EOF'
{
  "$schema": "https://opencode.ai/config.json"

  // Personal, per-device overrides. This file is NEVER touched by
  // `git pull` in the pipeline repo — it lives outside it, in
  // ~/.config/opencode/, and is loaded on top of opencode.jsonc via
  // OPENCODE_CONFIG. Deep-merges: only the keys you set here override
  // the template; everything else still comes from opencode.jsonc.
  //
  // Example — swap the T1 build model to the free tier on this device:
  // "agent": {
  //   "build": {
  //     "model": "opencode/deepseek-v4-flash-free"
  //   }
  // }
}
EOF
  echo "created override file: $OVERRIDE_FILE (edit this for personal tweaks)"
else
  echo "override file already exists, leaving it alone: $OVERRIDE_FILE"
fi

case "$SHELL" in
  */zsh) SHELL_RC="$HOME/.zshrc" ;;
  */bash) SHELL_RC="$HOME/.bashrc" ;;
  *) SHELL_RC="$HOME/.profile" ;;
esac
EXPORT_LINE="export OPENCODE_CONFIG=\"$OVERRIDE_FILE\""

if ! grep -qF "OPENCODE_CONFIG=" "$SHELL_RC" 2>/dev/null; then
  echo ""
  echo "Add this line to $SHELL_RC (or your shell's rc file) and restart your shell:"
  echo ""
  echo "  $EXPORT_LINE"
  echo ""
else
  echo "OPENCODE_CONFIG already set in $SHELL_RC — check it points at $OVERRIDE_FILE"
fi

if [ "$DO_RTK" = 1 ]; then
  echo "RTK: not installed for OpenCode (see README, \"RTK\")."
fi

fi

if [ "$DO_CLAUDE" = 1 ]; then
echo "== Claude Code =="
link_to "$REPO_DIR" "$CLAUDE_DIR/pipeline"
link_to "$REPO_DIR/shared/AGENTS.md" "$CLAUDE_DIR/rules/pipeline.md"
for d in "$REPO_DIR"/claude/skills/*/; do
  n="$(basename "$d")"
  link_to "${d%/}" "$CLAUDE_DIR/skills/$n"
done
# A skill removed from the repo leaves a dead link behind. Only ours are touched.
for l in "$CLAUDE_DIR"/skills/*; do
  if [ -L "$l" ] && [ ! -e "$l" ] && [[ "$(readlink "$l")" == "$REPO_DIR"/claude/skills/* ]]; then
    rm "$l"
    echo "removed dead skill link: $l"
  fi
done
"$REPO_DIR/scripts/build-explore-agent.sh" >/dev/null
link_to "$REPO_DIR/claude/agents/Explore.md" "$CLAUDE_DIR/agents/Explore.md"
link_to "$REPO_DIR/claude/agents/lean-checker.md" "$CLAUDE_DIR/agents/lean-checker.md"
python3 "$REPO_DIR/scripts/merge-claude-settings.py" \
  "$CLAUDE_DIR/settings.json" "$REPO_DIR/claude/settings.pipeline.json"
if [ "$DO_RTK" = 1 ]; then
  python3 "$REPO_DIR/scripts/merge-claude-settings.py" \
    "$CLAUDE_DIR/settings.json" "$REPO_DIR/claude/settings.rtk.json"
fi
fi

echo ""
echo "Done. To update this device in future: cd $REPO_DIR && git pull"
echo "Re-run only if a new skill or file is added upstream (it is idempotent)."
