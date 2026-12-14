# Source overlays

The patches here adapt [Wemino’s Alice1-decomp at `9266dea`](https://github.com/Wemino/Alice1-decomp/tree/9266deaeffdd553f525b863ee0f1ca5936e5c6d0/src). Following [Crimson’s adapter](https://github.com/banteg/crimson/blob/b0496eccd643e7504565fbaa348aae32ea15e5f7/crimson-core/adapter.py), put edits to specific code in named unified diffs. Keep generated code, input-derived values and repeated mechanical rules with checked counts in Python. Work on disposable copies. The upstream checkout stays untouched.

## Which patches run

| Target | Order |
| --- | --- |
| Native port | [Stage](../tools/stage_port.py) the pinned sources with LF endings, extract `audio_policy.inc`, apply [port](port), redirect the CRT random calls and generate the core GL bindings. |
| Automation | Start from that port and apply [automation](automation) last. A regular build omits these hooks. |

## Editing a patch

[The loader](../tools/overlays.py) reads each directory in filename order. Paths are relative to the staged source root. Each hunk’s context and removed lines must match exactly once, as complete lines, after earlier hunks for that file. Line numbers are descriptive. A missing or ambiguous match identifies the patch, hunk line and affected file. The loader validates the whole group before writing changes. CMake tracks additions, edits and removals in the active native patch directories.

Start with the file as it looks immediately before the patch you’re editing. Use a short rationale followed by one or more unified diffs. For example, with two scratch copies of `renderer/tr_draw.c`, run

```sh
diff -u -L a/renderer/tr_draw.c -L b/renderer/tr_draw.c before.c after.c
```

Exit status 1 means the files differ. Keep the `--- a/…` and `+++ b/…` headers, LF endings, tabs and blank context lines. Increase context if necessary. The loader supports edits to existing files with the same path. It rejects context-free insertions, renames and Git metadata. Keep [source provenance](../PROVENANCE.md) in scope when sharing patches.
