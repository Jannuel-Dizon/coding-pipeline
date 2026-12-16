#!/usr/bin/env python3
"""
dashboard.py — a read-only web page over your registered projects.

    dashboard.py start | stop | status     # background service (macOS)
    dashboard.py run                       # foreground, for debugging
    dashboard.py add [PATH] | remove PATH | list
    dashboard.py scan DIR [--yes]          # offer each project with .handoff/

It listens on 127.0.0.1 only, never writes to a project, and runs nothing from
one. Projects are listed in ~/.config/coding-pipeline/projects.
"""

import argparse
import json
import os
import plistlib
import socket
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import dashboard_data as data  # noqa: E402

PAGES = HERE.parent / "shared" / "dashboard"
LABEL = "com.coding-pipeline.dashboard"
HOST = "127.0.0.1"
CSP = ("default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
       "img-src data:; font-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def port() -> int:
    return int(os.environ.get("CODING_PIPELINE_DASHBOARD_PORT") or 8799)


def url() -> str:
    return f"http://{HOST}:{port()}"


# ----------------------------------------------------------------- server ---

def render(payload) -> bytes:
    # "<" never appears raw, so project text cannot close the script element.
    blob = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
    page = (PAGES / "page.html").read_text(encoding="utf-8")
    return page.replace("/*__DATA__*/", "const DATA = " + blob + ";", 1).encode("utf-8", "replace")


def respond(path):
    """(status, content type, body) for a request path."""
    html = "text/html; charset=utf-8"
    if path == "/":
        return 200, html, render(data.front_data())
    if path == "/mermaid.js":
        return 200, "text/javascript", (PAGES / "mermaid.min.js").read_bytes()
    if path.startswith("/p/"):
        for root in data.registered():
            if data.project_id(root) == path[3:]:
                return 200, html, render(data.project_data(root))
    return 404, "text/plain; charset=utf-8", b"not found"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        allowed = self.server.server_address[1]
        if self.headers.get("Host") not in (f"{HOST}:{allowed}", f"localhost:{allowed}"):
            self.send_error(403)  # another site's name resolving here
            return
        try:
            status, kind, body = respond(urlsplit(self.path).path)
        except Exception as e:  # keep serving; the log has the reason
            print(f"error for {self.path}: {e!r}", file=sys.stderr, flush=True)
            status, kind, body = 500, "text/plain; charset=utf-8", b"could not build this page; see the log"
        self.send_response(status)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))),
                            ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                            ("Content-Security-Policy", CSP)):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def run():
    server = ThreadingHTTPServer((HOST, port()), Handler)
    print(url(), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


# ---------------------------------------------------------------- service ---

def plist_path() -> Path:
    return Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


def launchctl(*args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def domain() -> str:
    return f"gui/{os.getuid()}"


def loaded() -> bool:
    return launchctl("print", f"{domain()}/{LABEL}").returncode == 0


def port_free() -> bool:
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((HOST, port()))
        except OSError:
            return False
    return True


def answering() -> bool:
    try:
        with socket.create_connection((HOST, port()), timeout=1):
            return True
    except OSError:
        return False


def wait_for(condition, seconds=5.0) -> bool:
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.2)
    return True


def service_definition():
    log = str(data.config_dir() / "dashboard.log")
    environment = {k: os.environ[k] for k in
                   ("XDG_CONFIG_HOME", "CODING_PIPELINE_DASHBOARD_PORT") if os.environ.get(k)}
    definition = {"Label": LABEL, "ProgramArguments": [sys.executable, "-I", str(HERE / "dashboard.py"), "run"],
                  "RunAtLoad": True, "KeepAlive": True, "StandardOutPath": log, "StandardErrorPath": log}
    if environment:
        definition["EnvironmentVariables"] = environment
    return definition


def uninstall():
    if loaded():
        launchctl("bootout", f"{domain()}/{LABEL}")
        wait_for(lambda: not loaded())
    plist_path().unlink(missing_ok=True)


def start() -> int:
    if sys.platform != "darwin":
        print("start needs macOS; use `dashboard.py run` here", file=sys.stderr)
        return 2
    if loaded():  # restart, so that updated code is picked up
        uninstall()
    if not wait_for(port_free):
        print(f"port {port()} is in use; nothing was installed", file=sys.stderr)
        return 2
    data.config_dir().mkdir(parents=True, exist_ok=True)
    plist_path().parent.mkdir(parents=True, exist_ok=True)
    plist_path().write_bytes(plistlib.dumps(service_definition()))
    result = launchctl("bootstrap", domain(), str(plist_path()))
    if result.returncode or not wait_for(answering, 10):
        uninstall()
        print(f"did not start: {result.stderr.strip() or 'see ' + str(data.config_dir() / 'dashboard.log')}",
              file=sys.stderr)
        return 2
    print(f"running at {url()}\nit returns after a reboot; `dashboard.py stop` removes it")
    return 0


def stop() -> int:
    if sys.platform != "darwin":
        print("stop needs macOS; end `dashboard.py run` with Ctrl+C", file=sys.stderr)
        return 2
    was = loaded() or plist_path().exists()
    uninstall()
    if loaded():
        print("could not unload the service", file=sys.stderr)
        return 2
    print("stopped" if was else "it was not running")
    return 0


def status() -> int:
    installed = sys.platform == "darwin" and loaded()
    print(f"service: {'installed' if installed else 'not installed'}")
    print(f"page:    {url() + ' is answering' if answering() else 'not answering'}")
    return 0


# --------------------------------------------------------------- registry ---

def scan(folder, yes) -> int:
    folder = Path(folder).expanduser().resolve()
    if not folder.is_dir():
        print(f"not a directory: {folder}", file=sys.stderr)
        return 2
    known = set(data.registered())
    found = [p for p in [folder, *sorted(folder.iterdir())] if (p / ".handoff").is_dir() and p not in known]
    if not found:
        print("no unregistered projects found")
    for path in found:
        if yes or (sys.stdin.isatty() and input(f"add {path}? [y/N] ").strip().lower() == "y"):
            data.add_project(path)
            print(f"added {path}")
        elif not sys.stdin.isatty():
            print(f"found {path} (add it with: dashboard.py add, or rerun with --yes)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("start", "stop", "status", "run", "list"):
        sub.add_parser(name)
    sub.add_parser("add").add_argument("path", nargs="?", default=".")
    sub.add_parser("remove").add_argument("path")
    s = sub.add_parser("scan")
    s.add_argument("dir")
    s.add_argument("--yes", action="store_true")
    args = ap.parse_args(argv)

    try:
        if args.command == "add":
            added = data.add_project(args.path)
            print("added" if added else "already registered")
        elif args.command == "remove":
            if not data.remove_project(args.path):
                print("not registered", file=sys.stderr)
                return 2
            print("removed")
        elif args.command == "list":
            for path in data.registered():
                print(f"{path}{'' if path.is_dir() else '   (missing)'}")
        elif args.command == "scan":
            return scan(args.dir, args.yes)
        elif args.command == "run":
            run()
        else:
            return {"start": start, "stop": stop, "status": status}[args.command]()
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
