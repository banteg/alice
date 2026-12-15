# Alice

This native port of *American McGee’s Alice* builds on **[Wemino’s Alice1-decomp](https://github.com/Wemino/Alice1-decomp/tree/9266deaeffdd553f525b863ee0f1ca5936e5c6d0)**. We compile that reconstruction of the 2011 Windows release with [our portability changes](overlays/port) and a [native SDL host](native/port).

The native Apple silicon app runs the recovered engine, server, game, client, UI and OpenGL renderer. It plays both retail editions with your own data and supports four languages on the multilingual 2011 release. The [Windows x64 build](DEVELOPING.md#cross-build-windows-x64-from-macos) uses the same game and SDL host. Windows gameplay is untested. See [gameplay checks](DEVELOPING.md#test-the-port) for map and campaign coverage. Retail files, compilers, the external reconstruction and generated source stay local.

We adapted fixes and options from **[Wemino’s VorpalFix](https://github.com/Wemino/VorpalFix/tree/050ca242337705c74a5f3a6e27310e3eeb71093f)** directly in the engine and SDL host. See [credits and sources](#credits-and-sources) for the engine’s history and the work behind our verification.

You can also [play in a browser](https://alice.banteg.xyz/) using the same game files. See the [development guide](DEVELOPING.md) for incremental builds, testing and replaying recorded games.

## Play in a browser

Open [alice.banteg.xyz](https://alice.banteg.xyz/) in a recent desktop Chrome or Firefox with WebGL 2 enabled. Drop your [game folder](#game-data-and-saves) anywhere on the page or click **Choose game folder**, select a language if offered, then click **Play**. The picker may call this an upload. The player reads files on demand from your computer and never sends them to the server. Choose the folder again each time you start.

If you have a [local web bundle](deploy/STREAMING.md#local-web-bundle), drop `Alice-Web.zip` or `Alice-Web-Compact.zip` onto the page, or click **Open web ZIP**. The player reads either ZIP directly. You can also drop the extracted folder. Both English bundles share saves with the 2011 installation. For other archives, extract the game folder first.

A [private streaming build](deploy/STREAMING.md) can also offer **Play in English**. It loads the 2011 game data as you play. Selecting local files uses them exclusively.

To host it locally, install Emscripten, CMake, Ninja, just and uv. With `emcmake` on your path, run these commands from the repository root.

```sh
just setup
just web-serve
```

Open [127.0.0.1:8080](http://127.0.0.1:8080/). Saves on localhost and the hosted site are separate.

Click the game to capture the mouse and press **Esc** to release it. If the browser denies capture, move the pointer inside the game to look around. Pause and resume to try capture again.

Use **Fullscreen** below the game or Alt/Command-Enter to fill the screen. Press a button on a standard gamepad to activate it. **F4** saves and **F1** loads.

Use **Quit** to finish writing saves before closing the tab. The browser stores settings and saves separately for each edition. Keep the same browser profile, address and port to see them again. Clearing site data or ending a private browsing session removes them. Only one tab can play at a time.

If browser storage fails, keep the tab open. Free some space and click **Retry save**. If quitting fails, you can retry or **Download saves** to keep a ZIP of the current edition’s save files. The download uses the native profile layout. Discarding changes closes the player and loses any progress since the last successful browser write.

See [WebAssembly development](DEVELOPING.md#webassembly) for build details, browser checks and limitations. The [source provenance review](PROVENANCE.md) remains open.

## Play on macOS

### Build the Mac app

Install Apple's command line developer tools, CMake, Ninja, just, uv and librsvg. The last dependency renders the original [app icon](native/macos/Alice.svg) at build time. You can build the app without retail data or Windows executables.

```sh
just setup
just app
open build/Alice.app
```

The app targets macOS 12 by default and was tested on Apple silicon with macOS 27.2.1. This is a local build without a Developer ID or notarization. Keep it private while the [source provenance review](PROVENANCE.md) remains open.

### Game data and saves

Choose the installation folder, its `bin` folder or `base` itself when Alice first opens.

- **2000 discs.** Put `pak0.pk3`, one of `pak1_large.pk3` or `pak1_small.pk3`, `pak2.pk3`, `pak3.pk3` and `pak4_english.pk3` together in `base`.
- **2011 release.** Keep the full `bin/base` tree including loose files.

Alice remembers the folder after a successful startup. If the folder moves, the picker opens again. Hold Shift while starting Alice or pass `--choose-data` to switch editions. Cancelling leaves the previous selection intact.

If you have the [local reference sets](DEVELOPING.md#prepare-private-references), press Command-Shift-G in the picker and enter the full path to `.local/refs/win-2011` or `.local/refs/disc-2000`.

Press **F4** to quicksave and **F1** to reload. Open **Load/Save** from the pause menu to browse automatic and manual saves. The newest slot is selected when you open the menu. F4 and F1 use a separate quicksave. Quick actions are ignored while the menu slides in or out. Once a fatal fall begins, the game blocks saving even if the health meter still looks full.

If a save fails, check free space and write permissions before retrying. Alice keeps the previous slot during an overwrite and rolls back interrupted replacements at startup. When copying a native profile, include the hidden `save/.alice` directory with the rest of the save folder.

On macOS, Alice stores user data in `~/Library/Application Support/Alice/Alice`. It contains `media.txt` and separate `2000/base` and `2011/base` directories for settings and saves. Pass `--user-dir DIR` to relocate that entire structure. The `--profile DIR` option overrides the profile for a single run and leaves the remembered choice alone. If you used the old shared default profile, use `--profile "$HOME/Library/Application Support/Alice/Alice"` with the corresponding media. The launcher does not move old saves. Use a separate profile for this port. Interchange with original Windows saves is unverified.

### Launch options

To use the options below, run the app executable from the project directory. Put launcher options such as `--data` and `--language` before engine commands such as `+map` and `+set`. With the multilingual 2011 edition selected, this example starts Alice in French with the studio logos enabled.

```sh
build/Alice.app/Contents/MacOS/Alice --language fr +set ui_originalIntro 1
```

### Optional startup screens

Use `+set ui_originalIntro 1` to play the EA and Rogue logos after the legal screen. Escape during a logo skips the rest of the sequence. Add `+set ui_consoleTitle 1` for the localized 2011 title artwork and prompt. Continue with Return, Space, Escape, a left click, or the controller’s Start or bottom face button.

Both choices are off by default and saved in the active profile. Set either value to `0` to turn it off again. Missing artwork falls back to the main menu. A direct map or save launch bypasses the sequence.

### Languages

English is the default. With a complete 2011 installation, use `--language de`, `--language fr` or `--language es` for German, French or Spanish. The French defaults use ZQSD and a separate `config_pc_fra.cfg`. The other languages share `config.cfg`. The launcher still needs the English base data.

Alice loads the selected stock pack from `base/loc`, then any additional PK3 files in `base/loc/INT`, `DEU`, `FRA` or `ESN` for that language. Later filenames win within each directory. Profile packs take precedence over installed packs. Put your own translations in the profile to keep the installation untouched.

### Game data corrections

Alice corrects missing or mismatched dialogue timing for the English Cheshire Cat, the Spanish Caterpillar and the Queen in German, French and Spanish.

The Pale Realm knight board has working directional arrows. In the Garden, the Cat and music return after the bridges collapse and the exit opens when the ice breaks. Skipping the Fortress drawbridge scene stops its sound. Skipping the Funhouse ending keeps Alice in the shot as the floor gives way. In the Keep, only the first portrait you hit counts on each attempt. The correct portrait shatters.

The port checks the selected files before making changes in memory. Use `+set com_retailData 1` at launch to keep the original behavior. A save keeps the scripts it started with. To pick up a script fix, enter the affected level from an earlier save.

### Advanced and gamepad settings

**Settings → Video** controls fullscreen, window size and brightness. The two buttons below the illustrated head open these additional pages.

- **Advanced** controls MSAA, supersampling, the frame limit, camera smoothing, vertical sync, cutscene letterboxing, the console HUD, startup logos and cursor scaling. The 2011 edition also offers its console title screen.
- **Gamepad** controls prompts, button icons, face-button layout, stick sensitivity, vertical inversion, the stick dead zone, gyro aiming and gyro speed.

Choose **Apply** to keep changes. **Cancel** and Escape restore the previous values on that page. Startup choices take effect at the next launch. Camera smoothing defaults to the original 0.8. Choose 0.685 for the VorpalFix setting. The engine stores the complementary value in `cg_camerascale`, so those choices correspond to 0.2 and 0.315.

Leave **Letterbox** checked for the original in-engine cutscene bars. Clearing it (or using `+set cg_letterbox 0`) removes the bars and narrows the cinematic field of view by the VorpalFix factor of 1.11. Pre-rendered movies and gameplay keep their normal framing.

Use D-pad up and down to move between settings, left and right to change a value, and confirm to toggle a checkbox or press a button. Back cancels the page.

### Console

Press the backtick key to open and close the console during play. New profiles also bind F2 for keyboards without a convenient backtick. Type a command such as `bind F8 toggleconsole` and press Return to choose another key. Saved bindings take precedence on later launches. Use `+set ui_console 0` to disable the console or `+set ui_console 1` if an older profile disabled it. Opening the console leaves developer mode off.

### Mouse and focus

The **Invert mouse** checkbox in Settings changes only the sign of `m_pitch` when you choose Apply. Back and Cancel leave it untouched. A custom vertical sensitivity survives both the change and a restart.

The pointer scales with the menu. Clear **Settings → Advanced → Scale cursor** or pass `+set ui_scaleCursor 0` to keep the original 16 × 32 pixels. D-pad navigation hides the pointer until you use the mouse or left stick again.

The mouse uses SDL relative motion, with the two side buttons available as `MOUSE4` and `MOUSE5`. Slow motion carries fractional movement forward on each axis. Opening or leaving a menu resets it so pointer motion cannot turn the camera. Each full wheel notch sends one press and release, including combined scrolls. Partial wheel steps reset when the direction changes. Losing focus clears partial steps, releases held input and stops gyro calibration.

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

Each game profile keeps the last eight calibrations by SDL device GUID and a checksum of the serial number, when available. Identical pads without serials share the same offsets. Use `joy_clearCalibration` to forget the connected pad. Launch with `+set joy_gyroPersist 0` to ignore stored offsets and keep new measurements in memory until disconnect.

Controller tests use virtual SDL devices. Physical controller feel and motion-sensor accuracy still need a hands-on check.

### Widescreen

Choose **Settings → Video → Fullscreen → Apply** or use **F11**, **Command-Return**, **Option-Return** or the green window button. The resolution selector sets the windowed size. Fullscreen uses the desktop size. Alice remembers the selection in each profile. The window is resizable. To choose a mode on launch use `--fullscreen` or `--windowed --size 1280x720 +set r_mode 0`.

On macOS, window sizes are in points. Retina displays render at full pixel density by default, including in fullscreen. Use `+set r_highDpi 0` on launch to reduce GPU load. Mode 0 remembers your custom window dimensions in `r_customwidth` and `r_customheight`. The original mode -1 and obsolete preset indices fall back to mode 0.

To switch modes with a gamepad, pause with Start, use the left stick or D-pad to open **Settings → Video**, toggle **Fullscreen** and choose **Apply**. Press Start to back out.

Fresh profiles use the original PC limit of 85 fps. Set `+set com_maxfps 60` to change the cap or `+set com_maxfps 0` to remove it.

Widescreen is automatic. Try `--size 1920x1080 +set r_mode 0` to use a specific window size. The camera keeps its original vertical framing and shows more of the world at the sides. A 90° horizontal view at 4:3 becomes 106.26° at 16:9. Scripted cameras and zoom use their own angles. The original view stays intact at 4:3.

The HUD vials follow the screen edges. On wide displays, `+set ui_consoleHUD 1` moves both vials and the quicksave camera in from the edges. Menus, the cursor and the opening movie share a centered 4:3 area. Save thumbnails use the central 4:3 view. Ordinary screenshots retain the full frame. See the [display changes and references](DEVELOPING.md#widescreen-and-fullscreen).

### Character textures

The 2011 edition loads all 30 replacement textures from your `pak5_mod.pk3`, including the nine Cheshire Cat, Card Guard and Mock Turtle skins stored under different names. To play with the original art, launch with `+set fs_remasteredModels 0`. This is a startup option. The disc edition always uses its own textures.

### Graphics settings

Fog, cinematics, lightmaps, projected lights and sky textures sample the edge texel at their borders. Fresh profiles use trilinear filtering, round texture sizes up and keep distant particles visible. To restore the earlier quality settings, add `+set r_textureMode GL_LINEAR_MIPMAP_NEAREST +set r_roundImagesDown 1 +set cg_particledistanceratio 150`. Existing saved preferences take precedence over defaults.

Brightness in Settings → Video updates only the game window. The renderer applies the original 256-entry gamma ramp after antialiasing and includes it in captures. Set `+set r_gamma 1` for an identity ramp with the default overbright setting. `+set r_ignorehwgamma 1` keeps the older texture-only path. Neither path changes the system display calibration.

For smoother edges, add `+set r_multisamples 4` (MSAA) or `+set r_ssaa 1.5` (supersampling). Both are optional and can be combined or changed in the console during play. The defaults are `0` and `1`. The port limits MSAA to the GPU's supported sample count and caps each dimension at twice the window size. Large displays may use fewer samples or a smaller scale to keep the scene buffers within 384 MiB. The console reports the resulting settings.

On fresh profiles, the renderer submits indexed batches (`r_primitives 2`), keeps more geometry at a distance (`r_lodbias -2`, `r_lodCurveError 4096`, `r_subdivisions 1`) and requests vertical sync (`r_swapInterval 1`). Mipmapped textures request 16× anisotropic filtering, capped at the driver maximum. Use `+set r_ext_max_anisotropy 1` to turn it off.

The renderer closes gaps between neighboring surfaces at map load. These can show up as gaps under mushroom caps in the Pool of Tears or bright lines between pieces of a wall. Use `+set r_stitchCurves 0` for the original curved meshes and `+set r_weldFaces 0` for the original flat faces.

### Audio

Alice plays stereo audio through the system device. EAX, hardware reverb and speaker-specific effects are unsupported. The mixer keeps 16-bit effects at their source precision by default. `+set s_loadas8bit 1` enables the original conversion.

## Credits and sources

- **Original game.** Rogue Entertainment developed *American McGee’s Alice*. Electronic Arts published it in 2000.
- **Engine and game code.** Our [build](tools/fetch_source.py) starts from Wemino’s initial Alice1-decomp commit, `9266dea`. The reconstruction draws on id Software’s [Quake III Arena](https://github.com/id-Software/Quake-III-Arena) and Ritual Entertainment’s [FAKK2 SDK](https://github.com/a1batross/fakk2-sdk/tree/445026040df3131e5ee696b1675370269b363818). Our [source inventory](PROVENANCE.md) documents the shared SDK code. Redistribution permissions remain unresolved.
- **Widescreen and fixes.** Wemino’s VorpalFix guided the [native backport](PROVENANCE.md). The [Widescreen Gaming Forum’s Alice report](https://www.wsgf.org/dr/american-mcgees-alice) supplied reference field-of-view angles for 16:10 and 16:9.
- **Native platform support.** [SDL3](https://github.com/libsdl-org/SDL) and [SDL3_mixer](https://github.com/libsdl-org/SDL_mixer) provide windowing, input and audio. The Mac app includes both licenses.
- **Binary and format research.** We compared the port against the original Windows releases and the [official Mac 1.1.2 update](PROVENANCE.md). [themuffinator’s fnTech3](https://github.com/themuffinator/fnTech3/tree/94ec8326b987c0f91c6bafb3b8a1b1f099714e32) provided retail fingerprints, format research and the message codec used by the archived recording checker.
- **Campaign reference.** [Andres “Mad Andy” Montalbetti’s Easy and Nightmare runs](https://speeddemosarchive.com/AmericanMcGeesAlice.html), archived by Speed Demos Archive, supplied the 105 recordings we used to establish the [campaign route](tests/port/campaign.tsv). We recorded separate inputs for the [native playthroughs](DEVELOPING.md#campaign-verification).

See [source history and verification](PROVENANCE.md) for findings and the archived research tools.
