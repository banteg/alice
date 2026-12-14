# Progress ledger

Run `just dashboard` and open <http://127.0.0.1:4186/>. The server reads the ledger from the working tree and recent commits from Git. It binds only to loopback. It serves only the dashboard, status and selected local PNG captures. Source, game archives and executables stay private.

`status.json` is the versioned snapshot. Every milestone is an array of stable ID, label, state, observation or exit criterion, and a reproducible check. States are `queued`, `active`, `partial`, `blocked`, or `verified`. Only a verified row counts as passed. A verified row must include a command. Record limitations separately. Milestones vary in size, so the count is not an overall completion percentage. Measurements are value, label, scope triples. Update these entries with evidence in the commit that changes the result. Git history records when each observation changed.

`uv run tools/dashboard.py --check` validates the snapshot without starting a server.

## Reading the charts

`just scope` reconciles compiled objects with all three project manifests in `analysis/units.tsv`, groups pre-link code comparisons from `analysis/renderer.tsv`, and compares both retail BSP inventories to `scope.json`. Run `uv run tools/scope.py --write` after reviewing any intended inventory change. The three targets share some source files. Each project entry counts once, including each project's own copy of a shared unit.

The level grid reads `loaded` from the ledger. Only record a map after the native server and client enter the map with a live player. Selecting a cell highlights the same map in both editions. These are startup observations. Full playthroughs, transitions, cinematics and save restoration require separate checks.

Select a map square to view its latest local framebuffer capture. The year buttons switch media. Click the frame to enlarge it. The PNGs stay under `build/evidence` and are never checked in. The captures are independent runs with different timing and do not establish pixel equality.

The [first complete sweep](launches.tsv) records the final active snapshot from all 72 fresh processes running build `2bf49c8`. Reproduce the procedure with `just village --all` and add `--record` to refresh the grid. Each log includes the map, entity count, server time in milliseconds, health, player origin and view angles. Only the startup state was sampled. Entity allocation and script timing may vary between runs.

## Save coverage

The **Restore** grid is independent of startup. Run `just checkpoints` for all levels, or `just checkpoints hedge2 --edition disc-2000` for one case. Each test starts a map, presses F4 at frame 80, checks the archive, server header and thumbnail, and relaunches the executable with that slot. It requires active snapshots, a live player, advancing time beyond the first run, a frame and an offline mix. The result records the two server times in milliseconds and the final restored state. Script equivalence and a complete playthrough need separate evidence.

Set `restore.live` to true to read successful rows as the run writes `build/<run>/results.tsv`. Pass the same directory as `--out` to the runner. A blank cell has no passing observation for this run. Inspect the log for failures. After reviewing the results, copy the table to `progress/checkpoints.tsv`, set `restore.live` to false and identify the tested revision and instrumentation in `restore.build`. The checked table then works without local media. Frame previews still come from the named build directory.

The capture selector also lists named gameplay scenes from `build/sessions/<edition>`. Reproduce them with `just session`. The server rejects paths outside the named captures, including symlinks.

The [first complete restore sweep](checkpoints.tsv) used `32b2637` on Apple silicon with Clang 22 and AddressSanitizer. All 144 save and restore processes exited cleanly. The preceding run on `bb82107` failed on both copies of `hedge2`. Each reached `planes[-1]` in `CM_EdgePlaneNum` before the original code discarded a cell with two degenerate triangles. The repair moves that rejection ahead of edge construction. Cells with one valid triangle retain the original fallback.

## Campaign coverage

The campaign checks run independently of these sweeps. Select **Arrival in Pandemonium** or **After the automatic save** in the capture menu for the two sides of the first transition. Run `just session --scene campaign` to regenerate both sets of local frames.

Both easy and nightmare [recordings](../tools/README.md#recordings) establish the same [39 visits](../tests/port/campaign.tsv). The assisted probe dispatches exit effects and map commands, checks all 38 handoffs against those visits, and reopens each transition save. It bypasses each level's objectives.

The separate live runs use keyboard and mouse events. Medium covers three exits to `fortress2`. Easy crosses all 38 exits, clears both Queen encounters, plays the ending and leaves the credits for the main menu. The 40 easy saves include the first village checkpoint and the second Queen's arena. Run `just campaign --restore` for both checks on both editions. See [campaign verification](../DEVELOPING.md#campaign-verification) for the commands and limits.
