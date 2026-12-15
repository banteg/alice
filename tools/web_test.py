"""Exercise the local browser player with a temporary profile and retail media."""

import argparse
import base64
import hashlib
import math
import re
import tempfile
from contextlib import contextmanager, nullcontext
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from zipfile import ZipFile

from check_movies import MOVIES, contents
from localization import LANGUAGES
from playtest import MEDIA, ROOT, check, check_run, editions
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
STARTUP_MS = 120_000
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
    if folder is None:
        page.locator("#stream").wait_for()
        return
    if folder.is_file():
        page.locator("#archive").set_input_files(folder)
        page.locator("#play").wait_for()
    else:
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
    timeout=240,
    language="en",
):
    """Start a new worker for every playback so restores must come from IndexedDB."""
    files = files or {}
    print(f"  {log.stem} · {frames} ticks", flush=True)
    with context.new_page() as page, log.open("w") as output:
        page.route(
            "**/replay.js",
            lambda route: route.fulfill(
                path=HARNESS / "replay.js",
                headers={
                    "Content-Type": "application/javascript",
                    "Cross-Origin-Embedder-Policy": "require-corp",
                },
            ),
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
    samples = check_run(text, frames, source=log)
    rows = {int(row["frame"]): row for row in samples}
    for frame, label in re.findall(
        r"^INPUT frame=(\d+) sample (.+)$", text, re.MULTILINE
    ):
        rows[label] = rows[int(frame)]
    return rows, text


def compact_movies(context, url, folder, retail, out):
    with ZipFile(retail / "base/pak3.pk3") as pack:
        for name in MOVIES:
            count, fps, _ = contents(pack.read(f"video/{name}.roq"))
            duration = math.ceil(count * 1000 / (fps * 50))
            image = out / f"{name}.png"
            rows, log = replay(
                context,
                url,
                folder,
                out / f"{name}.log",
                f"{duration // 2} capture /movie.png\n",
                duration + 30,
                args=["+cinematic", name + ".roq"],
                files={"/movie.png": image},
            )
            backend = re.search(rf"AV1 (WebCodecs|Wasm) {count} of {count}\b", log)
            require(
                backend
                and rows[duration // 2]["client"] == "9"
                and rows[duration + 30]["client"] != "9"
                and image.stat().st_size > 4096
                and re.search(r"^NATIVE audio .*cinematic=1 ", log, re.MULTILINE),
                f"{name}: expected {count} frames with soundtrack and normal exit",
            )
            print(f"PASS {name} · {count} frames via {backend[1]}", flush=True)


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


def campaign(context, url, folder, edition, out, reference, trace=False):
    from campaign import EASY_SETTINGS
    from campaign_app import compare_samples, records, reference_run

    source = reference / edition / "input/easy"
    journal, frames, baseline, visits, expected = reference_run(
        source, ROOT / ".local/refs" / MEDIA[edition]
    )
    images = {name: out / f"{name}.png" for name in ("ending", "credits", "main-menu")}
    script = input_route(journal, out / "campaign.txt", images)
    rows, text = replay(
        context,
        url,
        folder,
        out / "campaign.log",
        script.read_text().replace(str(out) + "/", "/"),
        frames,
        args=MOUSE + EASY_SETTINGS + (["+set", "fs_debug", "1"] if trace else []),
        files={"/" + p.name: p for p in images.values()},
        timeout=3600,
    )
    compare_samples(
        edition, {k: v for k, v in rows.items() if isinstance(k, int)}, expected
    )

    # The browser sends PCM to the page instead of writing a WAV. Only
    # the three extra captures and the output file length can differ.
    def events(log):
        return [
            re.sub(r" bytes=\d+$", "", line)
            for line in records(log)
            if not re.match(r"INPUT frame=\d+ capture ", line)
        ]

    require(events(text) == events(baseline), "Inputs, saves, movies or audio differ")
    require(all(p.stat().st_size > 4096 for p in images.values()), "Missing ending")
    checkpoint = visits[-1]["checkpoint"]
    _, log = replay(
        context,
        url,
        folder,
        out / "checkpoint.log",
        "60 sample restored\n",
        100,
        args=["+loadgame", checkpoint],
    )
    require(
        archive_sample(text, "write", checkpoint)
        == archive_sample(log, "read", checkpoint),
        "Final checkpoint did not survive the restart",
    )
    print(f"PASS {edition} · {len(expected)} campaign samples and {checkpoint} restore")


def playback(context, url, folder, year, out, restore_from=None):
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
        restore_from or folder,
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
        restore_from or folder,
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


def screenshot(page, path):
    # The first compositor frame may still be black when the worker reports
    # a menu. The blank 1280x720 player and toolbar compress to under 26 KiB.
    for _ in range(12):
        png = page.screenshot(caret="initial")
        if len(png) > 64 * 1024:
            path.write_bytes(png)
            return
        page.wait_for_timeout(250)
    raise ValueError(f"Blank browser frame for {path.name}")


def drop(page, *paths):
    # Use Chromium's native drag events so the browser supplies real directory entries.
    session = page.context.new_cdp_session(page)
    data = {
        "items": [],
        "files": [str(p.resolve()) for p in paths],
        "dragOperationsMask": 1,
    }
    try:
        for event in ("dragEnter", "dragOver", "drop"):
            session.send(
                "Input.dispatchDragEvent",
                {"type": event, "x": 10, "y": 10, "data": data},
            )
    finally:
        session.detach()


def input_release(page):
    """Observe only the browser boundary, with the game running on the real canvas."""
    page.evaluate("""() => {
        window.keysSent = [];
        const post = Worker.prototype.postMessage;
        Worker.prototype.postMessage = function(msg, ...args) {
            if (msg.type === 'key') keysSent.push(msg.name + (msg.down ? '+' : '-'));
            if (msg.type === 'button') keysSent.push(msg.button + (msg.down ? '+' : '-'));
            return post.call(this, msg, ...args);
        };
        window.restorePost = () => { Worker.prototype.postMessage = post; };
    }""")
    try:
        for action in ("ordinary", "modifier", "footer", "hidden", "blur"):
            page.locator("canvas").focus()
            page.keyboard.down("w")
            if action == "modifier":
                page.keyboard.down("Meta")
            if action == "footer":
                page.locator("#sound").focus()
            if action == "blur":
                page.evaluate("""() => {
                    window.dispatchEvent(new Event('blur'));
                    window.dispatchEvent(new Event('focus'));
                }""")
            if action == "hidden":
                page.evaluate("""() => {
                    Object.defineProperty(document, 'hidden', {value:true, configurable:true});
                    document.dispatchEvent(new Event('visibilitychange'));
                    delete document.hidden;
                    document.dispatchEvent(new Event('visibilitychange'));
                }""")
            page.keyboard.up("w")
            if action == "modifier":
                page.keyboard.up("Meta")
            events = page.evaluate("keysSent.splice(0)")
            require(events == ["W+", "W-"], f"Unbalanced key in {action}: {events}")
        page.locator("canvas").focus()
        page.keyboard.down("a")
        page.keyboard.down("d")
        page.locator("#sound").focus()
        page.keyboard.up("d")
        page.keyboard.up("a")
        require(
            page.evaluate("keysSent.splice(0)") == ["A+", "D+", "A-", "D-"],
            "Losing focus did not release all controls exactly once",
        )
        page.locator("canvas").focus()
        page.evaluate("""() => {
            dispatchEvent(new KeyboardEvent('keydown', {code:'KeyD', key:'d', repeat:true}));
            dispatchEvent(new KeyboardEvent('keyup', {code:'KeyD', key:'d'}));
        }""")
        require(not page.evaluate("keysSent.length"), "Repeat restarted a released key")
        page.evaluate("""() => {
            canvas.dispatchEvent(new MouseEvent('mousedown', {button: 1}));
            document.querySelector('#sound').focus();
            dispatchEvent(new MouseEvent('mouseup', {button: 1}));
        }""")
        require(
            page.evaluate("keysSent.splice(0)") == ["2+", "2-"],
            "Losing focus did not release the mouse button exactly once",
        )
    finally:
        page.evaluate("restorePost()")
        page.locator("canvas").focus()


def launch(context, url, folder, year, out, bundle=False):
    # No scripted worker here. Use the actual launcher, keyboard and mouse
    # to reopen the quicksave produced by playback() in a new page.
    with context.new_page() as page, (out / "live.log").open("w") as log:
        messages = []
        page.on("console", lambda entry: messages.append(entry.text))
        page.on("console", lambda entry: print(entry.text, file=log, flush=True))
        page.add_init_script("navigator.getGamepads = () => window.pad ? [pad] : []")
        select(page, url, folder / "base" if folder and folder.is_dir() else folder)
        if folder and context.browser.browser_type.name == "chromium":
            manifest = "() => blobs.map(b => [b.name, b.data.size]).sort()"
            expected = page.evaluate(manifest)
            page.reload()
            drop(page, folder.parent if year == "2011" and not bundle else folder)
            page.locator("#play").wait_for()
            require(page.evaluate(manifest) == expected, "Drop and picker media differ")
        if folder:
            require(
                page.locator("#edition").inner_text().startswith(year), "Wrong edition"
            )
        button = "#play" if folder else "#stream"
        page.locator(button).click()
        page.locator("#player").wait_for(state="visible", timeout=STARTUP_MS)
        with context.new_page() as other:
            select(other, url, folder)
            other.locator(button).click()
            other.get_by_text("already running", exact=False).wait_for()
        page.bring_to_front()
        page.locator('#screen[data-mode="menu"]').wait_for()
        page.locator("canvas").focus()
        # Quick actions are ignored during the menu's slide-in.
        page.wait_for_timeout(500)
        screenshot(page, out / "menu.png")
        page.keyboard.press("F1", delay=100)
        page.locator("#notice").wait_for(state="visible")
        require(
            "Loading game...quicksave" in messages,
            "Browser key did not load from IndexedDB",
        )
        page.bring_to_front()
        page.locator("canvas").click()
        page.get_by_text("Click to capture", exact=False).wait_for(state="hidden")
        locked = page.evaluate("document.pointerLockElement === canvas")
        if not locked:
            page.get_by_text("Mouse capture unavailable", exact=False).wait_for()
        page.mouse.move(480, 360, steps=4)
        page.locator("#notice").wait_for(state="hidden")
        input_release(page)
        page.keyboard.press("w", delay=400)
        screenshot(page, out / "play.png")
        with page.expect_console_message(
            predicate=lambda msg: "Saved game quicksave" in msg.text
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
        return "pointer lock" if locked else "in-window mouse"


def storage_recovery(context, url, folder, year, out):
    """Only suppress writes in this worker. Restore from the real IndexedDB mount."""
    slot = f"{year}/base/save/quicksave.sav"

    def start(page):
        select(page, url, folder / "base" if folder.is_dir() else folder)
        with page.expect_worker() as ready:
            page.locator("#play").click()
        page.locator('#screen[data-mode="menu"]').wait_for(timeout=STARTUP_MS)
        return ready.value

    def digest(worker):
        return worker.evaluate(
            """async name => {
                const data = game.FS.readFile('/profiles/' + name);
                const sum = await crypto.subtle.digest('SHA-256', data);
                return Array.from(new Uint8Array(sum), b => b.toString(16).padStart(2, '0')).join('');
            }""",
            slot,
        )

    def guarded(page):
        return page.evaluate(
            """() => !dispatchEvent(new Event('beforeunload', {cancelable:true}))"""
        )

    with context.new_page() as page:
        worker = start(page)
        original = digest(worker)
        page.locator("canvas").focus()
        page.wait_for_timeout(550)
        page.keyboard.press("F1", delay=100)
        page.locator('#screen[data-mode="play"]').wait_for()
        page.wait_for_timeout(600)
        worker.evaluate("""() => {
            self.realSync = sync;
            sync = populate => populate ? realSync(true) : Promise.reject(Error('Test write failure'));
        }""")
        page.keyboard.press("F4", delay=100)
        page.locator("#retry").wait_for()
        changed = digest(worker)
        require(
            changed != original and guarded(page), "Failed write lost its dirty state"
        )
        page.locator("#quit").click()
        page.locator("#recovery").wait_for()
        require(guarded(page), "Unsaved quit allowed a silent reload")
        require(
            page.evaluate("""async () => (await navigator.locks.query()).held.some(
                lock => lock.name === 'alice-profiles')"""),
            "Recovery released the profile lock",
        )
        screenshot(page, out / "recovery.png")
        page.locator("#retry-quit").click()
        page.get_by_text("Still unable to save.", exact=False).wait_for()
        with page.expect_download() as download:
            page.locator("#export").click()
        with ZipFile(download.value.path()) as archive:
            require(archive.testzip() is None, "Save ZIP failed CRC validation")
            require(
                all(
                    re.fullmatch(year + r"/base/save/[^/]+\.(sav|ssv|spv|tga)", n)
                    for n in archive.namelist()
                ),
                "Export included unrelated files",
            )
            require(
                hashlib.sha256(archive.read(slot)).hexdigest() == changed,
                "Download did not contain the newer in-memory save",
            )
        page.once("dialog", lambda dialog: dialog.dismiss())
        page.locator("#discard").click()
        require(
            guarded(page) and digest(worker) == changed, "Cancelled discard lost data"
        )
        worker.evaluate("() => { sync = realSync; }")
        page.locator("#retry-quit").click()
        page.locator("#choose").wait_for()

    with context.new_page() as page:
        worker = start(page)
        require(digest(worker) == changed, "Retry did not persist the new save")
        worker.evaluate("() => { sync = () => Promise.reject(Error('Test discard')); }")
        page.locator("#quit").click()
        page.locator("#recovery").wait_for()
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#discard").click()
        page.locator("#choose").wait_for()
    print(
        "  failed write · export · retry · cold restore · explicit discard", flush=True
    )


def invalid_media(browser, url):
    with tempfile.TemporaryDirectory() as tmp, browser.new_page() as page:
        folder = Path(tmp)
        (folder / "game.dll").write_bytes(b"unused")
        page.goto(url)
        if browser.browser_type.name == "chromium":
            drop(page, folder / "game.dll")
            page.get_by_text(
                "Drop a game folder or an Alice web ZIP.", exact=True
            ).wait_for()
            drop(page, folder, folder / "game.dll")
            page.get_by_text("one game folder", exact=False).wait_for()
        page.locator("#files").set_input_files(folder)
        page.get_by_text("containing pak0.pk3", exact=False).wait_for()
        require(page.locator("#play").is_hidden(), "Accepted an unrelated folder")
        # Ordinary ZIPs (including save exports) cannot be mounted as game data.
        archive = folder / "save.zip"
        with ZipFile(archive, "w") as output:
            output.writestr("2011/base/save/quicksave.sav", b"unused")
        page.locator("#archive").set_input_files(archive)
        page.get_by_text("original Alice web ZIP", exact=False).wait_for()
        require(page.locator("#play").is_hidden(), "Accepted a save ZIP")
        # Use synthetic paths for case collisions on case-insensitive hosts.
        selected = page.evaluate("""() => {
            const files = names => names.map(webkitRelativePath => ({webkitRelativePath}));
            const names = ['Alice/bin/base/PAK0.PK3', 'Alice/bin/base/game.dll',
                'Alice/bin/base/pak1_small.pk3', 'Alice/bin/base/PAK1_LARGE.PK3',
                'Alice/bin/base/INT/Main2.urc', 'Alice/bin/base/loc/FRA/Voice.pk3',
                'Alice/bin/base/music/1.mp3', 'Alice/bin/base/save/quicksave.sav', 'Alice/config.cfg'];
            const result = mediaFiles(files(names)).map(blob => blob.name);
            try { mediaFiles(files([...names, 'Alice/bin/base/pak0.pk3'])); }
            catch (error) { if (error.message.includes('same name')) return result; }
            throw Error('Accepted duplicate pack names');
        }""")
        require(
            selected
            == [
                "base/pak0.pk3",
                "base/pak1_large.pk3",
                "base/INT/main2.urc",
                "base/loc/FRA/voice.pk3",
            ],
            f"Unexpected files passed to the worker: {selected}",
        )
        (folder / "pak0.pk3").write_bytes(b"PK\x03\x04")
        select(page, url, folder)
        page.locator("#play").click()
        # Even a rejected pack loads all three Wasm images before validation.
        # Wait for the launcher to return, then report the actual error.
        page.locator("#choose:enabled").wait_for(timeout=STARTUP_MS)
        message = page.locator("#message").inner_text()
        require("Missing or unreadable base/pak2.pk3" in message, message)


def stream_startup(browser, url, folder, out):
    """Measure every media GET in a clean profile, including speculative reads."""
    with browser.new_context() as context:
        requests = []
        prefix = url + "media/"

        def observe(request):
            if request.url.startswith(prefix):
                requests.append(request.url.removeprefix(prefix))

        context.on("request", observe)
        with context.new_page() as page:
            select(page, url, folder)
            require(
                page.locator("#stream").is_hidden(),
                "Stream still offered after folder selection",
            )
            page.locator("#play").click()
            page.locator('#screen[data-mode="menu"]').wait_for(timeout=STARTUP_MS)
            page.locator("#quit").click()
            page.locator("#choose").wait_for()
        require(not requests, "A local installation requested remote game data")

        # The API client gets the index independently of the page for accounting.
        manifest = context.request.get(prefix + "manifest.json")
        sizes = dict(manifest.json()["chunks"])
        sizes["manifest.json"] = len(manifest.body())
        samples = {}

        def sample(message):
            match = re.match(r"NATIVE frame=(300|620) ", message.text)
            if match:
                samples[int(match[1])] = sum(sizes[key] for key in requests) / 2**20

        context.on("console", sample)
        rows, _ = replay(
            context,
            url,
            None,
            out / "first-play.log",
            (SCRIPTS / "title.txt").read_text(),
            710,
        )
        context.remove_listener("console", sample)
        require(
            rows["title"]["menu"] == "1" and rows["control"]["valid"] == "1",
            "Could not start a streamed game",
        )
        require(
            requests.count("manifest.json") == 1
            and 0 < samples[300] < 16
            and samples[300] < samples[620] < 48,
            f"Unexpected cold transfer in MiB: {samples}",
        )
        print(
            f"  downloaded · menu {samples[300]:.2f} MiB · control {samples[620]:.2f} MiB"
        )
        requests.clear()
        replay(context, url, None, out / "warm.log", "300 sample title\n", 302)
        require(
            requests == ["manifest.json"], f"Did not reuse cached menu: {requests[:5]}"
        )
        print(
            "  local override · no media requests · warm menu fetched only the manifest"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", choices=MEDIA)
    parser.add_argument(
        "--bundle", type=Path, help="local web ZIP or its extracted folder"
    )
    parser.add_argument(
        "--compact-movies",
        action="store_true",
        help="check every compact movie against retail frame counts",
    )
    parser.add_argument(
        "--stream-port", type=int, help="use local Wrangler instead of retail folders"
    )
    parser.add_argument(
        "--trace", action="store_true", help="log campaign file opens for streaming"
    )
    parser.add_argument(
        "--channel",
        default="chrome",
        help="Chromium channel or Playwright's firefox or webkit",
    )
    parser.add_argument(
        "--campaign",
        type=Path,
        nargs="?",
        const=ROOT / "build/campaign",
        metavar="DIR",
        help="replay a full easy journal from just campaign",
    )
    parser.add_argument("--site", type=Path, default=ROOT / "build/wasm/site")
    parser.add_argument("--out", type=Path, default=ROOT / "build/web-results")
    args = parser.parse_args()
    if args.compact_movies and (not args.bundle or args.campaign):
        parser.error("--compact-movies requires a compact --bundle without --campaign")
    if args.bundle:
        if args.edition == "disc-2000" or args.stream_port or args.trace:
            parser.error(
                "The local web bundle uses 2011 media and cannot stream or trace"
            )
        args.edition = "win-2011"
    if args.trace and not args.campaign:
        parser.error("--trace requires --campaign")
    if args.stream_port:
        if args.edition == "disc-2000" or args.trace:
            parser.error(
                "Streaming uses the 2011 edition and requires a local media trace"
            )
        args.edition = "win-2011"
    host = (
        nullcontext(f"http://127.0.0.1:{args.stream_port}/")
        if args.stream_port
        else serve(args.site)
    )
    with (
        host as url,
        sync_playwright() as pw,
        (
            getattr(pw, args.channel).launch()
            if args.channel in ("firefox", "webkit")
            else pw.chromium.launch(channel=args.channel)
        ) as browser,
    ):
        print(f"{args.channel} {browser.version}", flush=True)
        invalid_media(browser, url)
        allowed = {
            url,
            url + "replay.js",
            *(url + f.name for f in args.site.iterdir() if f.is_file()),
        }
        for edition, folder, out in editions(args):
            print(edition, flush=True)
            retail = folder
            if args.bundle:
                folder = args.bundle.resolve(strict=True)
            if args.stream_port:
                # Chromium reports nested worker requests to Playwright.
                if not args.campaign and browser.browser_type.name == "chromium":
                    stream_startup(browser, url, folder, out)
                folder = None
            year = edition.split("-")[1]
            with browser.new_context() as context:
                unexpected = []
                errors = []

                def check_request(request, failures=unexpected):
                    # WebKit reports local FileReaderSync reads as blob: GETs.
                    dest = request.url
                    if (
                        args.stream_port
                        and request.method == "GET"
                        and dest.startswith(url + "media/")
                    ):
                        return
                    if request.method != "GET" or (
                        dest not in allowed and not dest.startswith("blob:" + url)
                    ):
                        failures.append((request.method, dest))

                context.on("request", check_request)
                context.on("weberror", lambda e, dest=errors: dest.append(str(e.error)))
                if args.compact_movies:
                    compact_movies(context, url, folder, retail, out)
                elif args.campaign:
                    campaign(
                        context, url, folder, edition, out, args.campaign, args.trace
                    )
                else:
                    playback(
                        context, url, folder, year, out, retail if args.bundle else None
                    )
                    mouse = launch(context, url, folder, year, out, bool(args.bundle))
                    if folder:
                        storage_recovery(context, url, folder, year, out)
                    if year == "2011" and folder and not args.bundle:
                        languages(context, url, folder, out)
                require(not unexpected, f"Unexpected requests: {unexpected[:5]}")
                require(not errors, str(errors))
                if not args.campaign and not args.compact_movies:
                    print(
                        f"PASS {edition} · replay, sound, saves, {mouse}, live input and quit",
                        flush=True,
                    )


if __name__ == "__main__":
    main()
