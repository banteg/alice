"""Type in the retail console, change its binding and test a fresh launch."""

import argparse
import tempfile
from pathlib import Path

from control import BINARY
from playtest import MEDIA, ROOT
from session import drive, require


def echoes(log):
    # Echo appends a trailing space. Match output lines, excluding the
    # replay log of the commands being typed.
    return {
        line.rstrip() for line in log.splitlines() if line.startswith("AliceConsole")
    }


def check(binary, media, out):
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        profile = Path(tmp)
        rows, log = drive(
            binary, media, profile, out, "console", 195, ["+map", "gvillage"]
        )
        require(
            echoes(log) == {"AliceConsoleF2", "AliceConsoleBacktick"},
            "Text input failed with F2 or backtick",
        )
        for label in ("f2", "backtick"):
            require(rows[label]["gui"] == "1", f"Console didn't open at {label}")
        for label in ("play", "closed", "resumed", "moved"):
            require(rows[label]["gui"] == "0", f"Console held focus at {label}")
        require(
            rows["resumed"]["origin"] != rows["moved"]["origin"],
            "No movement after console",
        )
        script = out / "bound.txt"
        script.write_text(
            "58 down Escape\n61 up Escape\n86 down F2\n88 up F2\n90 sample reassigned\n"
            "95 down F8\n97 up F8\n101 sample opened\n"
            "103 text echo AliceConsoleBound\n106 down Return\n108 up Return\n"
            "112 down F8\n114 up F8\n120 sample closed\n"
        )
        rows, log = drive(
            binary,
            media,
            profile,
            out,
            "bound",
            130,
            ["+map", "gvillage"],
            script=script,
        )
        require(
            echoes(log) == {"AliceConsoleBound", "AliceConsoleReassigned"}
            and rows["reassigned"]["gui"] == "0"
            and rows["opened"]["gui"] == "1"
            and rows["closed"]["gui"] == "0",
            "Custom binding didn't survive relaunch",
        )
        rows, log = drive(
            binary,
            media,
            profile,
            out,
            "disabled",
            130,
            ["+set", "ui_console", "0", "+map", "gvillage"],
            script=script,
        )
        require(
            echoes(log) == {"AliceConsoleReassigned"}
            and rows["opened"]["gui"] == "0"
            and rows["closed"]["gui"] == "0",
            "Console opened despite ui_console 0",
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=BINARY)
    p.add_argument("--out", type=Path, default=ROOT / "build/console")
    args = p.parse_args()
    for edition, path in MEDIA.items():
        check(args.binary, ROOT / ".local/refs" / path, args.out.resolve() / edition)
        print(
            f"PASS {edition} — F2, repeat, backtick, text, movement and saved binding"
        )


if __name__ == "__main__":
    main()
