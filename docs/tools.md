# MCP Tools & Local HTTP Reference

[← Back to README](../README.md) | **English** | [简体中文](tools.zh-CN.md) | [日本語](tools.ja.md)

## 1. Static MCP Tools (`python/gaku_mcp_server.py`)

| Tool | Key Arguments | Behavior |
|---|---|---|
| `gaku_launch_game` | `target_path?`, `wait_s=60`, `profile?`, `ini_path?`, `cleanup_registry=true`, `keep_bottom?`, `mute?` | Switches `gakuloader.ini` (`debug` / `hiro`), optionally cleans landscape `Screenmanager` registry residue, launches game (optionally at `HWND_BOTTOM` without focus steal and muted via WASAPI), waits for `/health` |
| `gaku_stop_game` | `wait_s=10`, `force=false`, `force_fallback=true`, `cleanup_registry=true`, `process_name="gakumas.exe"` | Attempts graceful exit first (`WM_CLOSE` / `QuitGuard`), optionally falls back to `taskkill /F` when `force_fallback=true`, optionally cleans Unity `Screenmanager` residue, waits offline |
| `gaku_status` | `{}` | Queries `/status` (`runtimeReady`, `windowFound`, `clientWidth/Height`, `frameProvider`, `presentCapture`, resolved paths) |
| `gaku_game_state` | `{}` | Reads the native scene, mode, Live playback state, master timeline time, and actors |
| `gaku_ui_snapshot` | `filter=""`, `include_buttons=false`, `compact=true`, `limit=80`, `include_paths=false`, `include_rect=false`, `include_offscreen=false`, `timeout_ms?` | Reads active visible `Canvas` texts and `Selectable` controls; compact mode dedupes and shrinks paths |
| `gaku_tap` | `x`, `y`, `hold_ms=60`, `activate=false`, `wait_ms=0` | Sends in-process virtual cursor tap at client coordinates `(x, y)` |
| `gaku_tap_text` | `text`, `exact=false`, `index=0`, `offset_x=0`, `offset_y=0`, `hold_ms=60`, `activate=false`, `wait_ms=0`, `allow_danger=false`, `require_unique=false`, `expected_scene=""`, `expected_top_screen=""`, `verify_after_ms=0`, `verify_text_gone=false`, `verify_scene_change=false` | Locates UI element by text, prefers exact match over partial match, enforces danger-label guard, taps (+ offset), and optionally verifies post-tap UI/scene transition |
| `gaku_wait_for` | `active_scene=""`, `top_screen=""`, `ui_text=""`, `live_state?`, `motion_ready?`, `actor_ready?`, `physics_ready?`, `delta_ticks=0`, `timeout_s=15`, `poll_ms=400` | Polls until scene, `topScreen`, text, native Live state, `GakuMotion`, actor, physics, or tick progress satisfies conditions |
| `gaku_swipe` | `x1`, `y1`, `x2`, `y2`, `duration_ms=300`, `hold_ms=0`, `fps=60`, `activate=false` | Virtual cursor swipe with endpoint `hold_ms` to suppress scroll inertia |
| `gaku_set_input_guard` | `enabled` | Suppresses physical `VK_LBUTTON` polling on Unity's thread during automated sessions |
| `gaku_set_window_guard` | `keep_bottom?`, `send_to_bottom=false`, `focus=false`, `ensure_taskbar=false`, `target="game"` | Controls no-focus `HWND_BOTTOM` guard for Unity/console/F1 panel, sinks windows, focuses a target window, or refreshes taskbar registration |
| `gaku_set_mute` | `muted` | Mutes or unmutes all WASAPI audio sessions belonging to `gakumas.exe` and its child processes |
| `gaku_fit_window` | `width?`, `height?` | Fits Unity client area cleanly to 9:16 work area (or resizes explicitly) |
| `gaku_capture_window` | `output_dir?`, `name?`, `method="auto"` (`auto\|present\|maafw\|gdi`) | Saves full 2D+3D PNG to disk and returns file path, dimensions, `frameSource`, and `unityFrame` |
| `gaku_capture_diff` | `delay_ms=1000`, `threshold=10`, `method="auto"`, `rois?`, `save_images=false`, `output_dir?`, `name_prefix="diff"`, `require_same_source=false`, `include_motion_context=false` | Captures two frames and returns numeric `meanAbsDiff` / `maxAbsDiff` / `gtThresholdPct` + frame provenance metadata |
| `gaku_doctor` | `game_root?`, `ini_path?`, `log_path?` | Runs pure-stdlib environment, `gakuloader.ini`, DLL hash, `/tools`, and `gakuloader.log` checks |
| `gaku_repro_bundle` | `output_dir?`, `name?`, `motion_key?`, `time_seconds?`, `slot_index?`, `pause=true`, `delay_ms=500`, `threshold=10`, `method="present"`, `rois?`, `capture_3d=true`, `include_face=true`, `include_burst=true`, `note?`, `settle_ms=400` | Collects synchronized Motion/Physics/Face/Burst diagnostics, paired window PNGs, optional 3D screenshot, `evidence.json`, `SUMMARY.md`, and `replayCommand` |
| `gaku_log_tail` | `lines=40`, `pattern=""`, `log_path?` | Reads tail lines of `gakuloader.log` with optional regex/substring filter |
| `gaku_tools` | `owner?` | Lists all native & plugin-registered tools from `/tools` |
| `gaku_call` | `name`, `arguments?` | Invokes any registry tool directly by registry name |
| `gaku_trace` | `action` (`status\|start\|stop\|recent\|clear`), `session_name="trace"`, `output_path?`, `capture_snapshots=true`, `clear_buffer=false`, `limit=40`, `include_errors=true` | Manages Action Trace recording & JSONL persistence |
| `gaku_flow_list` | `{}` | Lists discoverable `*.flow.json` workflows |
| `gaku_flow_run` | `flow`, `params?`, `capture_on_fail=true`, `dry_run=false` | Executes or dry-runs a declarative Flow with modal guards and failure snapshots |
| `gaku_flow_export` | `name`, `description=""`, `limit=60`, `trace_path?`, `output_flow_path?`, `export_skill=false`, `skill_root_dir?`, `include_errors=false` | Exports recorded Action Trace into a de-brittled `.flow.json` and optional Antigravity Skill |

---

## 2. Dynamic Plugin Tools (`gakuautotools.registry/v1`)

Plugins call `GakuAutoToolsRegistryV1::registerTool` (`include/GakuAutoToolsRegistry.h`). `gaku_mcp_server.py` automatically exposes each non-`base.*` tool as `gaku_<sanitized_name>` (plus alias `screenshot.capture_3d` → `gaku_screenshot_3d`) and emits `notifications/tools/list_changed` whenever plugins load or unload.

Because GakuAutoTools acts as a plugin-agnostic host registry, **GakuAutoTools does not maintain manuals or constraint docs for external plugins' dynamic tools**. Each plugin owns and documents its own registered tools, parameter semantics, and runtime boundaries (for example, `GakuMotion` maintains `docs/MCP_TOOLS.md` and `docs/CONTROL_API_V1.md` in its own repository); at runtime, call `gaku_tools` (or `GET /tools`) to inspect live tool names, descriptions, and `inputSchema` definitions.

Default safety rule in `python/client.py`: `DANGER_KEYWORDS` blocks `tap_text` and `tap_node` calls matching `ジュエル`, `購入`, `課金`, `有償`, `宝石`, `破棄`, `リタイア`, `放弃`, `重置`, `清除缓存`, `清除全部缓存`, `删除本地数据`, and `データ削除` unless `allow_danger=True`.

---

## 3. Native HTTP Endpoints (`127.0.0.1:17170`)

Optional header `X-Gaku-Token` is checked on all routes when a non-empty token is configured.

- `GET /health` — Lightweight online/window/runtime readiness check (`ticks`, `clientWidth`, `clientHeight`)
- `GET /status` — Extended runtime status (`toolCount`, `frameProvider`, `presentCapture`)
- `GET /game/state` — Native scene and Live snapshot on the Unity main thread
- `GET /tools` — JSON list of registered tools (`owner`, `name`, `description`, `inputSchema`, `executionThread`)
- `POST /call` — Body `{"name": "...", "arguments": {...}}`; dispatches on `AnyThread` or Unity main thread (`main`)
- `GET /ui/snapshot` — Query `filter`, `includeButtons` (`0|1`), `timeoutMs` (`500..10000`)
- `POST /input/tap` — Body `{"x": int, "y": int, "holdMs": int, "activate": bool}`
- `POST /input/swipe` — Body `{"x1": int, "y1": int, "x2": int, "y2": int, "durationMs": int, "holdMs": int, "fps": int, "activate": bool}`
- `POST /input/guard` — Body `{"enabled": bool}`
- `POST /window/guard` — Body `{"keepBottom"?: bool, "sendToBottom"?: bool, "focus"?: bool, "ensureTaskbar"?: bool, "target"?: "game|panel|console"}`
- `POST /audio/mute` — Body `{"muted": bool}`
- `POST /window/fit` / `POST /window/resize` — 9:16 fit or explicit `{"width": int, "height": int}`
- `GET /frame.raw` (legacy alias `GET /frame/bgr`) — Query `width`, `height`; returns raw BGR24 bytes with `X-Frame-Width`, `X-Frame-Height`, `X-Frame-Format: bgr24`, `X-Unity-Frame`, and `X-Frame-Source` (`present` or provider name such as `screenshotmanager`)

### Native game state

`activeScene` is Unity's active scene name. `mode` is `live` or `panorama_live` when a native Live component is present. In other scenes `mode` uses the top screen's runtime class when available.

`live.state` can be `inactive`, `not_started`, `playing`, `paused`, `ended`, or `unknown`. Campus playback state can differ from `live.directorState`, which is the Unity director's raw `PlayState`. `live.timelineSeconds` and `live.durationSeconds` come from the master director. Missing observations are represented by `null`. If several Live controllers cannot be disambiguated, the state is `unknown` and timeline values are `null`.

`actorSource` is `liveBinder` for the bound Live cast or `runtimeRegistry` for the game's wider actor registry. `actors` contains controller names, Unity instance IDs, actor indices, character IDs, and active flags where available. Treat instance IDs as valid for the current actor lifetime. A known empty list is `[]` and an unavailable list is `null`.

Use `gaku_wait_for` with `live_state` to wait for a native state such as `playing` or `ended`. These reads do not move the cursor, request foreground activation, or change Live playback.
