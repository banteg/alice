# Progress ledger

Run `just dashboard` and open <http://127.0.0.1:4186/>. The server reads the ledger from the working tree and recent commits from Git. It binds only to loopback. It serves only the dashboard, status and selected local PNG captures. Source, game archives and executables stay private.

[The ledger](status.json) summarizes capabilities and their reproducible checks. Keep the stable ID, label, state, observation and command for each row. Use `queued`, `active`, `partial`, `blocked` or `verified`. Update the relevant row when the evidence changes and record limits separately. The count describes checks of different sizes. Detailed recovery history lives in `git log -p -- progress/status.json`.

Run `uv run --frozen tools/dashboard.py --check` to validate the ledger offline.

## Reading the charts

`just scope` reconciles compiled objects with all three project manifests in `analysis/units.tsv`, groups pre-link code comparisons from `analysis/renderer.tsv`, and compares both retail BSP inventories to `scope.json`. Run `uv run tools/scope.py --write` after reviewing any intended inventory change. The three targets share some source files. Each project entry counts once, including each project's own copy of a shared unit.

The level grid reads `loaded` from the ledger. Only record a map after the native server and client enter the map with a live player. Selecting a cell highlights the same map in both editions. These are startup observations. Full playthroughs, transitions, cinematics and save restoration require separate checks.

Select a map square to view its latest local framebuffer capture. The year buttons switch media. Click the frame to enlarge it. The PNGs stay under `build/evidence` and are never checked in. The captures are independent runs with different timing and do not establish pixel equality.

The [recorded launches](launches.tsv) contain all 72 map and edition pairs from `6a9ac43`. Run `just village --all --record` to update the grid. To generate a new table, run `just map-grid` and then `uv run --frozen tools/map_grid.py --build "$(git rev-parse --short HEAD)" --out build/launches.tsv` on the same clean revision. Review that new file before replacing the ledger table.

## Save coverage

The **Restore** grid is independent of startup. Run `just checkpoints` for all levels, or `just checkpoints hedge2 --edition disc-2000` for one case. Each test starts a map, presses F4 at frame 80, checks the archive, server header and thumbnail, and relaunches the executable with that slot. It requires active snapshots, a live player, advancing time beyond the first run, a frame and an offline mix. The result records the two server times in milliseconds and the final restored state. Script equivalence and a complete playthrough need separate evidence.

Set `restore.live` to true to read successful rows as the run writes `build/<run>/results.tsv`. Pass the same directory as `--out` to the runner. A blank cell has no passing observation for this run. Inspect the log for failures. After reviewing the results, copy the table to `progress/checkpoints.tsv`, set `restore.live` to false and identify the tested revision and instrumentation in `restore.build`. The checked table then works without local media. Frame previews still come from the named build directory.

The capture selector also lists named gameplay scenes from `build/sessions/<edition>`. Reproduce them with `just session`. The server rejects paths outside the named captures, including symlinks.

The [restore table](checkpoints.tsv) first passed on `32b2637` after the hedge2 collision repair. The sanitizer sweep at `6a9ac43` reproduced the same rows.

## Campaign coverage

The [campaign checks](../DEVELOPING.md#campaign-verification) distinguish the route observed in original recordings, live input on two difficulties, signed app replay and the optional assisted exit sweep. Run `just session --scene campaign` to regenerate the **Arrival in Pandemonium** and **After the automatic save** previews.
