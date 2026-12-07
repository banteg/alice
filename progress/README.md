# Progress ledger

Run `just dashboard` and open <http://127.0.0.1:4186/>. The server reads the ledger from the working tree and recent commits from Git. It binds only to loopback. It serves only the dashboard, status and local PNG captures of verified maps. Source, game archives and executables stay private.

`status.json` is the versioned snapshot. Every milestone is an array of stable ID, label, state, observation or exit criterion, and a reproducible check. States are `queued`, `active`, `partial`, `blocked`, or `verified`. Only a verified row counts as passed. A verified row must include a command. Record limitations separately. Milestones vary in size, so the count is not an overall completion percentage. Measurements are value, label, scope triples. Update these entries with evidence in the commit that changes the result. Git history records when each observation changed.

`uv run tools/dashboard.py --check` validates the snapshot without starting a server.

## Reading the charts

`just scope` reconciles compiled objects with all three project manifests in `analysis/units.tsv`, groups pre-link code comparisons from `analysis/renderer.tsv`, and compares both retail BSP inventories to `scope.json`. Run `uv run tools/scope.py --write` after reviewing any intended inventory change. The three targets share some source files. Each project entry counts once, including each project's own copy of a shared unit.

The level grid reads `loaded` from the ledger. Only record a map after the native server and client enter the map with a live player. Selecting a cell highlights the same map in both editions. These are startup observations. Full playthroughs, transitions, cinematics and save restoration require separate checks.

Select a map square to view its latest local framebuffer capture. The year buttons switch media. Click the frame to enlarge it. The PNGs stay under `build/evidence` and are never checked in. The captures are independent runs with different timing and do not establish pixel equality.

The [first complete sweep](launches.tsv) records the final active snapshot from all 72 fresh processes running build `2bf49c8`. Reproduce the procedure with `just village --all` and add `--record` to refresh the grid. Each log includes the map, entity count, server time in milliseconds, health, player origin and view angles. Only the startup state was sampled. Entity allocation and script timing may vary between runs.
