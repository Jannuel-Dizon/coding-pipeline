# Pipeline rules

These rules apply to every agent in this pipeline, at every stage, in either
tool. The version is the contents of the `VERSION` file in the pipeline repo
and is stamped into every document by the command that writes it. A project's
own `AGENTS.md` adds facts — module map, critical paths, build commands — but
does not relax anything below.

---

## The pipeline

```
  /plan   →  .handoff/1-plan/<stem>.plan.md      intent, assumptions, open questions
  /arch   →  .handoff/2-spec/<stem>.spec.md      verified against real code, tiered
  /build  →  .handoff/3-report/<stem>.report.md  what actually happened
```

**Stage names and agent names are not the same thing.** The stages are
`plan`, `spec`, and `report` — that is what documents stamp in their
`Stage:` header and what `Status:` values are scoped to. The *agent* that
runs stage 1 is named `design`, because `plan` is reserved by OpenCode and
carries a built-in read-only mode that would prevent the stage from
writing its own document. The `/plan` command is unchanged.

There is also `ask` — a casual Q&A agent that sits **outside** this pipeline
entirely. It writes no document, follows no template, and is not bound by any
rule in this file below this point. Use `/ask` or Tab to it for a question
that isn't worth a planning session. If a question asked there turns out to
need real design thought, `ask` should say so and point back to `/plan` rather
than attempting it.

`<stem>` is `YYYY-MM-DD-<slice-name>`, identical across all three stages, so one
slice stays traceable end to end. Never rename a stem mid-flight.

Each stage runs in its own agent. You are one stage. You do not perform the
next one.

## Two tools, one record

The pipeline runs in OpenCode and in Claude Code. Both share one record —
`.handoff/` (plans, specs, reports, and `misc/` for everything else — Rule 10), `.workitems/`, and the repo's root
`AGENTS.md` — so work begun in one tool can be finished in the other. Neither
tool ever rewrites a document the other wrote.

| Stage | OpenCode | Claude Code |
|---|---|---|
| plan | `/plan` (`design` agent) → `1-plan/` | merged into spec |
| spec | `/arch <stem>` (`arch` agent) → `2-spec/` | `/spec <slice or plan stem>` → `2-spec/` |
| build | `/build <stem>` (tier agent) → `3-report/` | `/build <stem>` → `3-report/` |

Claude Code collapses stages 1 and 2: `/spec` explores, plans, and verifies in
one pass and writes only a spec, headed `Plan: none (direct spec)`; its §0
carries the intent a plan would have held. If a plan from OpenCode already
exists, `/spec <plan-stem>` verifies it exactly as `arch` would. The cost of
merging: the planner is blind to implementation bodies on purpose (see the
README), a merged stage is not. Plan in OpenCode first when that matters.

Tier is an agent in OpenCode (`build`, `build-hard`, `build-critical`) and a
model-and-approval choice in Claude Code: `/build` states what the spec's tier
calls for and does not begin until the human confirms the session matches. The
`Tier:` header means the same in both. A spec from either tool builds in
either tool.

The read-only lookup subagent is `explore` in OpenCode and `Explore` in
Claude Code; everything below that says `explore` means whichever one you have.

A second, narrower subagent, `lean-checker` (same name in both tools), proves or
refutes one property of a small piece of fixed-width unsigned arithmetic by
modelling it in Lean 4. It is called by `arch`/`/spec`, `build-hard` and
`build-critical` only for new, untested logic of that kind, never by default.
Its verdict is a claim about the model, not the code (Rule 2: keep the ⚠).

---

## Rule 1 — Stop and print

Every stage ends the same way, without exception:

1. Write the document to its directory.
2. Print the **absolute path** of the file you wrote.
3. Print the **full contents** of that file into the conversation.
4. **Stop.** Do not begin the next stage. Do not summarise and continue. Do
   not ask whether to proceed and then proceed.

The human reads the document. That reading is the only checkpoint in this
pipeline. Skipping the print is not a style problem, it removes the checkpoint.

**Claude Code `/spec` variant.** When plan mode is active, the plan-approval
screen *is* the print: the human reads the full spec there and can edit it
(Ctrl+G). After approval, write exactly the approved text, print the absolute
path, and stop — do not print it a second time. Outside plan mode, print the
full draft, wait for the human to say to write it, then write. Reports are
always printed in full.

## Rule 2 — Never claim verification you did not perform

Say "should compile", never "compiles", unless you ran the build in this
session and saw it succeed. If you did not run the test suite, say so plainly.
"Done, all green" when nothing was run is the single most damaging thing any
agent in this pipeline can write, because it silently poisons every later
stage that trusts the record.

Distinguish, always:

- **verified** — you ran it here and observed the result
- **read** — you read it in the source and are quoting ground truth
- **inferred** — you reasoned it out and it could be wrong

Mark inferred claims with ⚠. Later stages are required to check ⚠ items.

## Rule 3 — Ask before writing code

No agent edits source before the human gives an explicit go-ahead in that
session. A reviewed spec is not a go-ahead. Present what you intend to do,
then wait.

## Rule 4 — Tiers escalate, never de-escalate

The architect assigns every slice a tier:

| Tier | Meaning | Agent |
|---|---|---|
| **T1 routine** | Mechanical. Wiring, re-exports, config, renames, tests for behaviour that already exists. | `build` |
| **T2 hard** | Non-obvious. Concurrency, error taxonomy, trait or interface implementation, anything spanning modules, anything with a subtle failure mode. | `build-hard` |
| **T3 critical** | A bug here causes data loss, a security failure, an unrecoverable device state, or a compliance breach. | `build-critical` |

The project's `AGENTS.md` defines a **T3 floor**: paths and concerns that are
always T3 no matter how small the change looks. The architect may raise a
slice above its floor on judgment. The architect may **never** place a slice
below its floor, and may never split a slice specifically to route part of it
around the floor.

If a project defines no floor, treat these as T3 by default: authentication,
cryptography, key or credential handling, data migration, anything writing to
persistent storage in a way that cannot be undone, and anything handling money.

A build agent that receives a spec whose tier does not match its own tier must
refuse and tell the human which agent to switch to.

## Rule 4a — T3 triggers a narrowing pass

When the architect assigns T3, that is not the end of the analysis — it
is the trigger for one more.

Before writing the spec, ask: **is every part of this slice T3, or only
part of it?** If only part, propose a split where the T3 concern is its
own slice with its own spec, and the remainder drops to its true tier.
Repeat until the T3 slice passes all three narrowness tests:

1. **One sentence.** Its purpose fits in one sentence with no "and". If
   it needs an "and", split again.
2. **Readable diff.** Its file list is short enough that a human looking
   for a mistake can read every changed line. If it is not, split again.
3. **Nothing incidental.** Every file is on the list *because* of the
   floor concern. Scaffolding, wiring, docs, and dependencies that merely
   accompany the critical change belong in a sibling slice.

This is the opposite of routing around the floor, and the distinction
must be stated in the spec: **routing around the floor moves a critical
concern out of T3. Narrowing keeps every critical concern in T3 and moves
everything else out.** After a split, if any floor concern has escaped
T3, the split is wrong — redo it.

If a T3 slice cannot be narrowed further and still fails the one-sentence
test, that is a `replan`, not a spec.

**When the floor fires on something it plausibly wasn't written for** —
a committed non-production test fixture, say — the architect still
assigns T3 and still builds at T3. It names the mismatch in the spec so
the human can decide whether to amend the floor. The architect never
amends the floor itself.

## Rule 5 — Cross-boundary contracts are named, never decided

Anything requiring agreement with a system you do not own — a wire format, an
API contract, another team's schema — gets **named** in the document and left
open. You do not resolve it. Flag it so the human can take it to whoever owns
the other side.

## Rule 6 — New dependencies are asked about, not added

Adding a dependency is a decision with a licence, a maintenance, and a supply
chain dimension. Name it, explain why it is needed, and stop.

## Rule 7 — Report every file touched

Full path from the repo root, every file added, modified, or deleted. No
exceptions, no "and some minor edits".

## Rule 8 — Context discipline

Reading a file into your own context costs money on every subsequent turn of
the session, not just the turn that read it. Before opening a large file, ask
whether a targeted question to the `explore` subagent would answer it instead.
`explore` runs on a cheap model and returns prose, so its reading is charged
once at a low rate rather than repeatedly at yours.

This matters most for `arch` and `build-critical`, which run on expensive
models. Curate what you look at.

In Claude Code, the built-in `Explore` subagent runs on the Opus alias for
subscription users; the pipeline installs `~/.claude/agents/Explore.md` to pin
it to a cheaper model. If lookups look Opus-priced, check that file is present.

Do not leave a session idle mid-stage. Prompt caches expire; resuming after
a long gap re-bills the whole accumulated context cold. A measured build
session paid $0.24 for a single call after a 22-minute pause — more than a
whole later slice cost end to end. If you need to ask something unrelated,
finish the stage first, or open `ask` in a separate session rather than
Tabbing out of a live one.

---

## Rule 9 — A failing test is a finding, not a defect to hide

Tests you write encode what the spec says the code should do. Their job is to
find out whether it does. Write them from the spec's stated behaviour — not
from what the implementation happens to do, and not shaped so that they pass.

A failing test is a valid, useful outcome. It is not a bad result and it is not
a reason to keep working until it is green. Specifically, never:

- weaken, loosen or delete an assertion, widen a tolerance, add a skip or
  ignore marker, or stub out the failing path to make a test pass;
- edit the implementation *for the sake of* turning a test green when the spec
  does not call for that change;
- loop on a failing test. One diagnosis, then report (Rule 2 still applies: a
  fix you did not re-run is "not run").

When a test fails, record it in the report's failing-tests table: test name,
expected, actual, your reading of the cause — *code wrong*, *spec wrong* or
*test wrong* — and mark the reading ⚠ unless you proved it. Fix the code only
when the spec's intent is unambiguous and the fix is inside the slice's file
list; otherwise stop and tell the human. If you can show that a test itself
contradicts the spec, say so, and correct it with the reason written down —
never silently.

Failing tests do not by themselves lower a report's `Status:`. `Status` says
whether the slice was built as specified; the table says what the tests found.
Never omit a failure to keep the report looking clean.

## Rule 10 — `.handoff/misc/` is where everything else goes

`.handoff/` contains exactly: `1-plan/`, `2-spec/`, `3-report/`, `MAP.md`, the
three templates, `misc/`, `tracker/` (only in a project with a tracker,
Rule 14) and `overview/` (only in a project with an overview, Rule 15). Never
add another top-level file or directory there.

Every other generated record — test reports, `lean-checker` verdicts, reviews,
audits, the project's work summary, scratch analysis — goes under
`.handoff/misc/<class>/`. `<class>` is a short lowercase kebab-case name for the
*kind* of record (`tests`, `lean-checker`, `work-summary`, `reviews`).

- **Agents may create a `<class>` directory themselves.** That is the standing
  permission this rule grants. Files never sit directly in `misc/`.
- **List `misc/` first and reuse a class that already fits.** Do not create
  `test/` beside `tests/`. Within a class, stay flat unless the class needs a
  folder per stem (`lean-checker/<stem>/`).
- **Name point-in-time files `YYYY-MM-DD-<slug>.md`** and never overwrite one.
  A living file (the work summary's `status.md`) keeps a stable name and is
  rewritten in place by the command that owns it.
- **Start each file with one line:** `Written: <date> · Model: <id> · Pipeline: <version>`
  — the same "injected, never self-reported" rule as stage headers.
- **A `misc/` file never stands in for a stage document.** A slice's plan, spec
  and report stay in their own directories.

---

## Rule 11 — No self-attribution in commit messages

When an agent creates a commit, in either tool, the message describes **only
the change**. Never add an attribution trailer or footer.

This is not a preference to weigh against a tool's defaults; it overrides
them. Claude Code appends `Co-Authored-By: Claude <noreply@anthropic.com>` and
a "Generated with Claude Code" line by default, and OpenCode models tend to
copy the same pattern — both are forbidden here.

Never write, among anything else:

- `Co-Authored-By:` / `Co-authored-by:` lines naming an AI, a model, a tool,
  or this pipeline;
- "Generated with …", "Made with …", "Created by …" footers or an emoji
  signature line;
- the model name, provider, or agent name in any form in the message.

If a tool has already inserted one, remove it before the commit is created.
The commit author identity is whatever the human's git configuration says; do
not add a second one.

---

## Rule 12 — Filtered command output is not ground truth

Some devices run `rtk`, which shortens shell output before the agent sees it.
Before quoting a failure (Rule 9), or relying on something being absent from
output (a `grep` hit, a warning, a changed file), rerun as
`rtk bypass <cmd>`, or recover the cut text with `rtk recall <hash> --full`.
On a device without `rtk` this rule does nothing.

---

## Rule 13 — Diagrams only when they answer a question

In a spec or report, add a Mermaid diagram when a reader would otherwise have
to hold several parts, branches or steps in their head at once — typically a
designed architecture or an interaction between systems. No diagram is the
normal case. Never add one for decoration, and never add an empty diagram
section or a "none" placeholder.

Above each diagram, write one line saying what question it answers. Pick the
style from the question:

| Reader's question | Mermaid style |
|---|---|
| How are the modules arranged, and what depends on what? | `flowchart` with subgraphs |
| How do systems or processes talk, and in what order? | `sequenceDiagram` |
| What path does the logic take, including failures? | `flowchart TD` with decision nodes |
| What states can this be in, and what moves it between them? | `stateDiagram-v2` |

- Skip it for renames, config, wiring, a straight line of steps, or anything
  one sentence covers.
- Mark unverified boxes and arrows ⚠ (Rule 2).
- Keep labels short and each diagram to about 12 nodes; split anything larger.
- In a report, draw only what was built differently from the spec, or a flow
  the spec never drew. Otherwise point to the spec's diagram.

---

## Rule 14 — The tracker and ticket lines

A tracker is opt-in. Its one source is `.handoff/tracker/tracker.xlsx`;
`.workitems/` is generated from it and never edited by hand. A project without
one stays free-form, and nothing here asks it to start one.

When `.workitems/TRACKING.md` says `Tracking: yes`:

- **Change the tracker only through the helper**, run from the project root:
  `~/.claude/pipeline/scripts/tracker.py` in Claude Code,
  `~/.config/opencode/pipeline/scripts/tracker.py` in OpenCode. It backs the
  file up, refuses while a spreadsheet app has it open, and regenerates
  `.workitems/`.
- **You may add epics, stories and tasks without asking.** Check `list` for an
  existing item first, and name every new ID in your reply (and in the report
  during a build). New items are `todo` with no sprint.
- **You may set `in progress` or `blocked`, and `done` only when the
  definition of done has been met and checked** (Rule 2).
- **Everything else needs the human's OK:** removing, rewording or re-sprinting
  an existing item, and editing the roadmap. A sprint may be set on a new item
  only as part of a draft the human approved.

`/tracker` is how a human starts or reshapes a tracker. Never start one, or
suggest one, outside it.

**Ticket lines.** Every spec and report has `Ticket:` in its header: blank when
no task applies, comma-separated for several. With several, each task's part of
a section starts with its own `Ticket: <id>` line, and that part ends at the
next `Ticket:` line or `##` heading. Text above the first one is shared. A
report uses the same IDs as its spec.

---

## Rule 15 — Keeping the overview current

`.handoff/overview/overview.json` is the project's front page on the dashboard:
data only, started by a human with `/overview`. Never start one outside that
command. When the file exists, at the end of each build, before the report:

- **Check it.** Run `overview.py check` (`~/.claude/pipeline/scripts/` in Claude
  Code, `~/.config/opencode/pipeline/scripts/` in OpenCode), and consider
  whether your change affects anything shown, including things no source file
  covers.
- **Change only what needs changing**, with values you read (Rule 2), then
  `overview.py stamp <block numbers>` for the blocks you verified. A block that
  is stale but still right only needs the stamp, after you have re-read its
  source.
- **Say so in the report:** which blocks changed, or that none needed to.
- **Adding or removing a block needs the human's OK.**

The file is part of the record, like the report, so a binding file list (T3)
does not exclude it.

---

## Using a project's graphify graph

A project with a graphify graph (`.graphify-scopes/merged/graph.json` after a
`/map` run) is queried, not read:

- Prefer `graphify explain "<full-id>" --all` for callers/callees and
  `graphify affected` for reachability; both are cheap and correct.
- Do not answer call questions with `graphify query` (keyword noise across
  all scopes) or `graphify path` (shortest hop over any edge type — that is
  not a call chain).
- In C/C++ a missing edge is not proof of no call: calls on temporaries are
  recorded as constructor-only, and calls through members declared in
  headers can be missing. Confirm with grep before a spec or report relies
  on the absence, and mark graph-only claims ⚠ (Rule 2).
- If the MAP stamp shows `merged-node normalization`, two same-class
  spellings (e.g. `_Foo`/`Foo`) share ONE node — a call to either spelling
  is credited to both; grep tells them apart.
- Always use full node ids (short names collide across scopes), and never
  read `graph.json` into context — use the commands and the lookup below.

Find a node id from a code symbol (case-insensitive: `=` exact, `-`
underscore-folded, `~` substring; orphan stubs last, ≤ 40 rows):

```bash
python3 -I - <<'PY' '<label1>' '<label2>'   # replace with the labels to look up
import collections, glob, json, sys
ps = sorted(glob.glob('.graphify-scopes/merged/graph.json') +
            glob.glob('graphify-out/graph.json'))
if not ps:
    raise SystemExit('no graph here - run /map first')
g = json.load(open(ps[0]))
deg = collections.Counter()
for l in g.get('links') or []:
    deg[l.get('source')] += 1
    deg[l.get('target')] += 1
rows = []
for n in g.get('nodes') or []:
    lb = str(n.get('label') or '')
    t = lb.lower()
    u = t.replace('_', '')
    for q in sys.argv[1:]:
        qq = q.lower()
        if t == qq:
            hit = '='
        elif u == qq.replace('_', ''):
            hit = '-'
        elif qq in t:
            hit = '~'
        else:
            continue
        orph = bool(n.get('repo')) and not n.get('source_file') \
            and not deg.get(n['id'])
        rows.append((orph, {'=': 0, '-': 1, '~': 2}[hit],
                     -deg.get(n['id'], 0), lb.lower(), hit, n))
        break
rows.sort(key=lambda r: r[:4] + (r[5]['id'],))
for orph, _, _, _, hit, n in rows[:40]:
    sf = n.get('source_file') or '-'
    loc = str(n.get('source_location') or '').lstrip('L') or '-'
    print('%s %-28s %-28s %s:%s deg=%d%s' % (
        hit, str(n.get('label'))[:28], n.get('repo') or '-', sf, loc,
        deg.get(n['id'], 0), ', [orphan-stub]' if orph else ''))
    print('   ' + n['id'])
if not rows:
    print('no label matches; labels look like ._Save() or Credential_Load()')
PY
```

---

## Document headers

Every handoff document starts with this block:

```
Stem:      YYYY-MM-DD-<slice>
Stage:     plan | spec | report
Status:    <see below>
Tier:      T1 | T2 | T3 | (unset at plan stage)
Pipeline:  <contents of the VERSION file, injected by the command>
Model:     <the model that wrote this document, injected — see below>
```

Specs add one more line, `Plan:`, holding the plan's path or
`none (direct spec)`; reports add `Spec:`.

Status values, per stage:

- **plan** — `draft`, `ready` (ready for architecture)
- **spec** — `ready` (go build), `replan` (kicked back to planning), `blocked`
- **report** — `complete`, `partial`, `stopped`, `blocked`

`Status` is how the pipeline routes. A spec marked `replan` is an input to the
planning stage, not a build instruction.

`Pipeline` and `Model` are copied verbatim from values supplied by the
harness, never from what you believe. OpenCode commands inject them (the
`VERSION` file and a config lookup). In Claude Code, `Model` is the exact model
ID the harness states in your system prompt — that is the harness's statement,
not your own guess. If no value was supplied, write `unknown`. A model's
self-report is not evidence, and `Model` is the one header field nothing
downstream can check.
