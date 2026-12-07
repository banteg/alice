# Progress ledger

Run `just dashboard` and open <http://127.0.0.1:4186/>. The server reads the ledger from the working tree and recent commits from Git. It binds only to loopback. No source, binaries or game data are served.

`status.json` is the versioned snapshot. Every milestone is an array of stable ID, label, state, observation or exit criterion, and a reproducible check. States are `queued`, `active`, `partial`, `blocked`, or `verified`. Only a verified row counts as passed. A verified row must include a command. Record limitations separately. Milestones vary in size, so the count is not an overall completion percentage. Measurements are value, label, scope triples. Update these entries with evidence in the commit that changes the result. Git history records when each observation changed.

`uv run tools/dashboard.py --check` validates the snapshot without starting a server.
