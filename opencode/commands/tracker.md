---
description: Create or update this project's task tracker and roadmap, by conversation
agent: design
---

<summary>
This is NOT a plan stage. Write no plan document and follow no plan template for
this conversation. You are running the tracker command.
</summary>

<request>
$ARGUMENTS
</request>

Tracking status for this repo:
!`head -8 .workitems/TRACKING.md 2>/dev/null || echo "no .workitems/TRACKING.md — run /init"`

Read `~/.config/opencode/prompts/tracker.md` with your read tool and follow it.
`TRACKER` is `~/.config/opencode/pipeline/scripts/tracker.py`.
