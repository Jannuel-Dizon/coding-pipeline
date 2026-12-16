"""
dashboard_data.py — the registry of projects, and what the dashboard shows.

Everything here only reads project files. Nothing from a project is executed,
and no file is read through a path that leaves its project.
"""

import hashlib
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import overview  # noqa: E402
import tracker  # noqa: E402

STAGES = (("1-plan", "plan"), ("2-spec", "spec"), ("3-report", "report"))
# The header block, with or without a code fence around it; group 1 is its lines.
HEADER = re.compile(r"^(Stem:[^\n]*\n(?:(?:[A-Za-z]+:|[ \t])[^\n]*\n)*)(?:```)?", re.M)
TICKET_LINE = re.compile(r"^Ticket:[ \t]*(.+?)[ \t]*$")
TICKET_ID = re.compile(r"[A-Za-z]+\d*-(?:S\d+-)?T\d+")
SPEC_KEYS = {"intent": 0, "tier": 1, "build": 4, "errors": 8, "acceptance": 11, "open": 12}
REPORT_KEYS = {"files": 1, "checks": 2, "diverged": 3, "wrong": 4, "decisions": 5, "open": 7}
# No .json, .env, .yaml: files a report lists must not become a way to show secrets.
CODE_EXT = {".c": "c", ".h": "c", ".cpp": "cpp", ".py": "python", ".ini": "ini", ".js": "js",
            ".ts": "ts", ".rs": "rust", ".go": "go", ".java": "java", ".sh": "sh"}


# --------------------------------------------------------------- registry ---

def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / "coding-pipeline"


def registered():
    path = config_dir() / "projects"
    if not path.is_file():
        return []
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [Path(line) for line in dict.fromkeys(lines) if line and not line.startswith("#")]


def _save_registry(projects):
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / ".projects.tmp"
    temp.write_text("".join(f"{p}\n" for p in projects), encoding="utf-8")
    os.replace(temp, folder / "projects")


def add_project(path) -> bool:
    """True if added, False if it was already there."""
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"not a directory: {root}")
    if "\n" in str(root):
        raise ValueError("a project path cannot contain a newline")
    projects = registered()
    if root in projects:
        return False
    _save_registry(projects + [root])
    return True


def remove_project(path) -> bool:
    root = Path(path).expanduser().resolve()
    projects = registered()
    if root not in projects:
        return False
    _save_registry([p for p in projects if p != root])
    return True


def project_id(root) -> str:
    return hashlib.sha256(str(root).encode()).hexdigest()[:12]


# ---------------------------------------------------------------- reading ---

def inside(root, path) -> bool:
    """path, with links followed, is still within root."""
    return root.resolve() in path.resolve().parents


def read(root, path) -> str:
    if not inside(root, path):
        raise OSError(f"{path.name} points outside the project; not read")
    return path.read_text(encoding="utf-8", errors="replace")


def natural(s):
    return [(0, int(x)) if x.isdigit() else (1, x.lower()) for x in re.split(r"(\d+)", s)]


def sections(text):
    """({section number: body}, header fields) of a handoff document."""
    head = {}
    m = HEADER.search(text)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                head[key.strip()] = value.strip()
    out = {}
    for part in re.split(r"^## ", text, flags=re.M)[1:]:
        title, _, body = part.partition("\n")
        number = re.match(r"(\d+)\.", title)
        if number:
            out[int(number.group(1))] = body.strip()
    return out, head


def ids_in(line):
    m = TICKET_LINE.match(line)
    return TICKET_ID.findall(m.group(1)) if m else []


def part_for(body, ticket):
    """Text shared by all tickets plus this ticket's own blocks (Rule 14)."""
    shared, own, current, fence = [], [], None, False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
        found = [] if fence else ids_in(line)
        if found:
            current = found
        elif current is None:
            shared.append(line)
        elif ticket in current:
            own.append(line)
    return "\n".join(shared + own).strip()


def mermaid_blocks(text):
    pattern = r"(?:^([^\n`|#>-][^\n]*\?)\n\n)?^```mermaid\n(.*?)^```"
    return [{"question": m.group(1) or "", "code": m.group(2).rstrip()}
            for m in re.finditer(pattern, text, re.M | re.S)]


def header_and_body_ids(text):
    """Ticket ids from the header block and from Ticket: lines outside code."""
    ids, body = [], text
    m = HEADER.search(text)
    if m:
        for line in m.group(1).splitlines():
            ids += ids_in(line)
        body = text[m.end():]
    fence = False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
        elif not fence:
            ids += ids_in(line)
    return list(dict.fromkeys(ids))


def documents(root, errors):
    out = []
    for folder, kind in STAGES:
        for path in sorted((root / ".handoff" / folder).glob(f"*.{kind}.md")):
            try:
                text = read(root, path)
            except OSError as e:
                errors.append(str(e))
                continue
            secs, head = sections(text)
            ids = header_and_body_ids(text)
            out.append({"stem": path.name[: -len(kind) - 4], "kind": kind, "text": text,
                        "head": head, "secs": secs, "ids": ids})
    return out


def merged(docs, ticket, keys):
    """One text per key over every document covering this ticket, oldest first."""
    out = {k: [] for k in keys}
    diagrams = []
    for d in docs:
        for key, number in keys.items():
            text = part_for(d["secs"].get(number, ""), ticket)
            if text:
                diagrams += [dict(b, stem=d["stem"], kind=d["kind"]) for b in mermaid_blocks(text)]
                out[key].append((d["stem"], text))
    many = len(docs) > 1
    return ({k: "\n\n".join((f"### {stem}\n" if many else "") + t for stem, t in v)
             for k, v in out.items()}, diagrams)


def added_sources(root, files_section):
    """Source files a report lists as added, up to 150 lines each."""
    out, adding = [], False
    for line in files_section.splitlines():
        if re.match(r"^\*\*(Added|Modified|Deleted)", line):
            adding = line.startswith("**Added")
        m = re.match(r"\|\s*`([^`|]+)`", line)
        if not (adding and m):
            continue
        name = Path(m.group(1))
        path = root / name
        if name.suffix not in CODE_EXT or any(part.startswith(".") for part in name.parts):
            continue
        if path.is_file() and inside(root, path) and path.stat().st_size < 500_000:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            out.append({"title": name.name, "file": str(name), "from": 1, "to": min(150, len(lines)),
                        "lang": CODE_EXT[name.suffix], "note": "First 150 lines." if len(lines) > 150 else "",
                        "code": "\n".join(lines[:150])})
    return out


def commits(root):
    # A repository's own config must not be able to start a program from here.
    try:
        run = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", "log.showSignature=false", "-C", str(root),
             "log", "--no-show-signature", "-30", "--format=%h%x09%cs%x09%s"],
            capture_output=True, text=True, errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    if run.returncode:
        return []
    return [dict(zip(("hash", "date", "subject"), line.split("\t", 2))) for line in run.stdout.splitlines()]


def tracker_data(root, errors):
    """(task rows, epic titles, story titles, roadmap rows)."""
    path = root / tracker.TRACKER
    if not path.is_file():
        if (root / ".workitems/WORKITEMS.md").is_file():
            errors.append("has .workitems/ but no tracker.xlsx, so no tickets are shown")
        return [], {}, {}, {}
    try:
        if not inside(root, path):
            raise OSError("tracker.xlsx points outside the project; not read")
        book, (_, _, _, records) = tracker.load(path)
        road = tracker.read_table(book, "Roadmap", tracker.ROADMAP_COLUMNS)[3]
    except Exception as e:  # a damaged workbook must not take the page down
        errors.append(f"tracker.xlsx could not be read: {e}")
        return [], {}, {}, {}
    rows = [r for _, r in records]
    return ([r for r in rows if r["level"] == "TASK"],
            {r["id"]: r["title"] for r in rows if r["level"] == "EPIC"},
            {r["id"]: r["title"] for r in rows if r["level"] == "STORY"},
            {r["sprint"]: r for _, r in road})


def overview_data(root, errors):
    """(blocks, {block number: why it is stale})."""
    path = root / overview.OVERVIEW
    if not path.is_file():
        return [], {}
    try:
        if not inside(root, path):
            raise OSError("it points outside the project; not read")
        doc = overview.load(path, root)
        stale = {n: "; ".join(why) for n, _, why in overview.stale_blocks(doc, root)}
    except Exception as e:
        errors.append(f"overview.json: {e}")
        return [], {}
    return doc["blocks"], stale


# ------------------------------------------------------------------ pages ---

def project_data(root):
    errors = []
    if not root.is_dir():
        errors.append(f"folder not found: {root}")
    rows, epics, stories, road = tracker_data(root, errors)
    docs = documents(root, errors)
    specs = [d for d in docs if d["kind"] == "spec"]
    reports = [d for d in docs if d["kind"] == "report"]

    tasks = []
    for r in sorted(rows, key=lambda r: natural(r["id"])):
        ticket = r["id"]
        parent, epic = tracker.parent_of(ticket), ticket.split("-")[0]
        epics.setdefault(epic, epic)
        stories.setdefault(parent, "Tasks")
        ss = [d for d in specs if ticket in d["ids"]]
        rs = [d for d in reports if ticket in d["ids"]]
        sprint = r.get("sprint", "")
        task = {"id": ticket, "title": r.get("title", ""), "desc": r.get("description", ""),
                "dod": r.get("dod", ""), "p": r.get("priority", ""), "status": r["status"],
                "deps": re.findall(r"[A-Za-z]+\d*(?:-[ST]\d+)+", r.get("deps", "")),
                "story": parent, "epic": epic, "sprint": int(sprint) if sprint.isdigit() else "",
                "tier": ss[-1]["head"].get("Tier", "") if ss else "",
                "stem": ", ".join(dict.fromkeys(d["stem"] for d in ss + rs)),
                "spec": None, "report": None, "diagrams": [], "snippets": []}
        for key, found, keys in (("spec", ss, SPEC_KEYS), ("report", rs, REPORT_KEYS)):
            if found:
                task[key], diagrams = merged(found, ticket, keys)
                task["diagrams"] += diagrams
        if task["report"]:
            task["snippets"] = added_sources(root, task["report"]["files"])
        tasks.append(task)

    sprints = []
    for n in sorted({t["sprint"] for t in tasks if t["sprint"] != ""}):
        row = road.get(str(n), {})
        sprints.append({"n": n, "name": row.get("goal", ""),
                        "gate": f"needs: {row['needs']}" if row.get("needs") else "",
                        "ids": [t["id"] for t in tasks if t["sprint"] == n]})

    work = {}
    for d in docs:
        work.setdefault(d["stem"], []).append(d)
    done = {t["id"] for t in tasks if t["status"] == "done"}
    known = {t["id"] for t in tasks}
    slices, attention = [], []
    for stem in sorted(work, reverse=True):
        by_kind = {d["kind"]: d for d in work[stem]}
        report, spec = by_kind.get("report"), by_kind.get("spec")
        latest = report or spec or by_kind["plan"]
        status = latest["head"].get("Status", "")
        ids = sorted({i for d in work[stem] for i in d["ids"]}, key=natural)
        slices.append({"stem": stem, "ids": ids, "tier": next(
                           (d["head"]["Tier"] for d in (report, spec) if d and d["head"].get("Tier")), ""),
                       "status": status if report else f"{latest['kind']} {status}",
                       "docs": [{"kind": d["kind"], "text": d["text"]} for d in work[stem]]})
        if report and status != "complete":
            attention.append(f"{stem}: report is {status or 'unreadable'}")
        elif spec and not report and status == "ready":
            attention.append(f"{stem}: spec ready, not built")
        elif report:
            open_ids = [i for i in ids if i in known and i not in done]
            if open_ids:
                attention.append(f"{stem}: built, but {', '.join(open_ids)} still open")

    blocks, stale = overview_data(root, errors)
    if stale:
        attention.append(f"overview: {len(stale)} block(s) may be out of date")
    blocked = sum(t["status"] == "blocked" for t in tasks)
    if blocked:
        attention.append(f"{blocked} tickets blocked")

    return {"name": root.name, "path": str(root), "errors": errors,
            "epics": [{"id": k, "title": epics[k]} for k in sorted(epics, key=natural)],
            "stories": [{"id": k, "title": stories[k], "epic": k.split("-")[0]} for k in sorted(stories, key=natural)],
            "tasks": tasks, "sprints": sprints, "slices": slices,
            "commits": commits(root) if root.is_dir() else [],
            "attention": attention, "overview": blocks, "stale": stale,
            "generated": time.strftime("%Y-%m-%d %H:%M:%S")}


def ready(tasks):
    """Unfinished, unblocked tasks whose known dependencies are all done."""
    status = {t["id"]: t["status"] for t in tasks}
    return [t for t in tasks if t["status"] == "todo"
            and all(status.get(d, "done") == "done" for d in t["deps"])]


def front_data():
    projects, doing, startable, recent = [], [], [], []
    for root in registered():
        try:
            d = project_data(root)
        except Exception as e:  # one broken project, one broken card
            projects.append({"id": project_id(root), "name": root.name, "errors": [str(e)],
                             "done": 0, "total": 0, "slices": 0, "sprint": "", "last": None, "attention": 0})
            continue
        pid = project_id(root)
        current = next((s for s in d["sprints"]
                        if any(t["status"] != "done" for t in d["tasks"] if t["id"] in s["ids"])), None)
        projects.append({"id": pid, "name": d["name"], "errors": d["errors"], "slices": len(d["slices"]),
                         "done": sum(t["status"] == "done" for t in d["tasks"]), "total": len(d["tasks"]),
                         "sprint": f"Sprint {current['n']} · {current['name']}" if current else "",
                         "last": d["commits"][0] if d["commits"] else None, "attention": len(d["attention"])})
        brief = lambda t: {"project": pid, "name": d["name"], "id": t["id"], "title": t["title"]}
        doing += [brief(t) for t in d["tasks"] if t["status"] == "in progress"]
        startable += [brief(t) for t in ready(d["tasks"])
                      if not current or t["sprint"] == current["n"]][:5]
        recent += [{"project": pid, "name": d["name"], "stem": s["stem"]}
                   for s in d["slices"] if s["status"] == "complete"]
    recent.sort(key=lambda r: r["stem"], reverse=True)
    return {"front": True, "projects": projects, "doing": doing, "startable": startable,
            "recent": recent[:10], "generated": time.strftime("%Y-%m-%d %H:%M:%S")}
