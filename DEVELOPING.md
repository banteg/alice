# Developing Alice

For the [Mac app, game data and controls](README.md#play-on-macos), see the README. Run the commands below from the repository root.

- [Build and run the port](#build-and-run-the-port) or [package a release](#package-a-release).
- [Prepare private references](#prepare-private-references) for the retail checks.
- [Test the port](#test-the-port), [replay the campaign](#campaign-verification) or [check individual features](#feature-checks).
- [Compare movement](#compare-native-and-original-movement) or [work on matching](#work-on-matching).

The reconstructed source has an [unresolved provenance question](PRIOR_ART.md#what-to-take-from-existing-work). Patches include context and removed lines from the pinned reconstruction. Keep complete upstream files and generated content out of commits while that review is open.

## Build and run the port

Follow the [Mac setup instructions](README.md#build-the-mac-app) through `just setup`. The incremental build can skip librsvg. Setup fetches the [pinned reconstruction](tools/workspace.py) and needs no emulator. `just test` and the original-code replay recipes select the optional `replay` dependency group automatically. For direct use, run `uv run --frozen --group replay tools/replay_movement.py` after `just native`.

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

### Build the native simulation

The movement tests need no game discs, SDL libraries or Windows compilers. After `just setup`, run the tests and either edition’s movement harness.

```sh
just test
build/native/alice-move-2000
build/native/alice-move-2011
```

The [stager](tools/stage_native.py) checks five source hashes and generates both editions under `build/native/recovered`. It uses the complete movement unit, the recovered system math file and the needed vector definitions from a file that also contains naked x86 assembly. The 2000 variant applies the [movement patch](overlays/movement/pmove-2000.patch) with [three audited changes](PRIOR_ART.md#a-compiler-experiment-that-worked). The host supplies logging and world queries. Commands, acceleration, collision response, gravity and water movement run through recovered code.

### What the port builds

`just port` builds and tests both modules with the host. `just scope` also compares the compiled units, renderer results and retail map inventories with the [ledger](progress/README.md). [The port stager](tools/stage_port.py) exports the pinned source to a temporary directory and applies the [source overlays](overlays/README.md) to produce `build/port/source`. It omits an unused splash routine that embeds art from the Windows executable. In-game loading screens read the mounted media. The two shared libraries retain separate globals. A native C host loads both twice and verifies the API tables, callbacks and shared entity size.

## Prepare private references

The [manifest](decomp/builds.json) distinguishes the measured disc build from another reported retail installation. Use these directory names for existing extracted inputs, or place the archives in `.local/downloads/` using the filenames below. The importer stages and verifies each set before publishing it to the reference directory. Existing sets are checked in place. A mismatch stops the import.

| Reference root under `.local/refs/` | Archive inputs |
|---|---|
| `demo-2000` | [alice_demo.exe](https://archive.org/details/AmericanMcgeesAliceDemo) |
| `disc-2000` | [alice_disc1.iso](https://archive.org/details/alice_disc1) and [alice_disc2.zip](https://archive.org/details/americanmcgeesaliceusa) from the US Disc 2 entry |
| `win-2011` | [Alice1_2011_vanilla.7z](https://archive.org/details/alice_202106) |

```sh
# Import cached archives only, using 7z or 7zz.
uv run --frozen tools/references.py prepare

# Alternatively, also retrieve missing archives from Internet Archive.
just references
just verify
just replay
```

The 2000 profile contains the disc 1 executable and DLLs, both texture packs and English data from disc 2. The 2011 profile contains the Windows x86 images, original renderer library and the base data tree. These are research inputs. No installer, launcher or disc driver is run.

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

Run `just dashboard` to follow the [checked progress ledger](progress/README.md) at <http://127.0.0.1:4186/>.

### Play and save checks

`just village` starts two fresh processes in hidden OpenGL windows and checks for a running server, a connected client, a live player and advancing snapshots on the requested map. It saves the log and last rendered frame to `build/evidence/<edition>/`. Use `just village --all` to exercise all 36 maps on both data sets. These runs disable sound and advance simulation at 33 ms per frame. A pass demonstrates level entry, not a playthrough.

`just profiles` selects the 2011 installation, the 2000 disc folder, then 2011 again. It checks the two quicksave slots and settings in one disposable user directory. Each relaunch omits `--data` and has to find the correct map and continue from the save.

Run `just save-dates` to exercise F4 quicksave and F1 quickload, click Save and Load and verify six timestamps spanning 1970 to 2106, including two slots saved in the same second.

`just map-grid` checks all 36 levels with both retail data sets in the signed Mac app and a Debug build with AddressSanitizer. On this Mac the first sanitizer configure uses Homebrew LLVM 22 for `CC` and `CXX`. Each combination uses three fresh processes per build, one for a clean launch, one to save and one to restore. The launch clock advances by 33 ms per frame so the game gets the same random seed on fast and slow starts.

The [comparison](tools/map_grid.py) checks the saved player fields against the fresh load, every release snapshot against the corresponding Debug frame, the audio reports and all three final PNGs on the same GPU. The [launch table](progress/launches.tsv) and [restore table](progress/checkpoints.tsv) contain only the measured state. The dashboard reads local images from `build/evidence` and `build/checkpoints-asan`.

Run `just save-state` to quicksave during an attack in the village courtyard on each edition. The test checks the archived animation, player state, passable brush triggers and a scripted light in a fresh process. It repeats the load after removing the light styles to reproduce the older server save layout. New `.ssv` files append the 32 length-prefixed styles after the portal data. The [entity](overlays/port/37-restore-entities.patch) and [lighting](overlays/port/38-light-styles.patch) fixes adapt changes from Wemino’s Alice1-decomp.

Level saves buffer the small writes and backward seeks used to fill in each object's size, then write the finished `.sav` on close. `just save-io` measures direct and buffered writes separately. A third run mirrors each call to a temporary file and checks the file on disk before a fresh process loads it. All three independent processes must produce identical level archives. To compare builds too, add `--reference-binary build/automation-asan/alice` after building the sanitizer target. The timings cover the archive writer, excluding thumbnail capture. Logs stay in `build/save-io`.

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
| `just campaign-reference` | Checks all 105 [original recordings](tools/README.md#recordings) against the native client and compares both routes with the fixture. Requires the two local ZIPs and 2000 media. |
| `just campaign --difficulty easy` | Plays from New Game through all 38 exits, [the mirror rooms](tests/port/easy/keep-exit.txt), [both Queens](tests/port/easy/qlair-ending.txt), the entire ending movie and credits, then returns to the main menu. |
| `just campaign --difficulty medium` | Plays New Game on medium through the village, [Pandemonium](tests/port/pandemonium-exit.txt) and the [splitting room](tests/port/fortress1-exit.txt) to `fortress2`. Uses keyboard and mouse events, including Escape to skip some scenes. |
| `just campaign --controller --restore` | Plays the same three exits on medium with an SDL gamepad, checks the key and ship sequence, then reopens all four saves. Results go under `input/controller/`. |
| `just campaign --mode probe --restore` | Exercises all 38 transitions in order and opens each automatic save in a fresh process. It invokes 26 level-change effects and twelve script map commands directly, bypassing the puzzles, fights and trigger conditions that lead to them. |

The easy route finished on both editions with keyboard and mouse events, including Escape for some earlier scenes. It takes 125,192 fixed 50 ms ticks and uses no console commands, reloads or assisted exits. The [ending checks](tools/campaign_ending.py) follow the attached Queen as she moves, verify combat damage and the second Queen’s scripted death, and require all 1,952 movie frames before the credits. The final Escape returns to the main menu.

`just campaign` plays the two keyboard and mouse routes on both editions using disposable profiles. The assisted sweep runs only with `--mode probe`. Add `--restore` to reopen every automatic save in a fresh process, or `--edition disc-2000` or `--edition win-2011` to select one edition. The easy run writes 40 saves including the opening village and the checkpoint between the Queens. Each run leaves a log, a replay script and a verified visit table under `build/campaign/<edition>/` in `input/` (medium), `input/easy/` or `probe/`. The [test driver](tools/README.md#campaign-driver) is built separately from the app.

Run `just seek` after the easy campaign to check the same journal while drawing every 60th frame. The rehearsal matches 296,915 observations per edition, including every tick of player state.

To check the signed Mac build, run `just campaign --difficulty easy` followed by `just campaign-app --restore`. Generate the journal with the same source revision as the app. The app plays it without the test hooks. After the checks pass, the runner discards the campaign WAV. Pass `--keep-audio` to retain it. Failed replays leave the mix in the output directory for inspection. Both editions matched 11,670 sampled states, all save events and the mixer counts. All 40 saves on each edition reopened in fresh app processes.

## Feature checks

The checks below that use both retail editions accept `--edition disc-2000` or `--edition win-2011` where listed by `--help`. For example, `just mouse --edition disc-2000 --out build/mouse-check` writes logs and frames under `build/mouse-check/disc-2000/` and removes its temporary profiles.

### Startup, languages and settings

`just startup` checks the logos, skipping, the 2000 fallback, four languages and the centered artwork on 4:3 and ultrawide displays.

`just localization` plays through the title screens, compares menus and dialogue against the original archives and tests pack priority.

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

The pause button slides into place in half a second at every window size. Alice blinks on the original 20 Hz clock in Settings. `just menu-timing` checks both animations at 20 and 50 frames per second using the original menu files. It also chooses a difficulty during the fade and checks that the menu clears before the opening movie.

With ImageMagick installed, `just widescreen` plays the opening on both editions and compares real frames against 4:3 at the same height. It checks 16:10, 16:9, 21:9 and 1366 × 768, including menu clicks, the movie, a scripted camera, gameplay, both vials, a quicksave and the pause menu. Inspect `build/widescreen/<edition>/<size>/` for the captures.

### Camera and fog

The [camera overlay](overlays/port/39-camera-occlusion.patch) checks the raised pivot above the player and traces the smoothed third-person view against walls and moving brushes. The [far fog overlay](overlays/port/40-farplane-fog.patch) adds a texture pass for geometry that crosses the fog limit on hardware with multitexturing. These adapt Wemino’s [camera corrections](https://github.com/Wemino/Alice1-decomp/commit/60f1eb2405c163f42796da61e334dcd9343baf8d) and [fog cutoff](https://github.com/Wemino/Alice1-decomp/commit/a53718f2a2645ff2e06134dc250c188f4c69b85b).

With ImageMagick installed, run `just visibility`. The test turns the camera near a wall in the village, checks for a correction against the world and compares the same frame with and without the extra fog pass. It uses magenta fog to count fully obscured pixels and repeats the scene with multitexturing disabled. See `build/visibility/<edition>/` for all three frames.

### Textures and rendering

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

`just movies` plays each studio logo, the opening and the ending to completion in both editions. It counts frames in the retail RoQ files independently and checks the decoder count, elapsed ticks, a captured picture and soundtrack startup. Use `just movies --step 17` for a 17 ms clock instead of the default 50 ms.

The mixer keeps 16-bit effects at their source precision by default. `+set s_loadas8bit 1` enables the original conversion. Jump requests during scripted scenes are ignored. `just controller` checks both sample formats and listens for the jump effect before and after the first conversation.

Both editions use the [2000 demo's weighted sound selection](BUILDS.md#randomized-sound-in-the-demo-engine). Run `just aliases` to compare selections with the original x86 routines. After `just campaign --mode input`, run `just aliases --gameplay build/campaign` to confirm both card impact variants reached the mixer in each edition. The sound checks also play the opening with `s_initsound 0` and require a rendered movie without audio errors.

`just soundcheck` and `just soundcheck --edition disc-2000` exercise the menu, the opening RoQ movie with an MP3 soundtrack, and the village through the end of the first conversation. Logs, PNGs and 48 kHz stereo mixes stay under `build/audio/<edition>`. The checks require the expected categories of sample starts and non-silent stereo output.

[The audio stager](tools/audio_policy.py) takes channel allocation, looping, dialogue, obstruction, mood changes and fades from the pinned Windows project. [The native driver](native/port/audio.c) implements sample playback, panning, distance attenuation and pitch with SDL3_mixer. It uses stereo audio and does not reproduce EAX, hardware reverb or speaker-specific effects. The offline mixer advances once per simulation frame for tests. Normal play uses the system audio device.

## Compare native and original movement

`just replay` maps the six hash-checked DLLs into separate Unicorn x86 instances and calls their original `Pmove` entry points. It supplies trace and contents callbacks and never calls `DllMain`. Use `just replay --build disc-2000` for one edition. The JIT needs an environment that supports executable memory.

`just replay-mac` runs the Intel and PowerPC versions of both game and client from [Mac 1.1.2](tools/README.md#mac-names). Each module has release and debug variants. The check reads the updater without installing it. The eight original modules add 136 checks to the 102 from Windows.

Fourteen checks use ordinary movement commands. They cover noclip, split and stale commands, walking, falling, landing, swimming, jumping out of water, slowing after death, getting unstuck from a platform, slipping off a ledge and climbing a curb. Three additional checks call the separate ground probe and two alternative step and slide routines directly. The normal walking path skips those alternatives.

The checks require exact agreement on command time, collision and water state, movement flags, timers, callback counts and a hash of callback kinds in order. Positions, velocities and fall directions use a 0.0001 absolute tolerance after rounding the text report back to float32. The x87 control word is 0x027f for Windows and 0x037f for Intel Mac. These synthetic worlds exercise specific branches. They do not establish equality of every field, original startup settings or full-level behavior.

`just random` compares the native pseudo-random generator with the actual seed and draw routines in eight hash-checked x86 images. The [probe](tools/replay_random.py) supplies a private thread storage block to the runtime helper. Five seeds, including the renderer's 1001 and two high-bit values, gave 256 identical successive draws per image. The protected disc executable is excluded. The port uses separate state for the single-threaded callers in the engine, game and client, with 1 as the initial seed. The check covers explicit seeding. Runtime call order and initial state can still differ from Windows.

## Work on matching

`just mac-registry` compares the original Mac update's 286 classes and 1,798 event bindings across Intel, PowerPC and the Windows references. The [registration report](BUILDS.md#what-survived-in-the-original-mac-port) lists the four class size differences and the callback order changes.

The Windows comparison builds use Wibo and the sibling [Crimson compiler wrapper](../crimson/tools/match/cl.sh) with its `msvc6.3` profile. Set `ALICE_CL` for a compatible wrapper elsewhere. The VC9 root is `.local/vc9`, with `VC/bin/cl.exe`, `VC/lib/libcmt.lib` and `WinSDK/Include`. To extract it locally, install `msiextract` from msitools and run `just vc9`. This checks the [MSI fingerprint](https://phab.mercurial-scm.org/D8466?id=21168) before extraction.

| Command | Result |
|---|---|
| `just xinput` | Exercise the original 2011 controller with every button combination and compare all queued input events. |
| `just vc6-runtime` | Check character conversion, copying, formatting, stack and allocation helpers on the five readable 2000 images. |
| `just match --quick` | Check Win32 field offsets with both compilers and repeat the movement audits for all six DLLs. |
| `just match` | Rebuild the complete survey, compare the original renderer objects, pair candidates and verify the texture overlay. |
| `just c-match --replay --dlls` | Compare [C candidates](decomp/c) for the three naked x86 routines with both readable engines and replay the math against all six DLLs. See [results and limits](BUILDS.md#which-matches-use-assembly). |
| `just renderer tr_shadows` | Show the first difference for each unequal function and save the two objects under `build/renderer/tr_shadows/`. |
| `just renderer-replay` | Rebuild the three differing units and execute each changed instruction sequence on x86 with 256 inputs per pair. |
| `just renderer tr_shadows --candidate /path/to/tr_shadows.c` | Compile one local experiment in a fresh copy of the pinned tree, leaving the baseline alone. |
| `just check` | Verify local references, run native and import tests, compare original movement and reproduce the full survey. |

The full survey checks [247 compiled entries](analysis/units.tsv) under each compiler and [985 renderer code sections](analysis/renderer.tsv) under VC9. Of those, 978 match with the original relocation names. Four more match when comparing local jump targets by their offsets. Three still differ in code. All [993 procedure and frame records](analysis/renderer-debug.tsv) agree, along with the 3,013 named variable locations and the [11 auxiliary code sections](analysis/renderer-extra.tsv). The survey checks generated tables against `analysis/` and keeps fresh reports under `build/match/`. Candidate counts are separate from verified code and reference comparisons. The survey reads a pinned Git tree, so uncommitted upstream edits cannot silently change the reference.
