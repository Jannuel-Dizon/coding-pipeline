# coding-pipeline

A staged development pipeline for **OpenCode and Claude Code**: **plan →
architecture/spec → build**, with a markdown document at every seam and a hard
stop between stages. The record lives in the project, not in either tool, so
you can run Claude Code until its weekly limit runs out, then carry on in
OpenCode on free models from the same files.

Version **2.4.0** (see `VERSION`; `CHANGELOG.md` has the migration notes).

## One record, two tools

Every project gets this layout, written by `/init` from either tool:

```
.handoff/        plan / spec / report documents, templates, MAP.md, misc/<class>/   (shared)
.workitems/      work item index; TRACKING.md says whether tickets are tracked (shared)
.opencode/       opencode.jsonc — per-project OpenCode overrides      (OpenCode)
.claude/         settings.json — per-project Claude Code settings     (Claude Code)
AGENTS.md        project facts, T3 floor (shared)    CLAUDE.md  → imports AGENTS.md
```

| Stage | OpenCode | Claude Code | Writes |
|---|---|---|---|
| 1 plan | `/plan` | (skipped — `/spec` does 1+2) | `.handoff/1-plan/<stem>.plan.md` |
| 2 spec | `/arch <stem>` | `/spec <slice \| ticket \| plan stem>` in plan mode | `.handoff/2-spec/<stem>.spec.md` |
| 3 build | `/build <stem>` on the tier's agent | `/build <stem>` on the tier's model | `.handoff/3-report/<stem>.report.md` |
| late report | `/handoff <stem>` | `/handoff <stem>` | same |
| helpers | `/ask` `/status` `/tracker` `/overview` `/map` `/init` `/work-summary` | `/ask` `/progress` `/tracker` `/overview` `/map` `/init` `/work-summary` | — (`/work-summary` → `.handoff/misc/work-summary/`) |

In Claude Code only `/spec` writes the spec (explore + plan mode, written after
you approve the plan) and only the build session writes the report. A hook
(`claude/hooks/check-handoff-write.py`) rejects handoff writes with the wrong
name, a missing or placeholder header, or an overwrite. The `Pipeline:` and
`Model:` header fields record which tool and model produced each document, so a
spec from one tool is a valid build instruction in the other.

Which models run which stage is configuration, not documentation:
`opencode/opencode.jsonc` for OpenCode; in Claude Code you choose with `/model`
and `/build` tells you what the spec's tier calls for.

## Quick start

```sh
# 1. Clone once per device
git clone <your-fork-url> ~/dev/coding-pipeline
cd ~/dev/coding-pipeline

# 2. Global layer, once per device (idempotent; default is both tools)
./scripts/install-global.sh              # or --opencode / --claude
# OpenCode: symlinks ~/.config/opencode/{opencode.jsonc,AGENTS.md,prompts,
#   commands,templates,pipeline}; creates local-overrides.jsonc (never touched
#   again) and prints an OPENCODE_CONFIG line for your shell rc.
# Claude:   symlinks ~/.claude/pipeline, rules/pipeline.md, skills/*,
#   agents/Explore.md; merges the handoff guard into ~/.claude/settings.json
#   (backup first, nothing of yours is overwritten).

# 3. Project layer, once per repo — from either tool, or directly:
cd /path/to/your/repo
~/dev/coding-pipeline/scripts/init-project.sh        # or run /init in a tool
# Checks what already exists, creates only what is missing, never overwrites.
# Existing pre-2.0 layouts (.opencode/handoff, .opencode/workitems, ...) are
# flagged, and moved only with:  init-project.sh --migrate   (uses git mv)
# --dry-run shows what it would do.

# 4. Fill in AGENTS.md — especially the T3 floor (left as TODO on purpose)
# 5. Run /map once to generate .handoff/MAP.md
```

Updating any device afterwards is `cd ~/dev/coding-pipeline && git pull`.

**Per-project overrides.** `.opencode/opencode.jsonc` (models, permissions) and
`.claude/settings.json` (permissions; see `project/claude-settings.json.example`)
are real files owned by the project. Everything else is a symlink into the clone
and updates on pull.

Then, in Claude Code: `/spec <what you want>` (in plan mode) → approve →
`/build <stem>` → `/handoff <stem>` if needed. In OpenCode:
`/plan <what you want>` → read the doc → `/arch <stem>` → read the doc → Tab to
the agent the tier names → `/build <stem>` → `/handoff <stem>`.

`/ask <question>` works from any tab, any time, for something not worth
interrupting that flow for. `/status [scope]` is the
same idea aimed at the handoff record, and `/tracker` answers questions about the
work item index.

## Script commands

Both setup scripts are run from the clone (`./scripts/…`) or by full path.

| Script | Command | What it does |
|---|---|---|
| `install-global.sh` | `./scripts/install-global.sh` | Per-device setup for both tools (default) |
| | `./scripts/install-global.sh --opencode` | OpenCode global layer only |
| | `./scripts/install-global.sh --claude` | Claude Code global layer only |
| | `./scripts/install-global.sh [--claude] --rtk` | Also turn on RTK for Claude Code (see "RTK") |
| `init-project.sh` | `./scripts/init-project.sh [project-dir]` | Per-repo setup in `project-dir` (default: current directory). Creates only what is missing; never overwrites. In a git repo root, also adds the managed paths to `.git/info/exclude` (local only; `.gitignore` is untouched) |
| | `./scripts/init-project.sh --dry-run [project-dir]` | Print what would be created or flagged; change nothing |
| | `./scripts/init-project.sh --migrate [project-dir]` | Move a pre-2.0 layout into place (uses `git mv` for tracked paths) |
| | `./scripts/init-project.sh --help` | Print the script's header usage notes |
| `job-link.sh` | `./scripts/job-link.sh [--dry-run] [--name N] [project-dir]` | Wire one project into `job/` (see "Job directory"). Never overwrites; flags name collisions. Run by `/work-summary` |
| `job-sync.sh` | `./scripts/job-sync.sh [--dry-run]` | One-way, additive copy of `job/` into your Google Drive folder (see "Job directory") |
| `lean-check.py` | `./scripts/lean-check.py [--timeout N] <file.lean>` | The `lean-checker` subagent's only command; also runnable by hand |

`init-project.sh` output legend: `+` created, `=` kept, `>` moved, `!` needs a
human look.

## The agents

| Agent | Stage | Default model | Can it edit source? |
|---|---|---|---|
| `plan` | 1 | DeepSeek V4 Flash **(free)** | No — only `handoff/1-plan/` |
| `design` | 1 | DeepSeek V4 Flash **(free)** | No — only `handoff/1-plan/` |
| `arch` | 2 | DeepSeek V4 Flash | No — only `handoff/2-spec/` |
| `build` | 3 · T1 | DeepSeek V4 Flash **(free)** | Yes, on approval |
| `build-hard` | 3 · T2 | DeepSeek V4 Flash | Yes, on approval |
| `build-critical` | 3 · T3 | Claude Opus 5 | Yes, per-edit approval |
| `explore` | subagent | DeepSeek V4 Flash | No — read-only |
| `ask` | outside the pipeline | DeepSeek V4 Flash **(free)** | No — read-only |
| `lean-checker` | subagent | OpenCode: DeepSeek V4.1 Flash `#max` · Claude Code: Haiku, high effort | No source — writes only `.handoff/misc/lean-checker/` |

**Why the stage-1 agent is called `design`, not `plan`.** `plan` is a
reserved agent name in OpenCode and carries a built-in read-only mode
that overrides an agent's own `permission` block. An agent named `plan`
therefore cannot write its own plan document — the one write the stage
exists to perform. The agent is `design`; the stage is still "plan," the
command is still `/plan`, and documents still stamp `Stage: plan`. Only
the agent key differs.

`build-critical` is deliberately the one agent that stays on a frontier model.
It is also the rarest and the narrowest — a binding file list, per-edit
approval, so its context stays small and it contributes very little to the
bill. Downgrading it saves cents per slice and spends them on the one tier
where a wrong answer is a bricked device rather than a failed build.

**As of 1.6.0, `arch` runs on DeepSeek V4 Flash rather than V4 Pro.** DeepSeek's
officially retrained Flash (July 31, 2026) now matches or beats Pro-Preview on
the agent benchmarks DeepSeek publishes, at roughly a third of the price —
see the 1.6.0 entry in `CHANGELOG.md` for the numbers and the caveats on how
much to trust them. This is the pipeline's own team consolidating on one
vendor for cost reasons rather than a verified quality upgrade; if you run
`arch` on real slices and its specs start missing things V4 Pro used to catch,
that is useful signal — pin `arch` back to `opencode/deepseek-v4-pro` in your
project's `opencode.jsonc` and it stops inheriting the global default.

Tab switches between primary agents. Models are OpenCode Zen ids; swap them for
any provider by editing the `model` field.

**On the free-tier defaults (`design`, `build`, `ask`):** OpenCode Zen's free
models carry a data-retention caveat the paid tier doesn't — submitted content
may be used to improve the model. These three roles default there because
each is either structurally blind to your source (`design` cannot read
implementation bodies at all), read-only and low-stakes (`ask`), or bounded
by an already-verified spec (`build`, T1). `arch`, `build-hard`, and `explore`
deliberately do **not** default to the free tier, because they do handle real
source, and on proprietary code the zero-retention guarantee of the paid tier
is usually worth the extra fraction of a cent per slice. Decide this per
project, not by leaving the default unexamined.

## Failing tests are findings (Rule 9)

Tests are written from the spec's behaviour and are not bent to pass. A failing
test is reported in the report's failing-tests table (expected, actual, reading
of the cause, ⚠ if unproven); agents may not weaken an assertion, skip a test,
or edit code just to turn it green. Failing tests do not by themselves lower a
report's `Status`.

## `.handoff/misc/` (Rule 10)

Everything that is not a plan, spec or report goes in `.handoff/misc/<class>/`
(`tests`, `lean-checker`, `work-summary`, `reviews`, ...). Agents may create a
`<class>` directory themselves; nothing else may be added to `.handoff/`. In
Claude Code the handoff hook enforces this deterministically (it blocks a Write
anywhere else under `.handoff/`, nested stage directories, loose files in
`misc/`, and non-kebab-case class names). In OpenCode the writing agents are
allowed `.handoff/misc/**` and the rule is carried by the shared rules file.
`init-project.sh` creates `misc/`; re-run it in an existing project to add it.

## No self-attribution in commits (Rule 11)

Agents commit with a message that describes only the change. No
`Co-Authored-By:` trailer, no "Generated with Claude Code" footer, no model,
provider or agent name — Claude Code's default trailer is explicitly
overridden. In either tool the rule is carried by the shared rules file; there
is no deterministic guard, so a human reviewing the commits is the check.

## RTK (optional, Claude Code only)

[RTK](https://github.com/rtk-ai/rtk) shortens shell output before the agent
reads it. It is opt-in per device:

```bash
brew install rtk
./scripts/install-global.sh --claude --rtk   # then restart Claude Code
```

This merges `claude/settings.rtk.json`: a `Bash` hook (`rtk hook claude`) and an
ask rule. Only shell commands are filtered, not `Read`, `Grep` or `Glob`. Use
`rtk bypass <cmd>` for raw output, `rtk recall <hash> --full` for cut text
(Rule 12) and `rtk gain` for savings. On macOS the local history is in
`~/Library/Application Support/rtk/`.

**Permission rules.** Claude Code matches rules against the rewritten command,
so an ask or allow rule for `git commit *` no longer matches `rtk git commit`.
The snippet adds `Bash(rtk git commit *)`; give every other ask rule in your
projects the same `rtk` twin. Deny-matched commands are not rewritten, but a
command typed with the prefix (`rtk git push`, `rtk bypass git push`) is not
caught by a `git push *` deny rule. Add rules for those forms if that matters.

**OpenCode is not supported yet.** `rtk` 1.3.0 cannot parse our commented
`opencode.jsonc`, so it cannot honour its deny rules.

**Licence.** The CLI is Apache-2.0; its bundled engine is BUSL-1.1, which allows
free production use but not paid or hosted resale.

**Removal.** Delete the `Bash` hook group and the `Bash(rtk git commit *)` rule
from `~/.claude/settings.json`, then `brew uninstall rtk`. Uninstalling the
binary alone leaves a hook that reports a non-blocking error on every command.

## Job directory and `/work-summary`

`/work-summary` (either tool) writes `summary.md` and `status.md` for the
project you are in: source material for a resume, portfolio and freelance
applications. It asks once whether the project is `public`, `redacted` or
`private` (it may be employer or client work), cites every claim to a report or
commit, marks inference ⚠, and leaves `TODO(human)` for anything the repo cannot
know (your role, results, metrics). It never invents them.

```
coding-pipeline/job/              contents git-ignored; the directory itself is tracked
  Resume/  Portfolio/             you edit these by hand, locally
  Projects/<project>/             REAL files: summary.md, status.md
<project>/.handoff/misc/work-summary  ->  coding-pipeline/job/Projects/<project>
```

The link points from the project *into* `job/` because Google Drive for desktop
does not follow symlinks. `scripts/job-link.sh` makes it (collision-safe, never
overwrites). **All writes are local; Drive is a read-only mirror** so the Claude
app (including on your phone) can read it. `scripts/job-sync.sh` copies `job/`
one way and additively into a folder in *My Drive* — set
`PIPELINE_JOB_DRIVE` or put the path on one line in
`~/.config/pipeline/job-drive`, e.g.
`~/Library/CloudStorage/GoogleDrive-<account>/My Drive/Job Directory`. It never
deletes from Drive and does not copy the `.project-path` marker. `/work-summary`
runs it at the end; until it is configured it says `not configured`.

## `lean-checker` and Lean

A narrow subagent, not a general reviewer. It proves or refutes **one** property
of a small pure function over fixed-width **unsigned** integers (packing,
length/offset/index maths, masks, shifts, truncating casts) by modelling it in
Lean 4 and using `bv_decide`; otherwise it answers `OUT OF SCOPE` (signed or
floating-point maths, pointers, loops, concurrency, state machines, 32-bit-plus
multiplication). `arch`/`/spec`, `build-hard` and `build-critical` may call it for
new, untested logic of that kind. Its verdict is a claim about a hand-written
*model*, never the C — the model-vs-code gap is always stated.

`scripts/lean-check.py` is the only command it runs, and enforces the honesty
rules mechanically: no `sorry`/`axiom`/`native_decide`/macros, imports limited to
`Init`/`Std`/`Lean` (no Mathlib), a `#print axioms` after every theorem, and a
per-theorem verdict (`proved`, `counterexample`, `unproved`, `unsound`,
`incomplete`). Install Lean once per device (not done by `install-global.sh`):
`curl -sSfL https://elan.lean-lang.org/elan-init.sh -o elan-init.sh`, read it,
then `sh elan-init.sh -y --no-modify-path --default-toolchain stable`. The
script finds `~/.elan/bin/lean` itself; the toolchain is about 3 GB.

## Two design choices worth understanding

### The planner cannot read implementation bodies

Deliberate. A planner that reads the current implementation starts designing
the next slice to resemble it, and stops designing. It can read manifests,
docs, public entry points (`lib.rs`, `mod.rs`, `index.ts`, `__init__.py`) and
the whole handoff history — enough to know what exists, not enough to be
anchored by how it works.

It does not produce a list of things for the architect to grep. It produces
**assumptions and open questions**; the architect owns retrieval strategy and
decides how to verify them. That division is the point.

`grep` is denied for the planner as well as `read`, because grep returns
content lines and would otherwise be a way around the restriction. `glob` is
allowed — it returns paths only.

If this is too tight for a given project, loosen it in the project layer. Be
aware of what you are trading away.

### Tiers escalate but never de-escalate

The architect assigns T1, T2, or T3 to every slice and states why in one
sentence. The project's `AGENTS.md` defines a **T3 floor** — paths and concerns
that are always critical no matter how small the diff. The architect can raise
a slice above its floor on judgment; it cannot lower one below, and it cannot
split a slice so part of it escapes.

Build agents check the tier in the spec header before doing anything and refuse
work that is not theirs. `build-critical` requires per-edit approval, a binding
file list, and a written adversarial pass before any code is written.

**Fill in the T3 floor yourself.** `/init` deliberately leaves it as
TODO. An agent guessing at what is safety-critical in your project defeats the
purpose of having a floor at all.

## The stop-and-print rule

Every stage ends by writing its document, printing the absolute path, printing
the full contents, and halting. No stage advances to the next on its own.

This is the load-bearing rule. When planning and building lived in separate
tools, the tool boundary forced you to read each document. In one TUI it is
easy to Tab straight through without reading anything, and then the handoff
documents become an audit trail nobody audits. The pause is the only checkpoint
in the pipeline.

## Global and project layers

**Global** (`~/.config/opencode/`) is process: agent prompts, tier definitions,
commands, templates. Project-agnostic, applies to every repo on your machine.

**Project** (`.opencode/`) is facts: module map, T3 floor, check commands,
conventions, cross-boundary contracts, model overrides.

Config merges global → project, with project winning per key. That is fine for
settings but ambiguous for agent definitions, so:

> **If a repo's `opencode.json` defines agents at all, it defines all six.**

Partial overrides give you one agent name with two definitions and no clear
signal about which one ran. Repos that do not need overrides should simply not
have an `agent` block, and inherit global wholesale.

Every handoff document stamps `Pipeline: <version>` in its header. When a
document from six months ago reads strangely, that line tells you which process
version produced it.

## Cost

Cost is context size × turns, not how often you invoke an agent. The planner is
the most-used stage and among the cheapest, because it never loads source. The
architect used to be the expensive one because it reads the whole codebase —
as of 1.6.0 it's on the same cheap Flash tier as everything else except
`build-critical`, so the biggest remaining cost lever is elsewhere now.

The levers, in order of effect:

0. **Pick the tier down.** Still the biggest lever if you're pinning your own
   models: `arch` on a frontier model reading a whole codebase is where most
   of a slice's cost used to land before 1.6.0. If you've overridden `arch`
   back to a frontier model in your project config, moving it to a strong
   mid-tier model typically cuts a full plan→arch→build pass by several
   times over — that was the whole rationale for the 1.5.0 and 1.6.0 defaults.

1. **Scope the architect.** Give it a slice and a file list, not "look at the
   repo".
2. **Use `explore`.** It reads on a cheap model and returns prose. A file the
   architect pulls into its own context is re-billed on every subsequent turn
   of that session; a question delegated to `explore` is billed once, cheaply.
3. **Keep `MAP.md` short.** Under 200 lines. The planner reads it every
   session.
4. **Keep T3 narrow.** Narrow scope is simultaneously the safety property and
   the cost control.

### DeepSeek peak vs off-peak

DeepSeek V4 Flash and Pro are billed at **half price outside peak hours**.
Peak is 01:00–04:00 and 06:00–10:00 UTC. Convert that to your own timezone
before assuming it doesn't matter — for UTC+8, peak lands on roughly
09:00–12:00 and 14:00–18:00 local, which is precisely the working day. A long
architecture session moved to late afternoon or evening costs half what the
same session costs mid-morning. This matters more as of 1.6.0 than it did
before — `arch` is now one of the two DeepSeek-billed stages (alongside
`build-hard`) instead of running on a flat-rate frontier model, so its cost
actually responds to when you run it.

The $0.22 figure was measured during DeepSeek's *peak* window (08:27–09:17
UTC); the $3.50 baseline's build stage ran off-peak at half price. The
like-for-like gap is therefore wider than 15×, not narrower.

### On free-tier models

Zen's free models — including DeepSeek V4 Flash Free — carry a data-retention
caveat the paid tier does not: during the free period, submitted data may be
used to improve the model. Everything else on Zen is zero-retention.

That is a per-project judgement, not a universal answer. For `ask` (read-only,
no artifacts) and for T1 work on a hobby project it is usually fine. For T1
work on proprietary code it means your source is leaving the zero-retention
boundary for a saving of a fraction of a cent per slice — worth deciding
deliberately rather than inheriting. Switching `build` to the paid
`opencode/deepseek-v4-flash` is a one-line change.

Other Zen free-tier models exist beyond DeepSeek's (Laguna S 2.1, Nemotron 3
Ultra, MiMo-V2.5, Hy3, and the unidentified "Big Pickle") and some — Laguna S
2.1 in particular — publish benchmark claims competitive with DeepSeek V4
Flash on coding-specific suites. None of them have been run against real
slices in this pipeline as of 1.6.0. If you evaluate one, do it the same way
1.5.0's retiering was decided: measure a real plan→arch→build pass, don't
retier off a vendor chart alone.

## Files

```
shared/                         used by both tools
  AGENTS.md                     rules that apply to every stage
  prompts/                      one system prompt per stage / agent
  templates/                    the three handoff templates
opencode/                       → ~/.config/opencode/
  opencode.jsonc                seven agents: models and permissions
  commands/                     /plan /arch /build /handoff /map /init /ask /tracker /overview /status
claude/                         → ~/.claude/
  skills/                       /spec /build /handoff /ask /progress /tracker /overview /map /init
  agents/Explore.md             generated from shared/prompts/explore.md
  hooks/, settings.pipeline.json  handoff write guard and its settings entry
  settings.rtk.json             RTK hook and ask rule, merged only with --rtk
project/                        examples copied into each repo by /init
  opencode.jsonc.example        → .opencode/opencode.jsonc
  claude-settings.json.example  → .claude/settings.json
  AGENTS.md.example, CLAUDE.md.example
scripts/
  install-global.sh             per-device setup (--opencode / --claude / --rtk)
  init-project.sh               per-project setup for both tools (idempotent; --migrate, --dry-run)
  pipeline-ctx.sh               read-only context helper the Claude skills call
  configured-model.sh           reads the configured model for an OpenCode agent
  build-explore-agent.sh        generates claude/agents/Explore.md from the shared explore prompt
  merge-claude-settings.py      merges the hook into ~/.claude/settings.json safely
  tracker.py                    creates and edits .handoff/tracker/tracker.xlsx
  xlsx_lite.py                  the small .xlsx reader/writer both of these use
  overview.py                   checks and stamps a project's overview.json
  dashboard.py                  the read-only web page over your projects
  ingest-workitems.py           tracker.xlsx -> .workitems/
```

**On file extensions:** `.jsonc` (not `.json`) throughout this template,
specifically so real comments (`// like this`) are safe to use. A JSON object
key literally named `"//"` is *not* a comment in either format — it's a real
property name, and OpenCode's `permission` schema validates every key inside
a `permission` block strictly, so a `"//"` key there fails to load. Don't
reintroduce that pattern; use `.jsonc` and a real `//` comment line instead.

## Updating across devices and projects

Setup is covered in [Quick start](#quick-start) above — this section is just
the mechanics of what happens on a version bump, once that's done.

### What updates automatically vs. what needs a manual pass

| File | Updates on `git pull`? |
|---|---|
| Global `opencode.jsonc`, `AGENTS.md`, `prompts/`, `commands/`, `templates/` | Yes — pure process |
| Project handoff templates (`*_TEMPLATE.md`) | Yes — pure process |
| Project `opencode.jsonc` (the filled instance) | No — has to hold real facts, edit by hand |
| Project `AGENTS.md` (the filled instance) | No — same reason |

A version bump that only touches prompts, commands, or templates needs zero
action from you beyond the `git pull`. A version bump that changes something
structural in `opencode.json` itself — a new agent, a changed permission
default — is worth a quick look at what changed and a manual decision about
whether to port it into each project's filled config. The `CHANGELOG.md` in
this repo (start one if you haven't) is the right place to flag which kind of
change a release is, so you're not diffing blind.

### On other machines

The same clone-and-link steps apply to any machine — laptop, work desktop,
wherever. Each device needs its own clone and its own one-time
`install-global.sh` run, but after that, `git pull` on that device's clone is
the entire update procedure, same as any other machine tracking the same repo.

## Work items

Tracking is optional. A project that has it keeps one workbook,
`.handoff/tracker/tracker.xlsx`; one that doesn't stays free-form. The pipeline
reads only what `scripts/ingest-workitems.py` generates from that workbook:

```
.workitems/
├── WORKITEMS.md          compact index — the planner reads this
└── items/<ID>.md         full detail — read on demand when planning that item
```

Two tiers for the same reason `MAP.md` is capped: a full breakdown can be
20k tokens, too much to re-read every session. The index is a few KB; the
detail file is pulled only for the item actually being planned.

### `/tracker`

Run `/tracker` in either tool. With no tracker it asks about your goals, for as
many rounds as it needs or until you say to make it, shows a draft, and writes
only after you approve; then it offers a roadmap. With a tracker it reports
progress, adds or changes items and plans sprints. Point it at an old CSV or
notes to use them as reference.

### The tracker

| Sheet | Holds |
|---|---|
| `Tasks` | ID, Level, Title, User Story, Description, DOD, Priority, Deps, Status, Sprint |
| `Roadmap` | Sprint, Goal, Needs, Done when |
| `Progress` | task counts per status and sprint, as formulas |

Run from the project root:

```sh
T=~/.claude/pipeline/scripts/tracker.py     # OpenCode: ~/.config/opencode/pipeline/...
$T init
$T add --level epic --title "Bench bring-up"
$T add --level story --parent M1 --title "Board talks" --story "As a ... I want ..."
$T add --level task --parent M1-S1 --title "Upload over serial" --dod "..."
$T set M1-S1-T1 --status "in progress" --sprint 1
$T roadmap-set 1 --goal "Bench alive"
$T list --status todo
$T roadmap
$T remove M1-S1-T1
$T apply < draft.json                     # a whole draft, all or nothing
```

Status is `todo`, `in progress`, `blocked` or `done`. Every write keeps a copy
in `.handoff/tracker/backups/` (newest 20), refuses while a spreadsheet lock
file exists, and regenerates `.workitems/`. Agents' limits are Rule 14.

You can also edit the workbook by hand, then run
`ingest-workitems.py` with no arguments. Columns are matched by header name and
extra columns are ignored. **Numbers saves as `.numbers`**: use File → Export
To → Excel over `tracker.xlsx`, or your change is not read. ⚠ The Numbers round
trip has not been tested.

Only `.xlsx` is read. The HTML, CSV, Google Sheets and AppFlowy importers were
removed in 3.0.0 and can be recovered from git history.

### Hierarchy — epic / story / task

IDs are `M1`, `M1-S1`, `M1-S1-T1`. Only TASK rows become work items. Each
task's **parent story is folded in as context** under **Why — parent story**,
so the planner sees why the task exists, not only what it says.

### Why materialise rather than let agents fetch live

The planner has `bash` and `webfetch` denied on purpose — the read wall is
what keeps it designing rather than describing. Beyond that: a plan that
references a ticket which has since changed records nothing about *which*
version it was planned against, re-fetching costs tokens on every session,
and a network dependency breaks offline. The generated files carry a source
hash, so a stale snapshot is visible instead of silent.

### Priority is not a tier

Priority and size say nothing about blast radius. A tiny change to signature
verification is T3. Tier is assigned against the T3 floor, never read off the
tracker.

### The flow

`/tracker` reports what is unblocked. Then `/plan <ID> <what you want>` (or
`/spec` in Claude Code) starts the pipeline; the task's definition of done
carries into the acceptance section and its parent story into the intent.

`/status [scope]` looks at the *pipeline's own* history —
what's been planned, specced, and actually built, distinguishing `complete`
from `partial`/`stopped`/still-in-progress rather than rounding everything
up to "done". It's a summary for the conversation, not a new record: if a
status write-up should persist, that's what `/handoff` and a real report are
for. Letting a convenient Q&A answer quietly become a second, informal
decision record is exactly the failure mode the stop-and-print discipline
elsewhere in this pipeline exists to prevent — `ask` deliberately can't
write files at all, so this can't happen by accident.

### Regeneration

Ingest rebuilds `.workitems/` in full. Items removed from the workbook have
their files deleted. If a run would remove at least 5 items and 40% of what is
on disk, it refuses and lists them; confirm with `--force-prune`.

## Project overview

A project can describe its own front page for the dashboard in
`.handoff/overview/overview.json`. Run `/overview` in either tool: the agent
recommends what to show, you add or remove until it is right, and it writes the
file. The file is data only (text, cards, chip groups, tables, on/off strips,
bars, diagrams), so no project supplies HTML or code. `overview.py --help` has
the format.

A block can name the files it came from. `overview.py check` reports blocks
whose files have changed since they were written, and after each build the agent
checks whether anything shown needs updating (Rule 15).

## Dashboard

A read-only page over your projects: a front page across all of them, and per
project its overview, epics, sprints, tasks and slices.

```
scripts/dashboard.py scan ~/Dev     # register projects that have .handoff/
scripts/dashboard.py start          # http://127.0.0.1:8799, in the background
scripts/dashboard.py stop           # stop it and remove the login item
```

`start` (macOS) installs a login item, so it stays running and returns after a
reboot. After updating the pipeline, run `start` again to pick up the new code.
`add`, `remove` and `list` manage the registry
(`~/.config/coding-pipeline/projects`); `init-project.sh` registers each project
it sets up. Elsewhere than macOS, use `run`.

It listens on this machine only, writes nothing and runs nothing from a project.
Diagrams are drawn by a bundled copy of Mermaid 11.17.2.

## Adapting it

Written with a Rust workspace in mind, but nothing is Rust-specific except some
default glob patterns. To port it, change three things in the project layer:

1. **Planner read globs** — deny your source extensions, allow your public
   entry points.
2. **Check and build commands** in `AGENTS.md` and the build agents' bash
   permissions.
3. **The T3 floor** — what is unrecoverable in *this* system.
