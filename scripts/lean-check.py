#!/usr/bin/env python3
"""
lean-check.py [--timeout SECONDS] <file.lean>

The only command the lean-checker subagent runs. It exists so the honesty
checks are a script, not the model's discipline: a cheap model must not be able
to "prove" something by sneaking in `sorry`, a new axiom, a macro, or a theorem
nobody audited.

It runs `lean` on one self-contained file (core Lean and Std only — no Lake
project, no Mathlib) and prints one line per theorem plus a final verdict line:

    lean-check: proved | counterexample | unproved | unsound | incomplete |
                refused | timeout | no-lean

Per theorem:
  proved           lean accepted it, and every axiom it depends on is allowed
  counterexample   bv_decide found an assignment that breaks it (printed)
  unproved         lean could not close it — a failed tactic or a statement
                   outside the tactic's fragment. NOT the same as "invalid".
  unsound          it depends on an axiom outside the allow-list
  incomplete       no `#print axioms <name>` line followed it, so it was not audited

Allowed axioms: propext, Classical.choice, Quot.sound, and the auxiliary
`<thm>._native.bv_decide.ax_*` that bv_decide introduces. That last one means
the proof trusts bv_decide's SAT-certificate checker (compiled code), a weaker
base than a pure kernel proof; the line says so ("sat-certificate").

Refused before running (static scan, comments stripped): sorry, admit, axiom,
native_decide, #exit, macro/elab/syntax/run_cmd-style metaprogramming, `example`
(unauditable), imports outside Init/Std/Lean (Rule 6: no new dependencies), and
a file with no `theorem`.

Always exits 0 so callers can read the output; the last line is the verdict.
"""

import os
import re
import shutil
import subprocess
import sys
import time

ALLOWED_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
BV_AUX = re.compile(r"\._native\.bv_decide\.ax_\d+(_\d+)*$")
FORBIDDEN = [
    (r"\bsorry\b", "sorry"),
    (r"\badmit\b", "admit"),
    (r"^\s*(?:@\[[^\]]*\]\s*)?(?:private\s+|protected\s+)?axiom\b", "axiom declaration"),
    (r"\bnative_decide\b", "native_decide"),
    (r"^\s*#exit\b", "#exit (stops lean reading the rest of the file)"),
    (r"\b(?:macro|macro_rules|elab|elab_rules|syntax|declare_syntax_cat|run_cmd|run_elab|run_meta|initialize|builtin_initialize|implemented_by|extern)\b", "metaprogramming / implemented_by"),
    (r"^\s*example\b", "`example` (use a named theorem so it can be audited)"),
]
DECL = re.compile(r"^\s*(?:@\[[^\]]*\]\s*)?(?:private\s+|protected\s+)?theorem\s+([A-Za-z_][A-Za-z0-9_'.]*)")
IMPORT = re.compile(r"^\s*import\s+([A-Za-z0-9_.]+)")
AX_LINE = re.compile(r"^'([^']+)' (?:depends on axioms: \[(.*)\]|does not depend on any axioms)\s*$")
ERR = re.compile(r"^(?P<file>.+?):(?P<line>\d+):(?P<col>\d+): (?P<sev>error|warning): (?P<msg>.*)$")


def out(s=""):
    print(s)


def strip_comments(src: str) -> str:
    """Blank out comments, keeping every newline so line numbers stay valid."""
    res, i, depth, n = [], 0, 0, len(src)
    while i < n:
        if src.startswith("/-", i):
            depth += 1; res.append("  "); i += 2; continue
        if depth and src.startswith("-/", i):
            depth -= 1; res.append("  "); i += 2; continue
        if depth:
            res.append("\n" if src[i] == "\n" else " "); i += 1; continue
        if src.startswith("--", i):
            while i < n and src[i] != "\n":
                res.append(" "); i += 1
            continue
        res.append(src[i]); i += 1
    return "".join(res)


def find_lean():
    env = os.environ.get("LEAN_BIN")
    if env and os.path.isfile(env):
        return env
    w = shutil.which("lean")
    if w:
        return w
    p = os.path.expanduser("~/.elan/bin/lean")
    return p if os.path.isfile(p) else None


def main(argv):
    timeout, path = 120, None
    i = 0
    while i < len(argv):
        if argv[i] == "--timeout" and i + 1 < len(argv):
            try:
                timeout = max(5, min(600, int(argv[i + 1])))
            except ValueError:
                pass
            i += 2
        elif path is None:
            path = argv[i]; i += 1
        else:
            i += 1
    if not path or not path.endswith(".lean") or not os.path.isfile(path):
        out("usage: lean-check.py [--timeout SECONDS] <file.lean>")
        out("lean-check: refused")
        return 0

    src = open(path, encoding="utf-8", errors="replace").read()
    code = strip_comments(src)
    lines = code.split("\n")

    problems = []
    for pat, label in FORBIDDEN:
        for ln, text in enumerate(lines, 1):
            if re.search(pat, text):
                problems.append(f"line {ln}: {label}")
    for ln, text in enumerate(lines, 1):
        m = IMPORT.match(text)
        if m and m.group(1).split(".")[0] not in ("Init", "Std", "Lean"):
            problems.append(f"line {ln}: import {m.group(1)} — only Init/Std/Lean are allowed (no new dependencies)")
    decls = [(ln, m.group(1)) for ln, t in enumerate(lines, 1) if (m := DECL.match(t))]
    if not decls:
        problems.append("no `theorem` found")
    if problems:
        out(f"lean-check: {path}")
        for p in problems[:12]:
            out(f"  refused — {p}")
        out("lean-check: refused")
        return 0

    exe = find_lean()
    if not exe:
        out("lean-check: lean not found (expected on PATH or at ~/.elan/bin/lean)")
        out("lean-check: no-lean")
        return 0
    vm = re.search(r"version ([0-9][^,\s)]*)", subprocess.run([exe, "--version"], capture_output=True, text=True).stdout)
    ver = "lean " + (vm.group(1) if vm else "unknown")

    t0 = time.time()
    try:
        r = subprocess.run([exe, os.path.basename(path)], cwd=os.path.dirname(os.path.abspath(path)),
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        out(f"lean-check: {path} ({ver}, timed out after {timeout}s)")
        out("  A timeout is not a verdict. Use narrower widths, or fall back to a test or bounded model checker.")
        out("lean-check: timeout")
        return 0
    elapsed = time.time() - t0

    raw = [l for l in (r.stdout + "\n" + r.stderr).split("\n") if "could not canonicalize path" not in l]

    # Split output into messages: a header line starts a message, the rest are continuation.
    msgs, axioms = [], {}
    for l in raw:
        m = ERR.match(l)
        if m:
            msgs.append({"line": int(m["line"]), "sev": m["sev"], "text": [m["msg"]]})
            continue
        a = AX_LINE.match(l.strip())
        if a:
            axioms[a.group(1)] = [x.strip() for x in a.group(2).split(",")] if a.group(2) else []
            continue
        if msgs and l.strip():
            msgs[-1]["text"].append(l.strip())

    def owner(line):
        cur = None
        for dl, name in decls:
            if dl <= line:
                cur = name
        return cur

    status = {name: {"state": None, "note": ""} for _, name in decls}
    for m in msgs:
        name = owner(m["line"])
        blob = " ".join(m["text"])
        if name is None:
            if m["sev"] == "error":
                status.setdefault("(file)", {"state": "unproved", "note": blob[:200]})
            continue
        if "sorry" in blob and m["sev"] == "warning":
            status[name] = {"state": "unsound", "note": "uses sorry"}
        elif m["sev"] == "error" and status[name]["state"] != "unsound":
            if "found a counterexample" in blob:
                ce = re.split(r"assignment:\s*", blob, maxsplit=1)
                status[name] = {"state": "counterexample", "note": (ce[1] if len(ce) > 1 else blob)[:200]}
            else:
                if "supported BitVec fragment" in blob:
                    note = "statement is outside bv_decide's fragment (e.g. toNat / Nat arithmetic) — restate with BitVec operations only"
                else:
                    note = m["text"][0][:200]
                status[name] = {"state": "unproved", "note": note}

    for _, name in decls:
        if status[name]["state"]:
            continue
        if name not in axioms:
            status[name] = {"state": "incomplete", "note": f"add `#print axioms {name}` after it"}
            continue
        bad = [a for a in axioms[name] if a not in ALLOWED_AXIOMS and not BV_AUX.search(a)]
        if bad:
            status[name] = {"state": "unsound", "note": "axioms outside the allow-list: " + ", ".join(bad)}
        else:
            cert = any(BV_AUX.search(a) for a in axioms[name])
            std = [a for a in axioms[name] if a in ALLOWED_AXIOMS]
            status[name] = {"state": "proved",
                            "note": "axioms: " + (", ".join(std) or "none") + ("; sat-certificate (trusts bv_decide's checker)" if cert else "")}

    out(f"lean-check: {path} ({ver}, {elapsed:.1f}s)")
    counts = {}
    for name, st in status.items():
        counts[st["state"]] = counts.get(st["state"], 0) + 1
        out(f"  theorem {name}: {st['state']}" + (f" — {st['note']}" if st["note"] else ""))
    if r.returncode != 0 and not any(s["state"] in ("unproved", "counterexample", "unsound") for s in status.values()):
        out(f"  lean exited {r.returncode} with no attributable error:")
        for l in raw[:8]:
            out("    " + l)
        counts["unproved"] = counts.get("unproved", 0) + 1

    worst = next((k for k in ("unsound", "incomplete", "counterexample", "unproved") if counts.get(k)), "proved")
    summary = ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
    out(f"lean-check: {worst} ({summary})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
