"""Read the static memory sizes the Wasm linker reserves for each side module."""

import sys
from io import BytesIO
from pathlib import Path


def uleb(stream):
    """Decode a Wasm varuint32, including non-minimal encodings from the linker."""
    value = 0
    for shift in range(0, 35, 7):
        raw = stream.read(1)
        if not raw:
            raise ValueError("Truncated Wasm length")
        byte = raw[0]
        if shift == 28 and byte > 15:
            raise ValueError("Invalid Wasm length")
        value |= (byte & 127) << shift
        if byte < 128:
            return value


def field(stream):
    size = uleb(stream)
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("Truncated Wasm section")
    return data


def image_size(path):
    # The dynamic linking ABI places dylink.0 first. Its memory reservation
    # includes zero-initialized storage, which is absent from the data section.
    with path.open("rb") as f:
        if f.read(9) != b"\0asm\1\0\0\0\0":
            raise ValueError(f"{path} is not a Wasm side module")
        section = BytesIO(field(f))
    if field(section) != b"dylink.0":
        raise ValueError(f"Missing dylink.0 in {path}")
    while kind := section.read(1):
        data = BytesIO(field(section))
        if kind == b"\1":  # WASM_DYLINK_MEM_INFO
            size = uleb(data)
            for _ in range(3):  # Memory alignment, table size and table alignment.
                uleb(data)
            if not size:
                raise ValueError(f"Empty module image in {path}")
            return size
    raise ValueError(f"Missing WASM_DYLINK_MEM_INFO in {path}")


if __name__ == "__main__":
    output, game, client = map(Path, sys.argv[1:])
    output.write_text(
        f"#define GAME_IMAGE_SIZE {image_size(game)}\n"
        f"#define CLIENT_IMAGE_SIZE {image_size(client)}\n"
    )
