"""Check IN_XInputMove's operands using the rest of the 2011 image."""

from call_targets import check_body, destinations
from link_audit import Evidence, anchors
from probe_pmove import DIR32, u32

ENTRY = "_IN_XInputMove"
STATE = "_xinputOldState"
UI = ("_UI_MenuUp", "_UI_BindActive")


def state_address(body, start, parts):
    """Find the four adjacent XINPUT_STATE stores in IN_StartupJoystick."""
    text = parts[b".text"]
    stores = [ref for ref in body.refs if ref.symbol.name == STATE]
    if [u32(body.code, ref.offset) for ref in stores] != [0, 4, 8, 12]:
        raise ValueError("Missing or reordered controller state words")
    first = stores[0].offset
    addresses = set()
    for i, ref in enumerate(stores):
        if (
            ref.kind != DIR32
            or ref.offset != first + i * 5
            or not ref.offset
            or body.code[ref.offset - 1] != 0xA3
        ):
            raise ValueError("Expected four consecutive joystick startup stores")
        addresses.add(ref.target(body.code, start, text.raw, text.start))
    if len(addresses) != 1:
        raise ValueError("Conflicting controller state addresses")
    (state,) = addresses
    if not parts[b".data"].contains(state, bytes(16)):
        raise ValueError("Missing initial controller state")
    return state


def verify(located, definitions, parts, fixups, metadata):
    """No instruction in the current function can supply its own target."""
    text = parts[b".text"]
    ((body, entry),) = [(f, a) for f, a in located if f.entry.name == ENTRY]
    outside = [
        (f, a)
        for f, a in located
        if a + len(f.code) <= entry or a >= entry + len(body.code)
    ]
    ((init, address),) = [
        (f, a)
        for f, a in outside
        if f.unit == body.unit and f.entry.name == "_IN_StartupJoystick"
    ]
    prior = anchors(outside, parts, metadata.addresses)
    if check_body(init, address, text, prior, fixups) not in ("equal", "unresolved"):
        raise ValueError("Changed joystick startup instructions")
    witnesses = {STATE: state_address(init, address, parts)}
    votes = destinations(outside, text)
    for name in UI:
        calls = votes.get(("", 0, name), {})
        if len(calls) != 1:
            raise ValueError(f"Missing or conflicting independent calls to {name}")
        (target,) = calls
        if not definitions.get(name) or any(
            check_body(f, target, text, prior, fixups) not in ("equal", "unresolved")
            for f in definitions[name]
        ):
            raise ValueError(f"Unexpected controller UI destination for {name}")
        witnesses[name] = target

    bindings = {}

    def resolve(f, a, ref, actual):
        name = ref.symbol.name
        evidence, expected = prior(f, a, ref, actual)
        if name in witnesses:
            if expected is not None and expected != witnesses[name]:
                raise ValueError(f"Controller evidence disagrees for {name}")
            evidence, expected = Evidence.ANCHORED, witnesses[name]
        if expected is not None and bindings.setdefault(name, expected) != expected:
            raise ValueError(f"Conflicting controller references to {name}")
        return evidence, expected

    if check_body(body, entry, text, resolve, fixups) != "equal":
        raise ValueError("Could not reproduce the original controller routine")
    if not witnesses.keys() <= bindings.keys() or len(body.refs) != 48:
        raise ValueError("Unexpected controller reference set")
    # This one body uses private static state. Keep these bindings local to
    # this check and list the targets for replay in the usual metadata row.
    return [
        f"0x{entry:08x}",
        len(body.code),
        "joystick",
        body.unit,
        ENTRY,
        " ".join(f"{key}=0x{value:08x}" for key, value in sorted(bindings.items())),
    ]
