"""Check short and repeated contributions where the original code calls them."""

from collections import defaultdict
from typing import NamedTuple

from link_audit import Evidence, anchors
from probe_pmove import DIR32, REL32, u32

BODY_HEADER = ["body_bytes", "body_check", "earlier_start"]


class Callee(NamedTuple):
    address: int
    callers: int
    evidence: str


def destinations(located, text):
    """Each unambiguous caller start gets one vote per target address."""
    sites = defaultdict(set)
    for body, start in located:
        for ref in body.refs:
            if (
                ref.kind != REL32
                or ref.offset == 0
                or body.code[ref.offset - 1] not in (0xE8, 0xE9)
                or u32(body.code, ref.offset) != 0
            ):
                continue
            target = ref.target(body.code, start, text.raw, text.start)
            key = ref.symbol.key(body.unit)
            sites[start + ref.offset].add((key, start, target))

    votes = defaultdict(lambda: defaultdict(set))
    for options in sites.values():
        # Folded functions can give one operand several symbolic names.
        # None of those interpretations is an independent witness.
        if len(options) == 1:
            ((key, start, target),) = options
            if start != target:
                votes[key][target].add(start)
    return votes


def check_body(body, address, text, resolve, correct_fixups):
    """No new entry discovered here may be used to support another."""
    pos = address - text.start
    length = len(body.code)
    if not length or pos < 0 or pos + length > len(text.raw):
        return "outside"
    absolute = [r.offset for r in body.refs if r.kind == DIR32]
    if not correct_fixups(address, length, absolute):
        return "fixups"
    linked = bytearray(body.code)
    original = text.raw[pos : pos + length]
    end = 0
    complete = True
    for r in body.refs:
        if linked[end : r.offset] != original[end : r.offset]:
            return "different"
        actual = r.target(body.code, address, text.raw, text.start)
        level, expected = resolve(body, address, r, actual)
        if level == Evidence.CHANGED_DATA:
            return "different"
        if expected is None:
            complete = False
        else:
            r.apply(linked, address, expected)
            if actual != expected:
                return "different"
        end = r.offset + 4
    if linked[end:] != original[end:]:
        return "different"
    if not complete:
        return "unresolved"
    if linked != original:
        raise ValueError(f"Relink failed for {body.entry.name}")
    return "equal"


def follow_calls(located, pending, parts, correct_fixups):
    text = parts[b".text"]
    resolve = anchors(located, parts)
    votes = destinations(located, text)
    for index, body in pending:
        addresses = votes.get(body.entry.key(body.unit))
        if not addresses or len(addresses) != 1:
            continue
        ((address, callers),) = addresses.items()
        result = check_body(body, address, text, resolve, correct_fixups)
        yield index, Callee(address, len(callers), result)


def registered_check(located, definitions, called, parts, correct_fixups):
    """Compare each factory or handler at its registered address exactly once."""
    text = parts[b".text"]
    resolve = anchors(located, parts)
    primary = {addr for _, addr in located}
    direct = {addr for addr, _ in called}
    results = {}

    def check(symbol, address):
        if not symbol:
            return "-", "-", "-"
        if symbol in results:
            previous, record = results[symbol]
            if previous != address:
                raise ValueError(f"Competing registration addresses for {symbol}")
            return record
        # An inline definition can occur in several objects. All copies
        # have to agree on length and outcome. Never pick the best one.
        verdicts = {
            (len(body.code), check_body(body, address, text, resolve, correct_fixups))
            for body in definitions.get(symbol, [])
        }
        if len(verdicts) != 1:
            raise ValueError(f"Missing or inconsistent definitions for {symbol}")
        ((size, evidence),) = verdicts
        earlier = (
            "search" if address in primary else "call" if address in direct else "-"
        )
        record = size, evidence, earlier
        results[symbol] = address, record
        return record

    return check
