# VorpalFix on macOS

The [configuration reader](https://github.com/Wemino/VorpalFix/blob/050ca242337705c74a5f3a6e27310e3eeb71093f/src/dllmain.cpp#L382-L469) at revision `050ca24` reads **72 options**. The [example INI](https://github.com/Wemino/VorpalFix/blob/050ca242337705c74a5f3a6e27310e3eeb71093f/VorpalFix/VorpalFix.ini) shows 44. The Mac port implements the behavior in the engine and SDL host. It does not load the Windows DLL or parse that INI. Use the [Mac controls and launch options](README.md#play-on-macos).

Three defaults differ visibly. New Mac profiles start with the PC title, camera smoothing of 0.8 and MSAA off. To try the upstream choices on 2011 data, enable Console title, choose 0.685 for Camera smoothing and request 8× MSAA in **Settings → Advanced**. The renderer may lower the sample count on a Retina display. Fullscreen always follows the desktop. The windowed size is independent.

The table separates the default argument in the upstream reader from the behavior on the Mac. The final column names a related `just` recipe. It can cover several options at once. Some Windows-only settings have a native lifecycle equivalent or no counterpart. The related launch test checks the app, without exercising Windows. Controller checks use virtual SDL devices. None of these rows establishes identical rendering on every GPU or tests a physical controller.

## Fixes

| Upstream key | Default | In INI | Mac behavior | Related check |
|---|---|---|---|---|
| `FixSoundRandomization` | `1` | — | Weighted alias selection uses the recovered random stream. The mixer receives distinct takes. | aliases |
| `FixHardDiskFull` | `1` | — | The free-space check reads the profile volume, preserves the 4 MiB cutoff and caps large counts before multiplication. | port |
| `FixSaveScreenshotBufferOverflow` | `1` | — | Readback uses packed rows and the save thumbnail has its own bounded dimensions. Includes 1366 × 768. | widescreen |
| `FixDisplayModeBufferOverflow` | `1` | — | The SDL host builds seven stable entries with an array limit. It never enumerates an unbounded list of monitor modes. | fullscreen-check |
| `FixPak5` | `1` | — | Nine incorrect paths in the 2011 archive resolve to the right skins. Higher-priority custom content still wins. | remaster |
| `FixBlinkingAnimationSpeed` | `1` | — | The title model opens and closes its eyes on the original timer at different render rates. | menu-timing |
| `FixStretchedHUD` | `1` | yes | A central 4:3 canvas keeps the vials, messages and save indicator proportional. | widescreen |
| `FixStretchedFMV` | `1` | yes | Movies preserve aspect ratio with black side bars. | widescreen |
| `FixStretchedMenu` | `1` | yes | The menu artwork, pointer coordinates and click targets share the same canvas. | widescreen |
| `FixDPIScaling` | `1` | yes | The view uses drawable pixels. Visible windows request high density by default. `r_highDpi 0` opts out. | fullscreen-check |
| `FixFullscreenSetting` | `1` | — | Each profile retains its actual window mode across relaunch and Settings changes. | fullscreen-check |
| `FixParticleDistanceRatio` | `1` | — | `cg_particledistanceratio 0` keeps effects visible at a distance. | rendering |
| `FixMenuAnimationSpeed` | `1` | — | Slides use the menu's logical coordinates at 4:3 and widescreen sizes. | menu-timing |
| `FixMenuTransitionTiming` | `1` | — | Starting the movie releases the difficulty menu. Quick actions wait for a stable menu state. | save-dates |
| `FixResolutionModeOOB` | `1` | — | Invalid saved selections fall back to the custom slot. The test includes an obsolete index of 999. | fullscreen-check |
| `FixCutsceneJumpSound` | `1` | — | Pressing jump during a cutscene no longer plays the jump sound. | controller |
| `FixPusherOvershoot` | `1` | — | Moving platforms stop at the scripted limit. The test rides the tower platforms. | scenes |
| `FixFrozenCameraRotation` | `1` | — | The cinematic camera keeps tracking Alice when all eight prop slots are occupied. | scenes |
| `FixUnfocusedCursorLock` | `1` | — | Unfocused windows release relative mode and clear held input and fractional motion. | mouse |
| `FixLocalizationFiles` | `1` | — | Localized strings, dialogue and language packs follow the selected language and pack priority. | localization |
| `FixUnlitModels` | `1` | — | Missing grid samples use a nearby lit sample within a bounded distance. | rendering |
| `FixCharacterShading` | `1` | — | World-space distance and overbright normalization keep distant lights from changing a character. | rendering |
| `FixSystemWideGamma` | `1` | yes | The brightness slider uses a lookup table on the resolved window image. It leaves desktop gamma alone. | gamma |
| `FixTextureDownscaling` | `1` | yes | `r_roundImagesDown 0` preserves detail in non-power-of-two textures. | rendering |
| `FixFrameRateLimiter` | `1` | yes | SDL timing carries fractional nanoseconds forward and sleeps between frames. | pacing |
| `FixMouseWheel` | `1` | — | The event queue preserves partial notches, combined scrolls, direction changes and press/release order. | mouse |
| `FixTextureClamping` | `1` | — | Edge sampling prevents wrap at fog, sky, lightmap and movie boundaries. | rendering |
| `FixLongPk3FileNames` | `1` | — | A 101-byte member name loads. An oversized entry is skipped and the following member still loads. | remaster |
| `FixYear2038Crash` | `1` | — | Unsigned archive timestamps sort through 2106. The tests include equal timestamps. | save-dates |
| `FixWindowBackgroundFlash` | `1` | — | The renderer clears and presents black before revealing the window. The transition test checks mode changes. Individual compositor frames are unmeasured. | fullscreen-check |
| `OptimizeSaveSpeed` | `1` | yes | Buffered archives match direct writes through seeks, overwrites and a fresh restore. | save-io |

## Input

| Upstream key | Default | In INI | Mac behavior | Related check |
|---|---|---|---|---|
| `CustomControllerBindings` | `1` | yes | Stick presses provide item assignment, centering, quickload and quicksave. The Controls menu shows and edits pad assignments separately from the keyboard and mouse. | controller |
| `UseMouseRawInput` | `1` | yes | SDL relative motion uses unscaled deltas and keeps subpixel remainders on both axes. | mouse |
| `EnableMouse45` | `1` | yes | The two side buttons bind as `MOUSE4` and `MOUSE5`. | mouse |
| `CameraSmoothingFactor` | `0.685` | yes | Fresh profiles use the retail factor 0.8. Choose 0.685 in Advanced for the VorpalFix setting, equivalent to `cg_camerascale 0.315`. | settings |
| `DisableLegacyJoystickInitialization` | `1` | yes | SDL handles input. There is no Windows Multimedia joystick path in the Mac host. | controller |
| `UseSDLControllerInput` | `1` | yes | SDL3 discovers pads and handles hotplug. `in_gamepad 0` disables the device. | controller |
| `GyroEnabled` | `0` | yes | `joy_gyro 1` enables aiming. The Gamepad page also offers sensitivity and calibration. | gyro |
| `GyroCalibrationPersistence` | `1` | yes | Save offsets for up to eight devices per profile. Identical pads without serials can share offsets. `joy_gyroPersist 0` disables storage. | gyro |
| `InvertABXYButtons` | `1` | yes | Automatic layout follows Nintendo labels. `joy_swapButtons` accepts -1 for Auto, 0 for Off and 1 for On. | controller-prompts |

## General

| Upstream key | Default | In INI | Mac behavior | Related check |
|---|---|---|---|---|
| `LaunchWithoutAlice2` | `1` | — | The signed Mac executable starts directly from either installation. | app-check |
| `PreventAlice2OnExit` | `0` | yes | Exiting ends the app. The Mac host never launches the sequel. | app-check |
| `DisableWinsockInitialization` | `1` | yes | The local Mac game has no Winsock startup. | app-check |
| `Alice2Path` | `ALICE2_DEFAULT_PATH` | yes | Windows launcher setting. The Mac app has no sequel executable path. | app-check |
| `LanguageId` | `0` | yes | `--language en`, `de`, `fr` or `es` selects available data. The test disc carries English. | localization |
| `UseOriginalIntroVideos` | `0` | yes | `ui_originalIntro 1` enables both studio logos. The normal launch skips them. | startup |
| `Disable8BitAudioAsDefault` | `1` | — | Effects retain 16-bit samples by default. `s_loadas8bit 1` restores the lower precision. | controller |
| `UseConsoleTitleScreen` | `1` | yes | The PC title is the default. Set `ui_consoleTitle 1` for the localized 2011 console artwork when present. | startup |
| `DisableRemasteredModels` | `0` | yes | `fs_remasteredModels 0` selects the original art. | remaster |
| `CustomSavePath` | `""` | yes | `--profile DIR` selects one profile. `--user-dir DIR` relocates both profiles and the saved installation choice. | profiles |

## Display

| Upstream key | Default | In INI | Mac behavior | Related check |
|---|---|---|---|---|
| `ConsolePortHUD` | `0` | yes | `ui_consoleHUD 1` uses the console insets for the vials and save indicator. | hud |
| `EnableControllerIcons` | `1` | yes | Localized keycaps follow the last input device. Stick presses reveal shortcuts. `joy_prompts 0` hides them. | controller-prompts |
| `UsePS3ControllerIcons` | `0` | yes | `joy_labels 3` forces PlayStation symbols. Automatic, Xbox and Nintendo labels are also available. | controller-prompts |
| `WindowConsoleMode` | `1` | yes | The Mac app has no separate Win32 console window. F2 and the grave key open the game console. | console |
| `DisableLetterbox` | `0` | yes | `cg_letterbox 0` removes the cinematic bars and adjusts scene projection. | letterbox |
| `DisableCursorScaling` | `0` | yes | `ui_scaleCursor 0` keeps the original 16 × 32 pixel pointer. | mouse |
| `ForceBorderlessFullscreen` | `0` | yes | `--fullscreen` uses a native desktop Space. F11, Command-Return, Option-Return and Settings can switch back. | fullscreen-check |
| `FirstAutoResolution` | `1` | — | Desktop fullscreen follows the display from first launch. Windowed play keeps a separate size. There is no first-run monitor mode search. | fullscreen-check |
| `AutoResolution` | `0` | yes | SDL supplies the current desktop drawable size on every fullscreen transition and resize. | fullscreen-check |
| `CustomResolution` | `0` | yes | Select custom mode 0 in the Video settings. Use `--size WxH +set r_mode 0` to force it on launch. | fullscreen-check |
| `CustomResolutionWidth` | `640` | yes | The custom window uses `r_customwidth` in points, 1280 by default. Hidden runs use pixels. | fullscreen-check |
| `CustomResolutionHeight` | `480` | yes | The custom window uses `r_customheight` in points, 720 by default. Hidden runs use pixels. | fullscreen-check |
| `EnableAltF4Close` | `1` | — | The Mac host handles SDL close and quit requests. Use the window close button or Command-Q. Windows shortcuts are outside this pass. | app-check |

## Graphics

| Upstream key | Default | In INI | Mac behavior | Related check |
|---|---|---|---|---|
| `MaxAnisotropy` | `16` | yes | `r_ext_max_anisotropy 16` requests the hardware limit up to 16× on mipmapped textures. | rendering |
| `MultiSampleAntiAliasing` | `8` | yes | MSAA is opt-in on the Mac. Choose `r_multisamples 8` to request eight samples. Hardware and memory limits can reduce the count. | antialias |
| `SSAAScale` | `1.0` | yes | `r_ssaa 1` renders at native size. Larger scales resolve to the drawable before display and readback. | antialias |
| `TrilinearTextureFiltering` | `1` | yes | The initial mip filter is `GL_LINEAR_MIPMAP_LINEAR`. | rendering |
| `ForceBatchedRendering` | `1` | yes | `r_primitives 2` submits indexed batches. | rendering |
| `EnhancedLOD` | `1` | yes | `r_lodbias -2`, `r_lodCurveError 4096` and `r_subdivisions 1` retain model and curve detail. | rendering |
| `OverrideFPSLimit` | `1` | yes | The default `com_maxfps` is 85. Advanced offers additional limits. | pacing |
| `EnableVsyncAsDefault` | `1` | — | Visible windows request `r_swapInterval 1`. Hidden tests disable vertical sync. | rendering |
| `AutoFOV` | `1` | yes | The camera preserves vertical framing and expands horizontally with display aspect, including zoom and scripted views. | widescreen |

## Reproduce the inventory

Fetch the two pinned files once. The [checker](tools/vorpal.py) verifies their Git blob IDs, every group and key, the reader defaults, presence in the sample, and the names of the referenced test recipes. It checks the inventory only. Run the individual recipes to check behavior. `just fullscreen-check` changes macOS Spaces briefly and uses a temporary profile.

```sh
mkdir -p .local/vorpalfix
root=https://raw.githubusercontent.com/Wemino/VorpalFix/050ca242337705c74a5f3a6e27310e3eeb71093f
curl -fLsS "$root/src/dllmain.cpp" -o .local/vorpalfix/dllmain.cpp
curl -fLsS "$root/VorpalFix/VorpalFix.ini" -o .local/vorpalfix/VorpalFix.ini
just vorpal
```
