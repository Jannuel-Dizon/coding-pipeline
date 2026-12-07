---
name: work-summary
description: Write or refresh this project's work summary and current status (resume and portfolio source material) in .handoff/misc/work-summary/, which links into the pipeline's job directory
argument-hint: [refresh | disclosure | status only]
disable-model-invocation: true
model: sonnet
effort: medium
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash(~/.claude/pipeline/scripts/pipeline-ctx.sh *)
  - Bash(~/.claude/pipeline/scripts/job-link.sh *)
  - Bash(~/.claude/pipeline/scripts/job-sync.sh *)
  - Edit(/.handoff/misc/work-summary/**)
  - Write(/.handoff/misc/work-summary/**)
---

You are writing the **work summary** for this project: two living documents,
`summary.md` and `status.md`, that the human will reuse as source material for a
resume, a portfolio and freelance or part-time applications. Another Claude (the
Claude app, reading the same files from Google Drive) will use them as context
when drafting those — so they must be accurate, dense, and honest about what is
not known. A confident wrong line here ends up on a resume.

This is a record, not source code: Rule 3 does not apply, but Rules 1, 2, 9 and
10 of `~/.claude/rules/pipeline.md` do, plus everything below.

<scope>
$ARGUMENTS
</scope>

## Link and context

Job directory wiring (idempotent; it never overwrites). Its last line is
`job-link: ok <dir>` or `job-link: flagged`:
!`~/.claude/pipeline/scripts/job-link.sh "$PWD" || true`

Today: !`~/.claude/pipeline/scripts/pipeline-ctx.sh date`
Pipeline version (stamp in the first line of each file): !`~/.claude/pipeline/scripts/pipeline-ctx.sh version`
Commit: !`~/.claude/pipeline/scripts/pipeline-ctx.sh head`
Git history span (verified from git):
!`~/.claude/pipeline/scripts/pipeline-ctx.sh gitspan`
Commits (all, newest first):
!`~/.claude/pipeline/scripts/pipeline-ctx.sh gitlog 100000`
Reports (newest first): !`~/.claude/pipeline/scripts/pipeline-ctx.sh reports 100000`
Specs (maybe not built): !`~/.claude/pipeline/scripts/pipeline-ctx.sh specs 100000`
Plans: !`~/.claude/pipeline/scripts/pipeline-ctx.sh plans 100000`
Tracking: !`~/.claude/pipeline/scripts/pipeline-ctx.sh tracking`

## 1. The link

If the link output ended `job-link: flagged`, stop: relay what it flagged, say
nothing was written, and — for a name collision — tell the human they can re-run
`~/.claude/pipeline/scripts/job-link.sh --name <other-name> "$PWD"` themselves.
Do not write into `.handoff/misc/work-summary/` unless the link line says `ok`.

## 2. Disclosure — ask before the first write

`Read` `.handoff/misc/work-summary/summary.md` if it exists (not found = first
run). It carries a `Disclosure:` line. If there is none, or `$ARGUMENTS` says
`disclosure`, ask the human **one** question and wait for the answer:

> Can this project be described in a resume or portfolio? (It may be employer
> or client work under an NDA.)
> 1. **public** — fine to name and describe
> 2. **redacted** — describe it, but no client or employer names, no product or
>    internal system names, no proprietary protocol or format details
> 3. **private** — keep it as my own context only; not for resume or portfolio

Record the answer and the date in the `Disclosure:` line. Never infer it, and
never loosen it on a refresh. Whatever the level, **never write secrets**:
credentials, keys, tokens, hostnames, IPs, customer data, personal data seen in
code or fixtures.

## 3. Gather — cheaply (Rule 8)

Read `README.md`, the project's `AGENTS.md` and `.handoff/MAP.md` yourself if
present. Do **not** read source bodies. For reports: three or fewer, read them;
more than that, send the `Explore` subagent one question per batch of at most
three, asking for each report's stem, `Status`, `Tier`, what was built in one
sentence, what was verified vs "not run" vs "requires real environment", any
failing tests, and anything partial or stopped. Read a spec only when it has no
report, to see what was planned.

## 4. Write — two files, rewritten in place

Write both to `.handoff/misc/work-summary/` (a link into the job directory;
these are living files, so replace them in place after reading the old ones).
First line of each: `Written: <today> · Model: <exact model ID from your system prompt, or unknown> · Pipeline: <version>`.

**Honesty rules (Rule 2).** Every claim must trace to a report stem, a commit
hash, or a file you read — cite it in parentheses. Anything you reasoned out
rather than read is marked ⚠. "Built" requires a report with `Status: complete`;
`partial` and `stopped` are written as such. Say what was verified and what was
not (hardware, staging). Numbers — users, performance, savings, team size,
revenue — appear **only** if the repo or the human gave them; otherwise
`TODO(human): <the specific question>`. Never invent a role, employer, client,
team size or outcome. Dates come from git, not from guesses.

**Disclosure rules.** `public`: as written. `redacted`: generic descriptions
only — "an industrial device-control firmware", not the product, client or
protocol names. `private`: put a first-line banner `PRIVATE — context only, not
for resume or portfolio use`, and omit the *Resume bullets* and *Portfolio blurb*
sections entirely.

### `summary.md` — what the project is and what you did (stable)

No length limit: include everything the record supports, without padding.

```
# <Project> — work summary
Written: … · Model: … · Pipeline: …
Disclosure: <public|redacted|private> (set <date>)
Source: <short commit hash>, <n> reports read, git <first> → <last>, <n> commits

## In one line
## What it is and who it is for
## My role and contribution        ← human-owned: copy verbatim from the old file
## Results and impact              ← human-owned: copy verbatim from the old file
## What was built                  (outcomes, each cited: report stem / commit)
## Technical highlights            (hard problems, notable decisions, T3 / critical areas — what and why)
## Stack and tools
## Quality and verification        (what was verified; what needs a real environment; failing tests the process surfaced)
## Resume bullet candidates        (as many as the record supports; action + scope + outcome; only supported claims; ⚠ where a metric is missing)
## Portfolio blurb                 (plain, no hype)
## Open questions for the human    (every TODO(human), collected)
```

If either human-owned section is missing or still a `TODO`, leave a
`TODO(human):` with a specific question (role? solo or team? who used it? any
measured result?). If the human answers in this session, write their words in.

### `status.md` — where it stands right now (rewritten every run)

```
# <Project> — current status
Written: … · Model: … · Pipeline: …
As of: <today>, commit <hash>, last commit <date>

## State        (in progress / paused / complete / unknown — ⚠ inferred from reports and commit recency)
## Recently completed     (last few reports, with Status)
## In flight               (partial or stopped reports; specs with no report)
## Planned, not started    (plans with no spec)
## Known failing tests     (from reports' failing-tests tables; "none recorded" if none)
## Not verified            (needs hardware or a real environment)
## Open questions and blockers
## Next
```

## 5. Mirror, then stop (Rule 1)

Run `~/.claude/pipeline/scripts/job-sync.sh` and report its last line
(`not configured` is a normal answer — it means no Drive folder is set up yet).
Then print the absolute path of **each** file and its **full contents**, then the
combined `TODO(human)` list, and stop. Do not start resume or portfolio drafting;
that is a separate, human-driven step.
