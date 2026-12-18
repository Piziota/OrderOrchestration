# CLAUDE.md

@AGENTS.md

## Notes for Claude Code

- Start every session by reading `TASKS.md` and running `cd api && pytest -q` to confirm the baseline is green.
- When asked to "continue", take the first `todo` task in `TASKS.md` whose dependencies are `done`.
- Prefer editing existing files over adding new ones. Keep the repo map in `AGENTS.md` accurate if you add a file.
- Before finishing, run the checks in "Definition of done" in `AGENTS.md` and update `TASKS.md`.
