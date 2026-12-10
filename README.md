<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/GakuAutoTools-logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/GakuAutoTools-logo-light.svg">
    <img src="assets/GakuAutoTools-logo-light.svg" width="460" alt="GakuAutoTools — MCP automation for Gakumas">
  </picture>
</p>

<p align="center"><b>AI agents automate Gakuen Idolmaster behind your windows. Your mouse and focus stay yours.</b></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-513BDF" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-513BDF" alt="Windows 10 and 11">
  <img src="https://img.shields.io/badge/MCP-server-513BDF" alt="MCP server">
  <img src="https://img.shields.io/badge/Python-3.10%2B%20stdlib-513BDF" alt="Python 3.10+ stdlib">
</p>

<p align="center"><b>English</b> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.ja.md">日本語</a></p>

GakuAutoTools lets Antigravity, Claude, Codex, Cursor, or any MCP client inspect UI text, tap buttons, run declarative flows, and capture reproducible 3D/2D evidence inside *Gakuen Idolmaster* (`gakumas.exe`) running behind your active windows — without stealing your physical cursor, moving your window, or fighting `GakuLocalify` hooks.

## Why GakuAutoTools

- **Your cursor and foreground window stay untouched**: `VirtualInput` isolates `GetCursorPos` / `GetKeyState` / `GetAsyncKeyState` spoofing to the Unity window thread and posts client messages directly.
- **Zero-touch cold boot to completed task**: Pair `gaku_launch_game` with an optional third-party DMM-bypass launcher (from [Gaku-Mod-Tools/Mod-Directory](https://github.com/Gaku-Mod-Tools/Mod-Directory)) so an agent handles launch, login/promo modals, flow execution, evidence export, and graceful exit in one unattended pass — with optional `keep_bottom` (Unity window, console, and F1 panel stay at `HWND_BOTTOM` without focus steal), `mute` (per-process WASAPI mute), and reliable taskbar registration.
- **Reads real Unity UI trees, not blind full-screen images**: `Il2CppUiProbe` traverses active `Canvas` hierarchies on demand (`TMP_Text` / `Text` / `Selectable`) and defaults to compact deduped output, avoiding `GakuLocalify` text setter hook conflicts.
- **Captures background frames without base64 bloat**: `/frame.raw` serves raw binary BGR24 frames (delegating to `ScreenshotManager` when loaded, or lazy-hooking D3D12 `Present` otherwise); MCP capture tools return file paths or numeric pixel diffs only.
- **Built-in F1 Desktop UI status panel**: Inside `GakuLoader`'s F1 panel, GakuAutoTools renders a lightweight Dear ImGui dashboard showing the vector icon, version, HTTP server status, subsystem readiness, live agent activity/recent requests, and an `Input Guard` toggle.
- **Decoupled registry & zero-dep Python**: `GakuAutoTools.dll` has zero compile-time dependency on `GakuMotion`, `ScreenshotManager`, or `VideoExporter`. Python tools (`client.py`, `gaku_mcp_server.py`, `doctor.py`, `repro_bundle.py`, `flow_runner.py`) run purely on Python 3.10+ stdlib.

## Quick start

Deploy `GakuAutoTools.dll` to `<game>/GakuLoader/plugins/` (or build from source via `build.ps1`), then register the stdio MCP server in your client ([mcp_config.example.json](mcp_config.example.json)):

```json
{
  "mcpServers": {
    "gaku-autotools": {
      "command": "python",
      "args": ["<path-to-GakuAutoTools>/python/gaku_mcp_server.py"]
    }
  }
}
```

| Client | Where |
|---|---|
| Antigravity | `~/.gemini/config/mcp_config.json` |
| Claude Code | `claude mcp add gaku-autotools -- python <path-to-GakuAutoTools>/python/gaku_mcp_server.py` |
| Cursor | `~/.cursor/mcp.json` |
| Codex | `codex mcp add gaku-autotools -- python <path-to-GakuAutoTools>/python/gaku_mcp_server.py` |

See [docs/setup.md](docs/setup.md) for MSBuild source builds, `-Deploy` flags, environment variables, starter workspace `skills/`, and `hiro-gakumas-hero` (`HIRO_DEVICE=gaku`) integration.

You can also ask your AI agent to configure it directly:

```text
Set up GakuAutoTools (https://github.com/crested-ezios/GakuAutoTools) in my MCP settings:
clone or locate the repo, verify Python 3.10+ and run `python python/doctor.py`,
then register a stdio MCP server named "gaku-autotools" with command "python"
and args ["<repo-path>/python/gaku_mcp_server.py"]. Tell me once configured.
```

Run `python python/doctor.py` anytime to verify paths, DLL hash, `gakuloader.ini`, live `/status`, registered plugins, and `gakuloader.log`.

## Closed-loop automation: from game off to task done

When combined with an optional third-party launcher indexed in [Gaku-Mod-Tools/Mod-Directory](https://github.com/Gaku-Mod-Tools/Mod-Directory) — such as [`Gakumas_Launcher`](https://github.com/a4nqi3n/Gakumas_Launcher) or [`gakumas-launcher`](https://github.com/i0rph/gakumas-launcher) — GakuAutoTools turns an offline PC into a complete, hands-off execution loop:

```text
[1. Cold Launch] ──▶ [2. Title → Clean Home] ──▶ [3. Execute Goal / Flow] ──▶ [4. Evidence & Clean Exit]
gaku_launch_game      title_to_home flow         home_to_dance_room /          repro_bundle / PNG diff /
(cleans Screenmanager (TAP TO START, download    gaku_call("motion.*") /       gaku_stop_game (WM_CLOSE)
 & polls /health)      confirm, promo banners)   diag.* / hiro device
```

With one natural-language prompt while the game is closed:

```text
Launch the game, enter the 3-person Dance Practice Room, collect a repro_bundle with frame diff and 3D shot, then close the game cleanly.
```

Your agent runs `gaku_launch_game` → `gaku_flow_run("title_to_home")` → `gaku_flow_run("home_to_dance_room", {"run_repro": true})` → `gaku_stop_game` without asking you to open DMM Game Player, click login popups, or give up your mouse.

> **Decoupled by design**: GakuAutoTools neither bundles nor modifies third-party launcher binaries or account credentials. Point `GAKU_LAUNCHER_PATH` (or `gaku_launch_game(target_path=...)`) to your own launcher/shortcut, or launch the game yourself via DMM before connecting; see [docs/setup.md](docs/setup.md#optional-cold-boot-launchers-mod-directory).

## How it compares

| | GakuAutoTools | Generic computer use | Win32 / OCR scripts |
|---|:-:|:-:|:-:|
| Keeps your mouse & focus free | ✅ Unity-thread isolated input | ❌ Moves pointer / steals focus | ⚠️ Often moves window or fails when occluded |
| Works behind other windows | ✅ Direct client messages + DXGI `Present` | ❌ Needs visible foreground | ⚠️ `BitBlt` / `PrintWindow` breaks when covered |
| Reads exact Unity text & node paths | ✅ `Il2CppUiProbe` (compact mode) | ❌ Full-screen screenshots | ⚠️ OCR guesses labels |
| Integrates `GakuMotion` / `Screenshot` / `Video` | ✅ Dynamic `gakuautotools.registry/v1` | ❌ UI clicks only | ❌ UI clicks only |

## Usage

```console
$ python python/doctor.py --json
$ python python/flow_runner.py list
$ python python/flow_runner.py run title_to_home
$ python python/flow_runner.py run home_to_dance_room --param run_repro=true
$ python python/repro_bundle.py --name btw_t69 --motion "Beyond the way" --time 69.25 --slot 0
```

| Tool / CLI | What it does |
|---|---|
| `gaku_ui_snapshot` / `probe_m0.py ui` | Compact text/button UI tree with client coordinates and optional Unity hierarchy paths |
| `gaku_tap_text` / `gaku_wait_for` | Semantic tapping (exact/unique/offset/post-verify) and event-driven waits (`scene`, `topScreen`, `motion_ready`) |
| `gaku_capture_window` / `gaku_capture_diff` | Full-window PNG export + zero-image numeric pixel diffing with `frameSource` & `unityFrame` provenance |
| `gaku_trace` / `gaku_flow_run` / `gaku_flow_export` | Record mutating actions, resolve raw `tap(x,y)` via snapshots, export de-brittled `.flow.json` / `SKILL.md` |
| `doctor.py` / `repro_bundle.py` | Standalone installation check and shareable Motion evidence bundles (`evidence.json`, `SUMMARY.md`, frames, diagnostics) |
| `gaku_tools` / `gaku_call` / `gaku_<plugin>_*` | Auto-mapped tools from `GakuMotion`, `ScreenshotManager`, and `VideoExporter` (`notifications/tools/list_changed`) |

Full MCP schemas, HTTP endpoints, and flow DSL syntax are documented in [docs/tools.md](docs/tools.md) and [docs/flows.md](docs/flows.md).

## Under your control

- **Localhost only + optional token**: The plugin binds strictly to `127.0.0.1` (default port `17170`) and supports `X-Gaku-Token`.
- **Destructive action guard**: `tap_text` and `flow_runner` block irreversible labels (`ジュエル`, `購入`, `課金`, `リタイア`, `放弃`, `清除全部缓存`, `删除本地数据`, `データ削除`, etc.) unless `allow_danger=True` is passed explicitly.
- **Timeout-safe main-thread queue**: `MainThread.hpp` uses atomic CAS cancellation and `std::shared_ptr` contexts so timed-out requests never dangle or execute stale work later.
- **Graceful shutdown + display cleanup**: `stop_game` attempts graceful `WM_CLOSE` / `QuitGuard` shutdown before `/F` fallback, and `launch_game` clears corrupted Unity `Screenmanager` landscape registry dimensions.
- **Separate from player packs**: End-user All-in-One bundles keep `GakuAutoTools.dll` excluded; creators and testers opt in individually.

## Plugin capabilities & boundaries

| Loaded plugins | Input & UI probe | Background capture (`/frame.raw`) | Dynamic plugin tools (`gakuautotools.registry/v1`) |
|---|:-:|:-:|:-:|
| `GakuAutoTools` only | ✅ | ✅ Lazy D3D12 `Present` | Base `base.*` tools only |
| + `ScreenshotManager` | ✅ | ✅ `GakuAutoToolsFrameProviderV1` | ✅ Offscreen capture & capability tools (e.g. `screenshot.*`) |
| + `GakuMotion` | ✅ | ✅ | ✅ Motion, stage, formation, camera & diagnostic tools (e.g. `motion.*`, `diag.*`) |
| + `VideoExporter` | ✅ | ✅ | ✅ Video recording & export tools (e.g. `video.*`) |

By design, GakuAutoTools stays decoupled from external plugins: each plugin registers its own tools and JSON schemas via `gakuautotools.registry/v1` and maintains its own MCP tool manual and runtime boundaries. Inspect live tools anytime with `gaku_tools` (or `GET /tools`), and consult each plugin's repository docs (such as `GakuMotion/docs/MCP_TOOLS.md`) for plugin-specific parameters and constraints.

## Troubleshooting

Run `python python/doctor.py` first — it never taps any UI and checks paths, `GakuAutoTools.dll` SHA-256, `gakuloader.ini`, HTTP `/tools`, and `gakuloader.log`.

- **Cannot reach `127.0.0.1:17170`**: Ensure `gakumas.exe` is running with `GakuLoader` (`version.dll`) and `GakuAutoTools.dll = true` in `gakuloader.ini`.
- **HTTP `503` waiting for Unity main thread**: Occurs briefly during heavy asset/scene loading; `wait_for` and `ui_snapshot` retry safely while timed-out native tasks are atomically cancelled.
- **Running `hiro-gakumas-hero` (`HIRO_DEVICE=gaku`)**: Disable `GakuLocalify.dll` in `gakuloader.ini` (or `probe_m0.py profile hiro`) so Japanese UI text stays intact.

See [docs/setup.md](docs/setup.md#6-verification--troubleshooting) for details.

## License

[MIT License](LICENSE). Third-party interface notices are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
