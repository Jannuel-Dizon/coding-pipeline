import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import tracker  # noqa: E402
import xlsx_lite  # noqa: E402

HEADER = [h for h, _ in tracker.TASK_COLUMNS]
PATH = tracker.TRACKER


def row(item_id, level="TASK", title="A title", status="todo", deps="", sprint=""):
    return [item_id, level, title, "", "", "", "", deps, status, sprint]


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)

    def tool(self, *args, code=0):
        """Run tracker.py as agents do: a fresh process with -I."""
        run = subprocess.run([sys.executable, "-I", str(SCRIPTS / "tracker.py"), *args],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return run.stdout + run.stderr

    def ingest(self, *args, code=0):
        run = subprocess.run(
            [sys.executable, "-I", str(SCRIPTS / "ingest-workitems.py"), *args],
            capture_output=True, text=True)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return run.stdout + run.stderr

    def seed(self):
        self.tool("init")
        self.tool("add", "--level", "epic", "--title", "Epic one")
        self.tool("add", "--level", "story", "--parent", "M1", "--title", "Story",
                  "--story", "As a user I want X")
        self.tool("add", "--level", "task", "--parent", "M1-S1", "--title", "First",
                  "--dod", "It works")
        self.tool("add", "--level", "task", "--parent", "M1-S1", "--title", "Second",
                  "--deps", "M1-S1-T1")

    def make(self, rows, header=HEADER, sheet="Tasks"):
        PATH.parent.mkdir(parents=True, exist_ok=True)
        xlsx_lite.create(PATH, [{"name": sheet, "rows": [header] + rows}])


class RoundTrip(Base):
    def test_init_add_set_ingest(self):
        self.seed()
        item = Path(".workitems/items/M1-S1-T1.md").read_text()
        self.assertIn("As a user I want X", item)
        self.assertIn("It works", item)
        self.assertIn("Status:    todo", item)
        self.assertIn("Sprint:    —", item)
        self.tool("set", "M1-S1-T1", "--status", "done", "--sprint", "2")
        done = Path(".workitems/items/done/M1-S1-T1.md").read_text()
        self.assertIn("Sprint:    2", done)
        self.assertFalse(Path(".workitems/items/M1-S1-T1.md").exists())
        index = Path(".workitems/WORKITEMS.md").read_text()
        self.assertIn("| ID | Title | Status | Sprint |", index)
        head = Path(".workitems/TRACKING.md").read_text().splitlines()[:8]
        self.assertIn("Tracking: yes", head)

    def test_init_refuses_to_overwrite(self):
        self.tool("init")
        before = PATH.read_bytes()
        self.tool("init", code=2)
        self.assertEqual(PATH.read_bytes(), before)

    def test_ids_take_next_free_number_and_duplicates_are_refused(self):
        self.seed()
        self.tool("add", "--level", "task", "--parent", "M1-S1", "--id", "M1-S1-T7",
                  "--title", "Seventh")
        self.assertIn("M1-S1-T8", self.tool("add", "--level", "task", "--parent",
                                             "M1-S1", "--title", "Eighth"))
        self.tool("add", "--level", "task", "--parent", "M1-S1", "--id", "M1-S1-T7",
                  "--title", "Other", code=2)
        self.tool("add", "--level", "task", "--parent", "M1-S1", "--title", "first", code=2)

    def test_new_items_have_no_sprint(self):
        self.seed()
        _, (_, _, _, records) = tracker.load(PATH)
        self.assertEqual({r["sprint"] for _, r in records}, {""})

    def test_roadmap_set_adds_then_updates_one_row(self):
        self.seed()
        self.tool("roadmap-set", "1", "--goal", "Start", "--needs", "board")
        self.tool("roadmap-set", "1", "--goal", "Changed")
        book = xlsx_lite.Workbook(PATH)
        records = tracker.read_table(book, "Roadmap", tracker.ROADMAP_COLUMNS)[3]
        self.assertEqual([(r["sprint"], r["goal"], r["needs"]) for _, r in records],
                         [("1", "Changed", "board")])

    def test_awkward_text_survives(self):
        self.seed()
        text = 'a < b & "c" > d\nsecond line — é'
        self.tool("set", "M1-S1-T1", "--desc", text + "\x01")
        _, (_, _, _, records) = tracker.load(PATH)
        found = next(r for _, r in records if r["id"] == "M1-S1-T1")
        self.assertEqual(found["description"], text)


class FileHandling(Base):
    def test_reads_shared_strings(self):
        self.make([row("M1-S1-T1")])
        ns = xlsx_lite.MAIN_NS
        words = HEADER + ["M1-S1-T9", "TASK", "Shared title", "todo"]
        shared = (f'<sst xmlns="{ns}">' + "".join(f"<si><t>{w}</t></si>" for w in words[:-2])
                  + "<si><r><t>Shared </t></r><r><t>title</t></r></si>"
                  + "<si><t>todo</t></si></sst>")
        words[-2:] = ["Shared title", "todo"]

        def cell(col, r, i):
            return f'<c r="{xlsx_lite.col_letter(col)}{r}" t="s"><v>{i}</v></c>'

        head = "".join(cell(c, 1, c - 1) for c in range(1, 11))
        body = cell(1, 2, 10) + cell(2, 2, 11) + cell(3, 2, 12) + cell(9, 2, 13)
        sheet = (f'<worksheet xmlns="{ns}"><sheetData><row r="1">{head}</row>'
                 f'<row r="2">{body}</row></sheetData></worksheet>')
        with zipfile.ZipFile(PATH) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        parts["xl/sharedStrings.xml"] = shared.encode()
        parts["xl/worksheets/sheet1.xml"] = sheet.encode()
        with zipfile.ZipFile(PATH, "w") as z:
            for name, data in parts.items():
                z.writestr(name, data)
        _, (_, _, _, records) = tracker.load(PATH)
        self.assertEqual([(r["id"], r["title"], r["status"]) for _, r in records],
                         [("M1-S1-T9", "Shared title", "todo")])

    def test_untouched_entries_and_namespaces_are_preserved(self):
        self.seed()
        with zipfile.ZipFile(PATH) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        parts["custom/keep.bin"] = b"\x00keep me"
        marker = (b'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
                  b'xmlns:x14ac="urn:x14ac" mc:Ignorable="x14ac" ')
        parts["xl/worksheets/sheet1.xml"] = parts["xl/worksheets/sheet1.xml"].replace(
            b"<worksheet ", b"<worksheet " + marker)
        with zipfile.ZipFile(PATH, "w") as z:
            for name, data in parts.items():
                z.writestr(name, data)
        self.tool("set", "M1-S1-T1", "--status", "blocked")
        with zipfile.ZipFile(PATH) as z:
            after = {n: z.read(n) for n in z.namelist()}
        for name, data in parts.items():
            if name != "xl/worksheets/sheet1.xml":
                self.assertEqual(after[name], data, name)
        self.assertIn(b'xmlns:x14ac="urn:x14ac"', after["xl/worksheets/sheet1.xml"])

    def test_title_row_above_header_and_numbers_style_sheet_name(self):
        self.make([HEADER, row("M1-S1-T1")], header=["Tasks"], sheet="Tasks - Table 1")
        self.ingest()
        self.assertTrue(Path(".workitems/items/M1-S1-T1.md").is_file())

    def test_lock_file_refuses_write(self):
        self.seed()
        before = PATH.read_bytes()
        for name in ("~$tracker.xlsx", ".~lock.tracker.xlsx#"):
            lock = PATH.parent / name
            lock.write_text("")
            self.tool("set", "M1-S1-T1", "--status", "done", code=2)
            self.assertEqual(PATH.read_bytes(), before)
            lock.unlink()

    def test_backup_holds_previous_version_and_only_20_are_kept(self):
        self.seed()
        before = PATH.read_bytes()
        self.tool("set", "M1-S1-T1", "--status", "done")
        backups = sorted((PATH.parent / "backups").glob("*.xlsx"))
        self.assertEqual(backups[-1].read_bytes(), before)
        with contextlib.redirect_stdout(io.StringIO()):
            for _ in range(25):
                tracker.backup(PATH)
        self.assertEqual(len(list((PATH.parent / "backups").glob("*.xlsx"))), 20)


class BadInput(Base):
    def assert_rejected(self, *expected):
        out = self.ingest(code=2)
        for text in expected:
            self.assertIn(text, out)
        self.assertFalse(Path(".workitems").exists())

    def test_missing_file(self):
        self.assert_rejected("no tracker")

    def test_not_an_xlsx(self):
        PATH.parent.mkdir(parents=True)
        PATH.write_text("ID,Level\n")
        self.assert_rejected(".xlsx")

    def test_missing_sheet(self):
        self.make([], sheet="Other")
        self.assert_rejected("Tasks")

    def test_missing_column(self):
        self.make([], header=["ID", "Level", "Title"])
        self.assert_rejected("Tasks", "Status")

    def test_unknown_status(self):
        self.make([row("M1-S1-T1", status="doing")])
        self.assert_rejected("Tasks", "row 2", "doing")

    def test_unknown_level(self):
        self.make([row("M1-S1-T1", level="CHORE")])
        self.assert_rejected("row 2", "CHORE")

    def test_duplicate_id(self):
        self.make([row("M1-S1-T1"), row("M1-S1-T1", title="Again")])
        self.assert_rejected("row 3", "M1-S1-T1")

    def test_malformed_id(self):
        self.make([row("first task")])
        self.assert_rejected("row 2", "first task")

    def test_blank_rows_skipped_and_unknown_dep_kept(self):
        self.make([[""] * 10, row("M1-S1-T1", deps="M9-S9-T9")])
        self.ingest()
        item = Path(".workitems/items/M1-S1-T1.md").read_text()
        self.assertIn("`M9-S9-T9` — *(not in this source)*", item)

    def test_broken_tracker_is_not_edited(self):
        self.make([row("M1-S1-T1", status="doing")])
        before = PATH.read_bytes()
        self.tool("set", "M1-S1-T1", "--status", "done", code=2)
        self.assertEqual(PATH.read_bytes(), before)

    def test_large_removal_is_refused(self):
        self.make([row(f"M1-T{i}", title=str(i)) for i in range(1, 11)])
        self.ingest()
        self.make([row("M1-T1")])
        self.ingest(code=3)
        self.ingest("--force-prune")

    def test_old_import_flags_are_gone(self):
        self.ingest("--from-csv", "x.csv", code=2)


DRAFT = {
    "items": [
        {"id": "M1-S1-T1", "level": "TASK", "title": "First", "sprint": 1, "status": "done"},
        {"id": "M1", "level": "EPIC", "title": "Epic"},
        {"id": "M1-S1", "level": "story", "title": "Story", "user_story": "As a user"},
        {"id": "M1-S1-T2", "level": "TASK", "title": "Second", "deps": "M1-S1-T1"},
    ],
    "roadmap": [{"sprint": 1, "goal": "Start", "needs": "board", "done_when": "boots"}],
}


class Batch(Base):
    def apply(self, data, code=0):
        text = data if isinstance(data, str) else json.dumps(data)
        run = subprocess.run([sys.executable, "-I", str(SCRIPTS / "tracker.py"), "apply"],
                             input=text, capture_output=True, text=True)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return run.stdout + run.stderr

    def backups(self):
        return list((PATH.parent / "backups").glob("*.xlsx"))

    def test_apply_creates_workbook_and_ingests_once(self):
        out = self.apply(DRAFT)
        self.assertEqual(out.count("wrote "), 1)
        _, (_, _, _, records) = tracker.load(PATH)
        found = {r["id"]: (r["status"], r["sprint"]) for _, r in records}
        self.assertEqual(found["M1-S1-T1"], ("done", "1"))
        self.assertEqual(found["M1-S1-T2"], ("todo", ""))
        self.assertIn("As a user", Path(".workitems/items/M1-S1-T2.md").read_text())
        self.assertIn("boots", self.tool("roadmap"))
        self.assertEqual(self.backups(), [])

    def test_apply_appends_and_updates_roadmap_with_one_backup(self):
        self.apply(DRAFT)
        self.apply({"items": [{"id": "M1-S1-T3", "level": "TASK", "title": "Third"}],
                    "roadmap": [{"sprint": 1, "goal": "Changed"}]})
        self.assertEqual(len(self.backups()), 1)
        out = self.tool("roadmap")
        self.assertIn("Changed", out)
        self.assertIn("boots", out)
        self.assertEqual(out.count("Sprint 1"), 1)

    def test_one_bad_entry_writes_nothing(self):
        self.apply(DRAFT)
        before = PATH.read_bytes()
        good = {"id": "M1-S1-T8", "level": "TASK", "title": "Fine"}
        bad = [
            {"id": "M1-S1-T1", "level": "TASK", "title": "Taken ID"},
            {"id": "M1-S1-T9", "level": "TASK", "title": "first"},
            {"id": "M9-S1-T1", "level": "TASK", "title": "Orphan"},
            {"id": "M1-S1-T9", "level": "CHORE", "title": "x"},
            {"id": "M1-S1-T9", "level": "TASK", "title": "x", "colour": "red"},
            {"id": "M1-S1-T9", "level": "TASK", "title": "x", "status": "doing"},
            {"level": "TASK", "title": "No ID"},
        ]
        for entry in bad:
            self.apply({"items": [good, entry]}, code=2)
            self.assertEqual(PATH.read_bytes(), before, entry)
        for data in ("not json", {}, {"items": []}, {"other": 1}):
            self.apply(data, code=2)
        self.assertEqual(self.backups(), [])

    def test_rejected_first_draft_leaves_no_file(self):
        self.apply({"items": [{"id": "M1-S1-T1", "level": "TASK", "title": "Orphan"}]}, code=2)
        self.assertEqual(list(PATH.parent.iterdir()), [])

    def test_lock_refuses_apply(self):
        self.apply(DRAFT)
        before = PATH.read_bytes()
        (PATH.parent / "~$tracker.xlsx").write_text("")
        self.apply({"roadmap": [{"sprint": 2}]}, code=2)
        self.assertEqual(PATH.read_bytes(), before)

    def test_remove(self):
        self.apply(DRAFT)
        before = PATH.read_bytes()
        self.tool("remove", "M1-S1", code=2)
        self.tool("remove", "M9", code=2)
        self.assertEqual(PATH.read_bytes(), before)
        self.assertIn("depend on", self.tool("remove", "M1-S1-T1"))
        self.assertFalse(Path(".workitems/items/done/M1-S1-T1.md").exists())
        _, (_, _, _, records) = tracker.load(PATH)
        self.assertEqual(sorted(r["id"] for _, r in records), ["M1", "M1-S1", "M1-S1-T2"])
        self.assertIn("still lists", self.tool("remove", "M1-S1-T2"))


if __name__ == "__main__":
    unittest.main()
