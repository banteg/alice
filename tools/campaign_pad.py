"""A medium route from New Game to Fortress 2 with one virtual SDL pad."""

import math
import re

from playtest import snapshots
from session import require, vector

LEGS = (
    "controller-village.txt",
    "controller-pandemonium.txt",
    "controller-fortress1.txt",
)


def check_inputs(actions):
    """No keyboard, mouse, console, state probes or profile changes."""
    attached = False
    held = set()
    for _, action in actions:
        if action.startswith("sample "):
            continue
        if action == "pad attach":
            require(not attached, "Unexpected second pad")
            attached = True
            continue
        match = re.fullmatch(
            r"pad (leftx|lefty|rightx|righty|righttrigger|a|start) (-?\d+)", action
        )
        require(attached and match, f"Unexpected controller action {action!r}")
        name, value = match[1], int(match[2])
        button = name in ("a", "start")
        require(
            value in (0, 1) if button else -32768 <= value <= 32767, f"Invalid {action}"
        )
        if value == (-32768 if name == "righttrigger" else 0):
            held.discard(name)
        else:
            held.add(name)
    require(attached and not held, f"Missing pad or controls left active {held}")


def check_play(text):
    samples = {
        label: int(t)
        for t, label in re.findall(
            r"^INPUT frame=(\d+) sample (\S+)$", text, re.MULTILINE
        )
    }
    rows = {int(s["frame"]): s for s in snapshots(text)}

    def at(name):
        require(samples.get(name) in rows, f"Missing controller sample {name}")
        return rows[samples[name]]

    require(
        at("crossing")["ground"] == "1023" and at("arrived")["health"] == "85",
        "Missed the village crossing",
    )
    # The BSP's ambient_key_gnome has a generic inventory name. Check its
    # pickup position and the subsequent return through the unlocked door.
    key = at("key")
    require(
        at("keyapproach")["inventory"] == "Knife"
        and key["inventory"] == "Knife,Unknown_Item"
        and math.dist(vector(key), (-4312, -2528, 576)) < 32
        and vector(at("portal"))[1] > 800,
        "Missed the gnome key or the return portal",
    )
    require(
        at("ship")["cinematic"] == "1"
        and at("fortress")["health"] == "87"
        and at("health")["health"] == "100"
        and vector(at("balcony"))[2] > 32
        and at("walkway")["ground"] == "1023"
        and at("fortress2")["health"] == "54",
        "Missed the airship, health pickup, walkway or Fortress exit",
    )
    threads = re.findall(r"^TRIGGER .*? thread=(\S+)$", text, re.MULTILINE)
    expected = [
        "Minecart_Thread",
        "alice_return_trigger1",
        "Pand_End_Ship",
        "Fortress1_Start_Split",
    ]
    require(
        [t for t in threads if t in expected] == expected,
        "Unexpected controller route triggers",
    )
