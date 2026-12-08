# Source overlays

The patches here adapt [Wemino’s Alice1-decomp at `9266dea`](https://github.com/Wemino/Alice1-decomp/tree/9266deaeffdd553f525b863ee0f1ca5936e5c6d0/src). Following [Crimson’s adapter](https://github.com/banteg/crimson/blob/b0496eccd643e7504565fbaa348aae32ea15e5f7/crimson-core/adapter.py), put edits to specific code in named unified diffs. Keep generated code, input-derived values and repeated mechanical rules with checked counts in Python. Work on disposable copies. The upstream checkout stays untouched.

## Which patches run

| Target | Order |
| --- | --- |
| Native port | [Stage](../tools/stage_port.py) the pinned sources with LF endings, extract `audio_policy.inc`, apply [port](port), redirect the CRT random calls and generate the core GL bindings. |
| Automation | Start from that port and apply [automation](automation) last. A regular build omits these hooks. |
| Movement probe | Apply [movement](movement) to the 2000 copy only. Check the resulting [SHA-256](../tools/probe_pmove.py). |
| VC9 comparison | Apply [renderer](match/renderer) for individual objects. The full survey also applies [vc9](match/vc9). |
| VC6 comparison | [Specialize containers and map string calls](../tools/match_overlays.py) using the pinned source lines. Apply [vc6](match/vc6) with disc event order, then [XInput](match/vc6-xinput.patch) if the SDK is present. |
| Demo comparison | Switch from disc to [demo events](match/demo-events.patch) when needed. Apply [demo interfaces](match/demo-interfaces.patch) around each demo compilation and restore the original headers on exit. |

The [survey](../tools/survey.py) derives the player build date from each reference DLL. Neither compiler comparison contributes patches to the native game.

## Editing a patch

[The loader](../tools/overlays.py) reads each directory in filename order. Paths are relative to the staged source root. Each hunk’s context and removed lines must match exactly once, as complete lines, after earlier hunks for that file. Line numbers are descriptive. A missing or ambiguous match identifies the patch, hunk line and affected file. The loader validates the whole group before writing changes. CMake tracks additions, edits and removals in the active native patch directories.

Start with the file as it looks immediately before the patch you’re editing. Use a short rationale followed by one or more unified diffs. For example, with two scratch copies of `renderer/tr_draw.c`, run

```sh
diff -u -L a/renderer/tr_draw.c -L b/renderer/tr_draw.c before.c after.c
```

Exit status 1 means the files differ. Keep the `--- a/…` and `+++ b/…` headers, LF endings, tabs and blank context lines. Increase context if necessary. The loader supports edits to existing files with the same path. It rejects context-free insertions, renames and Git metadata. Keep [source provenance](../PRIOR_ART.md#what-to-take-from-existing-work) in scope when sharing patches.

## Checking the migration

We compared every relative path and every file byte between `68934f3` and `a750d30` in fresh staging directories. All 3,540 files across 10 distinct trees matched. The port and automation trees each contained 383 files, including `projects.cmake` and `audio_policy.inc`. The movement probe contained six. The renderer and VC9 trees each contained 396. The VC6 comparisons covered disc, temporary demo interfaces, restored headers, demo-only and combined runs, and the demo without SDK or generated loading headers.

To repeat the native comparison from the repository root after `just setup`, run

```sh
(
    set -eu
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    for rev in 68934f3 a750d30; do
        mkdir "$tmp/$rev"
        git archive "$rev" tools decomp | tar -x -C "$tmp/$rev"
        if [ "$rev" = a750d30 ]; then
            git archive "$rev" overlays | tar -x -C "$tmp/$rev"
        fi
        tools="$tmp/$rev/tools"
        uv run --frozen python "$tools/stage_native.py" .local/upstream "$tmp/$rev/movement"
        uv run --frozen python "$tools/stage_port.py" --source .local/upstream "$tmp/$rev/port"
        uv run --frozen python "$tools/stage_port.py" --source .local/upstream --automation "$tmp/$rev/automation"
    done
    for tree in movement port automation; do
        diff -qr "$tmp/68934f3/$tree" "$tmp/a750d30/$tree"
    done
)
```

For ongoing changes, `just test` parses all patches and exercises the movement probe. Run `just port` and `just automation` for the native builds. On a provisioned checkout, `just match` recompiles the comparison profiles and checks the reference tables.
