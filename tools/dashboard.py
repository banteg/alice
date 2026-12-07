"""Read-only preservation dashboard. Never expose the repo as a directory."""

import argparse
import json
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "progress"
CAPTURES = ROOT / "build/evidence"


def captures(data):
    # Only known, successful map captures under the ignored evidence tree.
    for edition, maps in data["loaded"].items():
        for name in maps:
            path = CAPTURES / edition / (name + ".png")
            if path.is_file() and path.resolve() == path:
                yield f"/frames/{edition}/{name}.png", path


def snapshot():
    data = json.loads((DATA / "status.json").read_text())
    if data["schema"] != 1:
        raise ValueError("Unknown progress schema")
    seen = set()
    for key, title, state, note, command in data["milestones"]:
        if (
            not key
            or key in seen
            or not title
            or not note
            or state not in {"queued", "active", "partial", "blocked", "verified"}
            or (state == "verified" and not command)
        ):
            raise ValueError(f"Invalid milestone {key}")
        seen.add(key)
    for value, name, scope in data["measurements"]:
        if not all((value, name, scope)):
            raise ValueError("Incomplete measurement")
    data["scope"] = json.loads((DATA / "scope.json").read_text())
    if set(data["loaded"]) != {"disc-2000", "win-2011"}:
        raise ValueError("Expected two retail map profiles")
    for names in data["loaded"].values():
        if len(names) != len(set(names)) or set(names) - set(data["scope"]["maps"]):
            raise ValueError("Invalid map observations")
    data["frames"] = {key: [] for key in data["loaded"]}
    for _, path in captures(data):
        data["frames"][path.parent.name].append(path.stem)
    data["ui"] = (DATA / "index.html").stat().st_mtime_ns
    log = subprocess.check_output(
        ["git", "log", "-12", "--format=%h%x09%ct%x09%s"], cwd=ROOT, text=True
    )
    data["commits"] = [line.split("\t", 2) for line in log.splitlines()]
    return data


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        route = self.path.partition("?")[0]
        if route == "/":
            body = (DATA / "index.html").read_bytes()
            content = "text/html; charset=utf-8"
        elif route.startswith("/frames/"):
            try:
                path = dict(captures(snapshot())).get(route)
                if path is None or path.stat().st_size > 32 * 1024 * 1024:
                    raise FileNotFoundError
                body = path.read_bytes()
                if not body.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise ValueError("Not a capture")
                content = "image/png"
            except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
                self.send_error(404)
                return
        elif route == "/status.json":
            try:
                body = json.dumps(snapshot()).encode()
            except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
                self.send_error(503)
                return
            content = "application/json"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content)
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    p.add_argument("--port", type=int, default=4186)
    args = p.parse_args()
    data = snapshot()
    print(len(data["milestones"]), "milestones validated")
    if not args.check:
        with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as httpd:
            print(f"http://127.0.0.1:{args.port}/", flush=True)
            httpd.serve_forever()
