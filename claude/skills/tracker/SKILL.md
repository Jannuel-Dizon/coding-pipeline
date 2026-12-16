---
name: tracker
description: Create or update this project's task tracker and roadmap, by conversation
argument-hint: [goal, question, or old files to use as reference]
disable-model-invocation: true
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash(~/.claude/pipeline/scripts/pipeline-ctx.sh *)
  - Bash(~/.claude/pipeline/scripts/tracker.py *)
  - Bash(~/.claude/pipeline/scripts/ingest-workitems.py *)
  - Bash(~/.claude/pipeline/scripts/ingest-workitems.py)
---

<request>
$ARGUMENTS
</request>

Tracking: !`~/.claude/pipeline/scripts/pipeline-ctx.sh tracking`

Read `~/.claude/pipeline/shared/prompts/tracker.md` and follow it.
`TRACKER` is `~/.claude/pipeline/scripts/tracker.py`.
