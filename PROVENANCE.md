# Source history and verification

## What we build

The port stages [Wemino’s reconstruction of the 2011 Windows release](https://github.com/Wemino/Alice1-decomp/tree/9266deaeffdd553f525b863ee0f1ca5936e5c6d0) from a pinned Git commit. [Source overlays](overlays/README.md) adapt it to the native host. Both the 2000 discs and the 2011 rerelease supply game data to this same engine. The [media hashes](tests/fixtures/media.json) identify the two installations used by our tests.

The camera, HUD, menus, movies and several compatibility fixes draw on [Wemino’s VorpalFix](https://github.com/Wemino/VorpalFix/tree/050ca242337705c74a5f3a6e27310e3eeb71093f). The [historical comparison](https://github.com/banteg/alice/blob/preservation-research/VORPALFIX.md) covers all 72 options and differences in defaults. See the [development guide](DEVELOPING.md#feature-checks) for current tests.

## Redistribution remains unresolved

The reconstruction shares code with id Software’s [Quake III Arena](https://github.com/id-Software/Quake-III-Arena) and Ritual’s [FAKK2 SDK](https://github.com/a1batross/fakk2-sdk/tree/445026040df3131e5ee696b1675370269b363818). Our [source inventory](https://github.com/banteg/alice/blob/preservation-research/PRIOR_ART.md#source-inventory) found 13,064 shared lines across 121 reconstruction files. Of these, 117 overlap SDK files carrying a [written-permission condition](https://github.com/a1batross/fakk2-sdk/blob/445026040df3131e5ee696b1675370269b363818/source/source/fgame/scriptslave.cpp#L1-L16). Text overlap alone cannot establish what permissions exist.

The browser release distributes the compiled engine and game modules. Players supply retail data locally. The redistribution question above applies to the compiled code too. Keep complete upstream sources, generated trees, native builds and retail assets private. Include patch context and removed lines in any redistribution review. See [credits](README.md#credits-and-sources) for original authors and other sources.

## What the original comparisons established

- The 2011 renderer library preserved compiler details and 42 object files. Of 985 named code sections, 978 matched byte for byte with matching relocations. Four more matched after resolving local targets by offset. Three still differed. Object matches do not establish identical source. Three naked x86 bodies also made assembly matches possible independently of the C experiments.
- The movement comparison covered all 31 sections in each of six Windows DLLs. The 2000 builds required two float suffix changes and a regrouped multiplication. Seventeen scenarios per module ran against those DLLs and eight Intel and PowerPC game and client modules from Mac 1.1.2. The [current test](native/port/movement_test.c) runs the staged game code on collision fixtures.
- For each of five seeds, 256 consecutive random draws agreed with eight original x86 images. The [random test](native/port/random_test.c) checks a digest of each sequence. The [sound test](native/port/alias_test.c) preserves eight alias ranges and 1,280 weighted selections checked against the 2000 demo. These tests cover explicit seeds. Call order in live play can still differ.

## Recover the research tools

The [preservation-research tag](https://github.com/banteg/alice/tree/preservation-research) records the last complete comparison suite, its reports and the progress dashboard. Inspect the [build findings](https://github.com/banteg/alice/blob/preservation-research/BUILDS.md) or the [experiment instructions](https://github.com/banteg/alice/blob/preservation-research/tools/README.md) without changing the current checkout.

```sh
git show preservation-research:BUILDS.md
git ls-tree --name-only preservation-research:analysis
```

Private game files, SDKs and compiler installations were never part of that snapshot.
