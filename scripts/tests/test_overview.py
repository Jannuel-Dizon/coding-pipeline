import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "overview.py"
PATH = Path(".handoff/overview/overview.json")

GOOD = [
    {"type": "text", "title": "About", "text": "**Hello**", "note": "n"},
    {"type": "cards", "title": "Numbers", "cards": [{"label": "tests", "value": 34}]},
    {"type": "groups", "title": "Pins", "groups": [
        {"label": "Mic", "sub": "INMP441", "chips": [{"text": "G4", "tone": "info"}, {"text": "G5"}]}]},
    {"type": "table", "title": "Keys", "columns": ["State", "Play"],
     "rows": [["Idle", {"text": "play", "tone": "good"}]]},
    {"type": "strips", "title": "LED", "strips": [{"label": "Idle", "pattern": "#..."}]},
    {"type": "bars", "title": "Tests", "bars": [{"label": "keys", "value": 12}]},
    {"type": "diagram", "title": "Flow", "mermaid": "flowchart TD\n a-->b"},
]

BAD = {
    "unknown type": {"type": "html", "title": "x"},
    "unknown field": {"type": "text", "title": "x", "text": "y", "script": "z"},
    "missing title": {"type": "text", "text": "y"},
    "missing body": {"type": "cards", "title": "x"},
    "tone": {"type": "groups", "title": "x", "groups": [
        {"label": "a", "chips": [{"text": "b", "tone": "pink"}]}]},
    "row length": {"type": "table", "title": "x", "columns": ["a", "b"], "rows": [["only"]]},
    "cell": {"type": "table", "title": "x", "columns": ["a"], "rows": [[["nested"]]]},
    "pattern": {"type": "strips", "title": "x", "strips": [{"label": "a", "pattern": "on off"}]},
    "negative bar": {"type": "bars", "title": "x", "bars": [{"label": "a", "value": -1}]},
    "outside": {"type": "text", "title": "x", "text": "y", "sources": [{"path": "../secret"}]},
    "absolute": {"type": "text", "title": "x", "text": "y", "sources": [{"path": "/etc/hosts"}]},
}


class Overview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)

    def write(self, blocks, raw=None):
        PATH.parent.mkdir(parents=True, exist_ok=True)
        PATH.write_text(raw if raw is not None else json.dumps({"version": 1, "blocks": blocks}))

    def run_tool(self, *args, code=0):
        run = subprocess.run([sys.executable, "-I", str(SCRIPT), *args],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return run.stdout + run.stderr

    def test_no_file_is_not_an_error_for_check(self):
        self.assertIn("no overview", self.run_tool("check"))
        self.run_tool("stamp", code=2)

    def test_every_block_type_is_accepted(self):
        self.write(GOOD)
        self.assertIn("current: 7", self.run_tool("check"))

    def test_each_bad_block_is_rejected_and_named(self):
        for name, block in BAD.items():
            with self.subTest(name):
                self.write([GOOD[0], block])
                self.assertIn("block 2", self.run_tool("check", code=2))

    def test_bad_files_are_rejected(self):
        for raw in ("not json", "[]", '{"blocks": []}', '{"version": 2, "blocks": []}'):
            with self.subTest(raw):
                self.write([], raw)
                self.run_tool("check", code=2)

    def test_symlink_leaving_the_project_is_rejected(self):
        Path("link").symlink_to("/etc/hosts")
        self.write([dict(GOOD[0], sources=[{"path": "link"}])])
        self.run_tool("check", code=2)

    def test_stamp_then_change_then_missing(self):
        Path("pins.h").write_text("#define A 4\n")
        self.write([dict(GOOD[0], sources=[{"path": "pins.h"}])])
        self.assertIn("never stamped", self.run_tool("check", code=1))
        self.run_tool("stamp")
        self.run_tool("check")
        Path("pins.h").write_text("#define A 5\n")
        self.assertIn("pins.h changed", self.run_tool("check", code=1))
        Path("pins.h").unlink()
        self.assertIn("missing", self.run_tool("check", code=1))

    def test_stamp_only_the_named_block(self):
        Path("a").write_text("1")
        self.write([dict(GOOD[0], sources=[{"path": "a"}]), dict(GOOD[1], sources=[{"path": "a"}])])
        self.run_tool("stamp", "2")
        out = self.run_tool("check", code=1)
        self.assertIn("block 1", out)
        self.assertNotIn("block 2", out)

    def test_failed_stamp_leaves_the_file_alone(self):
        Path("a").write_text("1")
        self.write([dict(GOOD[0], sources=[{"path": "a"}]), dict(GOOD[1], sources=[{"path": "gone"}])])
        before = PATH.read_bytes()
        self.run_tool("stamp", code=2)
        self.run_tool("stamp", "9", code=2)
        self.assertEqual(PATH.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
