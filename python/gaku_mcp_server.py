"""Zero-dependency stdio MCP server bridging Antigravity to GakuAutoTools.dll."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from client import (  # noqa: E402
    GakuAutoToolsClient,
    GakuClientError,
    GakuOfflineError,
    compact_ui_snapshot,
    configure_gakuloader_profile,
    discover_game_paths,
    read_log_tail,
)
from doctor import run_doctor  # noqa: E402
from flow_export import export_trace_bundle  # noqa: E402
from flow_runner import discover_flows, run_flow  # noqa: E402
from repro_bundle import collect_repro_bundle  # noqa: E402

DEFAULT_CAPTURE_DIR = Path(
    os.environ.get("GAKU_AUTOTOOLS_CAPTURES", str(HERE.parent / "captures"))
)


def _resolved_paths(client: GakuAutoToolsClient | None = None) -> dict[str, str]:
    return discover_game_paths(client)


_REGISTRY_TO_MCP_ALIASES: dict[str, str] = {
    "screenshot.capture_3d": "gaku_screenshot_3d",
}

_DYNAMIC_TOOL_MAP: dict[str, str] = {}
_LAST_ADVERTISED_DYNAMIC_NAMES: frozenset[str] | None = None
_LAST_KNOWN_ONLINE: bool | None = None


def registry_name_to_mcp_name(reg_name: str) -> str:
    if reg_name in _REGISTRY_TO_MCP_ALIASES:
        return _REGISTRY_TO_MCP_ALIASES[reg_name]
    sanitized = re.sub(r"[^a-zA-Z0-9_-]", "_", reg_name.replace(".", "_"))
    return f"gaku_{sanitized}"


def _static_tool_defs() -> list[dict[str, Any]]:
    return [
        {
            "name": "gaku_launch_game",
            "description": "Optionally switch gakuloader.ini profile ('debug' or 'hiro'), clean stale Screenmanager landscape/corrupt registry residue, and launch the game with optional keep_bottom (no-focus HWND_BOTTOM for game/console/F1 panel) and mute flags.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "target_path": {"type": "string", "description": "Path to shortcut (.lnk) or exe. Optional."},
                    "wait_s": {"type": "number", "default": 60.0},
                    "profile": {"type": "string", "enum": ["debug", "hiro"]},
                    "ini_path": {"type": "string"},
                    "cleanup_registry": {"type": "boolean", "default": True},
                    "keep_bottom": {"type": "boolean", "description": "If true, keep Unity window, debug console, and F1 panel at HWND_BOTTOM without stealing focus."},
                    "mute": {"type": "boolean", "description": "If true, mute all WASAPI audio sessions for the game process and its children."},
                },
            },
        },
        {
            "name": "gaku_stop_game",
            "description": "Stop the running game process (graceful WM_CLOSE/QuitGuard first by default, with optional /F fallback and post-exit Screenmanager registry cleanup).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "wait_s": {"type": "number", "default": 10.0},
                    "force": {"type": "boolean", "default": False},
                    "force_fallback": {"type": "boolean", "default": True},
                    "cleanup_registry": {"type": "boolean", "default": True},
                    "process_name": {"type": "string", "default": "gakumas.exe"},
                },
            },
        },
        {
            "name": "gaku_status",
            "description": "Query GakuAutoTools health, window dimensions, registry status, and GakuLoader config/log paths.",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "gaku_game_state",
            "description": "Read the native scene, mode, Live state, timeline time, and actor list. Runs on Unity's main thread.",
            "inputSchema": {"type": "object", "properties": {}},
            "annotations": {"readOnlyHint": True},
        },
        {
            "name": "gaku_ui_snapshot",
            "description": "Read active visible Unity UI texts/buttons with coordinates. Defaults to compact mode (deduped, on-screen, without verbose paths) to minimize tokens.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "filter": {"type": "string", "default": ""},
                    "include_buttons": {"type": "boolean", "default": False},
                    "compact": {"type": "boolean", "default": True},
                    "limit": {"type": "integer", "default": 80},
                    "include_paths": {"type": "boolean", "default": False},
                    "include_rect": {"type": "boolean", "default": False},
                    "include_offscreen": {"type": "boolean", "default": False},
                    "timeout_ms": {"type": "integer"},
                },
            },
        },
        {
            "name": "gaku_tap",
            "description": "Send an in-process virtual cursor tap at client coordinates (x, y) without moving the game window or stealing the physical cursor.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                    "hold_ms": {"type": "integer", "default": 60},
                    "activate": {"type": "boolean", "default": False},
                    "wait_ms": {"type": "integer", "default": 0, "description": "Optional post-tap settle wait (ms, up to 10000)."},
                },
                "required": ["x", "y"],
            },
        },
        {
            "name": "gaku_tap_text",
            "description": "Find a visible UI element by text and tap its center (+ optional offset, e.g. offset_y=-35 for grid icons), blocking destructive labels and supporting exact/unique/post-tap verification.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "exact": {"type": "boolean", "default": False},
                    "index": {"type": "integer", "default": 0},
                    "offset_x": {"type": "integer", "default": 0},
                    "offset_y": {"type": "integer", "default": 0},
                    "hold_ms": {"type": "integer", "default": 60},
                    "activate": {"type": "boolean", "default": False},
                    "wait_ms": {"type": "integer", "default": 0},
                    "allow_danger": {"type": "boolean", "default": False},
                    "require_unique": {"type": "boolean", "default": False},
                    "expected_scene": {"type": "string", "default": ""},
                    "expected_top_screen": {"type": "string", "default": ""},
                    "verify_after_ms": {"type": "integer", "default": 0},
                    "verify_text_gone": {"type": "boolean", "default": False},
                    "verify_scene_change": {"type": "boolean", "default": False},
                },
                "required": ["text"],
            },
        },
        {
            "name": "gaku_wait_for",
            "description": "Wait for native scene or Live state, topScreen, UI text, readiness, or tick progress.",
            "annotations": {"readOnlyHint": True},
            "inputSchema": {
                "type": "object",
                "properties": {
                    "active_scene": {"type": "string", "default": ""},
                    "top_screen": {"type": "string", "default": ""},
                    "ui_text": {"type": "string", "default": ""},
                    "live_state": {"type": "string", "enum": ["inactive", "not_started", "playing", "paused", "ended"]},
                    "motion_ready": {"type": "boolean"},
                    "actor_ready": {"type": "boolean"},
                    "physics_ready": {"type": "boolean"},
                    "delta_ticks": {"type": "integer", "default": 0},
                    "timeout_s": {"type": "number", "default": 15.0},
                    "poll_ms": {"type": "integer", "default": 400},
                },
            },
        },
        {
            "name": "gaku_swipe",
            "description": "Send an in-process virtual cursor swipe from (x1, y1) to (x2, y2) with optional endpoint hold_ms to eliminate scroll inertia.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "x1": {"type": "integer"},
                    "y1": {"type": "integer"},
                    "x2": {"type": "integer"},
                    "y2": {"type": "integer"},
                    "duration_ms": {"type": "integer", "default": 300},
                    "hold_ms": {"type": "integer", "default": 0},
                    "fps": {"type": "integer", "default": 60},
                    "activate": {"type": "boolean", "default": False},
                },
                "required": ["x1", "y1", "x2", "y2"],
            },
        },
        {
            "name": "gaku_set_input_guard",
            "description": "Enable or disable suppression of physical VK_LBUTTON polling on the Unity thread while automation owns the session.",
            "inputSchema": {
                "type": "object",
                "properties": {"enabled": {"type": "boolean"}},
                "required": ["enabled"],
            },
        },
        {
            "name": "gaku_set_window_guard",
            "description": "Configure no-focus HWND_BOTTOM guard for Unity window, debug console, and F1 panel, push windows to bottom, bring one into focus, or refresh the Windows taskbar entry.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "keep_bottom": {"type": "boolean"},
                    "send_to_bottom": {"type": "boolean", "default": False},
                    "focus": {"type": "boolean", "default": False},
                    "ensure_taskbar": {"type": "boolean", "default": False},
                    "target": {"type": "string", "enum": ["game", "panel", "console"], "default": "game"},
                },
            },
        },
        {
            "name": "gaku_set_mute",
            "description": "Mute or unmute all WASAPI audio sessions belonging to the game process and its children (e.g. WebView2).",
            "inputSchema": {
                "type": "object",
                "properties": {"muted": {"type": "boolean"}},
                "required": ["muted"],
            },
        },
        {
            "name": "gaku_fit_window",
            "description": "Resize the Unity game client area in-process (9:16 work-area fit by default, or explicit width/height).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "width": {"type": "integer"},
                    "height": {"type": "integer"},
                },
            },
        },
        {
            "name": "gaku_capture_window",
            "description": "Capture the full 2D+3D game window to a PNG file on disk and return its path/dimensions (never base64). Name may omit '.png'.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "output_dir": {"type": "string"},
                    "name": {"type": "string", "description": "Optional filename stem or .png filename."},
                    "method": {"type": "string", "enum": ["auto", "present", "maafw", "gdi"], "default": "auto"},
                },
            },
        },
        {
            "name": "gaku_capture_diff",
            "description": "Capture two frames separated by delay_ms and return pure-text full-frame and optional ROI pixel-diff metrics (zero images saved unless save_images=True).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "delay_ms": {"type": "integer", "default": 1000},
                    "threshold": {"type": "integer", "default": 10},
                    "method": {"type": "string", "enum": ["auto", "present", "maafw", "gdi"], "default": "auto"},
                    "rois": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "rect": {
                                    "type": "array",
                                    "items": {"type": "integer"},
                                    "minItems": 4,
                                    "maxItems": 4,
                                },
                            },
                            "required": ["rect"],
                        },
                    },
                    "save_images": {"type": "boolean", "default": False},
                    "output_dir": {"type": "string"},
                    "name_prefix": {"type": "string", "default": "diff"},
                    "require_same_source": {"type": "boolean", "default": False},
                    "include_motion_context": {"type": "boolean", "default": False},
                },
            },
        },
        {
            "name": "gaku_doctor",
            "description": "Run local GakuAutoTools installation, GakuLoader ini/log, HTTP endpoint, and plugin registration diagnostics.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "game_root": {"type": "string"},
                    "ini_path": {"type": "string"},
                    "log_path": {"type": "string"},
                },
            },
        },
        {
            "name": "gaku_repro_bundle",
            "description": "Collect a shareable, reproducible Motion inspection/regression evidence directory (evidence.json, SUMMARY.md, paired frames, optional 3D capture, and diagnostics).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "output_dir": {"type": "string"},
                    "name": {"type": "string"},
                    "motion_key": {"type": "string"},
                    "time_seconds": {"type": "number"},
                    "slot_index": {"type": "integer"},
                    "pause": {"type": "boolean", "default": True},
                    "delay_ms": {"type": "integer", "default": 500},
                    "threshold": {"type": "integer", "default": 10},
                    "method": {"type": "string", "enum": ["auto", "present", "maafw", "gdi"], "default": "present"},
                    "rois": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "rect": {"type": "array", "items": {"type": "integer"}, "minItems": 4, "maxItems": 4},
                            },
                            "required": ["rect"],
                        },
                    },
                    "capture_3d": {"type": "boolean", "default": True},
                    "include_face": {"type": "boolean", "default": True},
                    "include_burst": {"type": "boolean", "default": True},
                    "note": {"type": "string"},
                    "settle_ms": {"type": "integer", "default": 400},
                    "game_root": {"type": "string"},
                    "ini_path": {"type": "string"},
                    "log_path": {"type": "string"},
                },
            },
        },
        {
            "name": "gaku_log_tail",
            "description": "Read the last N lines of GakuLoader's log (default gakuloader.log) with optional substring/regex filter.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "lines": {"type": "integer", "default": 40},
                    "pattern": {"type": "string", "default": ""},
                    "log_path": {"type": "string"},
                },
            },
        },
        {
            "name": "gaku_tools",
            "description": "List all tools currently registered in GakuAutoTools (base.* and loaded plugin tools).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string", "description": "Optional owner plugin ID filter."},
                },
            },
        },
        {
            "name": "gaku_call",
            "description": "Invoke any registered GakuAutoTools tool by its registry name (e.g. 'motion.load', 'screenshot.capture_3d').",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Exact registry tool name."},
                    "arguments": {"type": "object", "description": "JSON arguments object."},
                },
                "required": ["name"],
            },
        },
        {
            "name": "gaku_trace",
            "description": "Manage Action Trace recording (status/start/stop/recent/clear). Starting trace resolves raw tap(x,y) via UI snapshots and logs JSONL.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["status", "start", "stop", "recent", "clear"], "default": "status"},
                    "session_name": {"type": "string", "default": "trace"},
                    "output_path": {"type": "string"},
                    "capture_snapshots": {"type": "boolean", "default": True},
                    "clear_buffer": {"type": "boolean", "default": False},
                    "limit": {"type": "integer", "default": 40},
                    "include_errors": {"type": "boolean", "default": True},
                },
            },
        },
        {
            "name": "gaku_flow_list",
            "description": "List discoverable declarative *.flow.json workflows from GakuAutoTools/flows and workspace .agents/skills/*/flows.",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "gaku_flow_run",
            "description": "Execute or dry-run a declarative *.flow.json workflow by flow name or file path, with parameter substitution, modal guards, and failure diagnostics.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "flow": {"type": "string", "description": "Flow name or path to .flow.json."},
                    "params": {"type": "object", "description": "Optional parameter overrides."},
                    "capture_on_fail": {"type": "boolean", "default": True},
                    "dry_run": {"type": "boolean", "default": False},
                },
                "required": ["flow"],
            },
        },
        {
            "name": "gaku_flow_export",
            "description": "Export recorded Action Trace events into a de-brittled *.flow.json and optionally an Antigravity Skill directory (SKILL.md + wrapper script).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Flow / skill identifier."},
                    "description": {"type": "string", "default": ""},
                    "limit": {"type": "integer", "default": 60},
                    "trace_path": {"type": "string", "description": "Optional .jsonl trace path instead of current ring buffer."},
                    "output_flow_path": {"type": "string"},
                    "export_skill": {"type": "boolean", "default": False},
                    "skill_root_dir": {"type": "string"},
                    "include_errors": {"type": "boolean", "default": False},
                },
                "required": ["name"],
            },
        },
    ]


def _refresh_dynamic_tools(client: GakuAutoToolsClient) -> list[dict[str, Any]]:
    static_tools = _static_tool_defs()
    static_names = {t["name"] for t in static_tools}
    resp = client.list_tools()
    raw_tools = resp.get("tools") or []

    new_map: dict[str, str] = {}
    dynamic_defs: list[dict[str, Any]] = []
    seen: set[str] = set(static_names)

    for item in raw_tools:
        if not isinstance(item, dict):
            continue
        reg_name = str(item.get("name") or "")
        if not reg_name or reg_name.startswith("base."):
            continue
        mcp_name = registry_name_to_mcp_name(reg_name)
        if mcp_name in seen:
            continue
        seen.add(mcp_name)
        new_map[mcp_name] = reg_name

        schema = item.get("inputSchema")
        if not isinstance(schema, dict) or not schema:
            schema = {"type": "object", "properties": {}}
        elif "type" not in schema:
            schema = {"type": "object", **schema}

        desc = str(item.get("description") or f"Registered plugin tool '{reg_name}'.")
        owner = str(item.get("owner") or "")
        if owner and f"[{owner}]" not in desc:
            desc = f"[{owner}] {desc}"

        dynamic_defs.append(
            {
                "name": mcp_name,
                "description": desc,
                "inputSchema": schema,
            }
        )

    _DYNAMIC_TOOL_MAP.clear()
    _DYNAMIC_TOOL_MAP.update(new_map)
    return dynamic_defs


def _tool_defs(client: GakuAutoToolsClient | None = None) -> list[dict[str, Any]]:
    global _LAST_ADVERTISED_DYNAMIC_NAMES, _LAST_KNOWN_ONLINE
    tools = list(_static_tool_defs())
    if client is None:
        return tools
    try:
        tools.extend(_refresh_dynamic_tools(client))
        _LAST_KNOWN_ONLINE = True
    except GakuClientError:
        _DYNAMIC_TOOL_MAP.clear()
        _LAST_KNOWN_ONLINE = False
    _LAST_ADVERTISED_DYNAMIC_NAMES = frozenset(_DYNAMIC_TOOL_MAP.keys())
    return tools


def maybe_tools_list_changed_notification(client: GakuAutoToolsClient) -> dict[str, Any] | None:
    """Refresh dynamic registry and return notifications/tools/list_changed when exposed tool names change."""
    global _LAST_ADVERTISED_DYNAMIC_NAMES, _LAST_KNOWN_ONLINE
    if _LAST_ADVERTISED_DYNAMIC_NAMES is None:
        return None
    try:
        _refresh_dynamic_tools(client)
        _LAST_KNOWN_ONLINE = True
        current = frozenset(_DYNAMIC_TOOL_MAP.keys())
    except GakuClientError:
        _DYNAMIC_TOOL_MAP.clear()
        _LAST_KNOWN_ONLINE = False
        current = frozenset()
    if current != _LAST_ADVERTISED_DYNAMIC_NAMES:
        _LAST_ADVERTISED_DYNAMIC_NAMES = current
        return {"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}
    return None


def dispatch_tool(client: GakuAutoToolsClient, name: str, args: dict[str, Any] | None) -> tuple[dict[str, Any], bool]:
    a = args or {}
    try:
        if name == "gaku_launch_game":
            paths = _resolved_paths(client)
            profile_res = None
            if profile := a.get("profile"):
                raw_ini = str(a.get("ini_path") or paths.get("iniPath") or "").strip()
                if not raw_ini:
                    return {"ok": False, "error": "GakuLoader ini_path not found; set GAKU_LOADER_INI or pass ini_path"}, True
                profile_res = configure_gakuloader_profile(Path(raw_ini), str(profile))
            raw_target = str(a.get("target_path") or paths.get("launcherPath") or "").strip()
            if not raw_target:
                return {"ok": False, "error": "Game launcher not found; set GAKU_LAUNCHER_PATH / GAKU_GAME_ROOT or pass target_path"}, True
            res = client.launch_game(
                Path(raw_target),
                wait_s=float(a.get("wait_s", 60.0)),
                cleanup_registry=bool(a.get("cleanup_registry", True)),
                keep_bottom=bool(a["keep_bottom"]) if ("keep_bottom" in a and a["keep_bottom"] is not None) else None,
                mute=bool(a["mute"]) if ("mute" in a and a["mute"] is not None) else None,
            )
            if profile_res is not None:
                res["profile"] = profile_res
            return res, not bool(res.get("ok"))

        if name == "gaku_stop_game":
            res = client.stop_game(
                wait_s=float(a.get("wait_s", 10.0)),
                force=bool(a.get("force", False)),
                force_fallback=bool(a.get("force_fallback", True)),
                cleanup_registry=bool(a.get("cleanup_registry", True)),
                process_name=str(a.get("process_name", "gakumas.exe")),
            )
            return res, not bool(res.get("ok"))

        if name == "gaku_status":
            st = client.status()
            paths = _resolved_paths(None)
            live_paths = st.get("paths") if isinstance(st.get("paths"), dict) else {}
            merged = {**paths, **{k: v for k, v in live_paths.items() if v}}
            if not merged.get("iniPath") and merged.get("localRoot"):
                merged["iniPath"] = str(Path(merged["localRoot"]) / "Configs" / "gakuloader.ini")
            if not merged.get("logPath") and merged.get("localRoot"):
                merged["logPath"] = str(Path(merged["localRoot"]) / "Logs" / "gakuloader.log")
            if not merged.get("launcherPath") and merged.get("gameRoot"):
                for fname in ("gakumas (bypass DMM).lnk", "gakumas.exe"):
                    cand = Path(merged["gameRoot"]) / fname
                    if cand.exists():
                        merged["launcherPath"] = str(cand)
                        break
            st.setdefault("defaults", merged)
            return st, False

        if name == "gaku_game_state":
            res = client.game_state()
            return res, not bool(res.get("ok"))

        if name == "gaku_ui_snapshot":
            include_buttons = bool(a.get("include_buttons", False))
            raw = client.ui_snapshot(
                filter_text=str(a.get("filter", "")),
                include_buttons=include_buttons,
                timeout_ms=int(a["timeout_ms"]) if a.get("timeout_ms") else None,
            )
            if bool(a.get("compact", True)):
                return compact_ui_snapshot(
                    raw,
                    limit=int(a.get("limit", 80)),
                    include_paths=bool(a.get("include_paths", False)),
                    include_rect=bool(a.get("include_rect", False)),
                    include_offscreen=bool(a.get("include_offscreen", False)),
                ), False
            return raw, False

        if name == "gaku_tap":
            return client.tap(
                int(a["x"]),
                int(a["y"]),
                hold_ms=int(a.get("hold_ms", 60)),
                activate=bool(a.get("activate", False)),
                wait_ms=int(a.get("wait_ms", 0)),
            ), False

        if name == "gaku_tap_text":
            res = client.tap_text(
                str(a["text"]),
                exact=bool(a.get("exact", False)),
                index=int(a.get("index", 0)),
                offset_x=int(a.get("offset_x", 0)),
                offset_y=int(a.get("offset_y", 0)),
                hold_ms=int(a.get("hold_ms", 60)),
                activate=bool(a.get("activate", False)),
                wait_ms=int(a.get("wait_ms", 0)),
                allow_danger=bool(a.get("allow_danger", False)),
                require_unique=bool(a.get("require_unique", False)),
                expected_scene=str(a.get("expected_scene", "")),
                expected_top_screen=str(a.get("expected_top_screen", "")),
                verify_after_ms=int(a.get("verify_after_ms", 0)),
                verify_text_gone=bool(a.get("verify_text_gone", False)),
                verify_scene_change=bool(a.get("verify_scene_change", False)),
            )
            return res, not bool(res.get("ok"))

        if name == "gaku_wait_for":
            res = client.wait_for(
                active_scene=str(a.get("active_scene", "")),
                top_screen=str(a.get("top_screen", "")),
                ui_text=str(a.get("ui_text", "")),
                live_state=str(a.get("live_state") or ""),
                motion_ready=bool(a["motion_ready"]) if "motion_ready" in a and a["motion_ready"] is not None else None,
                actor_ready=bool(a["actor_ready"]) if "actor_ready" in a and a["actor_ready"] is not None else None,
                physics_ready=bool(a["physics_ready"]) if "physics_ready" in a and a["physics_ready"] is not None else None,
                delta_ticks=int(a.get("delta_ticks", 0)),
                timeout_s=float(a.get("timeout_s", 15.0)),
                poll_ms=int(a.get("poll_ms", 400)),
            )
            return res, not bool(res.get("ok"))

        if name == "gaku_swipe":
            return client.swipe(
                int(a["x1"]),
                int(a["y1"]),
                int(a["x2"]),
                int(a["y2"]),
                duration_ms=int(a.get("duration_ms", 300)),
                hold_ms=int(a.get("hold_ms", 0)),
                fps=int(a.get("fps", 60)),
                activate=bool(a.get("activate", False)),
            ), False

        if name == "gaku_set_input_guard":
            return client.set_input_guard(bool(a["enabled"])), False

        if name == "gaku_set_window_guard":
            return client.set_window_guard(
                keep_bottom=bool(a["keep_bottom"]) if ("keep_bottom" in a and a["keep_bottom"] is not None) else None,
                send_to_bottom=bool(a.get("send_to_bottom", False)),
                focus=bool(a.get("focus", False)),
                ensure_taskbar=bool(a.get("ensure_taskbar", False)),
                target=str(a.get("target", "game")),
            ), False

        if name == "gaku_set_mute":
            return client.set_mute(bool(a["muted"])), False

        if name == "gaku_fit_window":
            w = a.get("width")
            h = a.get("height")
            if w and h:
                return client.resize_window(int(w), int(h)), False
            return client.fit_window(), False

        if name == "gaku_capture_window":
            out_dir = Path(a.get("output_dir") or _resolved_paths(client).get("captureDir") or DEFAULT_CAPTURE_DIR)
            return client.save_window_png(
                out_dir,
                name=a.get("name"),
                method=str(a.get("method", "auto")),
            ), False

        if name == "gaku_capture_diff":
            out_dir = Path(a.get("output_dir") or _resolved_paths(client).get("captureDir") or DEFAULT_CAPTURE_DIR)
            return client.capture_diff(
                delay_ms=int(a.get("delay_ms", 1000)),
                threshold=int(a.get("threshold", 10)),
                method=str(a.get("method", "auto")),
                rois=list(a.get("rois") or []) or None,
                save_images=bool(a.get("save_images", False)),
                output_dir=out_dir,
                name_prefix=str(a.get("name_prefix", "diff")),
                require_same_source=bool(a.get("require_same_source", False)),
                include_motion_context=bool(a.get("include_motion_context", False)),
            ), False

        if name == "gaku_doctor":
            rep = run_doctor(
                client,
                game_root=a.get("game_root"),
                ini_path=a.get("ini_path"),
                log_path=a.get("log_path"),
            )
            return rep, not bool((rep.get("summary") or {}).get("ok"))

        if name == "gaku_repro_bundle":
            out_dir = Path(
                a.get("output_dir")
                or (Path(_resolved_paths(client).get("captureDir") or DEFAULT_CAPTURE_DIR) / "repro_bundles")
            )
            res = collect_repro_bundle(
                client,
                out_dir,
                name=str(a["name"]) if a.get("name") is not None else "",
                motion_key=str(a["motion_key"]) if a.get("motion_key") is not None else "",
                time_seconds=float(a["time_seconds"]) if a.get("time_seconds") is not None else None,
                slot_index=int(a["slot_index"]) if a.get("slot_index") is not None else None,
                pause=bool(a["pause"]) if a.get("pause") is not None else True,
                delay_ms=int(a["delay_ms"]) if a.get("delay_ms") is not None else 500,
                threshold=int(a["threshold"]) if a.get("threshold") is not None else 10,
                method=str(a.get("method") or "present"),
                rois=list(a.get("rois") or []) or None,
                capture_3d=bool(a["capture_3d"]) if a.get("capture_3d") is not None else True,
                include_face=bool(a["include_face"]) if a.get("include_face") is not None else True,
                include_burst=bool(a["include_burst"]) if a.get("include_burst") is not None else True,
                note=str(a["note"]) if a.get("note") is not None else "",
                settle_ms=int(a["settle_ms"]) if a.get("settle_ms") is not None else 400,
                game_root=str(a["game_root"]).strip() or None if a.get("game_root") is not None else None,
                ini_path=str(a["ini_path"]).strip() or None if a.get("ini_path") is not None else None,
                log_path=str(a["log_path"]).strip() or None if a.get("log_path") is not None else None,
            )
            return res, not bool(res.get("ok"))

        if name == "gaku_log_tail":
            raw_log = str(a.get("log_path") or _resolved_paths(client).get("logPath") or "").strip()
            if not raw_log:
                return {"ok": False, "error": "GakuLoader log_path not found; set GAKU_LOADER_LOG or pass log_path"}, True
            res = read_log_tail(
                Path(raw_log),
                lines=int(a.get("lines", 40)),
                pattern=str(a.get("pattern", "")),
            )
            return res, not bool(res.get("ok"))

        if name == "gaku_tools":
            res = client.list_tools()
            owner_filter = str(a.get("owner") or "").strip()
            if owner_filter and isinstance(res.get("tools"), list):
                res = {
                    **res,
                    "tools": [t for t in res["tools"] if isinstance(t, dict) and t.get("owner") == owner_filter],
                }
            return res, not bool(res.get("ok", True))

        if name == "gaku_call":
            reg_name = str(a["name"])
            raw_args = a.get("arguments")
            if raw_args is not None and not isinstance(raw_args, dict):
                return {"ok": False, "error": "Field 'arguments' must be an object"}, True
            res = client.call_tool(reg_name, raw_args or {})
            return res, (res.get("ok") is False)

        if name == "gaku_trace":
            act = str(a.get("action") or "status").strip().lower()
            if act == "start":
                out_p = a.get("output_path")
                if not out_p:
                    sname = str(a.get("session_name") or "trace").strip() or "trace"
                    safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", sname).strip("._-") or "trace"
                    cap_root = Path(_resolved_paths(client).get("captureDir") or DEFAULT_CAPTURE_DIR)
                    out_p = str(cap_root / "traces" / f"{safe}.jsonl")
                return client.recorder.start(
                    log_path=out_p,
                    session_name=str(a.get("session_name") or "trace"),
                    capture_snapshots=bool(a.get("capture_snapshots", True)),
                    clear_buffer=bool(a.get("clear_buffer", False)),
                ), False
            if act == "stop":
                return client.recorder.stop(), False
            if act == "clear":
                return client.recorder.clear(), False
            if act == "recent":
                evs = client.recorder.recent(
                    limit=int(a.get("limit", 40)),
                    include_errors=bool(a.get("include_errors", True)),
                )
                return {"ok": True, "count": len(evs), "events": evs, "status": client.recorder.status()}, False
            if act == "status":
                return client.recorder.status(), False
            return {"ok": False, "error": f"Unknown gaku_trace action: {act!r}"}, True

        if name == "gaku_flow_list":
            flows = discover_flows()
            return {"ok": True, "count": len(flows), "flows": flows}, False

        if name == "gaku_flow_run":
            p_raw = a.get("params")
            if p_raw is not None and not isinstance(p_raw, dict):
                return {"ok": False, "error": "Field 'params' must be an object"}, True
            cap_dir = Path(_resolved_paths(client).get("captureDir") or DEFAULT_CAPTURE_DIR)
            res = run_flow(
                client,
                str(a["flow"]),
                params=p_raw,
                capture_dir=cap_dir,
                capture_on_fail=bool(a.get("capture_on_fail", True)),
                dry_run=bool(a.get("dry_run", False)),
            )
            return res, not bool(res.get("ok"))

        if name == "gaku_flow_export":
            trace_path = str(a.get("trace_path") or "").strip()
            src: Any = trace_path if trace_path else client.recorder.recent(
                limit=int(a.get("limit", 60)),
                include_errors=bool(a.get("include_errors", False)),
            )
            res = export_trace_bundle(
                src,
                name=str(a["name"]),
                description=str(a.get("description") or ""),
                output_flow_path=a.get("output_flow_path"),
                export_skill=bool(a.get("export_skill", False)),
                skill_root_dir=a.get("skill_root_dir"),
                include_errors=bool(a.get("include_errors", False)),
            )
            return res, not bool(res.get("ok"))

        # Dynamic plugin tool dispatch
        reg_name = _DYNAMIC_TOOL_MAP.get(name)
        if not reg_name:
            _refresh_dynamic_tools(client)
            reg_name = _DYNAMIC_TOOL_MAP.get(name)
        if reg_name:
            res = client.call_tool(reg_name, a)
            return res, (res.get("ok") is False)

        return {"ok": False, "error": f"Unknown tool: {name}"}, True

    except GakuOfflineError as e:
        return {"ok": False, "state": "game_not_running", "error": str(e)}, True
    except (GakuClientError, KeyError, ValueError, FileNotFoundError) as e:
        return {"ok": False, "state": "plugin_error", "error": str(e)}, True
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "state": "internal_error", "error": f"{type(e).__name__}: {e}"}, True


def handle_rpc_ex(client: GakuAutoToolsClient, msg: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    global _LAST_KNOWN_ONLINE
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications have no id
    if msg_id is None:
        return None, []

    if method == "initialize":
        proto = params.get("protocolVersion") or "2024-11-05"
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {"listChanged": True}},
                "serverInfo": {"name": "gaku-autotools", "version": "0.2.0"},
            },
        }, []

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}, []

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": _tool_defs(client)}}, []

    if method == "tools/call":
        tname = str(params.get("name", ""))
        targs = params.get("arguments")
        prev_online = _LAST_KNOWN_ONLINE
        payload, is_err = dispatch_tool(client, tname, targs if isinstance(targs, dict) else {})
        now_offline = bool(is_err and isinstance(payload, dict) and payload.get("state") == "game_not_running")
        if now_offline:
            _LAST_KNOWN_ONLINE = False
        elif not is_err:
            _LAST_KNOWN_ONLINE = True
        notifs: list[dict[str, Any]] = []
        should_probe = (
            tname in ("gaku_launch_game", "gaku_stop_game", "gaku_status", "gaku_tools")
            or (prev_online is not None and prev_online != (not now_offline))
        )
        if should_probe:
            note = maybe_tools_list_changed_notification(client)
            if note is not None:
                notifs.append(note)
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                "isError": is_err,
            },
        }, notifs

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }, []


def handle_rpc(client: GakuAutoToolsClient, msg: dict[str, Any]) -> dict[str, Any] | None:
    resp, _ = handle_rpc_ex(client, msg)
    return resp


def _read_message(stream) -> tuple[dict[str, Any] | None, str]:
    while True:
        line = stream.readline()
        if not line:
            return None, "line"
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr = stream.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stream.read(length)
            return json.loads(body.decode("utf-8")), "lsp"
        return json.loads(stripped.decode("utf-8")), "line"


def _write_message(stream, msg: dict[str, Any], framing: str) -> None:
    raw = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    if framing == "lsp":
        header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
        stream.write(header + raw)
    else:
        stream.write(raw + b"\n")
    stream.flush()


def main() -> int:
    client = GakuAutoToolsClient()
    in_stream = sys.stdin.buffer
    out_stream = sys.stdout.buffer
    while True:
        try:
            msg, framing = _read_message(in_stream)
        except Exception as e:  # noqa: BLE001
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {e}"},
            }
            _write_message(out_stream, err_resp, "line")
            continue
        if msg is None:
            break
        resp, notifs = handle_rpc_ex(client, msg)
        if resp is not None:
            _write_message(out_stream, resp, framing)
        for note in notifs:
            _write_message(out_stream, note, framing)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
