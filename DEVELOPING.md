# Developing Alice

For the [Mac app, game data and controls](README.md#play-on-macos), see the README. Run the commands below from the repository root.

- [Build and run the port](#build-and-run-the-port), [build for WebAssembly](#webassembly) or [package a release](#package-a-release).
- [Prepare private references](#prepare-private-references) for the retail checks.
- [Test the port](#test-the-port), [replay the campaign](#campaign-verification) or [check individual features](#feature-checks).

The reconstructed source has an [unresolved provenance question](PROVENANCE.md). Patches include context and removed lines from the pinned reconstruction. Keep complete upstream files and generated content out of commits while that review is open.

## Build and run the port

Follow the [Mac setup instructions](README.md#build-the-mac-app) through `just setup`. The incremental build can skip librsvg. Setup fetches the [pinned reconstruction](tools/workspace.py).

### Developer launch

For an incremental build, install SDL 3.4 or newer and SDL3_mixer 3.2 or newer. Use your own [game installation](README.md#game-data-and-saves). For 2011, point `--data` at `bin`.

```sh
just port
build/port/alice --data "/path/to/Alice"
```

If you have the [local reference directories](#prepare-private-references), these shortcuts start the village on the 2011 and 2000 editions respectively.

```sh
just play +map gvillage
just play2000 +map gvillage
```

Omit `+map gvillage` for the normal startup. The SDL3 host loads the native modules beside the executable. It uses the media as a read-only search path. The two play shortcuts put configuration, navigation caches and saves under `build/user/2011` or `build/user/2000`. Keep those profiles if you remove build outputs. The executable also accepts explicit `--data` and `--profile` directories before any engine commands. Run `build/port/alice --help` for the window and capture options.

For a layout check without starting the game, use `build/port/alice --check-data --data DIR`. The launcher checks the required packs and menu files. Use `just verify` for full reference hashes.

### What the port builds

`just port` builds and tests both modules with the host. [The port stager](tools/stage_port.py) exports the pinned source to a temporary directory and applies the [source overlays](overlays/README.md) to produce `build/port/source`. It omits an unused splash routine that embeds art from the Windows executable. In-game loading screens read the mounted media. The two shared libraries retain separate globals. A native C host loads both twice and verifies the API tables, callbacks and shared entity size.

## WebAssembly

Cloudflare Pages builds [alice.banteg.xyz](https://alice.banteg.xyz/) from `main` in the `alice` project. The GitHub integration runs [`bash tools/pages.sh`](tools/pages.sh) and publishes only `build/pages`. Set `SKIP_DEPENDENCY_INSTALL=true` in production so Pages skips `pip install .` and lets the script install its own build tools. Preview deployments are disabled. Keep the [published file list](tools/web_assets.sh) in sync with [Web.cmake](native/cmake/Web.cmake). The cloud build needs no retail files.

The [`alice-site` Worker](deploy/site.js) serves the production Pages origin on the custom domain. It forwards only GET and HEAD requests, without cookies or query strings. Changes to the player deploy automatically. Only changes to the domain or forwarding code need `wrangler deploy --config deploy/wrangler.toml` from the repository root.

Run `just setup` once, then `just web` with Emscripten on your path. This target uses CMake, Ninja and the same pinned SDL3 and SDL3_mixer sources as the packaged app. It builds without a game installation. To reuse downloaded archives, point `ALICE_SDL_ARCHIVES` at a directory containing `SDL3-3.4.18.tar.gz` and `SDL3_mixer-3.2.4.tar.gz`. The [web codecs](native/cmake/Stream.cmake) are pinned by SHA-256. To reuse those archives, set `ALICE_CODEC_ARCHIVES` to the directory containing `libwebp-1.6.0.tar.gz`, `opus-1.6.1.tar.gz`, `libogg-1.3.6.tar.gz`, `opusfile-0.12.tar.gz` and `libaom-3.15.2.tar.gz`. See [local web bundles](deploy/STREAMING.md#local-web-bundle) to package a private copy.

`just web-serve` builds the player and serves only `build/wasm/site` on loopback. See [Play in a browser](README.md#play-in-a-browser) for the folder picker and controls. To change the port, use `just web-serve 8081`. IndexedDB belongs to the origin, so changing the port also changes which saves the browser sees.

- The [worker](native/web/site/worker.js) mounts the selected files read-only with WORKERFS. A 16 MiB page cache handles short reads and seeks in the PK3 archives. Only profiles use IDBFS. A Web Lock keeps two tabs from overwriting each other's saves.
- A failed final sync keeps the worker and its lock alive. Retry uses the same memory filesystem. [Save export](native/web/site/saves.js) packages only the active edition’s visible slot files. The local browser check blocks writes in an isolated worker, checks the ZIP and compares the in-memory save with a fresh load after retry.
- The [build](native/cmake/Web.cmake) uses [standard Wasm exception handling](https://emscripten.org/docs/tools_reference/settings_reference.html#wasm-legacy-exceptions) and keeps the game and client in separate modules. Emscripten keeps them resident across level changes. The [loader](native/web/modules.c) runs their destructors, restores the relocated data and zero-initialized storage, then reruns constructors on the next load. [Image sizes](tools/wasm_images.py) come from the linked modules.
- The [WebGL 2 adapter](native/web/gl.c) draws the engine's fixed-function primitives on an OffscreenCanvas. The page handles pointer lock, standard gamepads, fullscreen and Web Audio. The worker advances one frame per animation callback. Desktop frame pacing, hardware gamma, MSAA, SSAA and gyro controls are unavailable here.

For the separate R2 Worker, see [Private streaming](deploy/STREAMING.md). It uses the same static build with an optional English media source. The public Pages build, the normal loopback server and every local folder session work independently of R2.

### Browser checks

With [both reference sets](#prepare-private-references) and desktop Chrome installed, run `just web-check`. Use `--edition disc-2000` or `--edition win-2011` to check just one. The [Playwright runner](tools/web_test.py) serves the build on a temporary loopback port and writes logs, captures and test saves to `build/web-results/<edition>`. It uses disposable browser profiles. The [replay worker](tests/web/replay.js) is only served during tests.

The checks cover the opening movie, sound, walking, jumping, the first level transition and reopening its automatic save in a fresh worker. They also exercise the real launcher, quicksave and quickload, mouse input, a simulated standard gamepad, exclusion of a second writer and clean shutdown. The 2011 pass includes German, French and Spanish. Each run reports whether the browser granted pointer lock or the player handled movement inside the window.

To check other engines, install Playwright's browsers and select a channel.

```sh
uv run --frozen --with playwright==1.66.0 playwright install firefox webkit
just web-check --channel firefox
just web-check --channel webkit
```

The tested setup used Emscripten 6.0.13 on Apple silicon with Chrome 158, Playwright Firefox 162 and Playwright WebKit 27.2. Headless WebKit denied pointer lock and exercised the in-window mouse controls.

For the full route, first run [`just campaign`](#campaign-verification) to generate the native easy journals. Then run `just web-check --campaign`, optionally followed by a different reference directory. This replays the same controls at 640 × 480 and 50 ms per tick. It compares the player snapshots, level changes, automatic saves, movies and sound counts with the native run. It also captures the ending, credits and main menu and reopens the last checkpoint in a new worker.

An actor turning exactly halfway around can choose a different direction if the heading rounds to the adjacent float. That changes the sequence of random draws later in the game. The [browser game module](native/web/angles.h) uses a polynomial fitted to the float rounding boundaries observed with `atan2f` on Apple silicon. The fit reduces the inputs to the first octant, approximates the angle there and restores the quadrant in double precision. [Native test cases](native/web/angles_test.c) cover turns that affected the recorded route.

## Prepare private references

The [media manifest](tests/fixtures/media.json) pins file sizes and SHA-256 hashes for both test installations. Use these directory names for existing extracted inputs, or place the archives in `.local/downloads/` using the filenames below. The importer stages and verifies each set before publishing it to the reference directory. Existing sets are checked in place. A mismatch stops the import.

| Reference root under `.local/refs/` | Archive inputs |
|---|---|
| `disc-2000` | [alice_disc1.iso](https://archive.org/details/alice_disc1) and [alice_disc2.zip](https://archive.org/details/americanmcgeesaliceusa) from the US Disc 2 entry |
| `win-2011` | [Alice1_2011_vanilla.7z](https://archive.org/details/alice_202106) |

```sh
# Import cached archives only, using 7z or 7zz.
uv run --frozen tools/references.py prepare

# Alternatively, also retrieve missing archives from Internet Archive.
just references
just verify
```

The importer extracts both 2000 texture packs and the English data into `disc-2000/base`. It keeps the complete 2011 `win-2011/bin/base` tree, including loose language files. It runs no game installers.

## Package a release

### Relocatable release

Run `just standalone` to build a release under `build/install`. Copy the whole directory and launch `bin/alice --data "/path/to/Alice"`. Keep both native modules beside the executable. The build links the pinned SDL 3.4.18 and SDL3_mixer 3.2.4 archives statically and includes their licenses. No Homebrew runtime, retail files or Windows code are needed in the install. The player supplies the game data separately.

For an offline build set `ALICE_SDL_ARCHIVES` to a directory containing `SDL3-3.4.18.tar.gz` and `SDL3_mixer-3.2.4.tar.gz` from their GitHub releases. [CMake](native/cmake/Dependencies.cmake) checks both SHA-256 digests. The normal `just port` developer build still uses system SDL packages.

`just relocate` checks the file list and, on macOS, the linked libraries. It copies the install into a temporary path containing a space and runs both retail gameplay sessions from outside the project.

### Build the Mac app

Install librsvg and run `just app`. The [packager](tools/package_app.py) creates a movable `build/Alice.app` and `build/Alice-macOS.zip` with the native executable, two modules under `Contents/Frameworks`, two SDL licenses, icon, metadata and an ad-hoc signature. The default deployment target is macOS 12. Set `MACOSX_DEPLOYMENT_TARGET` to override it.

Run `just app-check` with both local data sets to extract the zip to a temporary path containing spaces and Unicode. It checks the exact file list, native library dependencies, exported callbacks, application identity and signature. It then plays both editions through the first level change, tests saving, reloading and profile switching, and verifies the bundle again after play.

### Cross-build Windows x64 from macOS

Install LLVM and LLD 22, MinGW-w64 and Ninja. Use Clang for the recovered C++ sources. On this Mac the Homebrew setup is

```sh
export PATH="$(brew --prefix llvm@22)/bin:$(brew --prefix lld@22)/bin:$PATH"
export MINGW_ROOT="$(brew --prefix mingw-w64)/toolchain-x86_64"
just win64
```

This uses the same staging, engine, modules and SDL releases as the Mac install. [The toolchain](native/cmake/mingw-clang.cmake) selects the MinGW C++ runtime and static thread support. The [audit](tools/verify_install.py) checks the x64 file format, system imports and both exported entry points under `build/windows/bin`. Windows gameplay has not been tested.

## Test the port

Run `just test` after setup with the SDL development libraries installed. It builds the automation client and runs CTest and Python tests without retail media. The [movement test](native/port/movement_test.c) exercises the port’s staged movement and math code against simulated collision and water queries. The random stream and weighted sound tests use [reference values](PROVENANCE.md) captured from the original releases.

The [projected marks test](native/port/marks_test.c) measures the area covered by a shadow across a slope and a curved grid. It also moves and rotates a marked door and checks hidden brushes and demo playback. To run it on its own after the build, use `ctest --test-dir build/automation -R projected_marks --output-on-failure`. The [projection](overlays/port/43-mark-projection.patch) and [moving brush](overlays/port/44-mover-marks.patch) fixes adapt [Wemino’s Alice1-decomp](https://github.com/Wemino/Alice1-decomp/tree/5c717079dd1ddfade5ca832923a73ffb7ceb8973).

### Play and save checks

`just village` starts two fresh processes in hidden OpenGL windows and checks for a running server, a connected client, a live player and advancing snapshots on the requested map. It saves the log and last rendered frame to `build/evidence/<edition>/`. Use `just village --all` to exercise all 36 maps on both data sets. These runs disable sound and advance simulation at 33 ms per frame. A pass demonstrates level entry, not a playthrough.

`just profiles` selects the 2011 installation, the 2000 disc folder, then 2011 again. It checks the two quicksave slots and settings in one disposable user directory. Each relaunch omits `--data` and has to find the correct map and continue from the save.

Run `just save-dates` to exercise F4 quicksave and F1 quickload, click Save and Load and verify six timestamps spanning 1970 to 2106, including two slots saved in the same second.

`just map-grid` checks all 36 levels with both retail data sets in the signed Mac app and a Debug build with AddressSanitizer. On this Mac the first sanitizer configure uses Homebrew LLVM 22 for `CC` and `CXX`. Each combination uses three fresh processes per build, one for a clean launch, one to save and one to restore. The launch clock advances by 33 ms per frame so the game gets the same random seed on fast and slow starts.

The [comparison](tools/map_grid.py) checks the saved player fields against the fresh load, every release snapshot against the corresponding Debug frame, the audio reports and all three final PNGs on the same GPU. It reads the [36-map list](tests/fixtures/maps.txt) and checks the current run under `build/`.

Run `just save-state` to quicksave during an attack in the village courtyard on each edition. The test checks the archived animation, player state, passable brush triggers and a scripted light in a fresh process. It repeats the load after removing the light styles to reproduce the older server save layout. New `.ssv` files append the 32 length-prefixed styles after the portal data. The [entity](overlays/port/37-restore-entities.patch) and [lighting](overlays/port/38-light-styles.patch) fixes adapt changes from Wemino’s Alice1-decomp.

Level saves buffer the small writes and backward seeks used to fill in each object's size, then write the finished `.sav` on close. `just save-io` measures direct and buffered writes separately. A third run mirrors each call to a temporary file and checks the file on disk before a fresh process loads it. All three independent processes must produce identical level archives. To compare builds too, add `--reference-binary build/automation-asan/alice` after building the sanitizer target. The timings cover the archive writer, excluding thumbnail capture. Logs stay in `build/save-io`.

[Slot recovery](native/port/save_slot.c) stages the level, server header, thumbnail and optional player file under `save/.alice`. A rollback record identifies the old files until the replacement is complete. The previous files remain there with a `.bak` suffix until the next replacement or deletion. Only one process should use a given profile at a time. The `save_recovery` CTest exercises every move boundary for three slot layouts. `just save-io` also makes the old header read-only, checks that the original files survive a failed F4, reloads the old map and retries the overwrite in a fresh process.

The same test walks Alice backwards off the ledge in `grounds1` and presses F4 when the fatal fall starts. Her movement state changes to `PM_DEAD` while her health still reads 100. The test compares all quicksave files, reopens the original slot in a fresh process and saves again on the way down from a normal jump.

`just session` exercises both English data sets with a disposable profile and an offline stereo mix. The [title replay](tests/port/title.txt) clicks through New Game and medium difficulty, starts the opening movie and walks in the village. The [control replay](tests/port/session.txt) jumps, looks, walks, pauses and saves with F4. It moves away and reloads with F1 twice. A new process opens the save and continues. The checks compare map, position, view angles, difficulty and health. The logs, final frames and WAV files stay in `build/sessions/<edition>`. Use `--edition disc-2000` or `--edition win-2011` for one installation.

The longer `just session --scene campaign` check is included in `just session`. It [plays from New Game through the village exit](tests/port/village-exit.txt) with keyboard and mouse input. It sets mouse sensitivity and yaw, skips some scenes with Escape, and never issues a map, save or gameplay console command during the traversal. A new process opens the automatic Pandemonium save, recovers its persistent data and walks again. Both retail editions carried 58 health, 100 mana and the same inventory across the exit.

The server saves while Alice is moving. Time, health, mana, position, velocity and view angles matched immediately across serialization. At the same later simulation time the two resting positions were 0.202 units apart. The test checks this separately with a 0.25-unit bound. The stationary village quickload check retains its 0.01 tolerance.

### Replay scripts

To replay a file yourself, use `--frames N --step 50 --script path.txt`. Each non-comment line gives the frame (starting at 1), action and argument. Frames must be in order. Use `down W`, `up W`, `move dx dy`, `press 1`, `release 1` or `wheel -1` for SDL events. Wheel amounts can include fractions and multiple steps. Append `flipped` to simulate an inverted SDL direction. Use `sample label` to log the resulting snapshot, `capture path.png` for the next rendered frame or `cmd text` for an engine console command. During a scripted run, the window ignores live keyboard, mouse and gamepad input. You can still resize or close it. The optional step advances both input timestamps and the movie clock by a fixed number of milliseconds. Normal play uses real time.

Gamepad journals start with `pad attach`. Send buttons as `pad a 1` and `pad a 0`, and axes as signed values between −32768 and 32767. Center sticks with zero. Release a trigger with `pad righttrigger -32768`. A zero trigger value is half pressed. Use `pad detach` to disconnect during playback. The virtual device stays local to the game process.

### AddressSanitizer

For AddressSanitizer, run the following on the first configure. The module test intermittently crashed inside the Apple sanitizer when reopening a dynamic library, even without game data. Upstream LLVM 22 passed the same test and both retail sessions with instrumentation enabled.

```sh
llvm="$(brew --prefix llvm@22)/bin"
CC="$llvm/clang" CXX="$llvm/clang++" just sanitize
```

### Campaign verification

The original [Easy and Nightmare runs](README.md#credits-and-sources) follow the same [39 visits to 36 maps](tests/port/campaign.tsv), including three returns through different entrances. The recordings carry network snapshots. They give us the route and spawn positions, while live gameplay needs its own inputs.

| Command | What it verifies |
|---|---|
| `just campaign-reference` | Checks all 105 [original recordings](#recordings) against the native client and compares both routes with the fixture. Requires the two local ZIPs and 2000 media. |
| `just campaign --difficulty easy` | Plays from New Game through all 38 exits, [the mirror rooms](tests/port/easy/keep-exit.txt), [both Queens](tests/port/easy/qlair-ending.txt), the entire ending movie and credits, then returns to the main menu. |
| `just campaign --difficulty medium` | Plays New Game on medium through the village, [Pandemonium](tests/port/pandemonium-exit.txt) and the [splitting room](tests/port/fortress1-exit.txt) to `fortress2`. Uses keyboard and mouse events, including Escape to skip some scenes. |
| `just campaign --controller --restore` | Plays the same three exits on medium with an SDL gamepad, checks the key and ship sequence, then reopens all four saves. Results go under `input/controller/`. |

The easy route finished on both editions with keyboard and mouse events, including Escape for some earlier scenes. It takes 125,192 fixed 50 ms ticks and uses no console commands, reloads or assisted exits. The [ending checks](tools/campaign_ending.py) follow the attached Queen as she moves, verify combat damage and the second Queen’s scripted death, and require all 1,952 movie frames before the credits. The final Escape returns to the main menu.

The Easy journal predates the [Will fix](#will-recovery) and the [game data corrections](README.md#game-data-corrections). Its native, packaged and browser runners use `+set g_will20fps 1 +set com_retailData 1` to reproduce the original 0.3 Will per second, scripts and scene timings. A faster refill changes when Alice switches toys in `skool2`. Keeping the Cat on screen longer in `hatter1` changes the random sequence used by enemies. In `keep` the journal hits two portraits during the same attempt, using the first hit for the return trip and the second for the win. Both switches last for one session. The two Medium routes use the player defaults.

`just campaign` plays the two keyboard and mouse routes on both editions using disposable profiles. Add `--restore` to reopen every automatic save in a fresh process, or `--edition disc-2000` or `--edition win-2011` to select one edition. The easy run writes 40 saves including the opening village and the checkpoint between the Queens. Each run leaves a log, a replay script and a verified visit table under `build/campaign/<edition>/` in `input/` (medium), `input/easy/` or `input/controller/`. The [test driver](#campaign-driver) is built separately from the app.

To check the signed Mac build, run `just campaign --difficulty easy` followed by `just campaign-app --restore`. Generate the journal with the same source revision as the app. The app plays it without the test hooks. After the checks pass, the runner discards the campaign WAV. Pass `--keep-audio` to retain it. Failed replays leave the mix in the output directory for inspection. Both editions matched 11,670 sampled states, all save events and the mixer counts. All 40 saves on each edition reopened in fresh app processes.

### Will recovery

The original game awarded Will for every input command in one 50 ms window each second. At the [85 fps reference rate](https://github.com/Wemino/Alice1-decomp/commit/6250f915ebc529c74c99097c994d16ad24f258e7), that averages 4.25 commands. The [simulation](native/port/will.h) now awards that amount once per whole second. Easy gains 1.275 up to the player's maximum. Medium gains 0.425 up to 10. Hard and Nightmare have no passive recovery. Changing the rendering cap has no effect.

An [Easy player walkthrough](https://www.gameboomers.com/wtcheats/pcAa/AmMcGAlice.htm) reports about 90 seconds from empty to full. The default takes 79 pulses. After `just campaign-reference`, run `uv run --frozen tools/recording_will.py` to estimate recovery in the original [recordings](#recordings). Their integer meters gained 421 points in 314 seconds on Easy and zero in 733 seconds on Nightmare. The script excludes cutscenes, deaths, nearly full meters, visible spending, large jumps and sample gaps. It drops the first and last second of each stretch and requires at least five seconds left. The recordings cannot distinguish every simultaneous gain and cost. They contain no Medium run.

### Recordings

Use the [SDA run page](https://speeddemosarchive.com/AmericanMcGeesAlice.html) for context. Save the [easy demos](https://archive.org/download/AmericanMcgeesAlice_easy_4235/AmericanMcGeesAlice_easy_4235_Demos.zip) and [nightmare demos](https://archive.org/download/AmericanMcgeesAlice_nightmare_4752/AmericanMcGeesAlice_nightmare_4752_Demos.zip) as `.local/recordings/easy.zip` and `.local/recordings/nightmare.zip`. Leave them zipped. The native tests verify both archive hashes before use.

- `just recordings easy1 nightmare42` plays two samples. Omit the names to play all 105. The default media is `disc-2000`. Use `--edition win-2011` to check the other installation. The [independent reader](tools/recordings.py) compares the ordered map changes, message numbers and snapshot headers with the client's log.
- `just campaign-reference` also logs the decoded player trajectory and [checks both routes](tools/campaign_route.py) against [campaign.tsv](tests/port/campaign.tsv). The final column identifies the exit **from the previous visit**, by BSP model or map script. The library handoff uses `Book_Ingredients_Exit` in the school cinematic script. The additional BSP trigger `*35` points to the same destination, but live input reaches the script. Recheck existing logs with `uv run --frozen tools/campaign_route.py build/trails/disc-2000`.

In these two segmented recordings, New Game begins with a snapshot at 1300 ms. A map change within a file has a new gamestate whose first snapshot is at 1000 ms. The checker skips other file starts and reloads, verifies the preceding map and matches every destination, spawn suffix and arrival position in order. This timing rule is specific to the pinned runs. The client accepts 114,635 snapshots. Their headers provide an independent check of sequence and timing. The native client supplies the decoded player positions.

### Campaign driver

`just automation` stages a separate build under `build/automation` with `ALICE_AUTOMATION=ON`. The [hooks](overlays/automation) report accepted movement, script map events, requested and committed exits, and player state during demo playback. The ordinary app omits these hooks and the `--drive` interface. Staging checks that every source anchor occurs exactly once.

For a live test, run this from the checkout after building. The [controller](tools/control.py) drives a hidden process on a fixed 50 ms clock with offline audio. A call to `step` applies all listed events at the start of the next frame and waits for the requested number of ticks. Held keys stay down until released.

```sh
PYTHONPATH=tools uv run --frozen python - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from control import drive

with TemporaryDirectory() as profile:
    with drive("disc-2000", Path(profile), Path("build/walk")) as game:
        game.replay(Path("tests/port/title.txt"))
        game.until(lambda state: state["cinematic"] == "0", 100)
        game.step(5, "down W")
        print(game.step(1, "up W", "sample walked"))
PY
```

The driver requires `--hidden`, an explicit profile, a frame limit and a fixed step. It accepts SDL actions, `sample` and `capture` followed by `step N`, or `stop` between batches. It rejects console commands. The journal in `input.txt` can be replayed with the ordinary app's `--script` at 640 × 480 with the same tick, offline audio, `+set sensitivity 5 +set m_yaw 0.02` and a fresh profile. Scale only the initial menu moves by height / 480 when testing a wider display at a different height.

To inspect moving platforms, pickups and character animation, call `game.step(1, "sample models")`. Read `game.models` by entity number for that tick. Each entry records the client snapshot's model name, parent, network origin and angles, animation and pose. Attached models can have parent-relative coordinates. For a matching attachment in a live local game, `world` also records the server’s collision origin. This field is absent during demo playback. The next tick clears the sample. The ordinary app ignores the marker.

When rehearsing a long route, pass `draw_every=60` to `drive`. This submits every 60th frame to OpenGL and always draws requested captures. Input, simulation, sound and scene assembly still run every tick. The option is exclusive to the hidden automation driver. Normal campaign runs draw every frame. Save thumbnails between draws can show an earlier frame.

## Feature checks

The checks below that use both retail editions accept `--edition disc-2000` or `--edition win-2011` where listed by `--help`. For example, `just mouse --edition disc-2000 --out build/mouse-check` writes logs and frames under `build/mouse-check/disc-2000/` and removes its temporary profiles.

### Startup, languages and settings

`just startup` checks the logos, skipping, the 2000 fallback, four languages and the centered artwork on 4:3 and ultrawide displays.

`just localization` plays through the title screens, compares menus and dialogue against the original archives and tests pack priority.

`just dialogue` times the Cat's disappearance in the mirror room and the pauses between the Queen's lines against the selected WAV files. It checks the seven missing English timings, the four Spanish Caterpillar timings, replacement packs and the original English behavior with `+set com_retailData 1`. The repairs in [retail.c](native/port/retail.c) match the active path, size and CRC after pack selection. The German script and its first line must match together. The test also reopens a German save with the original compiled script in a new process.

`just knight` starts the knight sequence in `wchess1` and steers into the real arrow triggers with keyboard and mouse input. It compares the path to [the board nodes](tools/chess_course.py) and checks health, return of control, the full solution, a same-size replacement script and saves reopened in new processes. A level save keeps its compiled script. The fixes apply when the level is first loaded from the game files.

`just scene-exits` compares the original and corrected scripts on both editions. It runs the three Garden bridge scenes and the ice break with `testthread`, then checks the Cat, music volume and exit wall. It plays and skips the Fortress arrival and the Funhouse finale, including the German Fortress script when installed. Compare the two `skip/floor.png` captures in `build/scene-exits/<edition>/{retail,fixed}/`.

`just keep` adds test functions to a temporary copy of the Keep map driver. They position Alice at each entrance and activate the portrait triggers. The test checks all six wrong answers, two hits on the same tick in both orders, the three correct answers, a retry after turning the mirror and a walk through the Heart door. Compare the Club room captures in `build/keep/<edition>/{retail,fixed}/solution/club.png`.

Run `just settings` to exercise the [Advanced and Gamepad pages](README.md#advanced-and-gamepad-settings) with the pointer and D-pad, check that play stays paused and verify the saved values in a fresh process. It tests 17 controls on the 2000 disc, checks that the missing title option stays inactive, and tests all 18 in each of the four 2011 languages.

`just letterbox` compares New Game with cinematic letterboxing enabled and disabled at 4:3 and 16:9.

### Console and mouse

`just console` checks the keyboard and SDL text path on both editions, including key repeat, closing with a reassigned key, movement after closing, saved reassignment of F2 and the disabled setting.

`just mouse` checks [mouse input and focus changes](README.md#mouse-and-focus) with virtual input on both editions.

### Controllers

`just gyro` checks stationary bias, deliberate rotation, sensor loss, hotplug, persistence, opt-out and reset with virtual controllers.

Run `just controller` for both editions. The separate automation build connects a virtual SDL gamepad, starts New Game, jumps, walks, turns, aims with gyro samples, pauses, saves, reloads, disconnects with controls held and reconnects. The next replay assigns a D-pad shortcut, remaps a shoulder button and unbinds the other one. A fresh launch checks all three settings and uses the custom jump binding. These tests exercise SDL and the game without a physical pad. `just controller-prompts` compares the same menu and gameplay frames with prompts enabled and disabled at 4:3 and 16:9.

The [gamepad route](tests/port/controller-village.txt) also plays the village on medium from a fresh profile. It uses both sticks, the right trigger and the jump button, crosses the gap and holds the left stick through the transition into Pandemonium. A second process reopens the automatic save and continues with a newly connected pad.

Run `just campaign --controller --restore` to keep playing with the same pad through [Pandemonium](tests/port/controller-pandemonium.txt) and [the splitting room](tests/port/controller-fortress1.txt). The route starts with the default stick settings, picks up the gnome key, boards the airship and reaches Fortress 2. Follow it with `just campaign-app --controller --restore` to replay that journal in the signed app. Both checks use a virtual SDL device. Physical controller feel and motion-sensor accuracy still need a hands-on check.

### Widescreen and fullscreen

Hidden runs stay off screen. Hidden captures use the requested pixel size and tests disable the swap interval.

`just fullscreen-check` is a visible test. It starts in a window, toggles fullscreen over New Game, clicks the same menu item after the resize, returns to a window, then enters fullscreen while walking. It also exercises Cancel and Apply in the original Video menu, checks that play stays paused throughout and reopens preset and custom window sizes after a restart.

`just fullscreen-controller` [toggles fullscreen](README.md#widescreen) through Settings → Video on the actual desktop with a virtual pad and a temporary profile. It also cancels a change, relaunches in fullscreen, switches back to a window and walks after each transition. Add `--dpad` to navigate without moving the pointer, or `--antialias` to check the render targets at each size. The fullscreen tests briefly switch macOS Spaces.

Run `just fullscreen-app --dpad --antialias` to check the signed app. It compares the visible Fullscreen check mark before and after each toggle, including after Cancel. The 2000 disc lacks the remaster's focus texture, so the port tints the check mark and slider thumb instead. Use `--gamepad` for the analog pointer or omit both input flags to test keyboard and mouse.

The frame limiter sleeps on a monotonic clock and carries fractional frame time forward. `just pacing` checks the 85 fps and 30 fps caps, uncapped play and fixed-time replays.

The [simulation clock](native/port/frame_clock.h) carries fractional milliseconds during scripted slow motion. A speed change or fixed step starts a new interval. The engine keeps its one-millisecond minimum step. `just test` checks all three retail slowdown factors at ten frame steps. `just scenes` also quickloads and changes maps during slow motion and checks that both restore normal speed.

The pause button slides into place in half a second at every window size. Alice blinks on the original 20 Hz clock in Settings. `just menu-timing` checks both animations at 20 and 50 frames per second using the original menu files. It also chooses a difficulty during the fade and checks that the menu clears before the opening movie.

With ImageMagick installed, `just widescreen` plays the opening on both editions and compares real frames against 4:3 at the same height. It checks 16:10, 16:9, 21:9 and 1366 × 768, including menu clicks, the movie, a scripted camera, gameplay, both vials, a quicksave and the pause menu. Inspect `build/widescreen/<edition>/<size>/` for the captures.

### Camera and fog

The [camera overlay](overlays/port/39-camera-occlusion.patch) checks the raised pivot above the player and traces the smoothed third-person view against walls and moving brushes. The [far fog overlay](overlays/port/40-farplane-fog.patch) adds a texture pass for geometry that crosses the fog limit on hardware with multitexturing. These adapt Wemino’s [camera corrections](https://github.com/Wemino/Alice1-decomp/commit/60f1eb2405c163f42796da61e334dcd9343baf8d) and [fog cutoff](https://github.com/Wemino/Alice1-decomp/commit/a53718f2a2645ff2e06134dc250c188f4c69b85b).

With ImageMagick installed, run `just visibility`. The test turns the camera near a wall in the village, checks for a correction against the world and compares the same frame with and without the extra fog pass. It uses magenta fog to count fully obscured pixels and repeats the scene with multitexturing disabled. See `build/visibility/<edition>/` for all three frames.

### Textures and rendering

The [curve overlay](overlays/port/52-stitch.patch) groups grids by brush model and level of detail before the engine synchronizes distance thresholds. When one grid lacks a point on a shared edge, [the splitter](native/port/stitch.inc) checks both ends of the new row or column for neighboring midpoints. It interpolates texture coordinates, vertex colors and lightmap coordinates on the receiving surface, then rebuilds normals and bounds. The collision mesh stays unchanged. This adapts [Wemino’s patch stitching](https://github.com/Wemino/Alice1-decomp/commit/464124e147842e7b027801b37ab9f2651e14c7ca).

`just test` includes `patch_seams`. It covers both edge directions on all four sides, two neighbors sharing a split, repeated application, group boundaries and the size limit. Compare `+set r_stitchCurves 0` and `1` on `potears1`, facing the underside of the mushroom near `(-2186, -2842, 923)`.

For flat surfaces, [face welding](native/port/face_seams.inc) uses the per-model scope and 0.2-unit tolerance of [Wemino’s renderer](https://github.com/Wemino/Alice1-decomp/blob/5c717079dd1ddfade5ca832923a73ffb7ceb8973/src/renderer/tr_bsp.c#L1257-L1299). It requires two matching endpoints and checks that joining them leaves each affected face with area and preserves the winding of its remaining triangles. `patch_seams` tests single-corner contacts, opposite normals, a narrow connector, fold prevention and preservation of texture samples. Compare `+set r_weldFaces 0` and `1` near `(-6296, 4384, 4224)` in `centipede2`.

The [pack index](native/port/remaster.inc) supports both names for each renamed [character texture](README.md#character-textures) and respects higher-priority mods. It never rewrites a pack. `just remaster` reads each texture through the game and checks its size and CRC against the local archives. It also checks a corrected archive, a custom pack, long filenames and both original-art configurations.

The renderer [samples nearby light](native/port/lighting.h) when a model lies in an entirely black grid cell. It preserves the model's world position for dynamic lights and switches to per-vertex shading only for lights within range. `just rendering` compares the light at the dice pickup in `centipede1` with an independent search of both retail maps and exercises near and distant lights in `grounds1`.

`just gamma` uses ImageMagick to compare the rendered pixels with the expected curve and checks the retail slider and saved preference.

`just antialias` checks edge coverage, clipping, depth, stencil, screenshots, save thumbnails and fallback with GL extensions disabled. `just fullscreen-check --antialias` exercises both filters across desktop and windowed sizes using a temporary profile.

`just rendering` checks the active filters and the original settings on both editions.

### Particle timing

The [client overlay](overlays/port/41-effect-time.patch) adapts the growth calculation from [Alice1-decomp](https://github.com/Wemino/Alice1-decomp/commit/b14a1ea15092a832cfbc5bc2ac4aa431cedfc85c). A particle starts at its authored size adjusted for its age at spawn. Later frames multiply that size by `exp(rate × elapsed seconds)`. The [effect_time test](native/port/effect_time_test.c) in `just port` checks one second of growth and shrinkage at seven frame rates from 20 to 240 fps.

The port keeps the original emission schedule, physics stepping and lifetime selection. In a trial with broader changes, the easy input replay first differed in player position at tick 15,291 on `skool2` and missed the exit on both editions. Recheck the complete route before changing those together.

### Moving platforms and cinematic cameras

The three sinking platforms in `tower2` stop at their 64-unit limit and move at most four units per physics step. An animated camera follows Alice’s origin tag even if all eight prop slots are occupied. `just scenes` tests both editions with a separate automation build. It places Alice on each platform, checks every step and verifies that all three switches lift the water by 256 units in five seconds each. It also compares two copies of the camera as she moves, one attached normally and one without a free slot.

### Audio and movies

The [spatial audio test](native/port/audio_test.inc) in `just test` mixes a generated tone without opening a device. It checks left, center and right at eight headings with pitch and roll, through both the effects and dialogue paths. It also exercises turning past a fixed emitter, clearing an obstruction, changing volume while paused, restoring sound after a mute or fade, and retiring shared or inaudible loops.

`just movies` plays each studio logo, the opening and the ending to completion in both editions. It counts frames in the retail RoQ files independently and checks the decoder count, elapsed ticks, a captured picture and soundtrack startup. Use `just movies --step 17` for a 17 ms clock instead of the default 50 ms.

The mixer keeps 16-bit effects at their source precision by default. `+set s_loadas8bit 1` enables the original conversion. Jump requests during scripted scenes are ignored. `just controller` checks both sample formats and listens for the jump effect before and after the first conversation.

Both editions use the [2000 demo’s weighted sound selection](PROVENANCE.md). The medium keyboard campaign checks that both card impact variants reach the mixer. The sound checks also play the opening with `s_initsound 0` and require a rendered movie without audio errors.

`just soundcheck` and `just soundcheck --edition disc-2000` exercise the menu, the opening RoQ movie with an MP3 soundtrack, and the village through the end of the first conversation. Logs, PNGs and 48 kHz stereo mixes stay under `build/audio/<edition>`. The checks require the expected categories of sample starts and non-silent stereo output.

[The audio stager](tools/audio_policy.py) takes channel allocation, looping, dialogue, obstruction, mood changes and fades from the pinned Windows project. [The native driver](native/port/audio.c) implements sample playback, panning, distance attenuation and pitch with SDL3_mixer. It uses stereo audio and does not reproduce EAX, hardware reverb or speaker-specific effects. The offline mixer advances once per simulation frame for tests. Normal play uses the system audio device.
