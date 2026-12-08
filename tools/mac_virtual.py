"""Compare virtual method identities across the Darwin and Win32 ABIs."""

import re
from collections import Counter
from itertools import groupby
from typing import NamedTuple

# Argument lists used by the registered classes. The VC type abbreviations
# reference the enclosing class (1) or a previously encoded type (2).
# The values are Darwin Itanium argument codes, including substitutions.
ARGUMENTS = {
    "XZ": "v",
    "H@Z": "i",
    "HH@Z": "ii",
    "M@Z": "f",
    "_N@Z": "b",
    "PBD@Z": "PKc",
    "PBDH@Z": "PKci",
    "PBDM@Z": "PKcf",
    "PBDMMH@Z": "PKcffi",
    "PBDPAD@Z": "PKcPc",
    "PBDW4weaponhand_t@@@Z": "PKc12weaponhand_t",
    "PAV1@MMMMHPBD@Z": "PS_ffffiPKc",
    "PAV1@0@Z": "PS_S0_",
    "PAV?$Container@PBD@@@Z": "P9ContainerIPKcE",
    "PAVuipopup_describe@@@Z": "P16uipopup_describe",
    "PAUtrace_t@@@Z": "P7trace_t",
    "PAVEvent@@@Z": "P5Event",
    "PAVItem@@@Z": "P4Item",
    "PAVSentient@@@Z": "P8Sentient",
    "PAVEntity@@@Z": "P6Entity",
    "PAV2@@Z": "P6Entity",
    "HPAVEntity@@@Z": "iP6Entity",
    "PAVEntity@@AAVEvent@@VVector@@2H@Z": "P6EntityR5Event6VectorS4_i",
    "AAVActor@@@Z": "R5Actor",
    "AAVArchiver@@@Z": "R8Archiver",
    "AAVstr@@00@Z": "R3strS1_S1_",
    "ABUUColor@@@Z": "RK6UColor",
    "ABUUColor@@_N@Z": "RK6UColorb",
    "Vstr@@@Z": "3str",
    "Vstr@@HMMPAVVector@@@Z": "3striffP6Vector",
    "V2@@Z": "6Vector",
    "VVector@@@Z": "6Vector",
    "VVector@@0@Z": "6VectorS0_",
    "VVector@@000PAVEntity@@Vstr@@M@Z": "6VectorS0_S0_S0_P6Entity3strf",
    "W4bodypart_t@@@Z": "10bodypart_t",
}
# All of these include a qboolean enum on Windows and a plain int on Mac.
BOOLEAN = {
    "W4qboolean@@@Z": "i",
    "PAV1@W4qboolean@@@Z": "PS_i",
    "HW42@@Z": "ii",
    "PAVEntity@@W42@@Z": "P6Entityi",
    "PAVEntity@@W4qboolean@@@Z": "P6Entityi",
    "VVector@@PAVEntity@@W42@@Z": "6VectorP6Entityi",
}
OVERLOADS = {"setOrigin": "6Vector", "setAngles": "6Vector", "HitSky": "P7trace_t"}


class Method(NamedTuple):
    owner: str
    name: str
    arguments: str


def darwin(symbol):
    """Read two length-prefixed names and keep argument substitutions intact."""
    prefix = re.match(r"__ZN([1-9][0-9]*)", symbol)
    if prefix:
        i = prefix.end()
        j = i + int(prefix[1])
        owner = symbol[i:j]
        tail = symbol[j:]
        if re.fullmatch(r"[a-zA-Z_]\w*", owner):
            if tail == "D0Ev":
                return Method(owner, "~", "v")
            length = re.match(r"[1-9][0-9]*", tail)
            if length:
                start = length.end()
                end = start + int(length[0])
                name = tail[start:end]
                if re.fullmatch(r"[a-zA-Z_]\w*", name) and re.fullmatch(
                    r"E\w+", tail[end:]
                ):
                    return Method(owner, name, tail[end + 1 :])
    raise ValueError(f"Unknown Darwin member encoding: {symbol}")


def windows(symbol):
    destructor = re.fullmatch(r"\?\?_[EG](\w+)@@UAEPAXI@Z", symbol)
    if destructor:
        return Method(destructor[1], "~", "v"), "destructor"
    # Skip the return type. Ordinary Itanium method names omit it.
    match = re.fullmatch(
        r"\?(\w+)@(\w+)@@[EMU]AE(X|H|M|_N|PAV(?:1@|\w+@@)|\?A(?:W4|V)\w+@@)(.+)", symbol
    )
    if not match:
        raise ValueError(f"Unknown Win32 member encoding: {symbol}")
    method, owner, result, args = match.groups()
    if (
        (args == "V2@@Z" and result != "?AVVector@@")
        or (args == "PAV2@@Z" and result != "PAVEntity@@")
        or ("W42@" in args and result != "?AW4qboolean@@")
    ):
        raise ValueError(f"Wrong Win32 type abbreviation in {symbol}")
    if args in BOOLEAN:
        return Method(owner, method, BOOLEAN[args]), "qboolean-to-int"
    if args not in ARGUMENTS:
        raise ValueError(f"Unknown Win32 arguments: {symbol}")
    return Method(owner, method, ARGUMENTS[args]), "same"


def relation(mac, pc):
    win, kind = windows(pc)
    if mac == win:
        return kind
    if mac[:2] != win[:2]:
        return None
    if mac.name == "KeyEvent" and (win.arguments, mac.arguments) == ("ii", "ij"):
        return "unsigned-second-argument"
    if mac[:2] == ("DialogText", "ParseEntryFile") and (
        win.arguments,
        mac.arguments,
    ) == ("PKcPc", "PcS0_"):
        return "mutable-first-argument"
    return None


def slot_order(virtual):
    """Remove the complete destructor and reverse only the known overload pairs."""
    # The Mac reader has verified the table header and both destructors.
    sequence = [virtual[0], *virtual[2:]]
    members = [(i, s, darwin(s)) for i, s in enumerate(sequence)]
    for name, items in groupby(members, key=lambda row: row[2].name):
        block = list(items)
        if len(block) == 1:
            yield block[0]
        else:
            if name not in OVERLOADS or [x[2].arguments for x in block] != [
                OVERLOADS[name],
                "v",
            ]:
                raise ValueError(f"Unexpected overload group {block}")
            yield from reversed(block)


def compare_class(owner, virtual, vc6, vc9):
    if len(vc6) + 1 != len(virtual) or len(vc9) not in (len(vc6), len(vc6) - 1):
        raise ValueError(f"Virtual table lengths differ for {owner}")
    for i, (mac_index, symbol, method) in enumerate(slot_order(virtual)):
        address, possible = vc6[i]
        matches = [(s, kind) for s in possible if (kind := relation(method, s))]
        if len(matches) != 1:
            raise ValueError(
                f"{owner} slot {i}: {symbol} has {matches} among {possible}"
            )
        pc, kind = matches[0]
        if i < len(vc9):
            later, names = vc9[i]
            new = f"0x{later:08x}"
            # These later overrides are separate, nonidentical implementations.
            # The earlier tables point to the inherited definition itself.
            changed = {
                ("UICheckBox", "UIWidget", "KeyEvent"),
                ("bubbles", "Entity", "Think"),
            }
            if (owner, method.owner, method.name) in changed:
                expected = pc.replace("@" + method.owner + "@@", "@" + owner + "@@")
            else:
                expected = pc
            if names != [expected]:
                raise ValueError(
                    f"2011 {owner} slot {i}: expected {expected}, got {names}"
                )
            later_name = "=" if pc == expected else expected
        else:
            if method != Method(owner, "Use", "P5Event"):
                raise ValueError(f"Unexpected missing 2011 slot: {symbol}")
            new = later_name = "-"
        yield symbol, pc, f"0x{address:08x}", new, kind, later_name, mac_index != i


def catalogue(group, definitions, old, new):
    counts = Counter()
    for owner, entry in definitions.items():
        counts.update(
            compare_class(owner, entry.virtual, old.slots(owner), new.slots(owner))
        )
    # Each Darwin name maps to one decorated VC6 name and address in this
    # module, including when a subclass overrides that method in 2011.
    if len({row[0] for row in counts}) != len({row[:3] for row in counts}):
        raise ValueError(f"Inconsistent virtual method identity in {group}")
    return [(group, *key[:-1], int(key[-1]), n) for key, n in counts.items()]
