"""Compare observable C results with the located Win32 engine routines."""

from random import Random
from struct import pack, unpack

from probe_pmove import DIR32
from unicorn import UC_ARCH_X86, UC_MODE_32, Uc
from unicorn import x86_const as x

CODE, DATA, STOP, STACK = 0x10000, 0x11000, 0x12000, 0x13F00
INPUT, OUTPUT = 0x14000, 0x17000
AUDIO = ("_snd_p", "_snd_out", "_snd_linear_count")
SAVED = (x.UC_X86_REG_EBX, x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)


class Function:
    def __init__(self):
        self.cpu = Uc(UC_ARCH_X86, UC_MODE_32)
        self.cpu.mem_map(CODE, 0x9000)
        for reg in SAVED:
            self.cpu.reg_write(reg, 0xABCDE000 + reg)
        self.audio = {}

    def call(self, *args, limit=256):
        cpu = self.cpu
        cpu.mem_write(STACK, pack("<I", STOP) + b"".join(args))
        cpu.reg_write(x.UC_X86_REG_ESP, STACK)
        cpu.reg_write(x.UC_X86_REG_FPCW, 0x27F)
        cpu.reg_write(x.UC_X86_REG_FPSW, 0)
        cpu.reg_write(x.UC_X86_REG_FPTAG, 0xFFFF)
        cpu.emu_start(self.entry, STOP, count=limit)
        if (
            cpu.reg_read(x.UC_X86_REG_EIP) != STOP
            or cpu.reg_read(x.UC_X86_REG_ESP) != STACK + 4
            or any(cpu.reg_read(reg) != 0xABCDE000 + reg for reg in SAVED)
        ):
            raise ValueError(f"Bad return from {self.entry:#x}")
        return cpu.reg_read(x.UC_X86_REG_EAX)

    def rsqrt(self, bits):
        self.call(pack("<I", bits))
        top = (self.cpu.reg_read(x.UC_X86_REG_FPSW) >> 11) & 7
        if top != 7:
            raise ValueError("Expected one x87 return value")
        # A caller can keep using ST(0) directly. Rounding through a Python
        # float here would hide differences in the returned significand.
        return self.cpu.reg_read(x.UC_X86_REG_FP0 + top)

    def plane(self, data):
        self.cpu.mem_write(INPUT, data)
        return self.call(pack("<III", INPUT, INPUT + 12, INPUT + 24))

    def mix(self, samples, fill):
        n = len(samples)
        for key, value in zip(AUDIO, (INPUT, OUTPUT, n), strict=True):
            self.cpu.mem_write(self.audio[key], pack("<I", value))
        self.cpu.mem_write(INPUT, pack(f"<{n}i", *samples))
        self.cpu.mem_write(OUTPUT - 4, b"left" + bytes([fill]) * (2 * n) + b"end!")
        self.call(limit=64 * n)
        result = self.cpu.mem_read(OUTPUT - 4, 2 * n + 8)
        if result[:4] != b"left" or result[-4:] != b"end!":
            raise ValueError("Overwrote a stereo buffer guard")
        return result[4:-4]


def original(sections, ref, address):
    fn = Function()
    fn.entry = address
    for base, data, size in sections.values():
        fn.cpu.mem_map(base, (size + 4095) & ~4095)
        fn.cpu.mem_write(base, data)
    base, text, _ = sections[b".text"]
    for r in ref.refs:
        if r.symbol.name in AUDIO:
            fn.audio[r.symbol.name] = r.target(ref.code, address, text, base)
    return fn


def candidate(body):
    fn = Function()
    fn.entry = CODE
    code = bytearray(body.code)
    if len(code) > DATA - CODE:
        raise ValueError("C candidate exceeds scratch code space")
    fn.audio = {key: DATA + 4 * i for i, key in enumerate(AUDIO)}
    cursor = DATA + 4 * len(AUDIO)
    for r in body.refs:
        if r.kind != DIR32:
            raise ValueError(f"Unexpected call in {body.entry.name}")
        if r.literal is not None:
            if cursor + len(r.literal) > STOP:
                raise ValueError("C candidate constants exceed scratch space")
            fn.cpu.mem_write(cursor, r.literal)
            target = cursor + r.symbol.value
            cursor += len(r.literal)
        elif r.symbol.name in fn.audio:
            target = fn.audio[r.symbol.name]
        else:
            raise ValueError(f"Unsupported candidate relocation to {r.symbol.name}")
        r.apply(code, CODE, target)
    fn.cpu.mem_write(CODE, bytes(code))
    return fn


def roots():
    yield from (0, 1, 2, 0x3FFFFF, 0x400000, 0x7FFFFF)
    # Low and high mantissas on both sides of every normal exponent boundary.
    rng = Random(2000)
    for exp in range(1, 255):
        for frac in (0, 1, 0x3FFFFF, 0x400000, 0x7FFFFE, 0x7FFFFF, rng.getrandbits(23)):
            yield (exp << 23) | frac


def planes():
    rng = Random(2011)
    # Axial planes touching the two bounds, including a zero-width box.
    for axis in range(3):
        normal = [int(j == axis) for j in range(3)]
        for extent in (0, 1, 32):
            for distance in (-extent, 0, extent):
                yield pack(
                    "<9ffBB2x",
                    *([-extent] * 3),
                    *([extent] * 3),
                    *normal,
                    distance,
                    axis,
                    0,
                )
    for signs in range(8):
        for i in range(32):
            mins = [rng.randint(-20000, 0) / 16 for _ in range(3)]
            maxs = [rng.randint(0, 20000) / 16 for _ in range(3)]
            normal = [
                (-1 if signs & (1 << j) else 1)
                * (1 if not i else rng.randint(1, 65535) / 65536)
                for j in range(3)
            ]
            for high in (False, True):
                edge = sum(
                    n * (hi if (n > 0) == high else lo)
                    for lo, hi, n in zip(mins, maxs, normal, strict=True)
                )
                (bits,) = unpack("<I", pack("<f", edge))
                for delta in (-1, 0, 1):
                    yield pack(
                        "<9fIBB2x", *mins, *maxs, *normal, bits + delta, 3, signs
                    )


def mixes():
    yield [-2147483648, 2147483647]
    yield [-8388609, -8388608, -8388607, -1, 0, 8388607, 8388608, 8388609]
    for start in range(-32768, 32768, 2048):
        yield [(i << 8) + (i & 255) for i in range(start, start + 2048)]


def replay(sections, ref, address, body):
    before, after = original(sections, ref, address), candidate(body)
    name = body.entry.name
    if name == "_Q_rsqrt":
        for i, bits in enumerate(roots(), 1):
            left, right = before.rsqrt(bits), after.rsqrt(bits)
            if left != right:
                raise ValueError(f"{name}({bits:#x}): {left} != {right}")
        print(f"  {i} x87 returns equal")
    elif name == "_BoxOnPlaneSide":
        for i, case in enumerate(planes(), 1):
            if before.plane(case) != after.plane(case):
                raise ValueError(f"{name} plane mismatch at {case.hex()}")
        print(f"  {i} side masks equal")
    elif name == "_S_WriteLinearBlastStereo16":
        count = 0
        for samples in mixes():
            if before.mix(samples, 0x55) != after.mix(samples, 0xAA):
                raise ValueError(f"{name} sample mismatch in block at {count}")
            count += len(samples)
        print(f"  {count} PCM samples equal")
    else:
        raise ValueError(name)
