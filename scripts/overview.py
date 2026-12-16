#!/usr/bin/env python3
"""
overview.py — check .handoff/overview/overview.json, the project's front page.

Run from the project root. The file is data only: the website draws it and runs
nothing from the project.

    overview.py check         # validate, and list blocks whose sources changed
    overview.py stamp [N...]  # record current source hashes (all, or blocks N)

Exit codes: 0 current (or no overview), 1 stale, 2 invalid.

FORMAT
    {"version": 1, "blocks": [BLOCK, ...]}

Every block has "type" and "title", may have "note", and may have "sources":
[{"path": "relative/to/root", "sha256": "written by stamp"}].

    text     "text": markdown
    cards    "cards": [{"label", "value"}]
    groups   "groups": [{"label", "sub"?, "chips": [{"text", "tone"?}]}]
    table    "columns": [text], "rows": [[cell]]; a cell is text, a number,
             or {"text", "tone"?}
    strips   "strips": [{"label", "sub"?, "pattern": "##..##"}]
    bars     "bars": [{"label", "value": number >= 0}]
    diagram  "mermaid": source

Tones: neutral, info, good, warn, bad, muted.
"""

import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

OVERVIEW = Path(".handoff/overview/overview.json")
TONES = ("neutral", "info", "good", "warn", "bad", "muted")


class Invalid(Exception):
    pass


def is_text(v):
    return isinstance(v, str)


def is_value(v):
    return is_text(v) or is_number(v)


def is_number(v):
    return type(v) in (int, float) and math.isfinite(v)


def is_tone(v):
    return v in TONES


def obj(value, where, required, optional=None):
    """value is an object with every required field, only known ones, all valid."""
    optional = optional or {}
    if not isinstance(value, dict):
        raise Invalid(f"{where}: not an object")
    unknown = sorted(set(value) - set(required) - set(optional))
    if unknown:
        raise Invalid(f"{where}: unknown field {', '.join(unknown)}")
    missing = sorted(set(required) - set(value))
    if missing:
        raise Invalid(f"{where}: missing {', '.join(missing)}")
    for name, v in value.items():
        rule = required.get(name) or optional.get(name)
        if not rule(v):
            raise Invalid(f"{where}: bad value for '{name}'")


def is_list(v):
    return isinstance(v, list)


def each(items, where, check):
    for i, item in enumerate(items, 1):
        check(item, f"{where} {i}")


def check_chip(chip, where):
    obj(chip, where, {"text": is_text}, {"tone": is_tone})


def check_group(group, where):
    obj(group, where, {"label": is_text, "chips": is_list}, {"sub": is_text})
    each(group["chips"], f"{where}, chip", check_chip)


def check_strip(strip, where):
    obj(strip, where, {"label": is_text,
                       "pattern": lambda v: is_text(v) and bool(re.fullmatch(r"[#.]+", v))},
        {"sub": is_text})


def check_cell(cell, where):
    if isinstance(cell, dict):
        check_chip(cell, where)
    elif not is_value(cell):
        raise Invalid(f"{where}: a cell is text, a number or {{text, tone}}")


# type -> ({its fields}, extra check)
BLOCKS = {
    "text": ({"text": is_text}, None),
    "diagram": ({"mermaid": is_text}, None),
    "cards": ({"cards": is_list}, lambda b, w: each(
        b["cards"], f"{w}, card", lambda c, at: obj(c, at, {"label": is_text, "value": is_value}))),
    "bars": ({"bars": is_list}, lambda b, w: each(
        b["bars"], f"{w}, bar", lambda c, at: obj(
            c, at, {"label": is_text, "value": lambda v: is_number(v) and v >= 0}))),
    "groups": ({"groups": is_list}, lambda b, w: each(b["groups"], f"{w}, group", check_group)),
    "strips": ({"strips": is_list}, lambda b, w: each(b["strips"], f"{w}, strip", check_strip)),
    "table": ({"columns": is_list, "rows": is_list}, None),
}


def check_table(block, where):
    if not all(is_text(c) for c in block["columns"]):
        raise Invalid(f"{where}: column names must be text")
    for i, row in enumerate(block["rows"], 1):
        if not is_list(row) or len(row) != len(block["columns"]):
            raise Invalid(f"{where}, row {i}: needs {len(block['columns'])} cells")
        each(row, f"{where}, row {i}, cell", check_cell)


def source_file(root, path, where):
    """The source as a path inside the project, or Invalid."""
    full = (root / path).resolve()
    if Path(path).is_absolute() or root.resolve() not in full.parents:
        raise Invalid(f"{where}: source '{path}' is not inside the project")
    return full


def validate(data, root):
    obj(data, "overview", {"version": lambda v: type(v) is int and v == 1, "blocks": is_list})
    for i, block in enumerate(data["blocks"], 1):
        where = f"block {i}"
        if not isinstance(block, dict) or not is_text(block.get("type")) or block["type"] not in BLOCKS:
            raise Invalid(f"{where}: type must be one of {', '.join(BLOCKS)}")
        where = f"block {i} ({block['type']})"
        fields, extra = BLOCKS[block["type"]]
        obj(block, where, dict(fields, type=is_text, title=is_text),
            {"note": is_text, "sources": is_list})
        if block["type"] == "table":
            check_table(block, where)
        elif extra:
            extra(block, where)
        for source in block.get("sources", []):
            obj(source, f"{where}, source", {"path": is_text}, {"sha256": is_text})
            source_file(root, source["path"], where)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stale_blocks(data, root):
    """[(number, title, [reasons])] for blocks whose sources no longer match."""
    out = []
    for i, block in enumerate(data["blocks"], 1):
        reasons = []
        for source in block.get("sources", []):
            path = source_file(root, source["path"], f"block {i}")
            if not path.is_file():
                reasons.append(f"{source['path']} is missing")
            elif "sha256" not in source:
                reasons.append(f"{source['path']} was never stamped")
            elif digest(path) != source["sha256"]:
                reasons.append(f"{source['path']} changed")
        if reasons:
            out.append((i, block["title"], reasons))
    return out


def load(path, root):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, RecursionError) as e:
        raise Invalid(f"{path} is not valid JSON: {e}") from None
    validate(data, root)
    return data


def stamp(data, root, numbers):
    total = len(data["blocks"])
    bad = [n for n in numbers if not 1 <= n <= total]
    if bad:
        raise Invalid(f"no block {bad[0]}; there are {total}")
    for i in numbers or range(1, total + 1):
        for source in data["blocks"][i - 1].get("sources", []):
            path = source_file(root, source["path"], f"block {i}")
            if not path.is_file():
                raise Invalid(f"block {i}: source {source['path']} is missing")
            source["sha256"] = digest(path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    sub.add_parser("stamp").add_argument("blocks", nargs="*", type=int)
    args = ap.parse_args(argv)
    root = Path.cwd()

    try:
        if not OVERVIEW.is_file():
            print(f"no overview ({OVERVIEW} does not exist)")
            return 0 if args.command == "check" else 2
        data = load(OVERVIEW, root)
        if args.command == "stamp":
            stamp(data, root, args.blocks)
            temp = OVERVIEW.with_name(f".{OVERVIEW.name}.tmp")
            temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(temp, OVERVIEW)
            print("stamped")
            return 0
        found = stale_blocks(data, root)
        for number, title, reasons in found:
            print(f"stale: block {number} '{title}': {'; '.join(reasons)}")
        if not found:
            print(f"current: {len(data['blocks'])} blocks")
        return 1 if found else 0
    except (Invalid, OSError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
