"""Exercise the local browser player with a temporary profile and retail media."""

import argparse
import base64
import re
import tempfile
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from localization import LANGUAGES
from playtest import MEDIA, ROOT, check, check_run
from playwright.sync_api import sync_playwright
from session import (
    SCRIPTS,
    archive_sample,
    distance,
    input_route,
    require,
    same_player,
    save_files,
    save_header,
)

HARNESS = ROOT / "tests/web"
MOUSE = ["+set", "sensitivity", "5", "+set", "m_yaw", "0.02"]


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextmanager
def serve(site):
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(Handler, directory=site)
    ) as http:
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{http.server_port}/"
        finally:
            http.shutdown()
            thread.join()


def select(page, url, folder):
    page.goto(url)
    page.locator("#files").set_input_files(folder)
    require(page.locator("#play").is_visible(), page.locator("#message").inner_text())


def replay(
    context,
    url,
    folder,
    log,
    script,
    frames,
    *,
    args=(),
    files=None,
    timeout=90,
    language="en",
):
    """Start a new worker for every playback so restores must come from IndexedDB."""
    files = files or {}
    print(f"  {log.stem} · {frames} ticks", flush=True)
    with context.new_page() as page, log.open("w") as output:
        page.route(
            "**/replay.js", lambda route: route.fulfill(path=HARNESS / "replay.js")
        )
        page.on("console", lambda msg: print(msg.text, file=output, flush=True))
        select(page, url, folder)
        if language != "en":
            page.locator("#language").select_option(language)
        result = page.evaluate(
            (HARNESS / "run.js").read_text(),
            {
                "script": script,
                "args": args,
                "frames": frames,
                "paths": list(files),
                "timeout": timeout * 1000,
            },
        )
    require(
        result["type"] == "complete", result.get("message", f"Replay failed in {log}")
    )
    require(result["audible"], f"Silent PCM in {log}")
    for path, data in zip(files.values(), result["files"], strict=True):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(data))
    text = log.read_text()
    samples = check_run(text, frames)
    rows = {int(row["frame"]): row for row in samples}
    for frame, label in re.findall(
        r"^INPUT frame=(\d+) sample (.+)$", text, re.MULTILINE
    ):
        rows[label] = rows[int(frame)]
    return rows, text


def languages(context, url, folder, out):
    for language, (_, pack) in LANGUAGES.items():
        if not pack:
            continue
        title = (SCRIPTS / "title.txt").read_text()
        if language == "fr":
            title = title.replace("down W", "down Z").replace("up W", "up Z")
        rows, text = replay(
            context,
            url,
            folder.parent,
            out / f"title-{language}.log",
            title,
            710,
            language=language,
        )
        require(
            f"/game/base/loc/{pack}" in text
            and rows["movie"]["client"] == "9"
            and distance(rows["control"], rows["moved"]) > 100,
            f"Could not start and move in {language}",
        )


def playback(context, url, folder, year, out):
    year_dir = f"/profiles/{year}/base/save"

    def save(slot):
        return {
            f"{year_dir}/{slot}.{ext}": out / "base/save" / f"{slot}.{ext}"
            for ext in ("sav", "ssv", "tga")
        }

    images = {
        name: out / (name + ".png")
        for name in ("title", "movie", "courtyard", "arrived")
    }
    script = input_route(SCRIPTS / "village-exit.txt", out / "route.txt", images)
    slot = "pandemonium0000"
    rows, text = replay(
        context,
        url,
        folder,
        out / "village.log",
        script.read_text().replace(str(out) + "/", "/"),
        2410,
        args=MOUSE,
        files={**{"/" + p.name: p for p in images.values()}, **save(slot)},
    )
    check(text, "pandemonium$player_start", 2410)
    require(
        rows["title"]["menu"] == "1"
        and rows["movie"]["client"] == "9"
        and re.findall(r"^Server: (.*)$", text, re.MULTILINE)
        == ["gvillage", "pandemonium$player_start"],
        "Expected New Game, movie and a normal level change",
    )
    for image in images.values():
        require(image.stat().st_size > 4096, f"Missing or blank capture {image}")
    require(
        re.search(
            r"NATIVE audio effects=[1-9]\d* music=[1-9]\d* dialog=[1-9]\d* cinematic=[1-9]",
            text,
        ),
        "Missing sound effects, music, dialogue or cinematic audio",
    )
    save_files(out, slot)
    require(save_header(out, slot)[1] == "pandemonium", "Wrong automatic save")
    resumed, log = replay(
        context,
        url,
        folder,
        out / "autosave.log",
        (SCRIPTS / "continue.txt").read_text(),
        140,
        args=["+loadgame", slot],
    )
    require(
        archive_sample(text, "write", slot) == archive_sample(log, "read", slot)
        and distance(rows["arrived"], resumed["restored"]) < 0.25
        and distance(resumed["restored"], resumed["continued"]) > 50,
        "Could not continue from the previous worker's automatic save",
    )

    rows, text = replay(
        context,
        url,
        folder,
        out / "session.log",
        (SCRIPTS / "session.txt").read_text(),
        560,
        args=["+map", "gvillage"],
        files=save("quicksave"),
    )
    check(text, "gvillage", 560)
    save_files(out, "quicksave")
    require(
        rows["airborne"]["ground"] == "1023" and rows["landed"]["ground"] != "1023",
        "Jump failed",
    )
    require(
        rows["paused"]["menu"] == "1" and rows["resumed"]["menu"] == "0", "Pause failed"
    )
    require(text.count("Loading game...quicksave") == 2, "Missing quickloads")
    for suffix in ("", "-again"):
        require(
            distance(rows["saved"], rows["changed" + suffix]) > 50, "Expected movement"
        )
        same_player(rows["saved"], rows["restored" + suffix])


def launch(context, url, folder, year, out):
    # No scripted worker here. Use the actual launcher, keyboard and mouse
    # to reopen the quicksave produced by playback() in a new page.
    with context.new_page() as page, (out / "live.log").open("w") as log:
        messages = []
        page.on("console", lambda entry: messages.append(entry.text))
        page.on("console", lambda entry: print(entry.text, file=log, flush=True))
        page.add_init_script("navigator.getGamepads = () => window.pad ? [pad] : []")
        select(page, url, folder / "base")
        require(page.locator("#edition").inner_text().startswith(year), "Wrong edition")
        page.locator("#play").click()
        page.locator("#player").wait_for(state="visible")
        with context.new_page() as other:
            select(other, url, folder)
            other.locator("#play").click()
            other.get_by_text("already running", exact=False).wait_for()
        page.bring_to_front()
        page.locator('#screen[data-mode="menu"]').wait_for()
        page.locator("canvas").focus()
        # Quick actions are ignored during the menu's slide-in.
        page.wait_for_timeout(500)
        page.screenshot(path=out / "menu.png")
        page.keyboard.press("F1", delay=100)
        page.locator("#notice").wait_for(state="visible")
        require(
            "Loading game...quicksave" in messages,
            "Browser key did not load from IndexedDB",
        )
        page.locator("canvas").click()
        page.locator("#notice").wait_for(state="hidden")
        require(
            page.evaluate("document.pointerLockElement === canvas"),
            "Missing mouse capture",
        )
        page.mouse.move(480, 360)
        page.keyboard.press("w", delay=400)
        page.screenshot(path=out / "play.png")
        with page.expect_console_message(
            predicate=lambda msg: (
                "to /profiles/" + year + "/base/save/quicksave.spv" in msg.text
            )
        ):
            page.keyboard.press("F4", delay=100)
        page.get_by_text("Saved locally", exact=True).wait_for()
        with page.expect_console_message(
            predicate=lambda msg: "Gamepad connected: Browser gamepad" in msg.text
        ):
            page.evaluate("""window.pad = {
                connected: true, mapping: 'standard', axes: [0, 0, 0, 0],
                buttons: Array.from({length: 17}, () => ({pressed: false, value: 0}))
            }""")
        page.evaluate("pad.buttons[9].pressed = true")  # Start pauses the game.
        page.locator('#screen[data-mode="menu"]').wait_for()
        require(page.evaluate("!document.pointerLockElement"), "Mouse remained locked")
        with page.expect_console_message(
            predicate=lambda msg: "Gamepad disconnected" in msg.text
        ):
            page.evaluate("window.pad = null")
        page.locator("#quit").click()
        page.locator("#choose").wait_for(state="visible")
        require("----- CL_Shutdown -----" in messages, "Quit did not finish shutdown")


def invalid_media(browser, url):
    with tempfile.TemporaryDirectory() as tmp, browser.new_page() as page:
        folder = Path(tmp)
        (folder / "pak0.pk3").write_bytes(b"PK\x03\x04")
        select(page, url, folder)
        page.locator("#play").click()
        page.get_by_text("Missing or unreadable base/pak2.pk3", exact=False).wait_for()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", choices=MEDIA)
    parser.add_argument("--channel", default="chrome")
    parser.add_argument("--site", type=Path, default=ROOT / "build/wasm/site")
    parser.add_argument("--out", type=Path, default=ROOT / "build/web-results")
    args = parser.parse_args()
    with (
        serve(args.site) as url,
        sync_playwright() as pw,
        pw.chromium.launch(channel=args.channel) as browser,
    ):
        print(f"{args.channel} {browser.version}", flush=True)
        invalid_media(browser, url)
        for edition in [args.edition] if args.edition else MEDIA:
            print(edition, flush=True)
            out = args.out.resolve() / edition
            out.mkdir(parents=True, exist_ok=True)
            folder = ROOT / ".local/refs" / MEDIA[edition]
            year = edition.split("-")[1]
            with browser.new_context() as context:
                requests = []
                errors = []
                context.on(
                    "request", lambda r, dest=requests: dest.append((r.method, r.url))
                )
                context.on("weberror", lambda e, dest=errors: dest.append(str(e.error)))
                playback(context, url, folder, year, out)
                launch(context, url, folder, year, out)
                if year == "2011":
                    languages(context, url, folder, out)
                allowed = {
                    url,
                    url + "replay.js",
                    *(url + f.name for f in args.site.iterdir() if f.is_file()),
                }
                require(
                    all(
                        method == "GET" and dest in allowed for method, dest in requests
                    ),
                    "Unexpected request",
                )
                require(not errors, str(errors))
                print(
                    f"PASS {edition} · replay, sound, saves, live input and quit",
                    flush=True,
                )


if __name__ == "__main__":
    main()
