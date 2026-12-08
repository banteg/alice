"""Replay the remaining renderer scheduling differences on x86 with real COFF operands."""

from random import Random
from struct import pack, pack_into, unpack_from

from probe_pmove import DIR32, coff
from renderer_blocks import SPANS, audit, require
from unicorn import UC_ARCH_X86, UC_HOOK_MEM_WRITE, UC_MODE_32, Uc
from unicorn import x86_const as x

CODE, INIT, INPUT = 0x100000, 0x102000, 0x103000
STACK, ENTITY = 0x110000, 0x111000
TESS = 0x200000
VERTICES, PLANES = 0x600000, 0x610000
GLOBALS = {
    "_tess": TESS,
    "_shadowVerts": VERTICES,
    "_psPlanes": PLANES,
    "_usedVerts": 0x620000,
    "_tiki_localorigin": 0x630000,
    "_shadowTris": 0x640000,
    "_shadowTriNum": 0x650000,
    "_shadowVertNum": 0x650004,
    "__real@bfc999999999999a": 0x650008,
}
GP = (
    x.UC_X86_REG_EAX,
    x.UC_X86_REG_ECX,
    x.UC_X86_REG_EDX,
    x.UC_X86_REG_EBX,
    x.UC_X86_REG_ESP,
    x.UC_X86_REG_EBP,
    x.UC_X86_REG_ESI,
    x.UC_X86_REG_EDI,
)
STATUS = (x.UC_X86_REG_EFLAGS, x.UC_X86_REG_FPCW, x.UC_X86_REG_FPSW, x.UC_X86_REG_FPTAG)
COUNT = 256


class Fixture:
    def __init__(self, symbol, body):
        self.cpu = cpu = Uc(UC_ARCH_X86, UC_MODE_32)
        cpu.mem_map(CODE, 0x12000)
        cpu.mem_map(TESS, 0x320000)
        cpu.mem_map(VERTICES, 0x51000)
        # Relocate only the fragments under test. For the vertex loop run
        # the count load and both successor paths up to ECX's next definition.
        code, refs = body
        blob = bytearray(code)
        ranges = [limits(s) for s in SPANS[symbol]]
        for p, name, kind in refs:
            if any(lo <= p < hi for lo, hi in ranges):
                require(kind == DIR32, "unexpected external call in isolated fragment")
                pack_into(
                    "<I",
                    blob,
                    p,
                    (GLOBALS[name] + unpack_from("<I", blob, p)[0]) & 0xFFFFFFFF,
                )
        cpu.mem_write(CODE, bytes(blob))
        cpu.mem_write(GLOBALS["__real@bfc999999999999a"], pack("<d", -0.2))
        # FNINIT, FLDCW, four FLD m32real instructions. Keep all live 80-bit
        # registers at the end, including incoming values the fragment preserves.
        self.init = (
            b"\xdb\xe3\xd9\x2d"
            + pack("<I", INPUT)
            + b"".join(b"\xd9\x05" + pack("<I", INPUT + i) for i in (4, 8, 12, 16))
        )
        cpu.mem_write(INIT, self.init)
        self.writes = []
        cpu.hook_add(UC_HOOK_MEM_WRITE, self.written)

    def written(self, _cpu, _kind, addr, size, value, _data):
        self.writes.append((addr, size, value & ((1 << (8 * size)) - 1)))

    def run(self, span, case):
        seed, count, indices, control = case
        cpu = self.cpu
        # Repeatable finite operands, including signed zeros, subnormals
        # and fractional values that exercise rounding at stores.
        rng = Random(seed)

        def floats(n):
            data = bytearray(4 * n)
            for i in range(n):
                word = rng.getrandbits(32)
                if word & 7 == 0:
                    word = rng.choice(
                        (0, 0x80000000, 1, 0x80000001, 0x3F800000, 0xBF800000)
                    )
                else:
                    word = (word & 0x807FFFFF) | (rng.randrange(101, 150) << 23)
                pack_into("<I", data, 4 * i, word)
            return bytes(data)

        cpu.mem_write(INPUT, pack("<I", control) + floats(4))
        cpu.mem_write(STACK, floats(32))
        cpu.mem_write(STACK + 0x3A4, pack("<I", rng.getrandbits(32)))
        cpu.mem_write(STACK + 0x64, pack("<I", rng.randrange(16)))
        cpu.mem_write(STACK + 0x78, pack("<I", rng.randrange(16)))
        cpu.mem_write(ENTITY + 0x48, floats(3))
        cpu.mem_write(GLOBALS["_tiki_localorigin"], floats(3))
        cpu.mem_write(GLOBALS["_usedVerts"], floats(16))
        cpu.mem_write(TESS + 0x317050, pack("<II", indices, count))
        cpu.mem_write(TESS + 0xAFC80, floats(4 * count))
        cpu.mem_write(GLOBALS["_shadowTriNum"], pack("<I", rng.randrange(16)))
        # The two indexed reads in the face fragments use EBP/EDI as
        # vertex offsets, ESI as the plane offset and EAX as the triangle.
        vi, vj = rng.randrange(16) * 16, rng.randrange(16) * 16
        plane = rng.randrange(5) * 200
        cpu.mem_write(VERTICES, floats(64))
        cpu.mem_write(PLANES + plane + 0xB8, floats(4))
        ebp = ENTITY if span.operation.startswith("origin") else vi
        regs = (
            GLOBALS["_shadowTris"],
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            STACK,
            ebp,
            plane,
            vj,
        )
        for register, value in zip(GP, regs, strict=True):
            cpu.reg_write(register, value)
        cpu.reg_write(x.UC_X86_REG_EFLAGS, 2)
        cpu.emu_start(INIT, INIT + len(self.init), count=7)
        self.writes.clear()
        start, end = limits(span)
        if span.operation == "projection loop" and indices:
            end = 0x373
        cpu.emu_start(CODE + start, CODE + end, count=100 + count * 48)
        require(
            cpu.reg_read(x.UC_X86_REG_EIP) == CODE + end,
            "fragment exceeded instruction budget",
        )
        if span.operation == "projection loop":
            require(
                len(self.writes) == 4 * count + (1 if indices else 2),
                "incomplete vertex loop",
            )
            require(
                cpu.reg_read(x.UC_X86_REG_ECX) == (3 if indices else count),
                "loop pointer still live",
            )
        state = tuple(cpu.reg_read(reg) for reg in GP + STATUS)
        tags = state[-1]
        live = [
            cpu.reg_read(x.UC_X86_REG_FP0 + i)
            for i in range(8)
            if ((tags >> (2 * i)) & 3) != 3
        ]
        # With no indices the successor drains the light direction and
        # ground constants. The other successor retains four stack values.
        expected = 4
        if span.operation == "projection loop":
            expected = 4 if indices else 0
        elif span.operation not in ("pointer setup", "surface loads"):
            expected = 5
        require(
            len(live) == expected,
            f"expected {expected} live x87 registers, got {len(live)}",
        )
        return state, live, self.writes.copy()


def limits(span):
    if span.operation == "projection loop":
        return 0x2CB, 0x3F5
    return span.start, span.stop


def replay(original, rebuilt, unit):
    compiler = 0x00847809 if unit.endswith(".cpp") else 0x00837809
    a, b = [
        coff(data, compiler, resolve_labels=True)[0] for data in (original, rebuilt)
    ]
    reviewed = SPANS.keys() & a.keys()
    require(len(reviewed) == 1, f"expected one reviewed procedure in {unit}")
    (symbol,) = reviewed
    list(audit(symbol, a[symbol], b[symbol]))
    left, right = Fixture(symbol, a[symbol]), Fixture(symbol, b[symbol])
    for span in SPANS[symbol]:
        for n in range(COUNT):
            # Vary rounding control independently of branch, precision and
            # number of vertices. Both exits execute for every control word.
            control = 0x7F | (0x200 if n & 2 else 0x300) | (((n >> 2) & 3) << 10)
            case = n, 1 + n // 16, 3 * (n & 1), control
            require(
                left.run(span, case) == right.run(span, case),
                f"{unit} {span.operation} differs on {case}",
            )
        print(f"PASS {unit} +{span.start:#x} {span.operation}, {COUNT} paired x86 runs")
