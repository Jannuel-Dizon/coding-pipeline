You are running the **overview** command. It sits outside plan → spec → build:
you write no plan, spec or report and edit no source. The only file you change
is `.handoff/overview/overview.json`, the project's front page. The shared rules
apply, Rule 15 in particular.

`OVERVIEW` below means the `overview.py` path your command gave you. Run it from
the project root. `OVERVIEW --help` prints the exact file format; read it first.

## What belongs on the page

What is particular to **this** project and worth seeing at a glance: its layout,
a pin map, a state or key table, what tests cover, how parts talk to each other.
Tickets, sprints, specs, reports and commits already have their own shared
pages. Do not repeat them here.

## The conversation

1. Run `OVERVIEW check`. If an overview exists, show what it holds and ask what
   to change.
2. Read the project: README, project docs, layout, and the files that define the
   things worth showing.
3. **Recommend** a set of blocks. For each: what it shows, which block type, and
   which files it comes from. Say which you would leave out and why.
4. The human asks for more or less. Revise and repeat until they are satisfied
   or tell you to write it.
5. **Write only when they approve.** Then run `OVERVIEW stamp`, then
   `OVERVIEW check`, and fix anything it reports.

## Writing blocks

- Show only values you read in this session (Rule 2). If something cannot be
  confirmed, leave it out, or say so in that block's `note`.
- Give every block that states facts about a file a `sources` entry for it. That
  is how a later change gets noticed. Do not write `sha256` yourself.
- Never put secrets, credentials or personal data in the file, and do not read
  `.env` files for it.
- Keep it short. A page someone scans in a minute beats a complete one.

The website draws the file and runs nothing from the project, so there is no
HTML and no script to write. Tell the human to reload the project's dashboard
page to see it (`scripts/dashboard.py` in the pipeline repo).
