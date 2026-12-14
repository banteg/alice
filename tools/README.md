# Reproducing the Alice probes

Run from the Alice workspace. For the automated workflow see the [project commands](../DEVELOPING.md). The static probes below use the Python standard library and read the game images as data. The separate movement replay uses Unicorn. The tests below were run on arm64 macOS.

## Movement

This uses the [Windows demo](https://archive.org/details/AmericanMcgeesAliceDemo), three files from the [initial reconstruction](https://github.com/Wemino/Alice1-decomp/tree/9266deaeffdd553f525b863ee0f1ca5936e5c6d0) and the [Crimson compiler wrapper](../../crimson/tools/match/cl.sh). The wrapper needs Wibo and the `msvc6.3` profile installed. See [Crimson’s setup](../../crimson/tools/match/README.md) or pass `--cl /path/to/cl.sh` for an equivalent setup. The demo and DLL hashes come from [builds.json](../decomp/builds.json). Three input source hashes and the transformed C file hash are pinned in the probe. Preserve LF line endings.

```sh
set -e
work=$(mktemp -d)
demo="$work/alice_demo.exe"
curl -fL https://archive.org/download/AmericanMcgeesAliceDemo/alice_demo.exe -o "$demo"
alice_rev=9266deaeffdd553f525b863ee0f1ca5936e5c6d0
git init -q "$work/wemino"
git -C "$work/wemino" fetch --depth=1 https://github.com/Wemino/Alice1-decomp.git "$alice_rev"
git -C "$work/wemino" checkout -q FETCH_HEAD -- \
  src/fgame/bg_pmove.c src/fgame/bg_public.h src/qcommon/q_shared.h
python3 tools/probe_pmove.py --source "$work/wemino" --demo "$demo" \
  --inferred "$work/inferred.tsv" > "$work/pmove.tsv"
diff -u analysis/pmove.tsv "$work/pmove.tsv"
diff -u analysis/pmove-inferred.tsv "$work/inferred.tsv"
```

The program stages the files in a private temporary directory and builds four objects. Each uses VC6 frontend 8472 and optimizer 8447, `/O2 /Ob1 /MT /Gy /DNDEBUG /DWIN32 /D_LIB /D_MBCS`, with either `/DGAME_DLL` or `/DCGAME_DLL`. The choice of profile is supported by the demo Rich headers and the emitted `@comp.id`. The reconstruction’s [game project](https://github.com/Wemino/Alice1-decomp/blob/9266deaeffdd553f525b863ee0f1ca5936e5c6d0/vs2008/fgamex86.vcproj#L265-L274) and [client project](https://github.com/Wemino/Alice1-decomp/blob/9266deaeffdd553f525b863ee0f1ca5936e5c6d0/vs2008/cgamex86.vcproj#L191-L200) give this file its own inlining setting. These flags reproduce the observed code. The original build command is unknown.

The first pass searches for the unmodified sections, the second for the three-line variant. Only the four-byte relocation operands are masked. No changes to branch offsets, padding, instruction order or literal bytes are permitted. A hit must be unique even with overlaps. The adjusted candidates must be disjoint, and every pre-existing unique hit must stay put.

For each adjusted reference, let `W` be the linked 32-bit word, `A` the COFF addend and `P` the virtual address of the operand. Infer `W − A` for `DIR32` or `W − A + P + 4` for `REL32`, modulo 2³². For each symbol all uses must agree. Cross-check the PE base relocation set, local target addresses and entire initialized data sections. The optional `--inferred` output lists only symbols for which these checks cannot establish identity. It requires a fresh output path.

Expected for **each 2000 DLL** — 28 unique unmodified sections, 31 adjusted, 533 PE base fixups, 66 local function references, 152 references to initialized data and 426 references to 12 inferred addresses. The TSV sizes include compiler padding. The VC9 run below audits the original source directly.

## C candidates for x86 routines

On a checkout provisioned for `just match`, run `just c-match --replay --dlls`. [The probe](c_match.py) compiles the pinned reference units and [isolated C candidates](../decomp/c) with the engine project flags. Use `--candidates DIR` to try other `q_math.c` and `snd_mix.c` files. Inspect both sets of objects under `build/c-match/{vc6,vc9}`. Each run replaces those objects.

The probe locates the original functions by their complete assembly section signatures and checks the [paired addresses](../analysis/pairs.tsv) where available. It compares section length, fixed bytes and relocation sites. A different instruction sequence is a reported research result. Missing references, compile failures and replay discrepancies fail the command.

* `--replay` runs the pinned executable bytes and the separately relocated C object code in independent Unicorn instances. [The replay](replay_c.py) checks the return address, stack and callee-saved registers. It uses x87 control word `0x027f` and compares the returned significand and exponent directly. Inputs include zero, subnormals and samples from every positive normal exponent. Plane cases cover axial contacts and all eight sign masks near both distance boundaries. The stereo cases cover every signed 16-bit output level and clipping in both directions.
* `--dlls` repeats the math checks with the same C objects against the demo, disc and 2011 game and client DLLs. The mixer only runs in the engine. The protected disc executable is outside this comparison.

The [results](../BUILDS.md#which-matches-use-assembly) describe this corpus. They do not establish equivalence on every input or with other rounding modes.

## Cross-build survey

Use the Git repository fetched above and Python 3.13. The [study](../BUILDS.md) describes the results and limitations. Supply the following local roots with the exact [pinned inputs](../decomp/builds.json). The survey checks every binary it reads by SHA-256.

* `disc` contains the 2000 CD's `alice.exe` and `base/{fgamex86,cgamex86}.dll`. The other installed retail sample has different hashes.
* `remaster` contains the 2011 `bin/alice.exe`, both `bin/*gamex86.dll` files and `lib/renderer.lib`.
* `sdk` is the extracted Microsoft Visual C++ Compiler for Python 2.7 directory containing `VC/bin/cl.exe`, `VC/lib/libcmt.lib` and `WinSDK/Include`. I used VC9 15.00.30729.01 from the 87,891,968-byte MSI with SHA-256 `070474db76a2e625513a5835df4595df9324d820f9cc97eab2a596dcbc2f5cbf`. The same Crimson wrapper runs both compiler profiles.

The survey expects an extracted demo directory. The movement and device probes take the original self-extracting ZIP. Use fresh output paths.

```sh
set -e
src="$work/wemino"
python3 -m zipfile -e "$demo" "$work/demo"
python3 tools/survey.py --source "$src" --demo "$work/demo" --disc "$disc" \
  --remaster "$remaster" --vc9 "$sdk" --jobs 5 --out "$work/survey"
python3 tools/pair_candidates.py "$work/survey" > "$work/survey/pairs.tsv"
for t in units renderer renderer-debug renderer-extra renderer-blocks pairs linked link-issues string-calls player-events callees classes responses vtables virtual-methods table-edges metadata confirmed layouts rejected; do
  diff -u "analysis/$t.tsv" "$work/survey/$t.tsv"
done
python3 tools/probe_pmove.py --source "$src" --disc "$disc" \
  --inferred "$work/pmove-disc-inferred.tsv" > "$work/pmove-disc.tsv"
python3 tools/probe_pmove.py --source "$src" --remaster "$remaster" --vc9 "$sdk" \
  --inferred "$work/pmove-2011-inferred.tsv" > "$work/pmove-2011.tsv"
for t in disc disc-inferred 2011 2011-inferred; do
  diff -u "analysis/pmove-$t.tsv" "$work/pmove-$t.tsv"
done
```

The survey exports `src` and `vs2008` from the pinned Git revision into temporary directories. For both profiles the full survey runs that revision's SHA-checked [asset generator](https://github.com/Wemino/Alice1-decomp/blob/9266deaeffdd553f525b863ee0f1ca5936e5c6d0/extract_assets.py) against the pinned 2011 executable to supply loading screens and resources. It reads the Release Win32 project definitions, include paths, optimization, inline overrides and per-file runtime type information flags. All 15 C++ client files disable RTTI in the Release configuration. The comparison disables RTTI throughout the VC6 build. The original 2000 images have no class type descriptors for the engine or game. It builds objects only. For VC6 it forces `math.h` before C++ headers, removes four `<>` friend qualifiers in `SafePtr` and casts away const at one `Container` assignment. These temporary accommodations measure compilability. Review each before using it in a port. The [comparison stager](match_overlays.py) specializes constructors and destructors using their original bodies. The [VC6 overlays](../overlays/match/vc6) align a callback declaration, use VC6 loop scope and enum syntax, and supply old SDK constants and inline debug-break syntax. With the full references VC6 can compile the 2011 splash data and the XInput declarations in the pinned SDK. A demo-only run without these inputs still records compilation gaps. The VC9 sky portal uses the shared vector parser. The native stager leaves these comparison edits out.

`candidates.tsv` retains the search result for every eligible code section. `units.tsv` summarizes by project entry. `renderer.tsv` compares raw code bytes and sorted COFF relocation tuples against original library members, including short bodies. The `result` column preserves the strict name comparison. For `resolved_result`, only VC9 `$LN` labels followed by decimal digits can be compared by offset. The reader uses the COFF symbol index, verifies a zero-addend DIR32 reference to an untyped local label in the same code section, and compares its storage class and offset. A label that fails those checks stops the survey. All other references keep their original names. `pairs.tsv` joins by module, filename and decorated name. The pairing tool prints distinct counts for both sides so that repeated aliases can be distinguished from one-to-one pairs.

The VC9 comparison uses `/Z7` to embed debug records for the 35 renderer sources. The [C13 reader](renderer_debug.py) pairs section and offset relocations by COFF symbol index. `renderer-debug.tsv` compares procedure visibility, bounds and flags, frame records including exception handlers, and call-site offsets. Named stack and register locations and instruction offsets for line entries count as multisets within each procedure. This preserves repeated locations. Source file IDs, absolute line numbers and type indices are specific to the build and excluded. Added or missing procedures appear explicitly. `renderer-extra.tsv` checks every `.text$` contribution separately by section and entry, including its labels, code bytes and relocation tuples.

`renderer-blocks.tsv` records the reviewed half-open instruction ranges, changed byte count and relocation count for each differing renderer function. The static checker rejects unexplained differences outside those ranges, branches into the middle of a fragment, unsupported operations and different symbolic results. Run `just renderer-replay` for the separate paired x86 checks, or `just renderer tr_shadows --replay` for one member. See the [model boundaries](../BUILDS.md#why-2011-is-the-practical-starting-point).

### Link evidence

The [link audit](link_audit.py) starts with the survey's unique candidates. It reads each COFF symbol by index, keeps static names local to the object and section, and decodes the 32-bit operand in the PE. It subtracts the COFF addend and, for a PC-relative reference, adds the address immediately after the operand. References to two different fields of a structure can therefore agree on the same base.

[linked.tsv](../analysis/linked.tsv) gives each code contribution the weakest grade among its references. The `references` column counts individual operands of that grade, even in contributions with a weaker overall grade. `starts` and `span_bytes` remove repeated starts and overlapping bytes within each grade. The cumulative columns do that again over all rows through the current grade in the same image. Use those columns to avoid double counting aliases. The separate `renderer.lib` rows use the original objects as inputs and overlap the engine.

| Grade | Evidence |
|---|---|
| fixed | Every byte matched during the original search. There are no masked operands. |
| anchored | All targets come from a symbol within this contribution, another separately located function or one unique occurrence of an entire relocation-free COFF read-only data section in PE data. The audit applies the relocations and compares every byte again. |
| repeated_data | The original target holds all the expected data bytes, with other possible locations for the same bytes. |
| corroborated | At least two distinct source starts yield the same address for a symbol. Several references or folded copies at one start count once. |
| single | An address has only one referring start and no independent location. |
| split | References to one symbol imply competing addresses. Examples include changed structure layouts and different runtime helpers. |
| changed_data | The original destination lacks the expected constant bytes. A different class name is one example. |
| contradiction | A function or local target disagrees with an independently determined address. |

[link-issues.tsv](../analysis/link-issues.tsv) lists each concrete disagreement and a representative site for each competing inference. An offset identifies the first byte of the operand relative to the source function. Changed literals are identified by their referring instruction. The complete local `candidates.tsv` includes a `link_evidence` column.

For the game version string the [comparison overlay](match_overlays.py) supplies the day of the PE link timestamp at a fixed UTC−6 offset. The timestamp is in the COFF header. No string is read from the game to choose the date. This rule reproduces the MSVC month, space-padded day and year in all three DLLs. It does not identify the original build time zone or prove compilation and linking occurred on the same machine.

The search for constants checks both `.rdata` and `.data`, including zero-initialized tails. VC6 placed many strings in the latter. An anchored call verifies the destination address of that call. The destination's own body and outgoing references have their own grade. A relinked body alone cannot establish matching global layouts or runtime behavior.

For the globals in [layouts.tsv](../analysis/layouts.tsv) the survey requires a single base in the image's writable data, including its zero-filled tail. It counts distinct referring starts and physical operands. The last column pairs each signed byte offset with the number of operands using that offset. Repeated copies of the same instruction count once. This checks consistency for the fields we observed. Other fields, their types and the total structure size can still be uncertain. The demo and disc client builds use different orders for the renderer imports. The survey restores the shared header after compiling the demo.

### Short and repeated callees

The [call pass](call_targets.py) revisits sections that were too short to search for or matched in several places. It decodes direct `E8` calls and `E9` jumps with a zero-addend COFF REL32 operand in a caller located by the first pass. A folded caller can give a physical operand several symbolic meanings. Those operands, self references and targets with conflicting addresses are excluded. Repeated calls from the same start count once.

At the inferred address the checker compares the whole body, applies the same PE fixup rule as the original search and requires an independent anchor for every outgoing reference. Newly found callees cannot supply those anchors. The demo executable lacks a base relocation directory, so its absolute fixups cannot be checked. See `call_target`, `caller_starts` and `callee_check` in the local `candidates.tsv` for unresolved operands, differing bytes, fixup failures and out-of-range addresses.

[callees.tsv](../analysis/callees.tsv) contains each successful object contribution. Group by build, module and address when counting starts. The summary also subtracts code already covered by the first pass. A one-byte return can be verified here even though its bytes alone cannot identify the function.

### Game classes

The [class checker](game_classes.py) first locates the six-argument `ClassDef` constructor by its code. Each original registration pushes the size, factory pointer, response table, parent, optional spawn ID and class name, then loads the class object into ECX and calls that constructor. The checker reads the names and checks the factory and data addresses against their sections. In the DLLs it also verifies every address operand against the PE fixups. The two fixed-base executables lack that directory. The wrapped retail disc engine is excluded.

Independently, the checker reads the compiler's registration code and COFF relocations from `.text` and VC9's `.text$yc`. It requires matching class names on the factory, table and class object. Every class must agree on size, parent and ID. The demo omits 12 named classes. An [observed factory](../analysis/classes.tsv) is known by its pointer alone. A located factory also agrees with the primary code survey. Sizes constrain object layouts but tell us little about the order of individual fields.

Three names in [rejected.tsv](../analysis/rejected.tsv) describe methods of classes missing from the demo's original registration set. Each masked pattern also has another candidate at the same address and length. The survey retains the raw hits in the unit totals and marks these names as `unregistered` in `candidates.tsv`. It excludes them from the link audit, direct call votes and metadata comparisons. A rejected hypothesis without an alternative covering exactly the same bytes would stop the survey for review.

For both 2000 game DLLs the checker reads the vtable and call targets of the inlined `Game` constructor at the registered factory. It then tests the separate constructor at every PE fixup that points to that vtable. Exactly one complete body must match, including the call to the base constructor, and the referenced `Init` must match too. These comparisons use factory operands and remain outside the independent search totals.

### Game events

The [response checker](game_events.py) starts at the response pointer passed to each original class constructor. For every static word in a DLL, the PE relocation must agree with the COFF pointer or zero value. In the fixed-base engine, all possible absolute store operands are indexed before reading the initializer. In four demo engine tables and 18 tables per VC6 game DLL the compiler switches from static data to startup stores, sometimes in the middle of a pair. The checker reads those stores separately in COFF and in the game. It requires unique original write sites, complete coverage of the same destinations, a zero-filled tail before initialization and a final null pair. It accepts only the observed immediate loads, zeroing of EAX, absolute stores and return.

In [responses.tsv](../analysis/responses.tsv), `initializer` identifies the startup routine that wrote the callback. The event name must agree with the C++ declaration and the name given to the original event constructor. A `located` callback agrees with a separate code search. For a `thunk`, the entire short dispatch sequence matches including the vtable slot offset. A `null` handler must be zero. An `observed` address is known from the registration alone. Repeated registrations can share a handler.

The two 2000 images have one boundary exception. The first `PuffDaddy` pair occupies the address where the reconstruction terminates `Emitter`. Both 2000 checks require that exact adjacency and count each physical pair once. The native game retains two separate terminated arrays.

### Registered code

The VC6 comparison places the base class registration before its constructor. This retains the exception cleanup in the five original factories. Removing the later allocation exception specification also preserves cleanup between adjacent window button allocations. The comparison inlines the empty player start and script librarian constructors, the torso turn constructor and the list box initialization. For `armor.cpp`, `/Ob1` preserves the separate 192-byte constructor and the 96-byte factory that calls it. The later `/Ob2` build expands the constructor inside the factory. These edits apply only to temporary comparison sources.

The [VC6 project reader](survey.py) also selects `/Ob1` for eight whole files where the later project uses `/Ob2`. They are `cg_predict.c`, `cm_marks.c`, `cm_test.c`, `compiler.cpp`, `ipfilter.cpp`, `snd_mix.c`, `sv_client.c` and `sv_main.c`. Rebuilding with those changes retained every previously located symbol, span and address. The demo engine gained 17 starts, each game DLL gained two and each client gained three. Better coverage alone is insufficient. In `cg_swipe.cpp` expanding the wrapper appeared to locate another function, but `CG_ServerRestarted` calls the 16-byte wrapper at `0x30029940` and the proposed match was its target at `0x30029910`. The comparison keeps the project setting there.

The last three columns of [classes.tsv](../analysis/classes.tsv) and [responses.tsv](../analysis/responses.tsv) describe code at the pointer supplied by the original image. `body_bytes` is the COFF length. The [checker](call_targets.py) requires all definitions of a symbol to agree on length and result, and all registrations of the same symbol to agree on its address.

The `body_check` value `equal` requires a complete byte comparison including independently resolved operands. For `unresolved`, every fixed byte and base fixup matches but one or more operands still lack independent support. A `different` result means that fixed code, a known reference or a literal differs. A `fixups` result means the PE base relocations differ. An unbound handler has no code.

`earlier_start` indicates whether the primary code search (`search`) or an already verified direct call target (`call`) identified this start. Count the remaining `equal` results once per build and address to measure new coverage. The registration address cannot supply anchors to the call pass or to another registered body.

### Virtual tables

The VC9 engine and game supply runtime type information (RTTI). The client disables it. The [checker](vtables.py) reads the compiler's type descriptors, hierarchy records and virtual tables from the COFF objects. Copies across translation units must agree. Each decorated type name in the original image leads to a unique complete object locator, then to the pointer just before slot zero. The comparison walks the entire graph, including shared base classes and cycles, checks every fixed byte, and verifies all base fixups where the PE supplies them. The engine has no base relocation directory.

Without RTTI, the checker starts with the class address passed to the original registration constructor. It locates the unique x86 method that loads this address into EAX and returns. It checks the base fixup when available and counts aligned pointers to that method in read-only data. Slot zero in the COFF object must name the same class's `classinfo()`. A shared getter alone cannot distinguish its class's table from an inheriting class's table. For those cases, the checker follows the registered factory and at most one direct constructor call or jump. It requires matching fixed code, matching fixup positions and a zero-addend reference that writes the table address to the object. The table must be among the original getter references. The `store` column gives the address of the pointer operand. The last pass excludes the factory and any constructor used this way.

The [table inventory](../analysis/vtables.tsv) checks contiguous code pointers and consistent target addresses for shared methods. The `boundary` column reports whether the next word points outside executable code (`noncode`), starts another class table (`getter`) or points to code with no getter. For the last group, the [boundary report](../analysis/table-edges.tsv) tests whether a separate, unregistered virtual table begins there. The checker never extends the registered table beyond the compiled slots.

A `store` boundary requires an independently located function with a zero-addend COFF table reference in a direct store to an object. The checker accepts a register base with an optional 8-bit or 32-bit displacement. It checks the fixed bytes, known destinations and PE fixups for the whole body and validates the next table's layout and executable pointers. For `repeated` it tests each occurrence of the proposed end address against every matching store in bodies with more than one candidate location. The report preserves all qualifying names and sites at the strongest available level. This weaker check can identify a boundary even when several template constructors have the same code. Without either form of evidence the end stays `open`. These observations never supply operands to the link checker.

The compiled table fixes the slot count. Every slot gets its proposed method name from the compiler's order. Where the code search located that method independently, its address must agree. Each [method](../analysis/virtual-methods.tsv) lists its first table and zero-based slot, total uses and the body comparison at the original address. This check resolves operands from the primary search and decoded metadata. It never feeds an inferred address back into the primary search.

MSVC declares some deleting destructors as weak externals with a library search and a fallback symbol. If the project lacks the requested definition, the checker compares the named fallback and marks it explicitly. A match there establishes the fallback bytes at that address. It cannot identify the library selected by the linker. The CRT `__purecall` entry has no project body and stays external.

### Game and client interfaces

[The PE reader](pe_symbols.py) follows the named export, ordinal index and function address tables in the six DLLs. [The interface check](dll_api.py) compares each getter and the client initializer at the resulting addresses, including the original base relocations. It decodes absolute stores into the returned table, subtracts the compiler's field offsets and requires every store to agree with the returned base. The first block copy fixes the size and destination of the module's host imports. The client initializer also supplies the addresses of the two cleared state structures.

Each row in [dll-api.tsv](../analysis/dll-api.tsv) covers one stored callback. `located` means the code search found that name at the same address. `earlier_start` also allows aliases. A body with unresolved operands remains separate from complete comparisons. The demo, retail and 2011 layouts are checked against their own images even when the exported code has the same address.

### Exported string class

The [export check](string_exports.py) compares the 2000 string implementation's COFF `.drectve` records with the complete set of decorated names in each readable PE export directory. The VC6 overlay emits the class exports in `str.cpp` and shares the method declarations and assignment operator with every translation unit. This keeps the other units from emitting a second export set. The additional constructor uses the unsigned format and emits its format symbol like the signed one.

Each record in [string-exports.tsv](../analysis/string-exports.tsv) identifies an ordinal and address. The checker compares each data symbol's complete initialized bytes, including the one-byte zero-fill, and checks method bodies at those addresses. The `api` step includes only complete bodies. Exported data can resolve operands but contributes no code bytes.

### VC6 runtime targets

[The 2000 check](vc6_runtime.py) starts at the 48 named string methods in each image. Only unambiguous direct calls with zero COFF addends can supply addresses. The [fingerprints](../decomp/vc6-runtime.tsv) cover complete routines with the listed four-byte operands zeroed. Offsets are decimal. The checker verifies call instructions and destinations, available PE fixups and uniqueness of the fixed bytes. For the repeated allocation wrappers it requires at least two distinct exported callers and a unique match including the call to the identified helper. It also checks shared locking and formatting destinations.

The [results](../analysis/vc6-runtime.tsv) list the source addresses, each helper or wrapper, the decoded targets and the number of other references in the primary search. The final comparison excludes any function overlapping an export that supplied an address. Runtime code stays outside the coverage count.

Run `just vc6-runtime` to [exercise the original routines](replay_vc6.py). It executes the original six-pointer initializer before formatting floats. It checks C-locale character conversion through every unsigned byte and EOF, fixed-length copies with all 16 alignment pairs, formatting via direct and variable argument lists, stack adjustment across page boundaries, and new and delete through their helpers. The harness supplies lower-level heap and lock results after checking their arguments and order. It tests these cases in isolation.

### VC9 runtime targets

[The runtime check](runtime_links.py) reads the SHA-256-pinned x86 `libcmt.lib` from the same compiler installation. It handles multiple public labels in a single assembly section and leaves multiply defined names out. It skips import records and the thread-local destructor section with unsupported section-relative operands.

[The results](../analysis/runtime.tsv) report one target per symbol per image. `unique` uses the ordinary fixed-byte search and the image's base fixups. `linked` requires a unique match after accounting for known runtime operands. `callers` requires at least two unambiguous, separately located runtime callers to agree and checks the candidate body at that destination. These last two grades also check section-local references and repeated symbol bases. They locate runtime code without claiming that all its own references are known.

The runtime search receives only the list of requested symbols. Its caller evidence is fixed before following short wrappers. Original game operands are checked against the resulting addresses afterward. Only the compared Alice bodies count toward coverage.

### System imports

With `--vc9`, the [survey](survey.py) reads the [pinned x86 import libraries](../decomp/imports.json) in `WinSDK/Lib`. The [reader](system_imports.py) uses the DLL, the short import record's lookup mode and its ordinal or name. The two bytes before a PE import string are a hint and never supply an ordinal. Each [slot](../analysis/imports.tsv) gives an address for its decorated `__imp_` symbol. Only a unique six-byte indirect jump with the matching slot and available fixups supplies a direct function address. The check leaves repeated jumps unassigned.

The SDK ships XInput 9.1.0. It gives the x86 decoration for `XInputGetState`. Two independently recorded 32-bit XInput 1.3 images give ordinal 2. Their hashes and named export lists are in the same manifest. Run `just xinput-exports /path/to/xinput1_3.dll` with either recorded file to check its list. The normal comparison uses the recorded lists and requires neither file.

### 2011 controller input

The [controller comparison](xinput.py) removes the entire `IN_XInputMove` range from the evidence used to relink it. The other full code candidates, imports, VC9 runtime and unique literals identify the main targets. For the two short UI queries, other direct calls must agree with each other and the compiled fixed instructions at their destination. The input startup function contains four adjacent stores to one zero-initialized state. Its address must agree at all 17 uses in the controller routine. The `joystick` row in [metadata.tsv](../analysis/metadata.tsv) records the resulting addresses without making them available to other comparisons.

Run `just xinput` to replay that row. The [harness](replay_xinput.py) supplies a controller state and the menu and binding flags. It collects calls to the event queue. The original code handles dead zones, conversions, button transitions and previous state. Each frame checks return value, stack, event order and the entire next state. Tests include triggers from 0 to 255, stick values around the thresholds, a 4,096-frame seeded sequence and every button mask starting from its complement. `--quick` skips the last sweep. This covers the original 2011 routine in isolation. Use the SDL tests for native behavior.

### Combined coverage

The [final pass](confirmed.py) uses runtime targets, the DLL interfaces, named exports, class records, event arrays and virtual tables as an address book for previously unresolved external symbols. It compares each complete body again, checking its fixups, fixed bytes and every relocated operand. It excludes instructions that supplied these DLL addresses or class registrations, or populated event arrays. No address inferred from this pass can become evidence for another result. [metadata.tsv](../analysis/metadata.tsv) gives the entry source and the additional targets used for each successful comparison. Some were already checked as virtual methods.

[confirmed.tsv](../analysis/confirmed.tsv) joins these results with the initial `fixed` and `anchored` candidates, direct callees and complete comparisons at registered, virtual and API addresses. Within each image, the six steps accumulate distinct starts and the union of their byte ranges. `added_starts` counts previously unverified bodies, including bodies that had a tentative search address. `spans` counts distinct address and length pairs for that step before removing overlap with earlier steps. The library overlaps the 2011 engine and is excluded. Zeroes for the on-disc 2000 engine mean there was no comparable code image.

### Player events

The [player checker](player_events.py) independently locates `Player::Responses`. VC6 stops initializing the static data halfway through the Holster pair. Its startup routine writes the rest of the array. All destination operands must imply the same table base, and the stores must cover the zero-filled tail in order. The disc and demo compile separate copies of `actor.cpp`, `player.cpp` and `weapon.cpp` to account for the different response lists. The other 80 VC6 game objects are shared.

VC9 initializes the entire array statically. To locate it in the 2011 image the checker uses the ordered event names and terminating null pair. It ignores all callback addresses during the search. In each build the checker reads the object and name at the original calls to the event constructor and requires a single constructor destination. A `located` [callback](../analysis/player-events.tsv) has the same address in the independent code survey. An `observed` callback has only the table's evidence. The reference grades of each callback body remain separate.

### String comparisons in the 2000 images

Run `just strings` after `just match`. To check the freshly generated table directly, run `just strings --table build/match/string-calls.tsv`. The [source locations](../decomp/vc6-string-calls.tsv) use one-based line numbers in the pinned Git archive, before any other changes. For each of the two CRT routines, the table lists the lines where all calls to its Q counterpart use the CRT instead. A dash means no substitutions. The comparison build checks each line and both totals.

To reproduce a location, compile that unit with the survey's VC6 flags and `/FAcs`. Match the listing's procedure name, then the offset of the four-byte operand (one byte after a direct call) to the original destination in the linked image. Use the surrounding source expression to resolve listings that attribute multiple calls to the last line of a condition. Check both DLL sets when both have a candidate. The survey records every observed destination and reference count, including calls left unchanged.

[The replay](replay_strings.py) requires a single, distinct destination per symbol in each image. It executes the original instructions with private buffers and a stack. Every possible ordered pair of bytes, including NUL, is compared at a limit of one. Longer tests vary the limit from zero past the terminator, including embedded NUL and equal prefixes. The CRT checks describe the startup C locale.

### Pack comparison

Use both extracted profiles with all five common English packs and the 2011 `bin/base/pak5_mod.pk3`. With a whole CD pack the probe requires the published retail SHA-256. To repeat the partial CD comparison in the study, additionally pass `--disc-tail` with a file containing exactly the final 1,048,576 bytes of the CD's `pak0.pk3`. The tool verifies SHA-256 and ZIP integrity for the remaining common packs in both editions, then checks overlay paths case-insensitively without aliases.

```sh
python3 tools/compare_paks.py --disc "$disc" --remaster "$remaster" > "$work/textures.tsv"
diff -u analysis/textures.tsv "$work/textures.tsv"
```

## Source inventory

The optional offline audit uses the same pinned reconstruction and 2011 library as the survey. Fetch the [Ritual SDK](https://github.com/a1batross/fakk2-sdk/tree/445026040df3131e5ee696b1675370269b363818) once into an ignored directory. The tool reads both revisions with `git archive`, regardless of the checked-out files.

```sh
git init -q .local/fakk2-sdk
git -C .local/fakk2-sdk fetch --depth 1 --no-tags https://github.com/a1batross/fakk2-sdk.git 445026040df3131e5ee696b1675370269b363818
git -C .local/fakk2-sdk checkout --detach FETCH_HEAD
just provenance
```

[Source overlap](../analysis/source-overlap.tsv) compares every `.c`, `.cpp` and `.h` under `src` to all such SDK files under `source/source`, including renamed files. It normalizes CRLF to LF, finds equal windows of 12 consecutive lines with at least 128 non-whitespace bytes, then extends each match in both directions while the lines remain identical. Comments and blank lines count. It preserves trailing whitespace and final newlines.

Each file pair lists the longest run's 1-based start lines, length and SHA-256 over the normalized bytes. Ties favor the earliest reconstruction line and then the earliest SDK line. `pair_lines` counts the union of covered reconstruction lines for that pair. `shared_lines` counts the union across all SDK files and repeats for every row with the same reconstruction path. Count it once per path. `sdk_notice` marks the literal written-permission phrase in the SDK file. A dash means the scan found no such phrase or no qualifying run. See the [provenance limits](../PRIOR_ART.md#source-inventory).

[Renderer inputs](../analysis/renderer-inputs.tsv) groups project filenames and MD5 values from the original COFF CodeView C13 checksum records. Each row counts distinct objects naming the file. Match columns search both entire trees by checksum, with `@git` for unmodified Git bytes and `@lf` or `@crlf` for converted line endings. The comparison writes no source text. Use `just provenance --write` only to regenerate the reviewed tables.

## Device calls

Use the same `work` and `demo` variables as above. The scanner uses `git archive` to read the pinned source tree directly from that repository. It ignores changes in your checkout.

```sh
python3 tools/device_calls.py --source "$work/wemino" --demo "$demo" > "$work/device-calls.tsv"
diff -u analysis/device-calls.tsv "$work/device-calls.tsv"
```

The scanner discards comments and string literals and looks for same-line `qglX(` and `AIL_X(` spellings in C, C++ and headers. It checks the corresponding NUL-delimited symbol names in the demo engine, normalizing Miles stdcall decoration. It also reports Miles exports named by the demo with no such call in the reconstruction. Source site counts include inactive preprocessor branches and miss calls made through aliases. The file is a worklist for tracing. No WGL platform functions are counted.

## Mac names

Install 7-Zip (`7z` or `7zz`). The [publisher’s updater](https://www.application-systems.de/alice/downloads.html) is read without mounting the image or installing anything. The script checks SHA-256 `8d3da2e12551383807e3fb60073bd0c26c05b54910b3d3099adf043dcd76b69e` and parses the nested cpio payload and universal Mach-O symbol tables.

```sh
work=$(mktemp -d)
mkdir -p .local/refs/mac-1.1.2
curl -fL https://www.application-systems.de/download/alice/AliceMac1.1.2.dmg -o .local/refs/mac-1.1.2/AliceMac1.1.2.dmg
uv run --frozen tools/mac_symbols.py --out "$work/mac"
just replay-mac
just mac-registry
export LC_ALL=C
tail -n +2 analysis/pmove.tsv | cut -f2 | sort -u > "$work/names"
for module in game client; do
  for arch in i386 ppc; do
    cut -f3 "$work/mac/$module-$arch.tsv" | sort -u | comm -12 "$work/names" - | wc -l
  done
done
```

Each intersection should have 31 names. The raw `T` and `t` inventory excludes STABS, undefined and non-code entries. The extractor reports distinct addresses separately.

| Image | i386 text names | PowerPC text names |
|---|---:|---:|
| Engine | 3,737 | 3,754 |
| AliceLib | 5,771 | 5,780 |
| ClientLib | 808 | 817 |
| AliceLib DEBUG | 5,787 | 5,795 |
| ClientLib DEBUG | 832 | 840 |

### Original Mac classes and events

`just mac-registry` checks the [ten original image slices](../analysis/mac-registry.tsv) against one another and the pinned Windows references. The [reader](mac_registry.py) starts from each address in `__mod_init_func` and runs the compiler's `__StaticInit` glue inside Unicorn. It records the arguments at the named `ClassDef` and `Event` constructors. On Intel the position-independent code helpers must have their original four-byte register loads and return. Other constructors, destructor registration, string allocation and the two forms of `sscanf` are intercepted and return zero. An unknown external call or an exhausted instruction budget fails the run. This isolates registration from the rest of startup.

Every [class descriptor](../analysis/mac-classes.tsv), response table and factory must agree with its original symbol. Each row gives the release addresses for both architectures. The registry checks the event object, flags, name, format, argument list and description across variants. The last three fields stay out of the repository and contribute to the event digest. Virtual tables start with `classinfo` and the two destructor entries. The scan stops at the next named object, section end or non-code word. The PowerPC client has a named member pointer right after the final `EmitterLoader` method.

The [response comparison](mac_compare.py) follows three words per [Mac slot](../analysis/mac-responses.tsv). The first points at an event object. An odd second word identifies a virtual byte displacement plus one, an even nonzero word points at the handler and zero suppresses it. All object adjustments are zero. For Windows virtual callbacks, the original thunk's displacement selects a pointer from the PE table and the COFF catalogue supplies its name. The comparison consumes repeated entries separately, including two `CameraManager::SetPath` registrations. Use `just mac-registry --out build/new-mac-tables` for fresh tables.

The [virtual method reader](mac_virtual.py) matches the declaring class, method name and encoded parameter list in each slot. It drops the Mac complete destructor and retains the deleting destructor. It reverses adjacent pairs only for the observed `setOrigin`, `setAngles` and `HitSky` signatures. Unknown type encodings, ambiguous addresses, a missing override or a changed slot order fail the check. The [method table](../analysis/mac-virtual.tsv) groups the results by symbol and target address. Its `uses` column counts shared slots. In `vc9_method`, `=` means the 2000 name remains, `-` means the item uses a direct callback, and a name identifies a later override. The `parameters` column records the explicit ABI differences. Ordinary Darwin names omit the return type.

### Original Mac movement

`just replay-mac` uses [the Mach-O reader](macho32.py) and [the shared movement fixture](replay_movement.py). It maps each original module's sections into its own Unicorn instance, resolves internal pointers by symbol index and calls the named `Pmove` directly. There is no bundle startup. On Intel the harness uses the stack for arguments and returns math values through the x87 stack. On PowerPC it uses big-endian memory, integer registers 3–10, the link register and floating-point register 1. It supplies the two world callbacks and the external memory, sine, cosine and square root functions used by the scenarios. Unexpected dependencies fail the run.

The [entry table](../analysis/mac-movement.tsv) records the unslid address and visits per case for all 31 names in each module. The first 14 cases call `Pmove` only. The last three columns cover `Pmove_GroundTrace` alone and the two dormant alternatives `PM_StepMove` and `PM_FakkSlideMove`. Each alternative starts with one idle command to set the module's movement globals, then applies the same oblique velocity against a 16-unit curb. The runner checks every row. Pass `--out build/entries.tsv` to write a new comparison file. The [numerical checks](../DEVELOPING.md#compare-native-and-original-movement) use the native 2000 build and the same tolerances as the original Windows comparisons.

## Recordings

Use the [SDA run page](https://speeddemosarchive.com/AmericanMcGeesAlice.html) for context. Save the [easy demos](https://archive.org/download/AmericanMcgeesAlice_easy_4235/AmericanMcGeesAlice_easy_4235_Demos.zip) and [nightmare demos](https://archive.org/download/AmericanMcgeesAlice_nightmare_4752/AmericanMcGeesAlice_nightmare_4752_Demos.zip) as `.local/recordings/easy.zip` and `.local/recordings/nightmare.zip`. Leave them zipped. The native tests verify both archive hashes before use.

- `just recordings easy1 nightmare42` plays two samples. Omit the names to play all 105. The default media is `disc-2000`. Use `--edition win-2011` to check the other installation. The [independent reader](recordings.py) compares the ordered map changes, message numbers and snapshot headers with the client's log.
- `just campaign-reference` also logs the decoded player trajectory and [checks both routes](campaign_route.py) against [campaign.tsv](../tests/port/campaign.tsv). The final column identifies the exit **from the previous visit**, by BSP model or map script. The library handoff uses `Book_Ingredients_Exit` in the school cinematic script. The additional BSP trigger `*35` points to the same destination, but live input reaches the script. Recheck existing logs with `uv run --frozen tools/campaign_route.py build/trails/disc-2000`.

In these two segmented recordings, New Game begins with a snapshot at 1300 ms. A map change within a file has a new gamestate whose first snapshot is at 1000 ms. The checker skips other file starts and reloads, verifies the preceding map and matches every destination, spawn suffix and arrival position in order. This timing rule is specific to the pinned runs. The client accepts 114,635 snapshots. Their headers provide an independent check of sequence and timing. The native client supplies the decoded player positions.

### Independent baseline check

The separate bit-level checker needs a C++20 compiler and [fnTech3’s compatibility headers](https://github.com/themuffinator/fnTech3/tree/94ec8326b987c0f91c6bafb3b8a1b1f099714e32/code/compat). A sparse fetch keeps the rest of the engine out of the build.

```sh
set -e
work=$(mktemp -d)
fn_rev=94ec8326b987c0f91c6bafb3b8a1b1f099714e32
git init -q "$work/fn"
git -C "$work/fn" remote add origin https://github.com/themuffinator/fnTech3.git
git -C "$work/fn" fetch --filter=blob:none --depth=1 origin "$fn_rev"
git -C "$work/fn" checkout -q FETCH_HEAD -- 'code/compat/alice_*'
curl -fL https://archive.org/download/AmericanMcgeesAlice_easy_4235/AmericanMcGeesAlice_easy_4235_Demos.zip -o "$work/easy.zip"
curl -fL https://archive.org/download/AmericanMcgeesAlice_nightmare_4752/AmericanMcGeesAlice_nightmare_4752_Demos.zip -o "$work/nightmare.zip"
(
  cd "$work"
  shasum -a 256 -c <<'SUMS'
e56f052925adc631bdb6ad814f8616502d0d369339c102df0ad56e748290d8f3  easy.zip
984b6f6be0404d2aeb7667fe4ef552b14ff4ea7e5d657cf0142617f360671a10  nightmare.zip
SUMS
)
c++ -std=c++20 -O2 -I"$work/fn/code/compat" tools/check_replays.cpp -o "$work/check"
(
  unzip -p "$work/easy.zip" '*.dm3'
  unzip -p "$work/nightmare.zip" '*.dm3'
) | "$work/check"
```

| ZIP | Files | Framed records | Leading gamestates | Baselines | Maps |
|---|---:|---:|---:|---:|---:|
| Easy | 47 | 53,032 | 130 | 39,545 | 36 |
| Nightmare | 58 | 61,886 | 153 | 48,314 | 36 |
| Combined | 105 | 114,918 | 283 | 87,859 | 36 |

The files have individual end markers. The archive member count differs from the published run segment count. The checker reads only messages starting with `svc_gamestate`, compares entity baselines at bit granularity, and strips `$spawn` suffixes when counting maps. Expect `exact_baselines=46796/87859 explicit_zero_only=41063 unexplained=0`.

The second comparison preserves the decoded state and changes the encoder’s reference only for explicitly selected zero-valued fields in a raw mask. It still requires identical bits and length. Observed byte offsets are 60, 120, 192 and 204, sometimes several per entity. A nonzero exit indicates a framing, decode or unexplained comparison failure. No snapshot deltas or player inputs are replayed.

## Campaign driver

`just automation` stages a separate build under `build/automation` with `ALICE_AUTOMATION=ON`. The [hooks](../overlays/automation) report accepted movement, script map events, requested and committed exits, and player state during demo playback. The ordinary app omits these hooks, the assisted `test_exit` command and the `--drive` interface. Staging checks that every source anchor occurs exactly once.

For a live test, run this from the checkout after building. The [controller](control.py) drives a hidden process on a fixed 50 ms clock with offline audio. A call to `step` applies all listed events at the start of the next frame and waits for the requested number of ticks. Held keys stay down until released.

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

When rehearsing a long route, pass `draw_every=60` to `drive`. This submits every 60th frame to OpenGL and always draws requested captures. Input, simulation, sound and scene assembly still run every tick. The option is exclusive to the hidden automation driver. Normal campaign runs draw every frame. Use `just seek` after an easy run to compare both runs, check the last live player model against the client origin and capture the main menu after credits. Save thumbnails between draws can show an earlier frame.

`just campaign --mode input` chains relative input scripts and checks movement, arrivals and carried state. The [ending](campaign_ending.py) requires damage to each Queen, the checkpoint in the second arena, the death sequence and the ten-second wait before the movie. It compares the decoder's frame and byte counts against the retail archive. Only after the credits appear does the route press Escape.

The separate `--mode probe` starts the village once, dispatches the actual changelevel effect for each named BSP model or the map command found in the named script, then observes the normal server handoff and autosave. The probe bypasses trigger conditions and upstream script logic. With `--restore`, every automatic save must recover its sampled server fields in a fresh process after removing the disposable profile's `current.spv`. The opening village save has no cross-level state. Every later save must recreate the corresponding persistent bytes.

After `just campaign --difficulty easy`, `just campaign-app --restore` verifies the signed Mac bundle, runs the journal through its ordinary `--script` path and checks the bundle again afterwards. The [app comparison](campaign_app.py) requires equal snapshots at frame one, every input and sample tick, and every 60th frame. It also compares the sequence of inputs, map starts, saves, movie starts and audio totals, checks the rendered main menu capture and scans the offline mix for non-silent stereo. The temporary profile and mix are discarded.

For the [controller campaign](campaign_pad.py), use `just campaign --controller --restore` followed by `just campaign-app --controller --restore`. These journals use default sensitivities. The checker requires a single attached virtual pad, gamepad actions and samples only, and neutral controls at the end. It checks the key pickup against the gnome key's position in Pandemonium, the order of the mine cart, return, airship and splitting room triggers, and the final health after three exits on medium. The signed app consumes the same raw SDL axis and button values through `--script`. Only the separate test build contains the live driver and the trigger observations.

## Static lights

Run `python3 tools/check_lights.py "$demo"` with the archive from [Movement](#movement), or supply its `demo/pak0.pk3` directly. The tool reads FAKK 42 lump 17 as 60-byte records. It recomputes each containing leaf from the BSP planes and nodes, then joins nonzero floats at offset 56 to light entities by origin and cap with multiplicity. Expected totals are 1,318 spheres, 1,318 leaf matches at offset 28, zero at 32, 504 nonzero caps, 512 source cap keys and 504 matches.
