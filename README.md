# Alice

This native port of *American McGee’s Alice* builds on **[Wemino’s Alice1-decomp](https://github.com/Wemino/Alice1-decomp/tree/9266deaeffdd553f525b863ee0f1ca5936e5c6d0)**. We compile that reconstruction of the 2011 Windows release with [our portability changes](overlays/port) and a [native SDL host](native/port).

The native Apple silicon app runs the recovered engine, server, game, client, UI and OpenGL renderer. It plays both retail editions with your own data and supports four languages on the multilingual 2011 release. The Windows x64 build uses the same game and SDL host. [Progress and test evidence](progress/README.md) distinguish level coverage from campaign play. Retail files, compilers, the external reconstruction and generated source stay local.

We adapted fixes and options from **[Wemino’s VorpalFix](https://github.com/Wemino/VorpalFix/tree/050ca242337705c74a5f3a6e27310e3eeb71093f)** directly in the engine and SDL host. The [VorpalFix comparison](VORPALFIX.md) covers all 72 upstream settings, differences in Mac defaults and the related tests. See [credits and sources](#credits-and-sources) for the engine’s history and the work behind our verification.

## Play on macOS

Open `build/Alice.app` and choose your game folder. If you have the local reference sets, press Command-Shift-G in the picker and enter the full path to `.local/refs/win-2011` or `.local/refs/disc-2000`. Hold Shift when starting Alice to change the selection. Press **F11** or **Command-Return** to toggle fullscreen. F4 saves the current game and F1 reloads it.

Open **Load/Save** from the pause menu to browse automatic and manual saves. The newest slot is selected when you open the menu. F4 and F1 use a separate quicksave. Quick actions are ignored while the menu slides in or out. Run `just save-dates` to exercise those shortcuts, click Save and Load and verify six timestamps spanning 1970 to 2106, including two slots saved in the same second.

### Build the Mac app

Install Apple's command line developer tools, CMake, Ninja, just, uv and librsvg. The last dependency renders the original [app icon](native/macos/Alice.svg) at build time. You can build the app without retail data or Windows executables.

```sh
just setup
just app
open build/Alice.app
```

The [packager](tools/package_app.py) creates a movable `build/Alice.app` and `build/Alice-macOS.zip` with the native executable, two modules under `Contents/Frameworks`, two SDL licenses, icon, metadata and an ad-hoc signature. The default deployment target is macOS 12. Set `MACOSX_DEPLOYMENT_TARGET` to override it. Testing used Apple silicon on macOS 27.2.1. This is a local build without a Developer ID or notarization. Keep it private while the [source provenance review](PRIOR_ART.md#what-to-take-from-existing-work) remains open.

Run `just app-check` with both local data sets to extract the zip to a temporary path containing spaces and Unicode. It checks the exact file list, native library dependencies, exported callbacks, application identity and signature. It then plays both editions through the first level change, tests saving, reloading and profile switching, and verifies the bundle again after play.

### Developer launch

For an incremental build with system libraries, also install SDL 3.4 or newer and SDL3_mixer 3.2 or newer. The shortcuts use the [local reference directories](#prepare-private-references).

```sh
just port
just play +map gvillage
just play2000 +map gvillage
```

For an existing installation elsewhere, run `build/port/alice --data "/path/to/Alice"`. You can select the installation, its bin folder, or base itself. For the original discs, put `pak0.pk3`, one of `pak1_large.pk3` or `pak1_small.pk3`, `pak2.pk3`, `pak3.pk3` and `pak4_english.pk3` together in `base`. For 2011, keep the full `bin/base` tree including loose files and point `--data` at `bin`.

Launching without arguments opens a native folder picker on first use. After a successful startup the launcher remembers the selected installation. If it moves, the picker opens again. Hold Shift while starting Alice on macOS or pass `--choose-data` to switch editions. Cancelling leaves the previous selection intact. For a layout check without starting the game, use `build/port/alice --check-data --data DIR`. The launcher checks the required packs and menu files. Use `just verify` for full reference hashes.

The default on macOS is `~/Library/Application Support/Alice/Alice`. It contains `media.txt` and separate `2000/base` and `2011/base` directories for settings and saves. Pass `--user-dir DIR` to relocate that entire structure. The original `--profile DIR` overrides the profile for a single run and leaves the remembered choice alone. If you used the old shared default profile, use `--profile "$HOME/Library/Application Support/Alice/Alice"` with the corresponding media. The launcher does not move old saves.

`just profiles` selects the 2011 installation, the 2000 disc folder, then 2011 again. It checks the two quicksave slots and settings in one disposable user directory. Each relaunch omits `--data` and has to find the correct map and continue from the save.

Omit `+map gvillage` for the normal startup. The SDL3 host loads the native modules beside the executable. It uses the media as a read-only search path. The two play shortcuts put configuration, navigation caches and saves under `build/user/2011` or `build/user/2000`. Keep those profiles if you remove build outputs. The executable also accepts explicit `--data` and `--profile` directories before any engine commands. Run `build/port/alice --help` for the window and capture options.

`just village` starts two fresh processes in hidden OpenGL windows and checks for a running server, a connected client, a live player and advancing snapshots on the requested map. It saves the log and last rendered frame to `build/evidence/<edition>/`. Use `just village --all` to exercise all 36 maps on both data sets. These runs disable sound and advance simulation at 33 ms per frame. A pass demonstrates level entry, not a playthrough.

### Optional startup screens

Use `just play +set ui_originalIntro 1` to play the EA and Rogue logos after the legal screen. Escape during a logo skips the rest of the sequence. Add `+set ui_consoleTitle 1` for the localized 2011 title artwork and prompt. Continue with Return, Space, Escape, a left click, or the controller’s Start or bottom face button.

Both choices are off by default and saved in the active profile. Set either value to `0` to turn it off again. Missing artwork falls back to the main menu. A direct map or save launch bypasses the sequence. `just startup` checks the logos, skipping, the 2000 fallback, four languages and the centered artwork on 4:3 and ultrawide displays.

### Languages

English is the default. With a complete 2011 installation, run `just play --language de`, `--language fr` or `--language es` for German, French or Spanish. You can also pass the option to the app executable before any `+map` or `+set` arguments. The French defaults use ZQSD and a separate `config_pc_fra.cfg`. The other languages share `config.cfg`. The launcher still needs the English base data.

Alice loads the selected stock pack from `base/loc`, then any additional PK3 files in `base/loc/INT`, `DEU`, `FRA` or `ESN` for that language. Later filenames win within each directory. Profile packs take precedence over installed packs. Put your own translations in the profile to keep the installation untouched. `just localization` plays through the title screens, compares menus and dialogue against the original archives and tests pack priority.

### Advanced and gamepad settings

**Settings → Video** controls fullscreen, window size and brightness. The two buttons below the illustrated head open these additional pages.

- **Advanced** controls MSAA, supersampling, the frame limit, camera smoothing, vertical sync, cutscene letterboxing, the console HUD, startup logos and cursor scaling. The 2011 edition also offers its console title screen.
- **Gamepad** controls prompts, button icons, face-button layout, stick sensitivity, vertical inversion, the stick dead zone, gyro aiming and gyro speed.

Choose **Apply** to keep changes. **Cancel** and Escape restore the previous values on that page. Startup choices take effect at the next launch. Camera smoothing defaults to the original 0.8. Choose 0.685 for the VorpalFix setting. The engine stores the complementary value in `cg_camerascale`, so those choices correspond to 0.2 and 0.315.

Leave **Letterbox** checked for the original in-engine cutscene bars. Clearing it (or using `+set cg_letterbox 0`) removes the bars and narrows the cinematic field of view by the VorpalFix factor of 1.11. Pre-rendered movies and gameplay keep their normal framing. `just letterbox` compares both settings through New Game at 4:3 and 16:9.

Use D-pad up and down to move between settings, left and right to change a value, and confirm to toggle a checkbox or press a button. Back cancels the page.

Run `just settings` to exercise both pages with the pointer and D-pad, check that play stays paused and verify the saved values in a fresh process. It tests 17 controls on the 2000 disc, checks that the missing title option stays inactive, and tests all 18 in each of the four 2011 languages.

### Console

Press the backtick key to open and close the console during play. New profiles also bind F2 for keyboards without a convenient backtick. Type a command such as `bind F8 toggleconsole` and press Return to choose another key. Saved bindings take precedence on later launches. Use `+set ui_console 0` to disable the console or `+set ui_console 1` if an older profile disabled it. Opening the console leaves developer mode off.

`just console` checks the keyboard and SDL text path on both editions, including key repeat, closing with the new binding, movement after closing, saved reassignment of F2 and the disabled setting.

### Mouse and focus

The **Invert mouse** checkbox in Settings changes only the sign of `m_pitch` when you choose Apply. Back and Cancel leave it untouched. A custom vertical sensitivity survives both the change and a restart.

The pointer scales with the menu. Clear **Settings → Advanced → Scale cursor** or pass `+set ui_scaleCursor 0` to keep the original 16 × 32 pixels. D-pad navigation hides the pointer until you use the mouse or left stick again.

The mouse uses SDL relative motion, with the two side buttons available as `MOUSE4` and `MOUSE5`. Slow motion carries fractional movement forward on each axis. Opening or leaving a menu resets it so pointer motion cannot turn the camera. Each full wheel notch sends one press and release, including combined scrolls. Partial wheel steps reset when the direction changes. Losing focus clears partial steps, releases held input and stops gyro calibration. `just mouse` checks these paths with virtual input on both editions.

### Controllers

Plug in a controller before or during play. Alice uses the first SDL gamepad and falls back to another connected pad on disconnect. Keyboard and mouse remain available.

The table shows the Xbox and PlayStation layout. **Settings → Gamepad → Swap A/B and X/Y** defaults to Auto (`joy_swapButtons -1`) on new profiles. When SDL reports a Nintendo layout, A on the right confirms and jumps, B on the bottom goes back, and X and Y trade places too. The change also applies to the save shortcuts. Select Off (`0`) to keep the positions below on every controller or On (`1`) to always swap them. Existing profiles keep their saved choice.

| Control | Action |
|---|---|
| Left stick | Walk or run, move the pointer in menus |
| Right stick | Look, press to center the view |
| Bottom (A / ×) | Jump, click the menu pointer or confirm a D-pad selection |
| Right (B / ○) | Use or swim down, back out of menus |
| Triggers, left and top face buttons | Right trigger or left button for primary, left trigger or top button for secondary |
| Left and right shoulders | Previous and next item |
| Back / View | Call the Cheshire Cat |
| Start / Options | Pause, resume or skip a scene |
| D-pad | Select an item, hold the left stick button and press a direction to assign the held item |
| Right stick button + bottom / right | Quickload / quicksave |

Left-stick speed follows how far you tilt it. A diagonal reaches the same full movement command as straight ahead. Inside the radial dead zone Alice stays still. Adjust **Settings → Gamepad → Stick dead zone** if she moves when you release the stick.

In **Load/Save**, move between thumbnails with the D-pad and turn pages with the shoulders. Confirm loads the selected slot. During play, press the left face button (X on Xbox, Square on PlayStation) for a new save. With automatic Nintendo mapping use X at the top. The title screen lets you browse and load. Opening Pause with Start restores focus to your last selection. Move the left stick to switch to the pointer.

To reassign a button, open **Settings → Controls**, select an action and press the new button. Start cancels the prompt. Moving a gamepad button to another action keeps your keyboard and mouse bindings. Editing a keyboard key also leaves the gamepad alone. For example, you can add the left shoulder to Jump and keep using Space and the bottom face button. These choices are saved in the current profile.

The right column follows the last device you used. When navigating with the D-pad, press the button labeled **Clear** in the footer to remove the first displayed gamepad assignment. The column fits two buttons and adds a `+` if there are more. Clearing Swim Down from the shared button leaves Use in place. The sticks (`LS` and `RS`), Start and the right-stick save shortcuts are always available.

On the 2011 edition, **Controls → Controller** shows the current actions for the four face buttons, triggers and shoulders. The illustration uses the selected icon style. A cleared assignment reads `--`, and a custom command without a name in the retail menu reads `...`. The 2000 edition has the binding list only.

Menu prompts follow the last input device. They use the face-button labels SDL reports for the pad. Set `joy_labels` to 1 for Xbox, 2 for Nintendo, or 3 for PlayStation. The default 0 uses automatic detection. This changes only the labels. During play, hold the left stick button for the D-pad shortcut or the right stick button for quickload and quicksave. Use `+set joy_prompts 0` to hide prompts.

**Settings → Gamepad → Invert stick Y** defaults to Auto (`joy_invertY -1`), which follows the mouse preference. Choose Off (`0`) or On (`1`) to set the right stick independently. The choice leaves mouse and gyro motion unchanged.

Set `+set joy_gyro 1` to aim with a supported motion sensor. The sensor is off by default. `joy_gyroSensitivity` and `joy_sensitivity` scale gyro and right-stick look independently of mouse sensitivity. Both default to 1. The radial `joy_deadzone` defaults to 0.2. Use `+set in_gamepad 0` to disable the controller. Config and item shortcuts are saved per profile.

If the view drifts, choose **Settings → Gamepad → Calibrate gyro** or enter `joy_calibrate` in the console. Rest the pad on a still surface for three seconds. Calibration takes effect immediately, even with prompts disabled. Moving the controller or disconnecting it cancels the measurement. This action leaves gyro aiming switched off if it was off before.

Each game profile keeps the last eight calibrations by SDL device GUID and a checksum of the serial number, when available. Identical pads without serials share the same offsets. Use `joy_clearCalibration` to forget the connected pad. Launch with `+set joy_gyroPersist 0` to ignore stored offsets and keep new measurements in memory until disconnect. `just gyro` checks stationary bias, deliberate rotation, sensor loss, hotplug, persistence, opt-out and reset with virtual controllers.

Run `just controller` for both editions. The separate automation build connects a virtual SDL gamepad, starts New Game, jumps, walks, turns, aims with gyro samples, pauses, saves, reloads, disconnects with controls held and reconnects. The next replay assigns a D-pad shortcut, remaps a shoulder button and unbinds the other one. A fresh launch checks all three settings and uses the custom jump binding. These tests exercise SDL and the game without a physical pad. `just controller-prompts` compares the same menu and gameplay frames with prompts enabled and disabled at 4:3 and 16:9.

The [gamepad route](tests/port/controller-village.txt) also plays the village on medium from a fresh profile. It uses both sticks, the right trigger and the jump button, crosses the gap and holds the left stick through the transition into Pandemonium. A second process reopens the automatic save and continues with a newly connected pad.

Run `just campaign --controller --restore` to keep playing with the same pad through [Pandemonium](tests/port/controller-pandemonium.txt) and [the splitting room](tests/port/controller-fortress1.txt). The route starts with the default stick settings, picks up the gnome key, boards the airship and reaches Fortress 2. Follow it with `just campaign-app --controller --restore` to replay that journal in the signed app. Both checks use a virtual SDL device. Physical controller feel and motion-sensor accuracy still need a hands-on check.

### Widescreen

Choose **Settings → Video → Fullscreen → Apply** or use **F11**, **Command-Return**, **Option-Return** or the green window button. The resolution selector sets the windowed size. Fullscreen uses the desktop size. Alice remembers the selection in each profile. The window is resizable. To choose a mode on launch use `just play --fullscreen` or `just play --windowed --size 1280x720 +set r_mode 0`. Hidden runs always stay off screen.

On macOS, window sizes are in points. Retina displays render at full pixel density by default, including in fullscreen. Use `+set r_highDpi 0` on launch to reduce GPU load. Hidden captures always use the requested pixel size. Mode 0 remembers your custom window dimensions in `r_customwidth` and `r_customheight`. The original mode -1 and obsolete preset indices fall back to mode 0.

`just fullscreen-check` is a visible test. It starts in a window, toggles fullscreen over New Game, clicks the same menu item after the resize, returns to a window, then enters fullscreen while walking. It also exercises Cancel and Apply in the original Video menu, checks that play stays paused throughout and reopens preset and custom window sizes after a restart.

To switch modes with a gamepad, pause with Start, use the left stick or D-pad to open **Settings → Video**, toggle **Fullscreen** and choose **Apply**. Press Start to back out. `just fullscreen-controller` performs that round trip on the actual desktop with a virtual pad and a temporary profile. It also cancels a change, relaunches in fullscreen, switches back to a window and walks after each transition. Add `--dpad` to navigate without moving the pointer, or `--antialias` to check the render targets at each size. The fullscreen tests briefly switch macOS Spaces.

Run `just fullscreen-app --dpad --antialias` to check the signed app. It compares the visible Fullscreen check mark before and after each toggle, including after Cancel. The 2000 disc lacks the remaster's focus texture, so the port tints the check mark and slider thumb instead. Use `--gamepad` for the analog pointer or omit both input flags to test keyboard and mouse.

Fresh profiles use the original PC limit of 85 fps. Set `+set com_maxfps 60` to change the cap or `+set com_maxfps 0` to remove it. The limiter sleeps on a monotonic clock and carries fractional frame time forward. `just pacing` checks the 85 fps and 30 fps caps, uncapped play and fixed-time replays.

Widescreen is automatic. Try `just play --size 1920x1080 +set r_mode 0` to use a specific window size. The camera keeps its original vertical framing and shows more of the world at the sides. A 90° horizontal view at 4:3 becomes 106.26° at 16:9. Scripted cameras and zoom use their own angles. The original view stays intact at 4:3.

The HUD vials follow the screen edges. On wide displays, `+set ui_consoleHUD 1` moves both vials and the quicksave camera in from the edges. Menus, the cursor and the opening movie share a centered 4:3 area. Save thumbnails use the central 4:3 view. Ordinary screenshots retain the full frame. See the [display changes and references](PRIOR_ART.md#widescreen).

The pause button slides into place in half a second at every window size. Alice blinks on the original 20 Hz clock in Settings. `just menu-timing` checks both animations at 20 and 50 frames per second using the original menu files. It also chooses a difficulty during the fade and checks that the menu clears before the opening movie.

With ImageMagick installed, `just widescreen` plays the opening on both editions and compares real frames against 4:3 at the same height. It checks 16:10, 16:9, 21:9 and 1366 × 768, including menu clicks, the movie, a scripted camera, gameplay, both vials, a quicksave and the pause menu. Inspect `build/widescreen/<edition>/<size>/` for the captures.

### Character textures

The 2011 edition loads all 30 replacement textures from your `pak5_mod.pk3`, including the nine Cheshire Cat, Card Guard and Mock Turtle skins stored under different names. To play with the original art, launch with `just play +set fs_remasteredModels 0`. This is a startup option. The disc edition always uses its own textures.

The [pack index](native/port/remaster.inc) keeps both names available and respects higher-priority mods. It never rewrites a pack. `just remaster` reads each texture through the game and checks its size and CRC against the local archives. It also checks a corrected archive, a custom pack, long filenames and both original-art configurations.

The renderer [samples nearby light](native/port/lighting.h) when a model lies in an entirely black grid cell. It preserves the model's world position for dynamic lights and switches to per-vertex shading only for lights within range. `just rendering` compares the light at the dice pickup in `centipede1` with an independent search of both retail maps and exercises near and distant lights in `grounds1`.

Fog, cinematics, lightmaps, projected lights and sky textures sample the edge texel at their borders. Fresh profiles use trilinear filtering, round texture sizes up and keep distant particles visible. To restore the earlier quality settings, add `+set r_textureMode GL_LINEAR_MIPMAP_NEAREST +set r_roundImagesDown 1 +set cg_particledistanceratio 150`. Existing saved preferences take precedence over defaults.

Brightness in Settings → Video updates only the game window. The renderer applies the original 256-entry gamma ramp after antialiasing and includes it in captures. Set `+set r_gamma 1` for an identity ramp with the default overbright setting. `+set r_ignorehwgamma 1` keeps the older texture-only path. Neither path changes the system display calibration. `just gamma` uses ImageMagick to compare the rendered pixels with the expected curve and checks the retail slider and saved preference.

For smoother edges, add `+set r_multisamples 4` (MSAA) or `+set r_ssaa 1.5` (supersampling). Both are optional and can be combined or changed in the console during play. The defaults are `0` and `1`. The port limits MSAA to the GPU's supported sample count and caps each dimension at twice the window size. Large displays may use fewer samples or a smaller scale to keep the scene buffers within 384 MiB. The console reports the resulting settings.

`just antialias` checks edge coverage, clipping, depth, stencil, screenshots, save thumbnails and fallback with GL extensions disabled. `just fullscreen-check --antialias` exercises both filters across desktop and windowed sizes using a temporary profile.

On fresh profiles, the renderer submits indexed batches (`r_primitives 2`), keeps more geometry at a distance (`r_lodbias -2`, `r_lodCurveError 4096`, `r_subdivisions 1`) and requests vertical sync (`r_swapInterval 1`). Hidden tests disable the swap interval. Mipmapped textures request 16× anisotropic filtering, capped at the driver maximum. Use `+set r_ext_max_anisotropy 1` to turn it off. `just rendering` checks the active filters and the original settings on both editions.

### Moving platforms and cinematic cameras

The three sinking platforms in `tower2` stop at their 64-unit limit and move at most four units per physics step. An animated camera follows Alice’s origin tag even if all eight prop slots are occupied. `just scenes` tests both editions with a separate automation build. It places Alice on each platform, checks every step and verifies that all three switches lift the water by 256 units in five seconds each. It also compares two copies of the camera as she moves, one attached normally and one without a free slot.

### Relocatable release

Run `just standalone` to build a release under `build/install`. Copy the whole directory and launch `bin/alice --data "/path/to/Alice"`. Keep both native modules beside the executable. The build links the pinned SDL 3.4.18 and SDL3_mixer 3.2.4 archives statically and includes their licenses. No Homebrew runtime, retail files or Windows code are needed in the install. The player supplies the game data separately.

For an offline build set `ALICE_SDL_ARCHIVES` to a directory containing `SDL3-3.4.18.tar.gz` and `SDL3_mixer-3.2.4.tar.gz` from their GitHub releases. [CMake](native/cmake/Dependencies.cmake) checks both SHA-256 digests. The normal `just port` developer build still uses system SDL packages.

`just relocate` checks the file list and, on macOS, the linked libraries. It copies the install into a temporary path containing a space and runs both retail gameplay sessions from outside the project.

### Cross-build Windows x64 from macOS

Install LLVM and LLD 22, MinGW-w64 and Ninja. Use Clang for the recovered C++ sources. On this Mac the Homebrew setup is

```sh
export PATH="$(brew --prefix llvm@22)/bin:$(brew --prefix lld@22)/bin:$PATH"
export MINGW_ROOT="$(brew --prefix mingw-w64)/toolchain-x86_64"
just win64
```

This uses the same staging, engine, modules and SDL releases as the Mac install. [The toolchain](native/cmake/mingw-clang.cmake) selects the MinGW C++ runtime and static thread support. The [audit](tools/verify_install.py) checks the x64 file format, system imports and both exported entry points under `build/windows/bin`. Windows gameplay has not been tested.

### Play and save checks

`just map-grid` checks all 36 levels with both retail data sets in the signed Mac app and a Debug build with AddressSanitizer. On this Mac the first sanitizer configure uses Homebrew LLVM 22 for `CC` and `CXX`. Each combination uses three fresh processes per build, one for a clean launch, one to save and one to restore. The launch clock advances by 33 ms per frame so the game gets the same random seed on fast and slow starts.

The [comparison](tools/map_grid.py) checks the saved player fields against the fresh load, every release snapshot against the corresponding Debug frame, the audio reports and all three final PNGs on the same GPU. The [launch table](progress/launches.tsv) and [restore table](progress/checkpoints.tsv) contain only the measured state. The dashboard reads local images from `build/evidence` and `build/checkpoints-asan`.

Level saves buffer the small writes and backward seeks used to fill in each object's size, then write the finished `.sav` on close. `just save-io` measures direct and buffered writes separately. A third run mirrors each call to a temporary file and checks the file on disk before a fresh process loads it. All three independent processes must produce identical level archives. To compare builds too, add `--reference-binary build/automation-asan/alice` after building the sanitizer target. The timings cover the archive writer, excluding thumbnail capture. Logs stay in `build/save-io`.

`just session` exercises both English data sets with a disposable profile and an offline stereo mix. The [title replay](tests/port/title.txt) clicks through New Game and medium difficulty, starts the opening movie and walks in the village. The [control replay](tests/port/session.txt) jumps, looks, walks, pauses and saves with F4. It moves away and reloads with F1 twice. A new process opens the save and continues. The checks compare map, position, view angles, difficulty and health. The logs, final frames and WAV files stay in `build/sessions/<edition>`. Use `--edition disc-2000` or `--edition win-2011` for one installation. Use a separate profile for this port. Interchange with original Windows saves is unverified.

The longer `just session --scene campaign` check is included in `just session`. It [plays from New Game through the village exit](tests/port/village-exit.txt) with keyboard and mouse input. It sets mouse sensitivity and yaw, skips some scenes with Escape, and never issues a map, save or gameplay console command during the traversal. A new process opens the automatic Pandemonium save, recovers its persistent data and walks again. Both retail editions carried 58 health, 100 mana and the same inventory across the exit.

The server saves while Alice is moving. Time, health, mana, position, velocity and view angles matched immediately across serialization. At the same later simulation time the two resting positions were 0.202 units apart. The test checks this separately with a 0.25-unit bound. The stationary village quickload check retains its 0.01 tolerance.

To replay a file yourself, use `--frames N --step 50 --script path.txt`. Each non-comment line gives the frame (starting at 1), action and argument. Frames must be in order. Use `down W`, `up W`, `move dx dy`, `press 1`, `release 1` or `wheel -1` for SDL events. Wheel amounts can include fractions and multiple steps. Append `flipped` to simulate an inverted SDL direction. Use `sample label` to log the resulting snapshot, `capture path.png` for the next rendered frame or `cmd text` for an engine console command. During a scripted run, the window ignores live keyboard, mouse and gamepad input. You can still resize or close it. The optional step advances both input timestamps and the movie clock by a fixed number of milliseconds. Normal play uses real time.

Gamepad journals start with `pad attach`. Send buttons as `pad a 1` and `pad a 0`, and axes as signed values between −32768 and 32767. Center sticks with zero. Release a trigger with `pad righttrigger -32768`. A zero trigger value is half pressed. Use `pad detach` to disconnect during playback. The virtual device stays local to the game process.

For AddressSanitizer, run the following on the first configure. The module test intermittently crashed inside the Apple sanitizer when reopening a dynamic library, even without game data. Upstream LLVM 22 passed the same test and both retail sessions with instrumentation enabled.

```sh
llvm="$(brew --prefix llvm@22)/bin"
CC="$llvm/clang" CXX="$llvm/clang++" just sanitize
```

### Campaign verification

Both original runs follow the same [39 visits to 36 maps](tests/port/campaign.tsv), including three returns through different entrances. The recordings carry network snapshots. They give us the route and spawn positions, while live gameplay needs its own inputs.

| Command | What it verifies |
|---|---|
| `just campaign-reference` | Checks all 105 [original recordings](tools/README.md#recordings) against the native client and compares both routes with the fixture. Requires the two local ZIPs and 2000 media. |
| `just campaign --difficulty easy` | Plays from New Game through all 38 exits, [the mirror rooms](tests/port/easy/keep-exit.txt), [both Queens](tests/port/easy/qlair-ending.txt), the entire ending movie and credits, then returns to the main menu. |
| `just campaign --difficulty medium` | Plays New Game on medium through the village, [Pandemonium](tests/port/pandemonium-exit.txt) and the [splitting room](tests/port/fortress1-exit.txt) to `fortress2`. Uses keyboard and mouse events, including Escape to skip some scenes. |
| `just campaign --controller --restore` | Plays the same three exits on medium with an SDL gamepad, checks the key and ship sequence, then reopens all four saves. Results go under `input/controller/`. |
| `just campaign --mode probe --restore` | Exercises all 38 transitions in order and opens each automatic save in a fresh process. It invokes 26 level-change effects and twelve script map commands directly, bypassing the puzzles, fights and trigger conditions that lead to them. |

The easy route finished on both editions with keyboard and mouse events, including Escape for some earlier scenes. It takes 125,192 fixed 50 ms ticks and uses no console commands, reloads or assisted exits. The [ending checks](tools/campaign_ending.py) follow the attached Queen as she moves, verify combat damage and the second Queen’s scripted death, and require all 1,952 movie frames before the credits. The final Escape returns to the main menu.

`just campaign` runs both difficulties and the assisted probe against both editions using disposable profiles. Use `--mode input` for the two input routes. Add `--restore` to reopen every automatic save in a fresh process, or `--edition disc-2000` or `--edition win-2011` to select one edition. The easy run writes 40 saves including the opening village and the checkpoint between the Queens. Each run leaves a log, a replay script and a verified visit table under `build/campaign/<edition>/` in `input/` (medium), `input/easy/` or `probe/`. The [test driver](tools/README.md#campaign-driver) is built separately from the app.

Run `just seek` after the easy campaign to check the same journal while drawing every 60th frame. The rehearsal matches 296,915 observations per edition, including every tick of player state.

To check the signed Mac build, run `just campaign --difficulty easy` followed by `just campaign-app --restore`. The app plays the same journal without the test hooks. Both editions matched 11,670 sampled states, all save events and the mixer counts. All 40 saves on each edition reopened in fresh app processes.

### Audio and movies

`just movies` plays each studio logo, the opening and the ending to completion in both editions. It counts frames in the retail RoQ files independently and checks the decoder count, elapsed ticks, a captured picture and soundtrack startup. Use `just movies --step 17` for a 17 ms clock instead of the default 50 ms.

The mixer keeps 16-bit effects at their source precision by default. `+set s_loadas8bit 1` enables the original conversion. Jump requests during scripted scenes are ignored. `just controller` checks both sample formats and listens for the jump effect before and after the first conversation.

Both editions use the [2000 demo's weighted sound selection](BUILDS.md#randomized-sound-in-the-demo-engine). Run `just aliases` to compare selections with the original x86 routines. After `just campaign --mode input`, run `just aliases --gameplay build/campaign` to confirm both card impact variants reached the mixer in each edition. The sound checks also play the opening with `s_initsound 0` and require a rendered movie without audio errors.

`just soundcheck` and `just soundcheck --edition disc-2000` exercise the menu, the opening RoQ movie with an MP3 soundtrack, and the village through the end of the first conversation. Logs, PNGs and 48 kHz stereo mixes stay under `build/audio/<edition>`. The checks require the expected categories of sample starts and non-silent stereo output.

[The audio stager](tools/audio_policy.py) takes channel allocation, looping, dialogue, obstruction, mood changes and fades from the pinned Windows project. [The native driver](native/port/audio.c) implements sample playback, panning, distance attenuation and pitch with SDL3_mixer. It uses stereo audio and does not reproduce EAX, hardware reverb or speaker-specific effects. The offline mixer advances once per simulation frame for tests. Normal play uses the system audio device.

## Build the native simulation

On macOS, install the command line developer tools, CMake, Ninja, just and uv. The first command creates a local Python environment and fetches the [pinned reconstruction](https://github.com/Wemino/Alice1-decomp/tree/9266deaeffdd553f525b863ee0f1ca5936e5c6d0). The native tests need no game discs or Windows compilers.

```sh
just setup
just test
build/native/alice-move-2000
build/native/alice-move-2011
```

The [stager](tools/stage_native.py) checks five source hashes and generates both editions under `build/native/recovered`. It uses the complete movement unit, the recovered system math file and the needed vector definitions from a file that also contains naked x86 assembly. The 2000 variant applies the [movement patch](overlays/movement/pmove-2000.patch) with [three audited changes](PRIOR_ART.md#a-compiler-experiment-that-worked). The host supplies logging and world queries. Commands, acceleration, collision response, gravity and water movement run through recovered code.

## Build the recovered modules

Run `just modules` with the native build dependencies installed. [The port stager](tools/stage_port.py) exports the pinned source to a temporary directory and applies the [source overlays](overlays/README.md) to produce `build/port/source`. It omits an unused splash routine that embeds art from the Windows executable. In-game loading screens read the mounted media. The two shared libraries retain separate globals. A native C host loads both twice and verifies the API tables, callbacks and shared entity size.

Run `just dashboard` to follow the [checked progress ledger](progress/README.md) at <http://127.0.0.1:4186/>.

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

## Credits and sources

- **Original game.** Rogue Entertainment developed *American McGee’s Alice*. Electronic Arts published it in 2000.
- **Engine and game code.** Our [build](tools/fetch_source.py) starts from Wemino’s initial Alice1-decomp commit, `9266dea`. The reconstruction draws on id Software’s [Quake III Arena](https://github.com/id-Software/Quake-III-Arena) and Ritual Entertainment’s [FAKK2 SDK](https://github.com/a1batross/fakk2-sdk/tree/445026040df3131e5ee696b1675370269b363818). Our [source inventory](PRIOR_ART.md#source-inventory) documents the shared SDK code. Redistribution permissions remain unresolved.
- **Widescreen and fixes.** Wemino’s VorpalFix guided the [native backport](VORPALFIX.md). The [Widescreen Gaming Forum’s Alice report](https://www.wsgf.org/dr/american-mcgees-alice) supplied reference field-of-view angles for 16:10 and 16:9.
- **Native platform support.** [SDL3](https://github.com/libsdl-org/SDL) and [SDL3_mixer](https://github.com/libsdl-org/SDL_mixer) provide windowing, input and audio. The Mac app includes both licenses.
- **Binary and format research.** We compare the port against the original Windows releases and the [official Mac 1.1.2 update](tools/README.md#mac-names). [themuffinator’s fnTech3](https://github.com/themuffinator/fnTech3/tree/94ec8326b987c0f91c6bafb3b8a1b1f099714e32) provided retail fingerprints, format research and the message codec used by our [independent recording checker](tools/check_replays.cpp).
- **Campaign reference.** [Andres “Mad Andy” Montalbetti’s Easy and Nightmare runs](https://speeddemosarchive.com/AmericanMcGeesAlice.html), archived by Speed Demos Archive, supplied the 105 recordings we used to establish the [campaign route](tests/port/campaign.tsv). We recorded separate inputs for the [native playthroughs](#campaign-verification).

## Research

- [Build choice, evidence and remaining gaps](BUILDS.md)
- [Prior art, platform boundaries and source provenance](PRIOR_ART.md)
- [Individual experiments and reproduction notes](tools/README.md)

The reconstructed source has an [unresolved provenance question](PRIOR_ART.md#what-to-take-from-existing-work). Patches include context and removed lines from the pinned reconstruction. Keep complete upstream files and generated content out of commits while that review is open.
