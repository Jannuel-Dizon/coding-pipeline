---
name: overview
description: Create or change this project's front page for the dashboard, by conversation
argument-hint: [what you want to see on the page]
disable-model-invocation: true
allowed-tools:
  - Read
  - Grep
  - Glob
  - Edit(/.handoff/overview/**)
  - Bash(~/.claude/pipeline/scripts/overview.py *)
---

<request>
$ARGUMENTS
</request>

Read `~/.claude/pipeline/shared/prompts/overview.md` and follow it.
`OVERVIEW` is `~/.claude/pipeline/scripts/overview.py`.
