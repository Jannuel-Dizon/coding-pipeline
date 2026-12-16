#!/usr/bin/env python3
"""
tracker.py — create and edit .handoff/tracker/tracker.xlsx.

Run from the project root. Every write keeps a timestamped backup, replaces the
file in one step, and then regenerates .workitems/ with ingest-workitems.py.

    tracker.py init
    tracker.py add --level EPIC|STORY|TASK --title T [--parent ID] [--id ID] ...
    tracker.py set ID [--status S] [--sprint N] ...
    tracker.py roadmap-set N [--goal T] [--needs T] [--done-when T]
    tracker.py list [--status S] [--sprint N] [--search TEXT]
    tracker.py roadmap
    tracker.py apply          # a whole approved draft, as JSON on stdin
    tracker.py remove ID

`apply` reads {"items": [...], "roadmap": [...]}. Items take the fields id,
level, title, user_story, description, dod, priority, deps, status, sprint;
id, level and title are required. Roadmap rows take sprint, goal, needs,
done_when. Nothing is written unless every entry is valid.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves the script's folder out

import xlsx_lite  # noqa: E402
from xlsx_lite import Formula, XlsxError  # noqa: E402

TRACKER = Path(".handoff/tracker/tracker.xlsx")
BACKUPS_KEPT = 20
STATUSES = ["todo", "in progress", "blocked", "done"]
LEVELS = ["EPIC", "STORY", "TASK"]
ID_RE = {
    "EPIC": re.compile(r"[A-Za-z]+\d*"),
    "STORY": re.compile(r"[A-Za-z]+\d*-S\d+"),
    "TASK": re.compile(r"[A-Za-z]+\d*-(?:S\d+-)?T\d+"),
}
# (header in the sheet, key in code)
TASK_COLUMNS = [
    ("ID", "id"), ("Level", "level"), ("Title", "title"), ("User Story", "user_story"),
    ("Description", "description"), ("DOD", "dod"), ("Priority", "priority"),
    ("Deps", "deps"), ("Status", "status"), ("Sprint", "sprint"),
]
ROADMAP_COLUMNS = [("Sprint", "sprint"), ("Goal", "goal"), ("Needs", "needs"),
                   ("Done when", "done_when")]
REQUIRED = {"Tasks": ["id", "level", "title", "status"], "Roadmap": ["sprint"]}
SPRINT_ROWS = 30


class TrackerError(Exception):
    pass


# ---------------------------------------------------------------- reading ---

def find_sheet(book, name):
    """Numbers can export a sheet as 'Tasks - Table 1'; accept that too."""
    names = book.sheet_names()
    for n in names:
        if n.strip().lower() == name.lower():
            return n
    for n in names:
        if n.lower().startswith(name.lower() + " - "):
            return n
    raise TrackerError(f"no sheet named '{name}' (found: {', '.join(names) or 'none'})")


def read_table(book, name, columns):
    """(sheet name, {key: column number}, header row number, [(row, record)])."""
    sheet = find_sheet(book, name)
    rows = book.rows(sheet)
    wanted = {header.lower(): key for header, key in columns}
    # The header is not always row 1: an exported table title can sit above it.
    for i, (number, cells) in enumerate(rows[:10]):
        found = {wanted[v.strip().lower()]: c for c, v in cells.items()
                 if v.strip().lower() in wanted}
        if all(k in found for k in REQUIRED[name]):
            records = []
            for row_no, values in rows[i + 1:]:
                record = {key: values.get(c, "").strip() for key, c in found.items()}
                if any(record.values()):
                    records.append((row_no, record))
            return sheet, found, number, records
    missing = ", ".join(h for h, k in columns if k in REQUIRED[name])
    raise TrackerError(f"sheet '{sheet}': no header row with the columns {missing}")


def read_tasks(book):
    """read_table for Tasks, with status, level and id checked and normalised."""
    sheet, columns, header_row, records = read_table(book, "Tasks", TASK_COLUMNS)
    seen = {}
    for row_no, r in records:
        where = f"sheet '{sheet}' row {row_no}"
        r["level"] = r["level"].upper()
        if r["level"] not in LEVELS:
            raise TrackerError(f"{where}: level '{r['level']}' is not one of {', '.join(LEVELS)}")
        if not ID_RE[r["level"]].fullmatch(r["id"]):
            raise TrackerError(f"{where}: '{r['id']}' is not a valid {r['level']} ID")
        if r["id"] in seen:
            raise TrackerError(f"{where}: ID {r['id']} is already used on row {seen[r['id']]}")
        seen[r["id"]] = row_no
        r["status"] = r["status"].lower()
        if r["level"] == "TASK" and not r["status"]:
            r["status"] = "todo"
        if r["status"] and r["status"] not in STATUSES:
            raise TrackerError(f"{where}: status '{r['status']}' is not one of {', '.join(STATUSES)}")
    return sheet, columns, header_row, records


def load(path):
    if not path.is_file():
        raise TrackerError(f"no tracker at {path} — create one with: tracker.py init")
    book = xlsx_lite.Workbook(path)
    return book, read_tasks(book)


# ---------------------------------------------------------------- writing ---

def lock_files(path):
    return [p for p in (path.with_name("~$" + path.name),
                        path.with_name(f".~lock.{path.name}#")) if p.exists()]


def check_unlocked(path):
    found = lock_files(path)
    if found:
        raise TrackerError(
            f"{path.name} looks open in a spreadsheet app ({found[0].name} exists). "
            "Close it and run this again; nothing was written.")


def backup(path):
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    shutil.copy2(path, folder / f"{path.stem}-{stamp}{path.suffix}")
    for old in sorted(folder.glob(f"{path.stem}-*{path.suffix}"))[:-BACKUPS_KEPT]:
        old.unlink()


def save(book, path):
    check_unlocked(path)
    backup(path)
    temp = path.with_name(f".{path.name}.tmp")
    try:
        book.save(temp)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def refresh(path) -> int:
    book, (_, _, _, records) = load(path)
    if not any(r["level"] == "TASK" for _, r in records):
        if any(Path(".workitems/items").rglob("*.md")):
            print("note: the tracker has no tasks left, so .workitems/ was not "
                  "regenerated and still lists the old ones.", file=sys.stderr)
        return 0
    code = subprocess.run([sys.executable, str(HERE / "ingest-workitems.py"),
                           "--from-xlsx", str(path), "--out", ".workitems"]).returncode
    if code:
        print(f"note: {path} WAS saved, but .workitems/ was not refreshed (see above).",
              file=sys.stderr)
    return code


def progress_rows():
    tasks = "Tasks!$B$2:$B$2000,\"TASK\""
    status = "Tasks!$I$2:$I$2000"
    rows = [["Status", "Tasks"]]
    for s in STATUSES:
        rows.append([s, Formula(f'COUNTIFS({tasks},{status},"{s}")')])
    rows.append(["total", Formula(f"COUNTIFS({tasks})")])
    rows.append([])
    rows.append(["Sprint"] + STATUSES)
    for i in range(2, SPRINT_ROWS + 2):
        here = len(rows) + 1
        row = [Formula(f'IF(Roadmap!$A${i}="","",Roadmap!$A${i})')]
        for s in STATUSES:
            row.append(Formula(
                f'IF($A{here}="","",COUNTIFS({tasks},{status},"{s}",Tasks!$J$2:$J$2000,$A{here}))'))
        rows.append(row)
    return rows


def init(path):
    if path.exists():
        raise TrackerError(f"{path} already exists; not overwriting it")
    path.parent.mkdir(parents=True, exist_ok=True)
    new_workbook(path)
    print(f"created {path}")


def new_workbook(path):
    xlsx_lite.create(path, [
        {"name": "Tasks", "rows": [[h for h, _ in TASK_COLUMNS]],
         "widths": [12, 8, 40, 40, 50, 40, 9, 16, 12, 8],
         "validations": [("B2:B2000", LEVELS), ("I2:I2000", STATUSES)]},
        {"name": "Roadmap", "rows": [[h for h, _ in ROADMAP_COLUMNS]],
         "widths": [8, 40, 40, 50]},
        {"name": "Progress", "rows": progress_rows(), "widths": [12, 10, 12, 10, 10]},
    ])


# --------------------------------------------------------------- commands ---

def parent_of(item_id):
    return item_id.rsplit("-", 1)[0] if "-" in item_id else ""


def next_id(level, parent, ids):
    if level == "EPIC":
        stem, pattern = "M", r"M(\d+)"
    else:
        letter = "S" if level == "STORY" else "T"
        stem = f"{parent}-{letter}"
        pattern = re.escape(stem) + r"(\d+)"
    used = [int(m.group(1)) for i in ids for m in [re.fullmatch(pattern, i)] if m]
    return f"{stem}{max(used, default=0) + 1}"


def sprint_value(text):
    if text.lower() in ("", "none"):
        return ""
    if not text.isdigit():
        raise TrackerError(f"sprint '{text}' is not a number (use 'none' to clear it)")
    return int(text)


def warn_unknown_deps(deps, ids):
    unknown = [d for d in re.findall(r"[A-Za-z]+\d*(?:-[ST]\d+)+", deps or "") if d not in ids]
    if unknown:
        print(f"warning: no such item: {', '.join(unknown)}", file=sys.stderr)


def add(path, args):
    book, (sheet, columns, header_row, records) = load(path)
    ids = {r["id"] for _, r in records}
    level, parent, item_id = args.level, args.parent or "", args.id or ""

    if item_id:
        if not ID_RE[level].fullmatch(item_id):
            raise TrackerError(f"'{item_id}' is not a valid {level} ID")
        if item_id in ids:
            raise TrackerError(f"ID {item_id} already exists")
        if parent and parent_of(item_id) != parent:
            raise TrackerError(f"ID {item_id} does not sit under {parent}")
        parent = parent_of(item_id)
    if level == "EPIC":
        if parent:
            raise TrackerError("an epic has no parent")
    else:
        allowed = ("EPIC",) if level == "STORY" else ("EPIC", "STORY")
        parents = {r["id"]: r["level"] for _, r in records}
        if parents.get(parent) not in allowed:
            raise TrackerError(f"a {level} needs --parent naming an existing "
                               f"{' or '.join(allowed).lower()}")
    title = args.title.strip()
    if not title:
        raise TrackerError("--title is empty")
    for _, r in records:
        if r["level"] == level and parent_of(r["id"]) == parent \
                and r["title"].lower() == title.lower():
            raise TrackerError(f"{r['id']} already has this title")
    item_id = item_id or next_id(level, parent, ids)

    warn_unknown_deps(args.deps, ids)
    values = {
        "id": item_id, "level": level, "title": title,
        "user_story": args.story or "", "description": args.desc or "",
        "dod": args.dod or "", "priority": args.priority or "", "deps": args.deps or "",
        "status": "todo" if level == "TASK" else "", "sprint": "",
    }
    lost = [k for k, v in values.items() if v and k not in columns]
    if lost:
        raise TrackerError(f"sheet '{sheet}' has no column for: {', '.join(lost)}")
    row_no = max([header_row] + [n for n, _ in records]) + 1
    for key, col in columns.items():
        book.set(sheet, row_no, col, values[key])
    save(book, path)
    print(f"added {item_id}: {title}")


def set_fields(path, args):
    book, (sheet, columns, _, records) = load(path)
    row = next(((n, r) for n, r in records if r["id"] == args.id), None)
    if row is None:
        raise TrackerError(f"no item {args.id}")
    changes = {
        "status": args.status, "title": args.title, "user_story": args.story,
        "description": args.desc, "dod": args.dod, "priority": args.priority,
        "deps": args.deps,
        "sprint": None if args.sprint is None else sprint_value(args.sprint),
    }
    changes = {k: v for k, v in changes.items() if v is not None}
    if not changes:
        raise TrackerError("nothing to change")
    if changes.get("title") == "":
        raise TrackerError("--title is empty")
    lost = [k for k in changes if k not in columns]
    if lost:
        raise TrackerError(f"sheet '{sheet}' has no column for: {', '.join(lost)}")
    warn_unknown_deps(changes.get("deps"), {r["id"] for _, r in records})
    for key, value in changes.items():
        book.set(sheet, row[0], columns[key], value)
    save(book, path)
    print(f"updated {args.id}: {', '.join(changes)}")


def roadmap_set(path, args):
    book, _ = load(path)
    sheet, columns, header_row, records = read_table(book, "Roadmap", ROADMAP_COLUMNS)
    number = sprint_value(args.number)
    if number == "":
        raise TrackerError("a roadmap row needs a sprint number")
    changes = {"goal": args.goal, "needs": args.needs, "done_when": args.done_when}
    changes = {k: v for k, v in changes.items() if v is not None}
    lost = [k for k in changes if k not in columns]
    if lost:
        raise TrackerError(f"sheet '{sheet}' has no column for: {', '.join(lost)}")
    row_no = next((n for n, r in records if r["sprint"] == str(number)),
                  max([header_row] + [n for n, _ in records]) + 1)
    book.set(sheet, row_no, columns["sprint"], number)
    for key, value in changes.items():
        book.set(sheet, row_no, columns[key], value)
    save(book, path)
    print(f"roadmap sprint {number} saved")


def entries(data, key, allowed):
    """The list under data[key], each an object with only the allowed fields."""
    found = data.get(key, [])
    if not isinstance(found, list):
        raise TrackerError(f"'{key}' must be a list")
    out = []
    for i, entry in enumerate(found, 1):
        where = f"{key} entry {i}"
        if not isinstance(entry, dict):
            raise TrackerError(f"{where}: not an object")
        unknown = sorted(set(entry) - set(allowed))
        if unknown:
            raise TrackerError(f"{where}: unknown field {', '.join(unknown)}")
        values = {}
        for field, value in entry.items():
            number = field == "sprint" and type(value) is int
            if not (number or isinstance(value, str)):
                raise TrackerError(f"{where}: '{field}' must be text")
            values[field] = str(value).strip()
        out.append((where, values))
    return out


def check_new_items(items, records):
    """Validate a batch against the tracker; returns complete records."""
    levels = {r["id"]: r["level"] for _, r in records}
    titles = {(r["level"], parent_of(r["id"]), r["title"].lower()): r["id"]
              for _, r in records}
    out = []
    for where, values in items:
        item = {key: values.get(key, "") for _, key in TASK_COLUMNS}
        item["level"] = item["level"].upper()
        level, item_id = item["level"], item["id"]
        if level not in LEVELS:
            raise TrackerError(f"{where}: level '{level}' is not one of {', '.join(LEVELS)}")
        if not ID_RE[level].fullmatch(item_id):
            raise TrackerError(f"{where}: '{item_id}' is not a valid {level} ID")
        if item_id in levels:
            raise TrackerError(f"{where}: ID {item_id} already exists")
        if not item["title"]:
            raise TrackerError(f"{where}: {item_id} has no title")
        key = (level, parent_of(item_id), item["title"].lower())
        if key in titles:
            raise TrackerError(f"{where}: {titles[key]} already has this title")
        item["status"] = item["status"].lower() or ("todo" if level == "TASK" else "")
        if item["status"] and item["status"] not in STATUSES:
            raise TrackerError(f"{where}: status '{item['status']}' is not one of {', '.join(STATUSES)}")
        item["sprint"] = sprint_value(item["sprint"])
        levels[item_id] = level
        titles[key] = item_id
        out.append((where, item))
    # parents are checked last, so the batch may list them in any order
    for where, item in out:
        if item["level"] == "EPIC":
            continue
        allowed = ("EPIC",) if item["level"] == "STORY" else ("EPIC", "STORY")
        parent = parent_of(item["id"])
        if levels.get(parent) not in allowed:
            raise TrackerError(f"{where}: {item['id']} needs {parent}, which is not "
                               "in the tracker or the batch")
    for _, item in out:
        warn_unknown_deps(item["deps"], set(levels))
    return [item for _, item in out]


def put_rows(book, sheet, columns, header_row, records, new_rows, key_field=None):
    """Write records below the data, or over the row with the same key_field."""
    existing = {r[key_field]: n for n, r in records} if key_field else {}
    last = max([header_row] + [n for n, _ in records])
    for values in new_rows:
        lost = [k for k, v in values.items() if v != "" and k not in columns]
        if lost:
            raise TrackerError(f"sheet '{sheet}' has no column for: {', '.join(lost)}")
        row_no = existing.get(str(values[key_field])) if key_field else None
        if row_no is None:
            last += 1
            row_no = last
            if key_field:
                existing[str(values[key_field])] = row_no
        for key, value in values.items():
            if key in columns:
                book.set(sheet, row_no, columns[key], value)


def apply(path, args):
    try:
        data = json.load(sys.stdin)
    except ValueError as e:
        raise TrackerError(f"stdin is not valid JSON: {e}") from None
    if not isinstance(data, dict) or set(data) - {"items", "roadmap"}:
        raise TrackerError("expected an object holding only 'items' and 'roadmap'")
    items = entries(data, "items", [k for _, k in TASK_COLUMNS])
    plan = []
    for where, values in entries(data, "roadmap", [k for _, k in ROADMAP_COLUMNS]):
        number = sprint_value(values.get("sprint", ""))
        if number == "":
            raise TrackerError(f"{where}: needs a sprint number")
        plan.append(dict(values, sprint=number))
    if not items and not plan:
        raise TrackerError("nothing to apply")

    existed = path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.new")
    try:
        if not existed:
            new_workbook(temp)
        book, (sheet, columns, header_row, records) = load(path if existed else temp)
        put_rows(book, sheet, columns, header_row, records,
                 check_new_items(items, records))
        if plan:
            sheet, columns, header_row, records = read_table(book, "Roadmap", ROADMAP_COLUMNS)
            put_rows(book, sheet, columns, header_row, records, plan, key_field="sprint")
        if existed:
            save(book, path)
        else:
            book.save(temp)
            os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()
    print(f"applied {len(items)} items and {len(plan)} roadmap rows")


def remove(path, args):
    book, (sheet, _, _, records) = load(path)
    row_no = next((n for n, r in records if r["id"] == args.id), None)
    if row_no is None:
        raise TrackerError(f"no item {args.id}")
    children = [r["id"] for _, r in records if r["id"].startswith(args.id + "-")]
    if children:
        raise TrackerError(f"{args.id} still has {', '.join(children)}; remove those first")
    dependants = [r["id"] for _, r in records
                  if args.id in re.split(r"[^A-Za-z0-9-]+", r.get("deps", ""))]
    if dependants:
        print(f"warning: {', '.join(dependants)} depend on {args.id}", file=sys.stderr)
    book.delete_row(sheet, row_no)
    save(book, path)
    print(f"removed {args.id}")


def show_roadmap(path, args):
    book, _ = load(path)
    for _, r in read_table(book, "Roadmap", ROADMAP_COLUMNS)[3]:
        print(f"Sprint {r['sprint']}: {r.get('goal') or '-'}")
        for label, key in (("needs", "needs"), ("done when", "done_when")):
            if r.get(key):
                print(f"  {label}: {r[key]}")


def list_items(path, args):
    _, (_, _, _, records) = load(path)
    for _, r in records:
        if args.status and r["status"] != args.status:
            continue
        if args.sprint and r.get("sprint", "") != args.sprint:
            continue
        if args.search and args.search.lower() not in f"{r['id']} {r['title']}".lower():
            continue
        print(f"{r['id']:<14}{r['level']:<7}{r['status'] or '-':<13}"
              f"{r.get('sprint') or '-':<4}{r['title']}")


def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("init")

    a = sub.add_parser("add")
    a.add_argument("--level", required=True, type=str.upper, choices=LEVELS)
    a.add_argument("--title", required=True)
    a.add_argument("--parent")
    a.add_argument("--id")

    s = sub.add_parser("set")
    s.add_argument("id")
    s.add_argument("--status", type=str.lower, choices=STATUSES)
    s.add_argument("--sprint")
    s.add_argument("--title")

    for p in (a, s):
        for flag in ("--story", "--desc", "--dod", "--priority", "--deps"):
            p.add_argument(flag)

    r = sub.add_parser("roadmap-set")
    r.add_argument("number")
    for flag in ("--goal", "--needs", "--done-when"):
        r.add_argument(flag)

    ls = sub.add_parser("list")
    ls.add_argument("--status", type=str.lower, choices=STATUSES)
    ls.add_argument("--sprint")
    ls.add_argument("--search")

    sub.add_parser("roadmap")
    sub.add_parser("apply")
    sub.add_parser("remove").add_argument("id")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        if args.command == "init":
            init(TRACKER)
            return 0
        if args.command in ("list", "roadmap"):
            {"list": list_items, "roadmap": show_roadmap}[args.command](TRACKER, args)
            return 0
        check_unlocked(TRACKER)
        writers = {"add": add, "set": set_fields, "roadmap-set": roadmap_set,
                   "apply": apply, "remove": remove}
        writers[args.command](TRACKER, args)
        sys.stdout.flush()
        return refresh(TRACKER)
    except (TrackerError, XlsxError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
