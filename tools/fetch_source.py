"""Fetch the pinned reconstruction as a local, unmodified research input."""

import subprocess
import tempfile
from pathlib import Path

from workspace import REV, ROOT

URL = "https://github.com/Wemino/Alice1-decomp.git"


def fetch(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True)
            subprocess.run(
                ["git", "-C", tmp, "fetch", "--depth=1", URL, REV], check=True
            )
            subprocess.run(
                ["git", "-C", tmp, "checkout", "-q", "--detach", REV], check=True
            )
            Path(tmp).rename(path)
    rev = subprocess.check_output(
        ["git", "-C", path, "rev-parse", "HEAD"], text=True
    ).strip()
    if rev != REV:
        raise SystemExit(f"unexpected {path} HEAD {rev}, expected {REV}")
    print(f"{path} at {rev}")


if __name__ == "__main__":
    fetch(ROOT / ".local/upstream")
