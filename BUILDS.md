# Which Alice should we recover first?

**Build the native port from the 2011 reconstruction first. Keep 2000 retail as the preservation reference and test its two game DLLs from day one.** Use one source tree, two compiler profiles and separate per-image evidence. I would defer a commitment to matching a second complete engine.

The evidence changed my initial recommendation. The 2011 release gives us an inspectable engine, original renderer objects, precise compiler records and a reconstruction that compiles across all three projects. The retail movement and gameplay evidence is strong enough to make 2000 a first-class target within the same tree. The largest remaining gap is a comparable 2000 engine image.

## What compiled

I built [Wemino’s initial reconstruction](https://github.com/Wemino/Alice1-decomp/tree/9266deaeffdd553f525b863ee0f1ca5936e5c6d0) under Wibo on arm64 macOS. The 247 project entries correspond to 227 distinct source files because several are compiled into more than one image. Compiler output was compared directly with the [2000 CD](https://archive.org/details/alice_disc1), [2000 demo](https://archive.org/details/AmericanMcgeesAliceDemo) and [2011 Windows release](https://archive.org/details/alice_202106). The initial survey used selected archive members and byte ranges. The [project setup](DEVELOPING.md#prepare-private-references) subsequently verified the complete archives and extracted the pinned inputs, including [US disc 2](https://archive.org/details/americanmcgeesaliceusa). The [native build](DEVELOPING.md#developer-launch) now launches both data sets. The tables below describe the separate Win32 object comparisons.

| Reference | Compiler | Units compiled | Unique candidate starts | Candidate spans / executable code section |
|---|---|---:|---:|---:|
| 2000 disc game | VC6 SP3 | 83/83 | 3,028 | 954,158 / 1,673,525 B · 57.0% |
| 2000 demo game | VC6 SP3 | 83/83 | 2,945 | 911,726 / 1,576,165 B · 57.8% |
| 2000 disc client | VC6 SP3 | 30/30 | 582 | 166,430 / 311,785 B · 53.4% |
| 2000 demo client | VC6 SP3 | 30/30 | 582 | 166,430 / 311,785 B · 53.4% |
| 2000 disc engine | VC6 SP3 | 134/134 | 0 on disk | **Unknown** |
| 2000 demo engine | VC6 SP3 | 134/134 | 2,146 | 494,193 / 1,037,570 B · 47.6% |
| 2011 game | VC9 SP1 | 83/83 | 3,161 | 942,005 / 1,411,966 B · 66.7% |
| 2011 client | VC9 SP1 | 30/30 | 591 | 185,048 / 402,318 B · 46.0% |
| 2011 engine | VC9 SP1 | 134/134 | 2,627 | 747,850 / 1,123,470 B · 66.6% |

All 247 entries now compile in both profiles. The [VC6 accommodations](overlays/match/vc6) close 11 compilation gaps. They include specializations using the original constructor bodies, an SDK declaration header and the loading images generated from the 2011 reference. These are comparison inputs, so the 2000 results do not establish the original input implementation or splash artwork.

The VC6 comparison infers [nine per-file inlining choices](tools/README.md#link-evidence). After restoring the separate `Armor` constructor, the other eight choices added 27 candidate starts without losing or moving an earlier one. Six additional bodies passed the complete comparison, five in the demo and one in the disc client. The original project settings remain unknown.

**Interpretation.** These percentages measure where to start auditing. They include masked relocation operands and any compiler padding. No percentage here measures recovered source, runtime fidelity or remaining effort. The next pass checks the masked operands. Native movement is tested separately below. Full Win32 linking and original-engine gameplay equivalence remain open.

* The scan takes a complete COFF `.text` contribution with one function symbol at offset zero. It requires at least 24 fixed bytes and a contiguous anchor of five. It compares every fixed byte, including local branch displacements. It excludes only the four bytes of each `DIR32` or `REL32` reference. The x86 SEH slot `__except_list` is a fixed zero at `FS:[0]` and stays in the comparison.
* Each candidate must occur exactly once in that PE’s `.text`. In DLLs its absolute relocation sites must also equal the PE’s `HIGHLOW` fixups within the span. Duplicate starts are counted once and overlapping spans are unioned. Short functions, repeated bodies and inlined code limit coverage. A unique byte pattern still needs independent bounds, symbol and reference checks.
* The 2000 CD engine has extra executable sections, an entry point outside ordinary `.text` and unrecognizable code at the expected client call site. The same objects give 2,146 candidates in the demo. Treat the CD result as a limitation of static comparison against this particular wrapped image. The demo cannot establish retail engine parity.

### Which matches use assembly?

The survey counts code locations, including inline assembly. Three functions in the [pinned reconstruction](https://github.com/Wemino/Alice1-decomp/tree/9266deaeffdd553f525b863ee0f1ca5936e5c6d0/src) use naked x86 bodies. Their locations alone give no credit for recovery in C.

* [BoxOnPlaneSide](https://github.com/id-Software/Quake-III-Arena/blob/master/code/game/q_math.c#L774-L1000) in id Software’s Quake III source has the same eight-way jump table, x87 instruction order and final flag tests. The two assembly bodies agree after removing whitespace and explicit `ds:` qualifiers.
* [S_WriteLinearBlastStereo16](https://github.com/id-Software/Quake-III-Arena/blob/master/code/client/snd_mix.c#L57-L98) agrees with id’s x86 mixer after removing whitespace, including the backwards pair loop and packed store.
* [Q_rsqrt](https://github.com/id-Software/Quake-III-Arena/blob/master/code/game/q_math.c#L525-L543) has a C implementation in Quake III. The Alice reconstruction instead uses a logical shift and an expanded Newton step in x87 assembly. Its original source form remains open.

These are precedents for the first two implementations. We do not have Alice’s original source to establish their lineage. The [native math](native/port/math.c) and [mixer](overlays/port/23-audio-device.patch) already use portable C.

The [C candidates](decomp/c) reproduce the tested outputs. **None of the three reproduce the original instructions**, even with relocations masked. Section sizes include compiler padding.

| Function | 2000 original / C bytes | 2011 original / C bytes | Equal outputs per image |
| --- | ---: | ---: | ---: |
| `Q_rsqrt` | 64 / 64 | 56 / 56 | 1,784 raw x87 returns |
| `BoxOnPlaneSide` | 638 / 176 | 638 / 165 | 1,563 side masks |
| `S_WriteLinearBlastStereo16` | 128 / 128 | 116 / 107 | 65,546 PCM samples |

The exploratory builds tried 1,664 reciprocal-square-root expressions and declarations, 72 switch-based plane tests and 432 stereo loops under both compilers. In the retained VC9 square root, the first instruction agrees. At offset 4 the compiler loads the integer constant while the original multiplies by one half. Keeping the products in double precision and locally disabling VC9’s precise rounding preserves the result in ST(0). Before the pragma, every normal input in the corpus agreed after storage as a float but differed in ST(0).

The original plane test writes eight local code addresses into a static table on its first call. The compilers emitted static switch tables for the expanded cases. The shorter candidate tests the three sign bits directly. The original mixer encodes explicit DS prefixes on ordinary memory accesses, even when DS is already the default. The compiled C loops omitted those prefixes.

Run [the comparison and replay](tools/README.md#c-candidates-for-x86-routines) to check the demo and 2011 engines and all six game and client DLLs. The experiment leaves the survey counts and playable port unchanged.

## Which functions still match with the addresses filled in?

The [link audit](tools/link_audit.py) reconstructs the bytes of individual contributions at their original addresses. It accepts a location for each target from a local label, an independently located function or the unique occurrence of a complete literal section. It applies the COFF addends, encodes absolute and relative operands, then checks every byte. This includes functions whose entire body matched during the first search.

| Image | Distinct starts with every byte checked | Union of those spans |
|---|---:|---:|
| 2011 engine | 436 | 47,993 B |
| 2011 game | 464 | 43,987 B |
| 2011 client | 132 | 11,720 B |
| 2000 disc game | 446 | 39,536 B |
| 2000 disc client | 144 | 11,744 B |
| 2000 demo engine | 471 | 51,267 B |
| 2000 demo game | 442 | 39,488 B |
| 2000 demo client | 144 | 11,744 B |

For 2011 that gives **1,032 distinct starts and 103,700 bytes**. The [results](analysis/linked.tsv) separate another tier where several addresses contain the right literal bytes, or two or more independent callers imply the same target. Including those weaker observations brings the 2011 total to 4,436 starts. A matching call operand establishes where that call goes. Each callee needs its own check. The renderer library is compared separately and overlaps the engine.

The [disagreement report](analysis/link-issues.tsv) has no remaining conflicts among the retained candidates. Many addresses remain singly referenced or inferred. See [the evidence grades](tools/README.md#link-evidence) and the individual results in `build/match/candidates.tsv` after running `just match`.

The comparison uses each game DLL's PE timestamp at UTC−6 to supply the `__DATE__` input in `Player::GameVersion`. This reproduces the three original dates of November 13, 2000 (disc), November 27, 2000 (demo) and May 5, 2011. The audit checks the date string at the address used by the original code. Its other references still require the corroborated tier.

The [demo overlay](overlays/match/vc6/04-engine.patch) restores the `demo` directory, `music/intro`, joystick threshold 0.15 and four diagnostic calls. In `FS_ReadFileEx`, the journal messages at offsets `0xec` and `0x227` call `Com_DPrintf`. The cache hit still uses `Com_Printf`. The recursion warning in `CL_Shutdown` and winding coordinates in `pw` use CRT `printf` at `0x004e766f`. The [survey](tools/survey.py) checks the selected stdout stream and three shared calls against the `fprintf` destination used by OpenGL logging. The masked instructions alone could not distinguish any of these choices.

### What the field offsets tell us

The [layout check](analysis/layouts.tsv) subtracts each compiler field offset from its original address and groups the results by global variable. All 590 references to the demo renderer's `tess` from 48 starts agree on `0x00e4d3e0`. The first vertex follows an index array of 72,000 bytes and the fixed fields start at byte 324,000. Those are 24 and 108 bytes per vertex at a capacity of 3,000. The same boundaries in 2011 are ten times as large.

The demo also has 128-byte path buffers. Fields after the two download names move back 264 bytes, and those after the server name move back 132. Video width precedes the remaining display fields at byte 5,160, four bytes earlier than in 2011. The UI's runtime values precede its callback pointers. The demo renderer export table lacks the later `SetFull2DWindow` slot. The three calls in `CL_MapLoading` go to `SCR_UpdateScreen` at `0x0042e580`.

The two 2000 clients each have 508 references to the import table at `0x3029eb60`. The demo places seven drawing and query callbacks before eleven scene callbacks. The disc and 2011 clients have the opposite order. The [VC6 overlays](overlays/match/demo-interfaces.patch) now compile both orders and leave the native build unchanged. These layout changes added 54 engine candidates covering 23,344 bytes and recovered the 912-byte `ClientGameCommandManager::SetAngles` candidate in both 2000 DLLs.

### Short and repeated callees

Following direct calls and jumps from the first search recovered **406 additional starts covering 9,332 bytes** in the 2011 images. The engine contributes 199, the game 181 and the client 26. Two or more distinct callers agree on 226 starts. The earlier search had skipped 337 as too short and found several possible locations for 69. The new check includes all 23 one-byte returns. The target bytes match at the address the original caller uses, but these counts depend on identifying that caller. They remain separate from the 1,032 above.

The [same check](tools/README.md#short-and-repeated-callees) recovered 54 starts in the demo engine, 127 in its game DLL and 130 in the disc game DLL, plus 12 in each 2000 client. See the [individual results](analysis/callees.tsv). All five 2000 copies of `Q_stricmp` now match at their call destinations.

### Game classes

All [787 registrations](analysis/classes.tsv) agree on class name, parent, spawn ID and object size. In the game DLLs each retail edition has 221 classes and the demo has 209. The [checker](tools/README.md#game-classes) also finds the address of each factory and event table. The code search independently located 95 factories in the disc build, 91 in the demo and 72 in 2011.

Both 2000 builds allocate 604 bytes for `Chase`. The 2011 build adds a four-byte `path_failed` flag and checks it in `GotoPathNode::Evaluate`. Restoring the earlier layout also corrected the sizes of nine classes that embed a `Chase`. The inlined `Aim` constructor now produces the disc factory at `0x1003d510`. The out-of-line form had incorrectly matched `CameraManager` at `0x10071d60`. Those VC6 changes brought the disc survey from 2,835 to 2,900 candidate starts, a gain of 21,952 covered bytes.

The survey also checks 59 classes in each readable engine and six in each of the three clients. Code search independently locates 30 of the 59 demo factories, 27 in 2011, all six in both 2000 clients and five in the 2011 client. The remaining locations come from the constructor arguments. The wrapped disc executable still has no readable registration set.

The demo registers a 464-byte `UIWidget` and a 480-byte `UILabel`. The remaster adds one four-byte field to each class for text highlighting and drop shadows. Removing those additions from the VC6 comparison restored the sizes of 41 classes and corrected nine factory misidentifications. The factory for `UIFloatingWindow` at `0x004c1e10` constructs its window in place. Inlining the constructor removes a false match at `0x0041e040`, the registered address of `UIFakkLabel`. Restoring the older allocation declaration and using the inline setter on all three children reproduce the fixed bytes in both the 432-byte window factory and the 576-byte notepad factory. The separate 784-byte `UIWidget3D` constructor matches at `0x004d22b0` after reordering two groups of independent field initializations.

The [rejected names](analysis/rejected.tsv) show why a unique location can still give the wrong identity. The demo registers `Watch` and `Explosion` at two factory addresses also found for `PhantasmAttack` and `Jacks`, classes absent from the demo. The 640-byte `RageBox::Archive` candidate also belongs to a missing class. At that address the layout matches `WeaponPickup::Archive` and the two final calls agree with other references to the object pointer serializer.

In the VC6 build, placing the global `Game` after the definition of `Init` lets the compiler omit exception handling around that call. The earlier 80-byte signature matched `MapCell`. The new [constructor comparison](tools/README.md#game-classes) checks all 32 bytes at `0x100a1990` in the demo and `0x100af240` on the disc, using the vtable and calls in each registered factory.

### Game events

The [5,048 response pairs](analysis/responses.tsv) cover the event slots of all 787 registered classes. The three game DLLs contribute 4,107 pairs. Each event name agrees with the original constructor call. Individual methods can handle several events.

| Image | Pairs | Callback located by code | Dispatch stub matched | Null | Located by registration |
|---|---:|---:|---:|---:|---:|
| 2000 demo game | 1,337 | 922 | 45 | 23 | 347 |
| 2000 disc game | 1,385 | 955 | 47 | 23 | 360 |
| 2011 game | 1,385 | 989 | 42 | 23 | 331 |
| 2000 demo engine | 300 | 197 | 1 | 0 | 102 |
| 2011 engine | 302 | 230 | 1 | 0 | 71 |
| 2000 demo client | 113 | 101 | 0 | 0 | 12 |
| 2000 disc client | 113 | 101 | 0 | 0 | 12 |
| 2011 client | 113 | 87 | 0 | 0 | 26 |

The [checker](tools/README.md#game-events) reads 18 runtime initializers in each 2000 game DLL. The 134 game dispatch entries share 84 distinct stubs. For example, the original 2000 inventory subclasses dispatch `useinvitem` through vtable offset `0x10c`. The 2011 registrations point directly to their methods. Matching a stub establishes the slot, leaving the final method body to be checked separately.

The demo lacks three Actor eye-beam events and the Watch event. On the disc, the Watch event moved relative to four other entries. Both 2000 images place the first `PuffDaddy` event where the 2011 build gives `Emitter` a null terminator. These are differences in the original files. The port keeps the 2011 terminator.

The demo engine fills four arrays at startup. One of them changes from static to runtime initialization between the event pointer and the handler for `UINotepad::OpenFile`. Its original initializer at `0x004c8f60` writes the handler at array offset 36. Compiling the event receiver as a void overload reproduces all 15 stores. The filename overload retains its boolean return value. The 2011 engine fills all 302 pairs statically.

### Code at registered addresses

The [body check](tools/README.md#registered-code) uses the original pointer to select a function, then compares its compiler output at that address. After removing repeated addresses and starts already identified by the primary search or direct calls, these additional bodies match with all operands accounted for.

| Game DLL | Direct handlers | Virtual dispatch stubs | Total starts | Bytes |
|---|---:|---:|---:|---:|
| 2000 demo | 78 | 23 | 101 | 1,804 |
| 2000 disc | 82 | 23 | 105 | 1,868 |
| 2011 | 129 | 38 | 167 | 2,044 |

The two engine tables add 41 complete starts in the demo and 40 in 2011. Each 2000 client adds six and the 2011 client adds 23. These counts exclude starts already found by the code search or call pass.

All **787 registered factories** agree on 67,219 fixed bytes out of 77,731 and every available base fixup. The primary search independently locates 332 of those factories. The other 455 addresses come from registrations. Each factory still has unresolved references in the first comparison. Of 1,320 direct handler registrations, 173 match completely, 1,144 have unresolved references and three differ in code. The three belong to `Actor`. The table records the address even where the code differs.

### Virtual methods

The [2011 engine and game virtual tables](analysis/vtables.tsv) contain 6,454 entries across 347 tables. Following type information and checking each class hierarchy located 1,363 distinct [method targets](analysis/virtual-methods.tsv). Where code search already identified a method by name, all 511 addresses agree. Reused methods count once per image.

| 2011 image | Tables | Slots | Complete bodies | Unresolved operands | Different | External |
|---|---:|---:|---:|---:|---:|---:|
| Engine | 81 | 999 | 52 | 233 | 1 | 1 |
| Game | 266 | 5,455 | 229 | 847 | 0 | 0 |

Of the 281 complete comparisons, **184 starts and 2,750 bytes** are additional to the code search, checked direct calls and registrations. This includes two 30-byte `Event` destructors compared against the compiler's [weak fallback](tools/README.md#virtual-tables). Only `UIMultiLineEdit::KeyEvent` still differs in code in this set.

The 2000 images and the 2011 client lack these type records. In those six images the game's own class registrations lead to 507 short `classinfo()` methods. Each returns its registered class address. For 499 of them just one aligned pointer in read-only data identifies the first slot of a virtual table. Eight getters have multiple references because subclasses inherit them. In all eight cases the registered factory or the constructor it calls writes the correct table address into the object. For example, five demo tables point to the same `UIWidget3D` getter. Its constructor at `0x004d22b0` stores `0x0050096c` at operand `0x004d2358`. The checker excludes the source of each such pointer when resolving further bodies.

The 507 tables supply **11,228 slots and 2,268 method names** across those images. All 789 methods also located by name in the code search agree on address. The comparison found 582 equal bodies, 1,562 with unresolved operands, 74 with different fixed bytes and 50 with different base fixups. For 32 tables, another code pointer follows the expected slots.

The [boundary check](analysis/table-edges.tsv) found 24 cases where a separately located function stores the address immediately after the expected slots as another virtual table. In two more cases, both following `TargetList`, the address is stored by a 96-byte constructor shared by six `SafePtr` types. These stores give evidence for the boundary without establishing the type. Six ends in the demo engine remain open. No extra slot or function enters the coverage counts through this check.

The virtual table predicted the address of `UIMultiLineEdit::Draw` before the code search could identify it. Inlining the two differences used for text width and selection length in the temporary VC9 source reproduced all 1,960 fixed bytes at `0x004cd260`. Of its 52 relocations, 32 resolve independently and 20 use other callers as evidence. This 2,168-byte body belongs to the corroborated tier.

### DLL interfaces

The six original DLLs expose their game or client entry point by name. Each game returns 17 callbacks and each client returns seven. All [72 callback bodies](analysis/dll-api.tsv) agree on fixed bytes and base relocation positions. A separate code search finds 62 at the same addresses. Four have all operands resolved before the metadata pass. The others still need one or more destinations checked at that stage.

The 2000 demo rearranges five game callbacks and the client export table. The retail disc and 2011 use the same export order. Both 2000 games copy 111 words of four bytes each from the host. The 2011 game copies 112, adding a loading-screen callback before the console command. All three clients copy 125. The [comparison overlays](overlays/match/demo-interfaces.patch) reproduce these layouts in temporary checkouts. The Mac modules share one interface.

### The exported 2000 string class

The demo engine and four 2000 DLLs each publish [48 methods and four data symbols](analysis/string-exports.tsv) for `str`. The VC6 compiler reproduces the complete set of 52 decorated names. All 20 data values match, including the three numeric format strings and a zero-initialized character per image. Each method agrees on fixed bytes and available fixups at the exported address. The independent code search finds 158 of 240 methods at the same addresses. The initial comparison resolves all operands for 149.

The earlier assignment operator retains the incoming reference and releases the previous one without testing either pointer first. Restoring this in the comparison tree and supplying the four absent overloads adds 328 distinct starts across the five images. Every earlier start is still present. The native build keeps its existing string implementation.

### Calls from the 2000 string class

The 48 exported methods per image give us named entry points independent of the code search. Their calls identify nine runtime routines and two allocation helpers per image. Each has the same [instruction fingerprint](decomp/vc6-runtime.tsv) across all five images after accounting for code and data operands. Two short wrappers also need the destinations of their calls to be unique.

All [3,914 other references](analysis/vc6-runtime.tsv) agree. Holding out the methods that supplied the addresses, this completes **211 more Alice bodies covering 30,562 bytes**. `just vc6-runtime` checks the original instructions in 14,120 calls, including startup of floating-point formatting, failure paths in allocation and copies with different alignments. Lower-level heap and lock operations use controlled results. These checks do not require the VC6 runtime library.

### Calls to the VC9 runtime

The 2011 images reference [151 named runtime code targets](analysis/runtime.tsv) with a single definition in the pinned x86 library. Searching the library independently located 118 by their fixed code. Another 28 became unique when checked against known destinations, including the 11-byte C++ deallocation wrapper that jumps to `free`. Five needed independent calls from the runtime itself. In the engine, ten such callers distinguish `memcpy` from four that select `memmove`, despite their identical fixed code.

All 5,855 game operands in this set agree with the resulting addresses. That resolves the last unknown operands in **299 more Alice bodies covering 45,514 bytes**. No runtime library body or library byte is added to the Alice totals.

### Engine imports

The [PE import tables](analysis/imports.tsv) give 921 slots across eight readable images. The SDK import libraries and two recorded XInput 1.3 export tables identify 883 named lookups and 38 ordinal lookups. The 2011 engine uses XInput 1.3 ordinal 2, `XInputGetState`. The [import check](tools/README.md#system-imports) uses a jump to a slot only where the jump is unique. It leaves 26 repeated jump locations ambiguous.

All 410 direct references to slots and 96 references to unique jumps in the original engine candidates agree. Those addresses complete seven more bodies in the demo engine and seven in the 2011 engine.

### The 2011 controller

The [comparison overlay](overlays/match/vc9/input.patch) keeps the two normalized right-stick components separate and subtracts the dead zone from the clamped length. This restores the original stack locations in `IN_XInputMove`. All 1,126 bytes agree, including the [48 operands](tools/xinput.py) after linking. Other calls identify the two menu queries. Four startup stores locate the previous controller state independently.

`just xinput` replays the original routine with injected controller states. All 70,588 states and 1,296,393 ordered events agreed with the [event model](tools/replay_xinput.py), including all 65,536 button combinations. The Mac port uses SDL with its own adjustable radial dead zones, trigger hysteresis, prompts and shortcuts. Its separate checks use `just controller` and `just campaign --controller --restore`.

### How much linked code has a complete comparison?

The [combined count](analysis/confirmed.tsv) includes a function only after the checker compares the entire body with every operand resolved. It counts a shared address once per image and takes the union of the byte ranges. The [last pass](tools/README.md#combined-coverage) uses DLL entry points, class records, events, virtual tables and runtime targets to resolve more operands, excluding the initialization code that supplied those addresses.

| Build | Engine starts | Client starts | Game starts | Total starts | Bytes |
|---|---:|---:|---:|---:|---:|
| 2000 demo | 769 | 252 | 1,522 | 2,543 | 196,614 |
| 2000 disc | Unknown | 252 | 1,575 | 1,827 | 131,511 |
| 2011 | 932 | 287 | 1,537 | 2,756 | 194,590 |

In 2011, the virtual tables add complete comparisons for 198 starts. The DLL tables add one more. The [additional operands](analysis/metadata.tsv) then account for **889 more starts and 75,002 bytes** after removing overlap. These counts depend on the identification of callers and C++ records. The separate 1,032-start result above uses only the original search and its independent targets. Neither count measures the fraction of the game that is playable.

### Player events

All **298 player registrations** in the [three arrays](analysis/player-events.tsv) agree with the script names in the original DLLs. The disc and remaster register the same 103 events in different orders. The demo registers 92. Rebuilding the smaller demo initializer gained a 672-byte candidate at `0x100dfb00`. Reordering the disc assignments resolved ten conflicts with known function addresses.

| Image | Player table | Names checked | Callbacks also located by code |
|---|---|---:|---:|
| 2000 demo | `0x101b1bf0` | 92 | 68 |
| 2000 disc | `0x101ccb70` | 103 | 75 |
| 2011 | `0x101a9d20` | 103 | 82 |

For the remaining 73 rows we know the address the game calls for a named event. The reconstructed function still needs an independent match. [How the arrays were recovered](tools/README.md#player-events).

The 2000 `show` handler and the virtual `Player::showModel` each clear the same flags as `Entity::showModel`. Both then call a short method. The event handler returns with stack cleanup and the virtual method ends in a tail jump. Adding `UpdateWeapons()` to both VC6 comparison bodies restores their two 64-byte signatures in each image. The disc addresses are `0x10111660` and `0x101116a0`. The demo addresses are `0x100fcc50` and `0x100fcc90`. Four callers agree on the destination in each image. Its body is just a return with padding, so its source name remains an inference.

### Which comparison routine did the game use?

The 2000 build uses both the CRT and the game's case-insensitive string comparisons, sometimes in the same shader parser. The [VC6 overlay](decomp/vc6-string-calls.tsv) restores 175 calls to `_stricmp` and six to `_strnicmp`. Those changes affect only the comparison build. All [18 observed entry points](analysis/string-calls.tsv) across the demo engine and four DLLs passed 65,536 byte pairs and 43 prefix cases each in `just strings`.

This matters for ordering. In the C locale, the CRT folds ASCII to lowercase and compares unsigned bytes. The game's functions fold to uppercase and compare signed bytes. The CRT sorts `_` before `a`, while the game comparison puts it after. See the [reproduction notes](tools/README.md#string-comparisons-in-the-2000-images).

## How much source can be shared?

I joined candidates by **module, source filename and decorated COFF name**, then collapsed identical address pairs. Each member had to match its own reference under its own compiler. The main survey contains no per-function edits to movement.

| Pair | Distinct start pairs | Fraction of located 2000 starts | Fraction of located 2011 starts | Pairs with ≥128 fixed bytes on each side |
|---|---:|---:|---:|---:|
| Retail game ↔ 2011 game | 2,753 | 90.9% | 87.1% | 1,182 |
| Retail client ↔ 2011 client | 511 | 87.8% | 86.5% | 211 |
| Demo engine ↔ 2011 engine | 1,896 | 88.4% | 72.2% | 739 |

The first two rows yield **3,264 paired DLL locations**. This is a conditional overlap among the candidates we could locate. It cannot establish that 91% of the game is identical. It does justify sharing translation units and isolating differences when measurements require them. The overlap reaches actors, player state, cameras, script compilation, the interpreter and event dispatch.

The [address pairs](analysis/pairs.tsv) include a conservative byte count and one representative symbol per pair. The [per-unit table](analysis/units.tsv) includes short, ambiguous and absent cases. Inline/template copies can recur across units, so summing unit rows double-counts some code.

### Randomized sound in the demo engine

The 2011 alias range routine initializes a match count to zero and never increments it. That makes every weighted group look empty. The [comparison overlay](overlays/match/vc6/03-aliases.patch) restores the demo's two bounded prefix scans, 64-entry scratch list, single-precision scale and comparison order. The [linked check](tools/alias_evidence.py) resolves each COFF operand to its pinned target, including references to the end of the scratch array. It compares 752 bytes across `randweight` at `0x423690`, `Alias_ListFindRandom` at `0x4236b0` and `Alias_ListFindRandomRange` at `0x423760`, with 13 references. The demo executable has no PE base relocation directory. Run `just match` to repeat this check.

The native build counts eligible sounds without storing the unused scratch pointers. It initializes the weight on a miss and still consumes one random draw. The [execution check](tools/replay_aliases.py) compares eight ranges and 1,280 selections on five seeds with the original demo instructions. It supplies sorted lists and CRT thread storage. Cases include uppercase names, a weighted group, an underscore suffix, singleton groups, missing keys and an overlong query. These observations cover the demo engine and native picker. They do not establish the disc engine's implementation or every sound event.

### Stronger test of movement

The separate whole-unit probe validated all 31 movement sections **in each of six DLLs**. Both 2000 builds needed the same two float suffixes and one multiplication regrouping described in [the pilot](PRIOR_ART.md#a-compiler-experiment-that-worked). The 2011 DLLs took the unmodified source.

| Per DLL | Unedited → audited | Internal references | References to checked initialized data | PE base fixups | Addresses initially inferred |
|---|---:|---:|---:|---:|---:|
| [2000 demo](analysis/pmove.tsv) | 28 → 31 | 66 | 152 across 53 sections | 533 | 12 |
| [2000 disc](analysis/pmove-disc.tsv) | 28 → 31 | 66 | 152 across 53 sections | 533 | 12 |
| [2011](analysis/pmove-2011.tsv) | 31 → 31 | 67 | 122 across 63 sections | 430 | 14 |

For each DLL, the candidate addresses independently found in `q_math.c`, `q_mathsys.c` and the module’s main file agreed with the inferred targets for six math functions and `Com_Printf`. The remaining five 2000 targets are four globals and the CRT conversion. In 2011 the helper set adds square root and memory clearing. The address lists preserve the original audit status for [2000](analysis/pmove-disc-inferred.tsv) and [2011](analysis/pmove-2011-inferred.tsv).

### Native execution follow-up

The [native harness](native/movement.c) runs both recovered movement variants on arm64 macOS. The [x86 replay](tools/replay_movement.py) calls the original movement code in each of the six DLLs through Unicorn. VC6 and VC9 each corroborate 47 Win32 sizes, offsets and constants. Across 17 cases the largest absolute difference was 0.000014663 for the 2000 demo and retail DLLs and 0.000003815 for the 2011 DLLs. The integer observations, callback counts and callback order hash agreed in every case. See the [fixture boundaries](DEVELOPING.md#compare-native-and-original-movement) before drawing conclusions about game fidelity.

The [Mac replay](tools/replay_mac.py) runs the same cases in both architectures of AliceLib, ClientLib and their debug variants from 1.1.2. All four Intel modules and both PowerPC debug modules matched the native 2000 results exactly. Both PowerPC release modules differed by at most 0.000003815. The [entry counts](analysis/mac-movement.tsv) show 20 of 31 named functions in release and 27 in debug from ordinary commands alone. The separate ground, step and slide probes reach four more in each module, including `AddPlane` through `PM_FakkSlideMove`. Inlining can bypass a named entry. A zero count alone does not establish an unused function.

### What survived in the original Mac port

The [Mac registry](analysis/mac-registry.tsv) is consistent across Intel and PowerPC and between release and debug modules. Counting each module once gives 286 [classes](analysis/mac-classes.tsv), 1,543 event declarations and 1,798 [response slots](analysis/mac-responses.tsv). The engine comparison uses the 2000 demo because the retail Windows executable is wrapped. The game and client use the retail DLLs.

| Module | Classes | Sizes equal to 2000 | Responses | Event declarations |
|---|---:|---:|---:|---:|
| Engine | 59 | 58 | 300 | 242 |
| Game | 221 | 221 | 1,385 | 1,183 |
| Client | 6 | 3 | 113 | 118 |

Class names, parents and IDs agree with both Windows builds. The Mac and 2000 game share the 604-byte `Chase` layout and virtual dispatch for five inventory item callbacks. Those five use direct calls in 2011. The Mac game has the 2011 response order throughout, including 18 `Player` and five `Weapon` positions that differ from the 2000 disc. It has its own zero terminator for `Emitter`. All 300 Mac engine responses have the demo order. The 2011 engine also has `UILabel::SetDropShadow` and `UIWidget::LayoutHighlightTextWidget`.

Four sizes in the 2000 comparison differ by four bytes. The Mac `Script` is smaller in both engine and client. The client also has a smaller `EmitterLoader` and a larger `ClientGameCommandManager`. The [initializer replay](tools/README.md#original-mac-classes-and-events) checks registration metadata. It leaves implementation equivalence and the actual member layouts open.

The [virtual method comparison](analysis/mac-virtual.tsv) accounts for all 6,245 Win32 slots in those classes using 1,279 distinct pairs of method names. The Mac tables have a second destructor entry per class. Three pairs of overloads appear in reverse order across 126 game classes. The argument types also expose 169 uses of Mac `int` for `qboolean`, 41 unsigned second arguments to `KeyEvent` and one mutable first argument to `DialogText::ParseEntryFile`. Return types are outside this comparison.

The Mac names helped resolve two apparent aliases. In the demo the checkbox and base widget share `UIWidget::KeyEvent` at `0x004bdbb0`. The disc's `bubbles` class points to `Entity::Think` at `0x10099eb0`, also true at `0x1008f410` in the demo. Both Mac tables explicitly name the inherited methods. Both 2011 tables have separate overrides. Removing the later overrides from the VC6 comparison eliminated one code mismatch and two fixup mismatches. The playable port retains the 2011 behavior.

### Why 2011 is the practical starting point

The 2011 engine hash agrees with [the upstream asset extractor](https://github.com/Wemino/Alice1-decomp/blob/9266deaeffdd553f525b863ee0f1ca5936e5c6d0/extract_assets.py#L62-L72). Its `lib/renderer.lib` is especially valuable. All 42 COFF members retain compiler command lines. The CodeView records in `tr_init.obj` identify frontend and backend 15.00.30729.01. The Win32 build used VC9, `/O2 /Ob2 /MT /Gy /GS-` for this unit. Seven console-named objects contain no code. The 35 code-bearing objects retain names, relocations and debug information.

I compared the objects **before linking** by original member and decorated function name, including short and repeated routines that would be hard to identify in the executable. Of 985 original named code sections, **978 have identical raw bytes and relocation tuples** (offset, type and target name). This includes the addends and 240,564 bytes of code contributions. Four more have identical bytes with different compiler-generated labels in `ComputeColors`, `ComputeTexCoords`, `R_AddEntitySurfaces` and `GL_State`. Restoring three inlined calls to `GL_TexEnv` in `GL_State` recovers both the original static-variable scopes and the helper's inlining flag. All 207 referenced local labels in the renderer resolve to the same offsets and storage classes. This brings the total to **982 sections covering 245,876 bytes and 16,103 relocations** when comparing local labels by target. Both counts are pre-link measurements. Using the shared `VectorFromString` helper for the sky origin also reproduced the original 42-byte parser and its two relocations in `tr_sky_portal`. Three bodies differ in bytes. See [all 985 results](analysis/renderer.tsv).

The library also has [11 auxiliary code sections](analysis/renderer-extra.tsv) outside plain `.text`. Four initialize global objects, four destroy them at exit and three provide exception cleanup. All 190 bytes, 28 relocations and 14 symbol locations match. The 985-function denominator above stays separate.

The [CodeView comparison](analysis/renderer-debug.tsv) now matches the scope, bounds, flags and frame record of all 993 original procedures, including the eight startup and shutdown routines. All 2,103 recorded call-site offsets agree. All 3,013 variable records match by name and storage location within their function. The original has 16,193 instruction offsets associated with source lines. The reconstruction reproduces 16,052 of them including duplicates, with identical lists for 881 procedures. Absolute source line numbers and PDB type indices remain outside this check.

The [comparison source](overlays/match/renderer) uses the original normal interpolation helper, removing the extra `InterpolateNormal3` and an unreachable call from the reconstruction. It recovers the original external or internal linkage of every renderer function. In `RB_ProjectionShadowDeform`, separate face counters and a shared distance temporary restore all 23 variable locations. All 124 line offsets agree there. Different bytes fell from 157 to 58 of 3,622. This source is one way to reproduce the available records. The original spelling and the external type database are unknown.

Scanning that original library against the 2011 engine located **541 distinct starts**. The independently recompiled source survey reaches **538 of those same addresses**. The remaining three are the same three whose object bytes differ.

| Original unit | Function | 2011 VA |
|---|---|---|
| `tr_shadows.obj` | `RB_ProjectionShadowDeform` | `0x004a2970` |
| `tr_sphere_shade.obj` | `RB_Light_Sphere_ExactDLights` | `0x004a4fb0` |
| `tr_mesh.obj` | `R_AddSkelSurfaces_V2` | `0x0049c0c0` |

The three bodies total 9,616 bytes. All 91 different bytes fall in [ten instruction sequences](analysis/renderer-blocks.tsv). The lighting code exchanges two independent moves. The mesh code loads two stack values in the opposite order and reverses two floating-point additions. Shadow projection uses a different vertex pointer offset and schedules some x87 loads and products differently. Both pointers advance 16 bytes per vertex. The next use of the pointer register on either exit overwrites it.

The [static check](tools/renderer_blocks.py) compares every byte and relocation outside these sequences, checks instruction boundaries and direct branches, and compares expressions, stores and live results inside. It assumes finite nontrapping arithmetic, valid disjoint objects, ordinary memory and a stable positive vertex count when the loop runs. It preserves subtraction order, rounding stores and grouping. It ignores x87 status and exception bookkeeping. NaNs, traps, timing and invalid geometry are outside the argument.

The [x86 replay](tools/replay_renderer.py) is an independent execution check on those sequences. `just renderer-replay` passed all 2,560 pairs using both 53-bit and 64-bit precision settings, all four rounding modes, signed zeros, subnormals and both shadow loop exits. The check compares general registers, flags, live floating-point registers, control, status, tags and ordered writes. These synthetic cases cover the changed sequences. They leave the exact comparison at **982/985**.

Even an equal code contribution leaves the contents and bounds of referenced data open. This comparison does not certify entire objects or prove which sections survived linking. The unsuffixed `bin/fgame.dll` and `bin/cgame.dll` in this package are Xbox PowerPC images importing `xboxkrnl.exe`. Use the `x86`-suffixed DLLs for Windows.

## Compatibility boundaries

The [image pins](decomp/builds.json) keep the disc sample separate from [fnTech3’s installed retail reference](https://github.com/themuffinator/fnTech3/blob/94ec8326b987c0f91c6bafb3b8a1b1f099714e32/docs/fntech3/2026-09-22-alice-contracts.md). Only the game DLL shares its full hash across those two samples. Their engine and client DLL sizes agree but their hashes differ. The disc engine has a Nov 14 PE timestamp, while fnTech3 reports Nov 29. Match by hash.

| Measured property | Demo 2000 | Disc 2000 | 2011 x86 |
|---|---:|---:|---:|
| `GetGameAPI` | `0x10096ff0` | `0x100a48a0` | `0x100754a0` |
| API version / game import slots | 4 / 111 | 4 / 111 | 4 / 112 |
| Entity stride | 732 | 732 | 732 |
| `GetCGameAPI` | `0x300241b0` | `0x300241b0` | `0x3001dec0` |
| Client Init slot / imports | 2 / 125 | 0 / 125 | 0 / 125 |

The disc client directly confirms the retail ordering. In 2011 the 112-word copy is visible at `0x100754a6` and the stride at `0x10075567`. The [reconstructed binding](https://github.com/Wemino/Alice1-decomp/blob/9266deaeffdd553f525b863ee0f1ca5936e5c6d0/src/qcommon/sv_game.c#L969-L978) adds a loading callback before the final console command. Keep typed per-build tables inside the recovered program. Preserve the distinct private state of each module even when linking statically.

## Can we use both sets of assets?

**Plan for two install profiles and one common loader.** The strongest evidence is the shared base pack. Separate the search paths, loose files, input defaults and saves by edition. Trace which file wins for every lookup during the opening sequence.

| Data | What I verified |
|---|---|
| `pak0.pk3` | SHA-256 agrees across the full 2000 disc 1 pack, 2011 pack and [fnTech3’s retail fingerprint](https://github.com/themuffinator/fnTech3/blob/94ec8326b987c0f91c6bafb3b8a1b1f099714e32/docs/fntech3/2026-09-22-alice-contracts.md). The pack has 7,143 files, including 36 BSPs and 73 scripts. |
| `pak1_large.pk3`, `pak2.pk3`, `pak3.pk3`, `pak4_english.pk3` | All four complete retail packs match their 2011 counterparts by SHA-256. The pack checks also verify ZIP member integrity. |
| `pak1_small.pk3` | The disc directory includes `default.cfg`, `global/alice_legs.st` and a TIKI file alongside smaller textures. Test the low-memory profile separately. |
| `pak5_mod.pk3` | All 30 files are FTX textures. Against the common pack and large retail pack, 21 paths match case-insensitively with different CRCs. Nine paths have no direct match. See the [per-texture comparison](analysis/textures.tsv). |
| Other files | The 2011 loose UI, bindings and language files matter. For example, `base/INT/newgame2.urc` queues `gvillage` and starts `opening.roq`. The 2011 profile also includes four localization packs under `base/loc`. Equivalence of non-English installations remains open. |

The nine unresolved paths are four CardGuard textures under an extra directory, three using `Cheshire_Cat` instead of `Cheshire` and two using `MorckTurtle` instead of `Mock_Turtle`. These are plausible counterparts. Check the original renderer’s requests before adding aliases. The archive inventory alone cannot tell us whether those files ever load.

## Preservation plan

1. **Start with the 2011 engine and both recovered DLLs.** Use the first reconstruction revision, user-supplied data, VC9 comparison and a separate portable build. Compare those three renderer discrepancies before porting the GL device layer. Keep original renderer policy and script execution.
2. **Keep the 2000 DLLs in the same test loop.** Use VC6 and the retail pairs for every changed shared unit. Keep the three movement differences explicit. Before certifying 2000 behavior, run both originals and compare timed movement inputs, script events, camera transforms and save/reload continuation. The [recordings](PRIOR_ART.md#independent-tests-and-secondary-projects) are also useful for the client decoder.
3. **Gate the second engine on evidence.** Obtain a verifiable reference for the retail engine’s executing code and compare startup timing, user commands, loopback, filesystem search order and serialization. Only split source where those comparisons show divergence. Ship edition-specific defaults and keep saves separate until cross-loads are verified.

See [current gameplay coverage](progress/README.md). Publishing rights for the reconstructed source remain open. See the [provenance finding](PRIOR_ART.md#what-to-take-from-existing-work) and [reproduction instructions](tools/README.md).
