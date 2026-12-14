set shell := ["bash", "-eu", "-o", "pipefail", "-c"]

default:
    @just --list

# Prepare the source and Python environment for native development.
setup:
    uv sync --frozen
    uv run --frozen tools/fetch_source.py

# Build only the recovered movement code and its native test hosts.
native:
    cmake -S . -B build/native -G Ninja -DCMAKE_BUILD_TYPE=Release
    cmake --build build/native

# Run the local native smoke tests without game data.
test: native
    ctest --test-dir build/native --output-on-failure
    uv run --frozen python -m unittest discover -s tests

# Import the pinned reference sets from .local/downloads or download missing archives.
references:
    uv run --frozen tools/references.py prepare --fetch

# Install the pinned VC9 SDK under .local with msiextract.
vc9:
    uv run --frozen tools/references.py vc9 --fetch

# Validate local inputs without fetching.
verify:
    uv run --frozen tools/references.py check

# Execute x86 movement with the same scenarios as the native code.
replay *args: native
    uv run --frozen tools/replay_movement.py {{args}}

# Run the same fixtures on the Intel and PowerPC game and client bundles.
replay-mac *args: native
    uv run --frozen tools/replay_mac.py {{args}}

# Recover original Mac class and event tables and compare both Windows releases.
mac-registry *args:
    uv run --frozen tools/mac_compare.py {{args}}

# Rebuild and compare the reference tables. Pass --quick for just movement.
match *args: native
    uv run --frozen tools/match.py {{args}}

# Compare isolated C candidates for the three naked x86 routines.
c-match *args:
    uv run --frozen tools/c_match.py {{args}}

# Run the entire offline reference suite on a provisioned checkout.
check: verify test replay match

# Compare a single renderer object, optionally with --candidate PATH.
renderer unit *args:
    uv run --frozen tools/renderer.py {{unit}} {{args}}

# Execute the ten reviewed compiler differences from both object files.
renderer-replay:
    for unit in tr_sphere_shade tr_mesh tr_shadows; do uv run --frozen tools/renderer.py "$unit" --replay; done

# Check shared text and VC9 source checksums against the two pinned Git trees.
provenance *args:
    uv run --frozen tools/provenance.py {{args}}

# Check Mac coverage notes against the pinned reader and example configuration.
vorpal *args:
    uv run --frozen tools/vorpal.py {{args}}

# Follow live recovery progress on http://127.0.0.1:4186/.
dashboard:
    uv run --frozen tools/dashboard.py

# Stage the recovered source and verify the native game and client entry points.
modules:
    cmake -S native -B build/port -G Ninja -DCMAKE_BUILD_TYPE=Debug
    cmake --build build/port --target module_test
    ctest --test-dir build/port -R module_api --output-on-failure

# Compile the engine, UI, renderer and modules without linking the platform host.
objects: modules
    cmake --build build/port --target engine

# Reconcile compiled units, the renderer comparison and both map inventories.
scope: objects
    uv run --frozen tools/scope.py

# Build the native client, local server, renderer and both game modules.
port:
    cmake -S native -B build/port -G Ninja -DCMAKE_BUILD_TYPE=Debug
    cmake --build build/port
    ctest --test-dir build/port --output-on-failure

# Compare the native random stream against eight original x86 images.
random: port
    uv run --frozen tools/replay_random.py

# Compare the restored weighted sound picker with the original demo engine.
aliases *args: automation
    uv run --frozen tools/replay_aliases.py {{args}}

# Compare all single-byte pairs in the original 2000 string routines.
strings *args:
    uv run --frozen tools/replay_strings.py {{args}}

# Exercise the 2000 runtime routines used to resolve game code references.
vc6-runtime *args:
    uv run --frozen tools/replay_vc6.py {{args}}

# Recheck one or more of the recorded 32-bit XInput DLL export lists.
[positional-arguments]
xinput-exports +files:
    uv run --frozen tools/system_imports.py "$@"

# Exercise the original 2011 controller event stream, including every button mask.
xinput *args:
    uv run --frozen tools/replay_xinput.py {{args}}

# Use the 2011 media and a separate writable profile. Pass +map gvillage to jump in.
play *args: port
    build/port/alice --data "$PWD/.local/refs/win-2011/bin" --profile "$PWD/build/user/2011" {{args}}

# Use the 2000 disc media with its own configuration, controls and saves.
play2000 *args: port
    build/port/alice --data "$PWD/.local/refs/disc-2000" --profile "$PWD/build/user/2000" {{args}}

# Verify active snapshots and capture frames with both media sets. Pass --all for every map.
village *args: port
    uv run --frozen tools/playtest.py {{args}}

# Render the menu, opening movie and village with an offline stereo mix.
soundcheck *args: port
    uv run --frozen tools/soundcheck.py {{args}}

# Click through New Game, exercise the controls and verify saves across processes.
session *args: port
    uv run --frozen tools/session.py {{args}}

# Compare the same menus, movie, camera, HUD and save at 4:3 and wider sizes.
widescreen *args: port
    uv run --frozen tools/check_widescreen.py {{args}}

# Remember game folders and restore separate 2000 and 2011 slots after switching.
profiles *args: port
    uv run --frozen tools/profiles.py {{args}}

# Quicksave and reopen each map in a fresh process with the offline mixer.
checkpoints *args: port
    uv run --frozen tools/checkpoints.py {{args}}

# Compare the signed Mac app and the instrumented host on every map.
map-grid: app
    cmake -S native -B build/automation-asan -G Ninja -DCMAKE_BUILD_TYPE=Debug -DALICE_ASAN=ON -DALICE_AUTOMATION=ON
    cmake --build build/automation-asan
    ctest --test-dir build/automation-asan --output-on-failure
    codesign --verify --deep --strict build/Alice.app
    uv run --frozen tools/playtest.py --binary build/Alice.app/Contents/MacOS/Alice --all
    uv run --frozen tools/playtest.py --binary build/automation-asan/alice --all --out build/evidence-asan
    uv run --frozen tools/checkpoints.py --binary build/Alice.app/Contents/MacOS/Alice --out build/checkpoints-app
    uv run --frozen tools/checkpoints.py --binary build/automation-asan/alice --out build/checkpoints-asan
    codesign --verify --deep --strict build/Alice.app
    uv run --frozen tools/map_grid.py

# Run the same sessions with the host, engine and both libraries instrumented.
# On this Mac use CC and CXX from Homebrew LLVM 22 on the first configure.
sanitize *args:
    cmake -S native -B build/sanitize -G Ninja -DCMAKE_BUILD_TYPE=Debug -DALICE_ASAN=ON
    cmake --build build/sanitize
    ctest --test-dir build/sanitize --output-on-failure
    uv run --frozen tools/session.py --binary build/sanitize/alice --out build/sessions-asan {{args}}

# Build a directory install with pinned SDL and mixer. Set ALICE_SDL_ARCHIVES for offline use.
standalone:
    cmake -S native -B build/standalone -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_OSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-12.0}" -DALICE_BUNDLED_SDL=ON -DALICE_SDL_ARCHIVES="${ALICE_SDL_ARCHIVES:-}"
    cmake --build build/standalone
    ctest --test-dir build/standalone --output-on-failure
    cmake --install build/standalone --prefix "$PWD/build/install"

# Test the release from a different directory, including the full village replay.
relocate: standalone
    uv run --frozen tools/verify_install.py build/install

# Cross-compile and inspect a Win64 release. Set MINGW_ROOT and use Clang and LLD on PATH.
win64:
    cmake -S native -B build/win64 -G Ninja -DCMAKE_TOOLCHAIN_FILE="$PWD/native/cmake/mingw-clang.cmake" -DCMAKE_BUILD_TYPE=Release -DALICE_BUNDLED_SDL=ON -DALICE_SDL_ARCHIVES="${ALICE_SDL_ARCHIVES:-}"
    cmake --build build/win64
    cmake --install build/win64 --prefix "$PWD/build/windows"
    uv run --frozen tools/verify_install.py build/windows --windows

# Assemble an ad-hoc signed Mac app and a media-free zip. Requires librsvg for the icon.
app: standalone
    uv run --frozen tools/package_app.py build/install

# Unpack the Mac zip outside the project and verify gameplay and profile switching.
app-check: app
    uv run --frozen tools/verify_install.py build/Alice-macOS.zip --app-zip --out build/packaged

# Play the hash-checked retail network recordings. Supply easy1 or nightmare42 for a sample.
recordings *args: port
    uv run --frozen tools/recordings.py {{args}}

# Build a separate client with synchronous controls and test-only game observations.
automation:
    cmake -S native -B build/automation -G Ninja -DCMAKE_BUILD_TYPE=Release -DALICE_AUTOMATION=ON
    cmake --build build/automation
    ctest --test-dir build/automation --output-on-failure

# Test the playable route and the assisted exit sweep independently.
campaign *args: automation
    uv run --frozen tools/campaign.py {{args}}

# Replay completed easy journals in the signed Mac app and compare sampled state.
campaign-app *args: app
    uv run --frozen tools/campaign_app.py {{args}}

# Compare a full-render input journal with a rehearsal that samples frames.
seek *args: automation
    uv run --frozen tools/seek.py {{args}}

# Derive both original routes from the hash-checked 2000 recordings.
campaign-reference jobs="3": automation
    uv run --frozen tools/recordings.py --binary build/automation/alice --out build/trails --jobs {{jobs}}
    uv run --frozen tools/campaign_route.py build/trails/disc-2000

# Check precise wheel motion, side buttons and losing focus with controls held.
mouse *args: automation
    uv run --frozen tools/check_mouse.py {{args}}

# Play with a virtual SDL controller, including sensors and hot unplug.
controller *args: automation
    uv run --frozen tools/controller.py {{args}}

# Measure sensor drift, switch controllers and reload their saved offsets.
gyro *args: automation
    uv run --frozen tools/check_gyro.py {{args}}

# Compare the gamepad overlays against clean retail frames.
controller-prompts *args: automation
    uv run --frozen tools/check_prompts.py {{args}}

# Exercise the real-time frame cap and the independent replay clock.
pacing *args: automation
    uv run --frozen tools/pacing.py {{args}}

# Check the pause menu and Settings animations at two frame rates.
menu-timing *args: automation
    uv run --frozen tools/menu_timing.py {{args}}

# Replay both studio logos, the optional 2011 title and a real New Game.
startup *args: automation
    uv run --frozen tools/startup.py {{args}}

# Compare complete video playback with every frame in the two retail archives.
movies *args: automation
    uv run --frozen tools/check_movies.py {{args}}

# Click the native options, cancel, apply and relaunch in every language.
settings *args: automation
    uv run --frozen tools/check_settings.py {{args}}

# Compare cutscene bars, the camera projection and the return to play.
letterbox *args: automation
    uv run --frozen tools/check_letterbox.py {{args}}

# Check both vial positions and the quicksave camera at three aspect ratios.
hud *args: automation
    uv run --frozen tools/check_hud.py {{args}}

# Type through SDL and verify console access and saved key bindings.
console *args: automation
    uv run --frozen tools/check_console.py {{args}}

# Compare camera clipping and far fog coverage with the original pass and fallback.
visibility: automation
    uv run --frozen tools/visibility.py

# Exercise the save menu across the 2038 boundary with real retail headers.
save-dates *args: automation
    uv run --frozen tools/save_dates.py {{args}}

# Reload an attack, brush triggers and a scripted light in fresh processes.
save-state: automation
    uv run --frozen tools/save_state.py

# Compare real archive bytes to direct writes, then load each in a fresh process.
save-io *args: automation
    uv run --frozen tools/save_io.py {{args}}

# Visible test. Toggle fullscreen in the menu and in play, then check both relaunches.
fullscreen-check *args: port
    uv run --frozen tools/fullscreen.py {{args}}

# Visible test. Switch desktop modes in Settings with an SDL virtual gamepad.
fullscreen-controller *args: automation
    uv run --frozen tools/fullscreen.py --gamepad --focus --binary build/automation/alice {{args}}

# Visible test. Exercise the same modes in the signed Mac application.
fullscreen-app *args: app
    uv run --frozen tools/fullscreen.py --app build/Alice.app --out build/fullscreen-app {{args}}

# Start all four 2011 localizations and check profile language pack priority.
localization *args: automation
    uv run --frozen tools/localization.py {{args}}

# Read the original and updated character skins through the native filesystem.
remaster *args: automation
    uv run --frozen tools/remaster.py {{args}}

# Compare a retail pickup with the BSP grid and check in-game lighting paths.
rendering *args: automation
    uv run --frozen tools/check_render.py {{args}}

# Exercise the animated camera with all prop slots full and ride three tower platforms.
scenes *args: automation
    uv run --frozen tools/scenes.py {{args}}

# Change GL sampling modes during play and inspect resolved pixels and captures.
antialias *args: automation
    uv run --frozen tools/antialias.py {{args}}

# Compare the game window with its gamma curve before and after antialiasing.
gamma *args: automation
    uv run --frozen tools/check_gamma.py {{args}}
