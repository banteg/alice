"""Compare the 2011 gamepad diagram with the installed, localized layout."""

import re
import tempfile
from pathlib import Path

from check_widescreen import pixels
from session import SCRIPTS, drive, require


def captions(layout):
    result = {}
    for block in re.findall(r"resource\s+Label\s*\{([^}]+)\}", layout):
        if not re.search(r'groupid\s+"group_control"', block):
            continue
        title = re.search(r'title\s+"([^"]+)"', block)
        rect = re.search(r"rect\s+(\d+)\s+(\d+)", block)
        if title and rect:
            result[tuple(map(int, rect.groups()))] = title[1]
    return result


def diagram(binary, media, out, language, suffix, size):
    out.mkdir(parents=True, exist_ok=True)
    script = out / "diagram.txt"
    # One up from the first binding wraps to the Controller button.
    lines = [
        s
        for s in (SCRIPTS / "bindings.txt").read_text().splitlines()
        if s and s[0].isdigit() and int(s.split()[0]) <= 233
    ]
    lines += """267 pad dpup 1
269 pad dpup 0
278 pad a 1
280 pad a 0
325 cmd joy_swapButtons 1
335 cmd joy_swapButtons 0; joy_labels 3
345 cmd joy_labels 2
355 cmd joy_labels 0; bind JOY11 +attackleft; bind JOY12 +moveup; unbind JOY10
365 cmd bind JOY9 +forward; bind JOY12 custom_slot""".splitlines()
    ticks = (320, 330, 340, 350, 360, 370)
    lines += [f"{n} capture {out / f'{n}.png'}" for n in ticks]
    lines.sort(key=lambda s: int(s.split()[0]))
    script.write_text("\n".join(lines) + "\n")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        rows, _ = drive(
            binary,
            media,
            Path(tmp),
            out,
            "diagram",
            375,
            ["+map", "gvillage"],
            level=None,
            language=language,
            size=size,
            script=script,
        )
    require(all(rows[n]["menu"] == "1" for n in ticks), "Left the controller diagram")
    layout = (media / "base" / f"controls_pc_{suffix}.urc").read_text("latin1")
    stock = captions(layout)
    log = (out / "diagram.log").read_text("latin1")

    def changed(n):
        frame = log.split(f"INPUT frame={n} capture ", 1)[1].split("INPUT frame=", 1)[0]
        return {
            # UIWidget::LayoutTitle appends a space after every argument.
            (int(x), int(y)): " ".join(title.split())
            for x, y, title in re.findall(
                r"^DIAGRAM x=(\d+) y=(\d+) title=(.*)$", frame, re.MULTILINE
            )
        }

    def action(table, low, high, x=467):
        return " ".join(
            title
            for (left, top), title in sorted(table.items())
            if left == x and low <= top <= high and title
        )

    shoulders = {(0, 175): stock[467, 175], (467, 175): stock[0, 175]}
    require(
        changed(320) == changed(340) == changed(350) == shoulders,
        f"Shoulder actions do not match the PC bindings in {language}",
    )
    for a, b, c, d in (
        (198, 217, 290, 305),
        (290, 305, 198, 217),
        (228, 243, 259, 274),
        (259, 274, 228, 243),
    ):
        expected = action(stock, c, d)
        require(
            expected and action(changed(330), a, b) == expected,
            "Face action swap failed",
        )
    require(
        changed(360)[0, 175] == action(stock, 140, 155, 0)
        and changed(360)[467, 175] == action(stock, 259, 274)
        and changed(360)[467, 140] == "--"
        and changed(370)[467, 175] == "..."
        and changed(370)[0, 140] not in ("...", "--", stock[0, 140]),
        "Diagram did not follow remaps, clearing or a custom command",
    )

    # Physical labels stay on the same buttons when swapping their actions.
    # The three device families must produce distinct keycaps on the drawing.
    width, height = map(int, size.split("x"))
    scale = height / 480
    images = [pixels(out / f"{n}.png") for n in ticks[:4]]

    def glyph(image, x, y):
        start = round(width / 2 + (x - 320 - 9) * scale)
        return b"".join(
            image[3 * (j * width + start) : 3 * (j * width + start + round(18 * scale))]
            for j in range(round((y - 8) * scale), round((y + 8) * scale))
        )

    for x, y in (
        (225, 141),
        (414, 141),
        (242, 170),
        (398, 170),
        (397, 212),
        (417, 233),
        (397, 254),
        (376, 233),
    ):
        xbox, swap, ps, nintendo = [glyph(image, x, y) for image in images]
        require(
            xbox == swap and len({xbox, ps, nintendo}) == 3, f"Wrong glyph at {x}, {y}"
        )


def check_diagrams(binary, media, out):
    for lang, suffix in (("en", "int"), ("de", "deu"), ("es", "esn"), ("fr", "fra")):
        size = "640x480" if lang in ("en", "de") else "1280x720"
        diagram(binary, media, out / lang, lang, suffix, size)
        print(
            f"PASS 2011 {lang} {size} controller diagram, eight labels and live actions"
        )
