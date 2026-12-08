"""Synchronous SDL controls for the opt-in native automation build."""

import queue
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from itertools import groupby
from pathlib import Path

from playtest import MEDIA, ROOT, snapshots
from session import require

BINARY = ROOT / "build/automation/alice"
ACTIONS = {
    "down",
    "up",
    "move",
    "press",
    "release",
    "wheel",
    "sample",
    "capture",
    "pad",
}


def check_action(action):
    op, sep, arg = action.partition(" ")
    require(
        op in ACTIONS
        and sep
        and arg.strip()
        and not any(c in action for c in "\r\n\0"),
        f"Invalid input: {action!r}",
    )


def events(path):
    """Read only input and observation directives, in their original order."""
    previous = 0
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        n, op, arg = line.split(maxsplit=2)
        action = f"{op} {arg}"
        check_action(action)
        frame = int(n)
        require(frame >= max(previous, 1), f"Bad frame in {line}")
        previous = frame
        yield frame, action


class Game:
    def __init__(self, process, log, journal, limit):
        self.process = process
        self.limit = limit
        self.log = log
        self.journal = journal
        self.frame = 0
        self.state = {}
        self.events = []
        self.models = {}
        self.lines = queue.SimpleQueue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            for line in self.process.stdout:
                self.lines.put(line)
        finally:
            self.lines.put(None)

    def _line(self):
        try:
            line = self.lines.get(timeout=30)
        except queue.Empty as e:
            raise TimeoutError(
                f"No response after frame {self.frame}, see {self.log.name}"
            ) from e
        if line is None:
            return None
        self.log.write(line)
        if any(
            s in line
            for s in (
                "FATAL:",
                "ERROR:",
                "AddressSanitizer:",
                "runtime error:",
                "Error while loading",
                "Audio decode failed",
                "Audio play failed",
            )
        ):
            raise ValueError(f"{line.strip()} in {self.log.name}")
        return line.rstrip("\r\n")

    def step(self, count=1, *actions):
        """Apply actions together on the next frame and advance exactly count ticks."""
        require(
            type(count) is int and 1 <= count <= self.limit - self.frame,
            f"Invalid step {count} at {self.frame}",
        )
        for action in actions:
            check_action(action)
        for action in actions:
            self.journal.write(f"{self.frame + 1} {action}\n")
        self.journal.flush()
        self.process.stdin.write("\n".join((*actions, f"step {count}\n")))
        self.process.stdin.flush()
        target = self.frame + count
        models = {}
        while self.frame < target:
            line = self._line()
            require(
                line is not None,
                f"Unexpected exit at frame {self.frame}, see {self.log.name}",
            )
            if line.startswith("NATIVE frame="):
                (self.state,) = snapshots(line)
                self.frame += 1
                require(int(self.state["frame"]) == self.frame, "Out-of-order frame")
                self.models = models
                models = {}
            elif line.startswith("MODEL frame="):
                fields, sep, name = line.partition(" name=")
                model = dict(item.split("=", 1) for item in fields.split()[1:])
                entity = int(model["entity"])
                require(
                    sep
                    and name
                    and int(model["frame"]) == self.frame + 1
                    and entity not in models,
                    f"Invalid model record at frame {self.frame + 1}",
                )
                models[entity] = {**model, "name": name}
            elif line.startswith(("EXIT ", "Server: ", "ARCHIVE ", "SCRIPT map ")):
                self.events.append((self.frame + 1, line))
        return self.state

    def until(self, predicate, budget):
        """Stop on the first matching snapshot, including the current one."""
        for _ in range(budget):
            if self.state and predicate(self.state):
                return self.state
            self.step()
        if not self.state or not predicate(self.state):
            raise TimeoutError(f"Condition missed after {budget} frames: {self.state}")
        return self.state

    def replay(self, path):
        """Play a normal input script relative to the current frame."""
        return self.replay_events(events(path))

    def replay_events(self, sequence):
        """Apply ordered actions, preserving simultaneous button changes."""
        start = self.frame
        for frame, group in groupby(sequence, lambda row: row[0]):
            gap = start + frame - self.frame - 1
            if gap:
                self.step(gap)
            self.step(1, *(action for _, action in group))
        return self.state

    def finish(self):
        if self.frame < self.limit:
            self.process.stdin.write("stop\n")
            self.process.stdin.flush()
        shutdown = False
        while (line := self._line()) is not None:
            shutdown |= line.startswith("----- CL_Shutdown")
        require(
            self.process.wait(timeout=10) == 0 and shutdown,
            f"Unclean shutdown, see {self.log.name}",
        )


@contextmanager
def drive(
    edition,
    profile,
    out,
    *,
    binary=BINARY,
    start=(),
    limit=20000,
    step=50,
    draw_every=None,
    default_input=False,
):
    """Use a dedicated profile, hidden window, offline audio and fixed input clock."""
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    args = [
        binary,
        "--data",
        ROOT / ".local/refs" / MEDIA[edition],
        "--profile",
        profile,
        "--hidden",
        "--drive",
        "--frames",
        str(limit),
        "--step",
        str(step),
        "--size",
        "640x480",
    ]
    if draw_every is not None:
        args += ["--draw-every", str(draw_every)]
    settings = [
        "+set",
        "r_mode",
        "0",
        "+set",
        "s_initsound",
        "1",
    ]
    if not default_input:
        settings += ["+set", "sensitivity", "5", "+set", "m_yaw", "0.02"]
    settings.extend(start)
    with (
        tempfile.TemporaryDirectory(dir=out) as tmp,
        (out / "game.log").open("w") as log,
        (out / "input.txt").open("w") as journal,
        subprocess.Popen(
            [*args, "--audio-dump", Path(tmp) / "mix.wav", *settings],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        ) as process,
    ):
        game = Game(process, log, journal, limit)
        try:
            yield game
            game.finish()
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            game.reader.join(timeout=5)
