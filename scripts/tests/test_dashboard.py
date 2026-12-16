import contextlib
import io
import json
import os
import plistlib
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import dashboard  # noqa: E402
import dashboard_data as data  # noqa: E402
import tracker  # noqa: E402

DOC = """# Spec

```
Stem:      2026-01-01-thing
Stage:     spec
Status:    ready
Tier:      T2
Ticket:    M1-S1-T1
```

## 0. Intent

**What this builds:** a thing </script><script>alert(1)</script>

```
Ticket: M9-S9-T9
```

## 4. What to build

Shared text.

Ticket: M1-S1-T2

Only for the second.
"""


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.tmp / "config"),
                                               "HOME": str(self.tmp / "home")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def project(self, name="proj", tasks=True):
        root = self.tmp / name
        for folder in ("1-plan", "2-spec", "3-report"):
            (root / ".handoff" / folder).mkdir(parents=True)
        if tasks:
            items = [{"id": "M1", "level": "EPIC", "title": "Epic"},
                     {"id": "M1-S1", "level": "STORY", "title": "Story"},
                     {"id": "M1-S1-T1", "level": "TASK", "title": "First", "status": "done", "sprint": 1},
                     {"id": "M1-S1-T2", "level": "TASK", "title": "Second", "deps": "M1-S1-T1", "sprint": 1},
                     {"id": "M1-S1-T3", "level": "TASK", "title": "Third", "deps": "M1-S1-T2", "sprint": 1}]
            run = subprocess.run([sys.executable, "-I", str(SCRIPTS / "tracker.py"), "apply"], cwd=root,
                                 input=json.dumps({"items": items, "roadmap": [{"sprint": 1, "goal": "Go"}]}),
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
        return root


class Registry(Base):
    def test_add_remove_list(self):
        root = self.project(tasks=False)
        self.assertTrue(data.add_project(root))
        self.assertFalse(data.add_project(root))
        self.assertEqual(data.registered(), [root])
        self.assertTrue(data.remove_project(root))
        self.assertFalse(data.remove_project(root))
        with self.assertRaises(ValueError):
            data.add_project(self.tmp / "nowhere")

    def test_scan_adds_only_projects_with_handoff(self):
        self.project("a", tasks=False)
        (self.tmp / "plain").mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            dashboard.main(["scan", str(self.tmp), "--yes"])
        self.assertEqual([p.name for p in data.registered()], ["a"])


class Data(Base):
    def test_project_with_tracker(self):
        root = self.project()
        (root / ".handoff/2-spec/2026-01-01-thing.spec.md").write_text(DOC)
        d = data.project_data(root)
        self.assertEqual(d["errors"], [])
        self.assertEqual([t["id"] for t in d["tasks"]], ["M1-S1-T1", "M1-S1-T2", "M1-S1-T3"])
        self.assertEqual(d["sprints"][0]["name"], "Go")
        second = d["tasks"][1]
        self.assertIn("Only for the second", second["spec"]["build"])
        self.assertNotIn("Only for the second", d["tasks"][0]["spec"]["build"])
        self.assertEqual(d["slices"][0]["ids"], ["M1-S1-T1", "M1-S1-T2"])
        self.assertEqual([t["id"] for t in data.ready(d["tasks"])], ["M1-S1-T2"])

    def test_open_ended_project_and_front_page(self):
        a, b = self.project("a"), self.project("b", tasks=False)
        report = DOC.replace("Stage:     spec", "Stage:     report").replace("Status:    ready", "Status:    complete")
        (b / ".handoff/3-report/2026-01-02-x.report.md").write_text(report)
        data.add_project(a)
        data.add_project(b)
        front = data.front_data()
        self.assertEqual([(p["name"], p["total"]) for p in front["projects"]], [("a", 3), ("b", 0)])
        self.assertEqual([s["id"] for s in front["startable"]], ["M1-S1-T2"])
        self.assertEqual(front["recent"][0]["stem"], "2026-01-02-x")

    def test_header_without_a_code_fence(self):
        _, head = data.sections("Stem:      x\nStatus:    complete\nTicket:    M1-S1-T1\n\n## 0. A\n")
        self.assertEqual(head["Status"], "complete")
        self.assertEqual(data.header_and_body_ids(DOC), ["M1-S1-T1", "M1-S1-T2"])

    def test_broken_and_missing_projects_show_a_message(self):
        root = self.project()
        (root / tracker.TRACKER).write_text("not a workbook")
        self.assertIn("tracker.xlsx", data.project_data(root)["errors"][0])
        data.add_project(root)
        data._save_registry([root, self.tmp / "gone"])
        front = data.front_data()
        self.assertEqual(len(front["projects"]), 2)
        self.assertIn("folder not found", front["projects"][1]["errors"][0])

    def test_links_and_secret_files_are_not_read(self):
        root = self.project(tasks=False)
        secret = self.tmp / "secret.py"
        secret.write_text("TOP-SECRET")
        (root / "leak.py").symlink_to(secret)
        (root / ".env").write_text("TOP-SECRET")
        (root / "keys.json").write_text("TOP-SECRET")
        (root / "ok.py").write_text("fine")
        section = "**Added**\n" + "".join(
            f"| `{n}` | x |\n" for n in ("leak.py", "../secret.py", ".env", "keys.json", "ok.py"))
        self.assertEqual([s["file"] for s in data.added_sources(root, section)], ["ok.py"])
        (root / ".handoff/2-spec/2026-01-01-l.spec.md").symlink_to(secret)
        d = data.project_data(root)
        self.assertNotIn("TOP-SECRET", json.dumps(d))
        self.assertIn("outside the project", d["errors"][0])

    def test_overview_blocks_and_staleness(self):
        root = self.project(tasks=False)
        (root / ".handoff/overview").mkdir()
        (root / "pins.h").write_text("1")
        (root / ".handoff/overview/overview.json").write_text(json.dumps(
            {"version": 1, "blocks": [{"type": "text", "title": "T", "text": "x",
                                       "sources": [{"path": "pins.h"}]}]}))
        d = data.project_data(root)
        self.assertEqual(d["overview"][0]["title"], "T")
        self.assertIn(1, d["stale"])

    def test_repository_config_cannot_run_a_program(self):
        root = self.project(tasks=False)
        marker = self.tmp / "ran"
        hook = self.tmp / "hook.sh"
        hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
        hook.chmod(0o755)
        git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "first\tcommit"], check=True)
        subprocess.run([*git, "config", "core.fsmonitor", str(hook)], check=True)
        self.assertEqual(len(data.commits(root)), 1)
        self.assertFalse(marker.exists())


class Server(Base):
    def setUp(self):
        super().setUp()
        self.root = self.project()
        (self.root / ".handoff/2-spec/2026-01-01-thing.spec.md").write_text(DOC)
        data.add_project(self.root)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def get(self, path, code=200, host=None, method="GET"):
        request = urllib.request.Request(self.base + path, method=method,
                                         headers={"Host": host} if host else {})
        try:
            with urllib.request.urlopen(request) as response:
                self.assertEqual(response.status, code)
                return response.read().decode(), response.headers
        except urllib.error.HTTPError as e:
            with e:
                self.assertEqual(e.code, code)
                return "", e.headers

    def test_pages(self):
        front, headers = self.get("/")
        self.assertIn('"front": true', front)
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        page, _ = self.get("/p/" + data.project_id(self.root))
        self.assertIn('"M1-S1-T1"', page)
        self.assertNotIn("<script>alert(1)", page)
        self.get("/mermaid.js")

    def test_rejections(self):
        for path in ("/p/unknown", "/p/../..", "/shared/dashboard/page.html", "/etc/passwd"):
            self.get(path, code=404)
        self.get("/", code=403, host="evil.example")
        self.get("/", code=501, method="POST")


class Service(Base):
    def setUp(self):
        super().setUp()
        self.calls, self.loaded = [], False

        def fake(*args):
            self.calls.append(args[0])
            if args[0] == "bootstrap":
                self.loaded = True
            if args[0] == "bootout":
                self.loaded = False
            code = 0 if args[0] != "print" or self.loaded else 1
            return subprocess.CompletedProcess(args, code, "", "")

        for name, value in (("launchctl", fake), ("answering", lambda: True), ("port_free", lambda: True)):
            patcher = mock.patch.object(dashboard, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(dashboard.sys, "platform", "darwin")
        patcher.start()
        self.addCleanup(patcher.stop)

    def quiet(self, command):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return dashboard.main([command])

    def test_start_then_stop(self):
        self.assertEqual(self.quiet("start"), 0)
        plist = plistlib.loads(dashboard.plist_path().read_bytes())
        self.assertTrue(plist["RunAtLoad"] and plist["KeepAlive"])
        self.assertEqual(plist["ProgramArguments"][-1], "run")
        self.assertEqual(self.quiet("start"), 0)
        self.assertIn("bootout", self.calls)
        self.assertEqual(self.quiet("stop"), 0)
        self.assertFalse(dashboard.plist_path().exists())
        self.assertFalse(self.loaded)

    def test_busy_port_installs_nothing(self):
        with mock.patch.object(dashboard, "wait_for", lambda condition, seconds=5: condition()), \
                mock.patch.object(dashboard, "port_free", lambda: False):
            self.assertEqual(self.quiet("start"), 2)
        self.assertFalse(dashboard.plist_path().exists())
        self.assertNotIn("bootstrap", self.calls)


if __name__ == "__main__":
    unittest.main()
