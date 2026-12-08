"""Read ClassDef and Event registrations in the 1.1.2 Mac updater."""

import re
from collections import Counter, defaultdict
from typing import NamedTuple

from mac_runtime import Module
from unicorn import UC_HOOK_BLOCK, UcError

CLASS = "__ZN8ClassDefC1EPKcS1_S1_P11ResponseDefI5ClassEPFPvvEi"
EVENT = "__ZN5EventC1EPKciS1_S1_S1_"
END = 0x3000000
SKIP = END + 16
STACK = END + 0x1FF00

# No host calls or game object construction. These other calls in the same
# translation units don't supply arguments to the two registration constructors.
BYPASS = {"___cxa_atexit", "_sscanf", "_sscanf$LDBLStub", "__ZN3str13EnsureAllocedEib"}
# PIC code calls a four-byte helper to read the return address into a register.
THUNKS = {
    f"___i686.get_pc_thunk.{name}x": bytes((0x8B, 4 + i * 8, 0x24, 0xC3))
    for i, name in enumerate("acdb")
}


class Event(NamedTuple):
    symbol: str
    name: str
    flags: int
    signature: tuple[bytes | None, ...]


class Response(NamedTuple):
    event: str
    symbol: str
    method: str
    dispatch: str


class Class(NamedTuple):
    parent: str
    identifier: str
    size: int
    responses: tuple[Response, ...]
    virtual: tuple[str, ...]


class Addresses(NamedTuple):
    initializer: int
    descriptor: int
    factory: int
    responses: int
    vtable: int


def member(symbol):
    """Decode just the simple member functions taking Event* in these arrays."""
    prefix = re.match(r"__ZN([1-9][0-9]*)", symbol)
    if prefix:
        i = prefix.end()
        j = i + int(prefix[1])
        owner = symbol[i:j]
        suffix = re.fullmatch(r"([1-9][0-9]*)([a-zA-Z_]\w*)EP5Event", symbol[j:])
        if suffix and len(suffix[2]) == int(suffix[1]) and re.fullmatch(r"\w+", owner):
            return f"{owner}::{suffix[2]}"
    raise ValueError(f"Not a simple Event* handler: {symbol}")


def target(ptr, adjust, virtual):
    # The Darwin member-function pointer has a function or (vtable byte
    # displacement + 1) followed by a signed adjustment to the object pointer.
    if adjust:
        raise ValueError("Unexpected response object adjustment")
    if not ptr:
        return None, "null"
    if not ptr & 1:
        return ptr, "direct"
    offset = ptr - 1
    if offset % 4 or offset // 4 >= len(virtual):
        raise ValueError(f"Bad virtual response displacement {offset:#x}")
    return virtual[offset // 4], f"vtable+{offset:#x}"


class Registry:
    """Run only the image's static initialization glue in an isolated machine."""

    def __init__(self, image):
        self.module = Module(image, END)
        self.cpu = self.module.cpu
        self.symbols = defaultdict(set)
        self.names = defaultdict(set)
        self.code = set()
        for s in image.symbols:
            if s.section and s.defined_in(s.section):
                section = image.sections[s.section - 1]
                self.symbols[s.name].add(s.address)
                self.names[s.address].add(s.name)
                # The bundle header and dso_handle carry section 1 but point
                # to zero, before the actual start of __text.
                if (
                    section.name in {"__text", "__textcoal_nt"}
                    and section.address <= s.address < section.address + section.size
                ):
                    self.code.add(s.address)
        (self.static,) = (s for s in image.sections if s.name == "__StaticInit")
        (init,) = (s for s in image.sections if s.name == "__mod_init_func")
        if init.kind != 9 or init.size % 4:
            raise ValueError("Bad initializer array")
        self.initializers = self.module.words(init.address, init.size // 4)
        self.literals = [s for s in image.sections if s.name == "__cstring"]
        self.sections = image.sections
        self.classes = {}
        self.addresses = {}
        self.events = {}
        self.calls = Counter()
        self.class_calls = []
        self.cpu.mem_map(END, 0x20000)
        self.cpu.mem_write(SKIP, self.module.ret)
        self.cpu.hook_add(UC_HOOK_BLOCK, self.dispatch)

    def name(self, addr):
        if len(self.names[addr]) != 1:
            raise ValueError(f"Expected one label at {addr:#x}, got {self.names[addr]}")
        return next(iter(self.names[addr]))

    def address(self, name):
        if len(self.symbols[name]) != 1:
            raise ValueError(f"Expected one definition of {name}")
        return next(iter(self.symbols[name]))

    def literal(self, addr):
        if not addr:
            return None
        for section in self.literals:
            available = section.address + section.size - addr
            if 0 < available <= section.size:
                raw = self.cpu.mem_read(addr, min(available, 16384))
                end = raw.find(b"\0")
                if end != -1:
                    return bytes(raw[:end])
        raise ValueError(f"Expected a terminated literal at {addr:#x}")

    def dispatch(self, cpu, addr, size, _):
        # Original local branches inside __StaticInit run normally. Every
        # transfer out of the section goes through this hook before executing.
        if (
            self.static.address <= addr < self.static.address + self.static.size
            or addr == SKIP
        ):
            return
        stub = self.module.stubs.get(addr)
        name = stub.name if stub else self.name(addr)
        if name in THUNKS and not self.module.powerpc and not stub:
            if cpu.mem_read(addr, 4) != THUNKS[name]:
                raise ValueError(f"Unexpected Intel PIC helper at {addr:#x}")
            return
        self.calls[name] += 1
        if name == CLASS:
            self.class_calls.append((self.current, *self.module.arguments(7)))
        elif name == EVENT:
            obj, literal, flags, *meta = self.module.arguments(6)
            if obj in self.events:
                raise ValueError(f"Repeated event object at {obj:#x}")
            self.events[obj] = Event(
                self.name(obj),
                self.literal(literal).decode("ascii"),
                flags,
                tuple(self.literal(p) for p in meta),
            )
        elif name not in BYPASS and not re.fullmatch(r"__ZN\w+C1E\w+", name):
            raise ValueError(f"Unexpected initializer dependency: {name}")
        cpu.reg_write(self.module.result, 0)
        cpu.reg_write(self.module.pc, SKIP)

    def vtable(self, key, table):
        (end,) = (
            s.address + s.size
            for s in self.sections
            if s.address <= table and table + 8 <= s.address + s.size
        )
        offset, info = self.module.words(table, 2)
        if offset or (info and info != self.address("__ZTI" + key)):
            raise ValueError(f"Unexpected vtable header for {key}")
        slots = []
        while (word := table + 8 + len(slots) * 4) + 4 <= end:
            # PowerPC EmitterLoader abuts a named local member pointer.
            # Its first word also points to code, but belongs to the next object.
            if word in self.names:
                break
            (addr,) = self.module.words(word, 1)
            if addr not in self.code:
                break
            slots.append(addr)
            if len(slots) > 512:
                raise ValueError(f"Unbounded vtable at {table:#x}")
        # Every registered class begins with classinfo and the complete
        # and deleting destructors. VC6/VC9 use a single destructor slot.
        expected = [
            self.address("__ZN" + key + s) for s in ("9classinfoEv", "D1Ev", "D0Ev")
        ]
        if slots[:3] != expected:
            raise ValueError(f"Wrong virtual dispatch base for {key}")
        return slots

    def responses(self, base, slots):
        for i in range(512):
            event, ptr, adjust = self.module.words(base + 12 * i, 3)
            if not event:
                if ptr or adjust:
                    raise ValueError(f"Partial response terminator at {base:#x}")
                return
            if event not in self.events:
                raise ValueError(f"Unregistered event {event:#x}")
            entry = self.events[event]
            address, dispatch = target(ptr, adjust, slots)
            if address is None:
                method = "-"
            else:
                if address not in self.code:
                    raise ValueError(f"Response target outside code at {address:#x}")
                method = member(self.name(address))
            yield Response(entry.name, entry.symbol, method, dispatch)
        raise ValueError(f"Unterminated response table at {base:#x}")

    def register(self, init, obj, name, identifier, parent, responses, factory, size):
        key = self.literal(name).decode("ascii")
        encoded = str(len(key)) + key
        if key in self.classes or factory not in self.code:
            raise ValueError(f"Duplicate or malformed registration {key}")
        for suffix, addr in (
            ("9ClassInfoE", obj),
            ("9ResponsesE", responses),
            ("12_newInstanceEv", factory),
        ):
            if self.address("__ZN" + encoded + suffix) != addr:
                raise ValueError(f"{key} registration disagrees with {suffix}")
        vtable = self.address("__ZTV" + encoded)
        slots = self.vtable(encoded, vtable)
        self.addresses[key] = Addresses(init, obj, factory, responses, vtable)
        self.classes[key] = Class(
            self.literal(parent).decode("ascii"),
            (self.literal(identifier) or b"-").decode("ascii"),
            size,
            tuple(self.responses(responses, slots)),
            tuple(self.name(addr) for addr in slots),
        )

    def run(self):
        starts = set(self.initializers)
        if len(starts) != len(self.initializers) or starts != {
            a
            for s, addresses in self.symbols.items()
            if s.startswith("__GLOBAL__I_")
            for a in addresses
        }:
            raise ValueError("Initializer table disagrees with local names")
        for entry in self.initializers:
            self.current = entry
            self.module.prepare(STACK, END)
            try:
                self.cpu.emu_start(entry, END, count=500_000)
            except UcError as error:
                pc = self.cpu.reg_read(self.module.pc)
                raise ValueError(
                    f"Initializer {entry:#x} failed at {pc:#x}: {error}"
                ) from error
            if self.cpu.reg_read(self.module.pc) != END:
                raise ValueError(
                    f"Initializer {entry:#x} exceeded its instruction budget"
                )
        for call in self.class_calls:
            self.register(*call)
        if len(self.classes) != sum(k.endswith("9ResponsesE") for k in self.symbols):
            raise ValueError("Class count disagrees with named response tables")
        if len({v.symbol for v in self.events.values()}) != len(self.events):
            raise ValueError("Repeated event name in Mach-O symbol table")
        return self
