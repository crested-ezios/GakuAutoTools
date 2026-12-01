# GakuAutoTools

## Repository & Branch Model

- Single-branch `main` repository at `git-work/GakuAutoTools`.
- Commit validated local checkpoints directly on `main`; do not push to remote repositories unless explicitly authorized.

## Build & Verification

- **Native DLL & tests**: Use `build.ps1` (`-Target Runtime|Tests|All`) for local MSVC/MSBuild builds (`GakuAutoTools.vcxproj`) and native verification (`tests/run_tests.ps1`, which checks `GakuPlugin_Query` / `GakuPlugin_QueryMetadata` exports and compiles/runs `test_gaku_autotools.cpp`).
- **Python unit tests**: Run `python -m unittest discover -s python -p "test_*.py" -v` (pure Python 3.10+ stdlib).
- **Contract header parity**: Run `powershell -NoProfile -ExecutionPolicy Bypass -File tools\check_contract_headers.ps1` to verify SHA256 parity of vendored `include/` headers against sibling `GakuLoader-API`/`GakuLoader`, `GakuMotion`, and `ScreenshotManager` checkouts.
- **Flow runner**: Use `python python/flow_runner.py` (`list`, `run <flow>`) for declarative `.flow.json` workflows under `flows/`.

## Architecture, Safety & Skills

- **Loopback HTTP**: The in-process server (`src/HttpServer.hpp`, `python/client.py`) binds strictly to `127.0.0.1:17170` and supports optional `X-Gaku-Token` authentication.
- **MCP server**: `python/gaku_mcp_server.py` is the zero-dependency stdio MCP server exposing built-in UI/capture/flow tools and dynamic `gakuautotools.registry/v1` plugin tools.
- **Danger-keyword guard**: `DANGER_KEYWORDS` and `DANGER_PATTERNS` (`match_danger_label` in `python/client.py`) block destructive/irreversible actions (purchases, cache clears, account resets, retire/abandon) in `tap_text` and `flow_runner.py` unless explicitly overridden.
- **Workspace skills sync**: Keep `skills/` (`gakumas-title-to-home`, `gakumas-dance-room-repro`) synchronized with workspace `.agents/skills/` whenever skill instructions or helper scripts change.

## Hygiene & Boundaries

- Keep all `.ps1` scripts strictly ASCII-only (Windows PowerShell 5.1 ANSI parsing).
- Store local handoff/planning notes under `DevAgents/handoffs/` (gitignored via `DevAgents/`).
- Do not auto-deploy (`-Deploy`), launch/control a live game, or push to remote repositories unless the current task explicitly authorizes it.
