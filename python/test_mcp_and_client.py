"""Offline unit tests for GakuAutoToolsClient and dynamic stdio MCP server."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import client as client_mod  # noqa: E402
from client import (  # noqa: E402
    GakuAutoToolsClient,
    GakuClientError,
    GakuOfflineError,
    GakuProtocolError,
    _encode_png_bgr24_stdlib,
    cleanup_screenmanager_registry,
    configure_gakuloader_profile,
    inspect_screenmanager_registry,
)
from doctor import run_doctor  # noqa: E402
import gaku_mcp_server  # noqa: E402
from gaku_mcp_server import handle_rpc, registry_name_to_mcp_name  # noqa: E402
from repro_bundle import collect_repro_bundle  # noqa: E402


class _MockState:
    def __init__(self) -> None:
        self.taps: list[dict] = []
        self.swipes: list[dict] = []
        self.tool_calls: list[dict] = []
        self.guard: bool = False
        self.present_enabled: bool = True
        self.frame_raw_404: bool = False
        self.token: str | None = "test-tok"
        self.ui_503_once: bool = False
        self.game_state_available: bool = True
        self.game_state_reads: int = 0
        self.ui_snapshot_reads: int = 0
        self.frame_seq: int = 0
        self.status_calls: int = 0
        self.frame_source: str = "present"
        self.frame_sources: list[str] = []
        self.keep_bottom: bool = False
        self.muted: bool = False
        self.window_guard_calls: list[dict] = []
        self.dynamic_tools: list[dict] = [
            {
                "owner": "gaku.autotools",
                "name": "base.status",
                "description": "Base status",
                "inputSchema": {"type": "object", "properties": {}},
                "executionThread": "any",
            },
            {
                "owner": "gaku.autotools",
                "name": "base.tap",
                "description": "Base tap",
                "inputSchema": {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}}},
                "executionThread": "any",
            },
            {
                "owner": "gakumotion",
                "name": "motion.status",
                "description": "Get GakuMotion status",
                "inputSchema": {"type": "object", "properties": {}},
                "executionThread": "any",
            },
            {
                "owner": "gakumotion",
                "name": "motion.load",
                "description": "Load a GakuMotion track",
                "inputSchema": {
                    "type": "object",
                    "properties": {"motionKey": {"type": "string"}},
                    "required": ["motionKey"],
                },
                "executionThread": "any",
            },
            {
                "owner": "gakumotion",
                "name": "motion.scene_nodes",
                "description": "List or apply GakuMotion scene nodes",
                "inputSchema": {"type": "object", "properties": {"action": {"type": "string"}}},
                "executionThread": "main",
            },
            {
                "owner": "gakumotion",
                "name": "motion.diag_physics",
                "description": "Read physics diagnostics",
                "inputSchema": {"type": "object", "properties": {}},
                "executionThread": "any",
            },
            {
                "owner": "gakumotion",
                "name": "motion.formation",
                "description": "Inspect or switch formation slot",
                "inputSchema": {"type": "object", "properties": {"action": {"type": "string"}, "slot_index": {"type": "integer"}}},
                "executionThread": "main",
            },
            {
                "owner": "gakumotion",
                "name": "motion.transport",
                "description": "Playback transport control",
                "inputSchema": {"type": "object", "properties": {"action": {"type": "string"}, "value": {"type": "number"}}},
                "executionThread": "main",
            },
            {
                "owner": "gakumotion",
                "name": "diag.physics",
                "description": "Read physics diagnostics",
                "inputSchema": {"type": "object", "properties": {}},
                "executionThread": "any",
            },
            {
                "owner": "gakumotion",
                "name": "diag.face",
                "description": "Read face diagnostics",
                "inputSchema": {"type": "object", "properties": {"only_active": {"type": "boolean"}}},
                "executionThread": "any",
            },
            {
                "owner": "gakumotion",
                "name": "diag.burst",
                "description": "Read frame burst diagnostics",
                "inputSchema": {"type": "object", "properties": {}},
                "executionThread": "any",
            },
            {
                "owner": "screenshotmanager",
                "name": "screenshot.capabilities",
                "description": "Read ScreenshotManager capabilities",
                "inputSchema": {"type": "object", "properties": {}},
                "executionThread": "any",
            },
            {
                "owner": "screenshotmanager",
                "name": "screenshot.capture_3d",
                "description": "Capture 3D camera screenshot",
                "inputSchema": {
                    "type": "object",
                    "properties": {"width": {"type": "integer"}, "height": {"type": "integer"}},
                },
                "executionThread": "any",
            },
        ]


def _make_handler(state: _MockState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def _check_auth(self) -> bool:
            if state.token and self.headers.get("X-Gaku-Token") != state.token:
                self._send_json(401, {"ok": False, "error": "unauthorized"})
                return False
            return True

        def _send_json(self, code: int, obj: dict) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _send_frame(self) -> None:
            if not state.present_enabled:
                self._send_json(503, {"ok": False, "error": "Present unavailable"})
                return
            state.frame_seq += 1
            w, h = 4, 2
            rows = []
            for _y in range(h):
                for x in range(w):
                    b = 35 if (state.frame_seq % 2 == 0 and x >= 2) else 10
                    rows.extend([b, 20, 30])
            pix = bytes(rows)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(pix)))
            self.send_header("X-Frame-Width", str(w))
            self.send_header("X-Frame-Height", str(h))
            self.send_header("X-Frame-Format", "bgr24")
            frame_source = state.frame_sources.pop(0) if state.frame_sources else state.frame_source
            self.send_header("X-Unity-Frame", str(70 + state.frame_seq))
            self.send_header("X-Frame-Source", frame_source)
            self.end_headers()
            self.wfile.write(pix)

        def do_GET(self):  # noqa: N802
            if not self._check_auth():
                return
            u = urlparse(self.path)
            qs = parse_qs(u.query)
            if u.path == "/health":
                self._send_json(200, {"ok": True, "plugin": "gaku.autotools", "clientWidth": 540, "clientHeight": 960})
            elif u.path == "/status":
                state.status_calls += 1
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "plugin": "gaku.autotools",
                        "version": "0.1.0",
                        "runtimeReady": True,
                        "windowFound": True,
                        "clientWidth": 540,
                        "clientHeight": 960,
                        "ticks": 100 + state.status_calls * 5,
                        "actorTicks": 200,
                        "toolCount": len(state.dynamic_tools),
                        "frameProvider": {"registered": False},
                        "presentCapture": {"hookInstalled": False},
                    },
                )
            elif u.path == "/tools":
                self._send_json(200, {"ok": True, "tools": state.dynamic_tools})
            elif u.path == "/game/state" and state.game_state_available:
                state.game_state_reads += 1
                self._send_json(200, {
                    "ok": True,
                    "activeScene": "LiveScene",
                    "mode": "panorama_live",
                    "live": {"present": True, "state": "paused", "timelineSeconds": 12.5},
                    "actorSource": "liveBinder",
                    "actors": [{"index": 0, "name": "Actor1"}],
                })
            elif u.path == "/ui/snapshot":
                state.ui_snapshot_reads += 1
                if state.ui_503_once:
                    state.ui_503_once = False
                    self._send_json(503, {"ok": False, "error": "Timed out waiting for Unity main thread"})
                    return
                flt = (qs.get("filter") or [""])[0]
                texts = [
                    {
                        "kind": "tmp_text",
                        "text": "TAP TO START",
                        "name": "StartText",
                        "path": "Canvas/Root/Very/Deep/Hierarchy/StartButton/Text",
                        "hasRect": True,
                        "rect": [100, 700, 300, 60],
                        "center": [250, 730],
                    },
                    {
                        "kind": "tmp_text",
                        "text": "拍摄",
                        "name": "Label",
                        "path": "Canvas/Menu/Grid/Photo/Label",
                        "hasRect": True,
                        "rect": [180, 560, 56, 20],
                        "center": [208, 582],
                    },
                    {
                        "kind": "tmp_text",
                        "text": "拍摄",
                        "name": "Label",
                        "path": "Canvas/Menu/Grid/Photo/Label",
                        "hasRect": True,
                        "rect": [180, 560, 56, 20],
                        "center": [208, 582],
                    },
                    {
                        "kind": "tmp_text",
                        "text": "OffscreenHidden",
                        "name": "Hidden",
                        "path": "Canvas/Hidden/Label",
                        "hasRect": True,
                        "rect": [-100, 200, 40, 20],
                        "center": [-80, 210],
                    },
                    {
                        "kind": "tmp_text",
                        "text": "【仅限1次优惠！】宝石12300个",
                        "name": "ShopItem",
                        "path": "Canvas/Shop/Cell/Text",
                        "hasRect": True,
                        "rect": [50, 300, 200, 30],
                        "center": [150, 315],
                    },
                    {
                        "kind": "tmp_text",
                        "text": "清除全部缓存",
                        "name": "ClearCacheAll",
                        "path": "Canvas/Menu/ClearCache",
                        "hasRect": True,
                        "rect": [50, 350, 120, 30],
                        "center": [110, 365],
                    },
                    {
                        "kind": "tmp_text",
                        "text": "删除本地数据",
                        "name": "DeleteLocal",
                        "path": "Canvas/Menu/DeleteData",
                        "hasRect": True,
                        "rect": [50, 390, 120, 30],
                        "center": [110, 405],
                    },
                    {
                        "kind": "tmp_text",
                        "text": "将拍摄准备内容全部随机设置。确定吗？",
                        "name": "ConfirmBody",
                        "path": "Canvas/Modal/Body",
                        "hasRect": True,
                        "rect": [120, 200, 300, 40],
                        "center": [270, 220],
                    },
                    {
                        "kind": "tmp_text",
                        "text": "确定",
                        "name": "ConfirmBtn",
                        "path": "Canvas/Modal/ConfirmButton/Text",
                        "hasRect": True,
                        "rect": [250, 430, 80, 36],
                        "center": [290, 448],
                    },
                    {
                        "kind": "tmp_text",
                        "text": "菜单",
                        "name": "MenuA",
                        "path": "Canvas/Bottom/MenuText",
                        "hasRect": True,
                        "rect": [420, 900, 40, 24],
                        "center": [440, 912],
                    },
                    {
                        "kind": "tmp_text",
                        "text": "菜单",
                        "name": "MenuB",
                        "path": "Canvas/Dialog/MenuText",
                        "hasRect": True,
                        "rect": [200, 400, 60, 28],
                        "center": [230, 414],
                    },
                ]
                if flt:
                    texts = [t for t in texts if flt.lower() in t["text"].lower()]
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "runtimeReady": True,
                        "activeScene": "HomeScene",
                        "topScreen": "HomeTopScreenPresenter",
                        "clientWidth": 540,
                        "clientHeight": 960,
                        "texts": texts,
                        "buttons": [],
                    },
                )
            elif u.path == "/frame.raw":
                if state.frame_raw_404:
                    self._send_json(404, {"ok": False, "error": "not found"})
                    return
                self._send_frame()
            elif u.path == "/frame/bgr":
                self._send_frame()
            else:
                self._send_json(404, {"ok": False, "error": "not found"})

        def do_POST(self):  # noqa: N802
            if not self._check_auth():
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            if self.path == "/input/tap":
                state.taps.append(body)
                self._send_json(200, {"ok": True, **body})
            elif self.path == "/input/swipe":
                state.swipes.append(body)
                self._send_json(200, {"ok": True, **body})
            elif self.path == "/input/guard":
                state.guard = bool(body["enabled"])
                self._send_json(200, {"ok": True, "enabled": state.guard})
            elif self.path == "/window/fit":
                self._send_json(200, {"ok": True, "before": [541, 961], "after": [540, 960]})
            elif self.path == "/window/guard":
                state.window_guard_calls.append(body)
                if "keepBottom" in body:
                    state.keep_bottom = bool(body["keepBottom"])
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "keepBottom": state.keep_bottom,
                        "sentToBottom": bool(body.get("sendToBottom", False)),
                        "focused": bool(body.get("focus", False)),
                        "taskbarRefreshed": bool(body.get("ensureTaskbar", False)),
                    },
                )
            elif self.path == "/audio/mute":
                state.muted = bool(body["muted"])
                self._send_json(200, {"ok": True, "muted": state.muted, "sessionsUpdated": 1})
            elif self.path == "/call":
                tname = body.get("name", "")
                targs = body.get("arguments") or {}
                state.tool_calls.append({"name": tname, "arguments": targs})
                if tname == "motion.status":
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "ready": state.status_calls >= 2,
                            "loadedMotionKey": "dance_jump",
                            "playback": 1,
                            "time": 1.25,
                            "actor": {"name": "fktn"},
                            "clock": {"time": 1.25, "frame": 75},
                        },
                    )
                elif tname == "motion.load":
                    self._send_json(200, {"ok": True, "loaded": targs.get("motionKey", targs.get("motion_key", ""))})
                elif tname == "motion.formation":
                    self._send_json(200, {"ok": True, "active": True, "selectedSlot": targs.get("slot_index", 0)})
                elif tname == "motion.transport":
                    self._send_json(200, {"ok": True, "action": targs.get("action", ""), "value": targs.get("value")})
                elif tname == "motion.scene_nodes":
                    self._send_json(200, {"ok": True, "nodes": [{"name": "StageBackdrop", "active": True}]})
                elif tname == "diag.physics":
                    self._send_json(200, {"ok": True, "available": True, "solvedBones": 12})
                elif tname == "diag.face":
                    self._send_json(200, {"ok": True, "activeCount": 2, "channels": [{"index": 1, "value": 0.42}]})
                elif tname == "diag.burst":
                    self._send_json(200, {"ok": True, "sampleCount": 4, "maxDelta": 0.002})
                elif tname == "motion.diag_physics":
                    self._send_json(200, {"ok": True, "available": True, "solvedBones": 12})
                elif tname == "screenshot.capabilities":
                    self._send_json(200, {"ok": True, "formats": ["png"], "alphaModes": ["opaque"]})
                elif tname == "screenshot.capture_3d":
                    out_path = str(targs.get("path") or "").strip()
                    if out_path:
                        p = Path(out_path)
                        p.parent.mkdir(parents=True, exist_ok=True)
                        p.write_bytes(_encode_png_bgr24_stdlib(2, 2, b"\x10\x20\x30" * 4))
                    self._send_json(
                        200,
                        {"ok": True, "path": out_path or "C:/mock/3d.png", "width": 1280, "height": 720},
                    )
                elif tname == "base.status":
                    self._send_json(200, {"ok": True, "plugin": "gaku.autotools"})
                else:
                    self._send_json(404, {"ok": False, "error": f"Unknown tool: {tname}"})
            else:
                self._send_json(404, {"ok": False, "error": "not found"})

    return Handler


class GakuAutoToolsPythonTests(unittest.TestCase):
    def setUp(self) -> None:
        gaku_mcp_server._DYNAMIC_TOOL_MAP.clear()
        gaku_mcp_server._LAST_ADVERTISED_DYNAMIC_NAMES = None
        gaku_mcp_server._LAST_KNOWN_ONLINE = None
        self.state = _MockState()
        self.srv = HTTPServer(("127.0.0.1", 0), _make_handler(self.state))
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()
        self.client = GakuAutoToolsClient(f"http://127.0.0.1:{self.port}", token="test-tok")

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()

    def test_client_endpoints_registry_and_frame_fallback(self) -> None:
        self.assertTrue(self.client.health()["ok"])
        tools = self.client.list_tools()
        self.assertTrue(tools["ok"])
        self.assertTrue(any(t["name"] == "motion.load" for t in tools["tools"]))

        call_res = self.client.call_tool("motion.load", {"motionKey": "test/dance.vmd"})
        self.assertTrue(call_res["ok"])
        self.assertEqual(call_res["loaded"], "test/dance.vmd")

        ui = self.client.ui_snapshot(filter_text="START")
        self.assertEqual(len(ui["texts"]), 1)

        self.client.tap(250, 730, hold_ms=70)
        self.assertEqual(self.state.taps[-1], {"x": 250, "y": 730, "holdMs": 70, "activate": False})

        self.client.swipe(100, 800, 100, 200, duration_ms=300, hold_ms=300)
        self.assertEqual(self.state.swipes[-1]["holdMs"], 300)

        self.client.set_input_guard(True)
        self.assertTrue(self.state.guard)

        with tempfile.TemporaryDirectory() as tmp:
            cap = self.client.save_window_png(tmp, name="check.png", method="present")
            self.assertTrue(cap["ok"])
            self.assertEqual((cap["width"], cap["height"], cap["source"]), (4, 2, "present"))
            self.assertTrue(Path(cap["path"]).is_file())

        # Fallback from /frame.raw 404 -> /frame/bgr
        self.state.frame_raw_404 = True
        img, hdrs = self.client.frame_bgr()
        self.assertEqual(img.shape, (2, 4, 3))
        self.assertEqual(hdrs.get("x-frame-format"), "bgr24")

    def test_auth_error_and_offline_error(self) -> None:
        bad = GakuAutoToolsClient(f"http://127.0.0.1:{self.port}", token="wrong")
        with self.assertRaises(GakuProtocolError) as ctx:
            bad.health()
        self.assertEqual(ctx.exception.status, 401)

        dead = GakuAutoToolsClient("http://127.0.0.1:1", timeout=0.4)
        with self.assertRaises(GakuOfflineError):
            dead.health()

    def test_mcp_dynamic_discovery_and_stdio_subprocess(self) -> None:
        self.assertEqual(registry_name_to_mcp_name("screenshot.capture_3d"), "gaku_screenshot_3d")
        self.assertEqual(registry_name_to_mcp_name("motion.scene_nodes"), "gaku_motion_scene_nodes")

        init_resp = handle_rpc(
            self.client,
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        )
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "gaku-autotools")
        self.assertEqual(init_resp["result"]["serverInfo"]["version"], "0.2.0")
        self.assertEqual(init_resp["result"]["capabilities"], {"tools": {"listChanged": True}})

        tools_resp = handle_rpc(self.client, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
        self.assertIn("gaku_ui_snapshot", tool_names)
        self.assertIn("gaku_tools", tool_names)
        self.assertIn("gaku_call", tool_names)
        self.assertIn("gaku_motion_load", tool_names)
        self.assertIn("gaku_motion_scene_nodes", tool_names)
        self.assertIn("gaku_screenshot_3d", tool_names)
        self.assertNotIn("gaku_base_status", tool_names)
        self.assertNotIn("gaku_base_tap", tool_names)

        # Dynamic tool call + meta-tools
        dyn_resp = handle_rpc(
            self.client,
            {
                "jsonrpc": "2.0",
                "id": 30,
                "method": "tools/call",
                "params": {"name": "gaku_screenshot_3d", "arguments": {"width": 1280, "height": 720}},
            },
        )
        self.assertFalse(dyn_resp["result"]["isError"])
        self.assertIn("3d.png", dyn_resp["result"]["content"][0]["text"])
        self.assertEqual(self.state.tool_calls[-1]["name"], "screenshot.capture_3d")

        meta_list = handle_rpc(
            self.client,
            {
                "jsonrpc": "2.0",
                "id": 31,
                "method": "tools/call",
                "params": {"name": "gaku_tools", "arguments": {"owner": "gakumotion"}},
            },
        )
        self.assertFalse(meta_list["result"]["isError"])
        meta_tools_payload = json.loads(meta_list["result"]["content"][0]["text"])
        self.assertTrue(all(t["owner"] == "gakumotion" for t in meta_tools_payload["tools"]))

        meta_call = handle_rpc(
            self.client,
            {
                "jsonrpc": "2.0",
                "id": 32,
                "method": "tools/call",
                "params": {"name": "gaku_call", "arguments": {"name": "motion.scene_nodes", "arguments": {"action": "list"}}},
            },
        )
        self.assertFalse(meta_call["result"]["isError"])
        self.assertIn("StageBackdrop", meta_call["result"]["content"][0]["text"])

        with tempfile.TemporaryDirectory() as tmp:
            call_resp = handle_rpc(
                self.client,
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "gaku_capture_window", "arguments": {"output_dir": tmp, "name": "mcp.png", "method": "present"}},
                },
            )
            self.assertFalse(call_resp["result"]["isError"])
            payload = json.loads(call_resp["result"]["content"][0]["text"])
            self.assertTrue(Path(payload["path"]).is_file())
            self.assertNotIn("base64", payload)

        # Offline game -> tools/list still returns static tools; tools/call returns clean error
        offline_client = GakuAutoToolsClient("http://127.0.0.1:1", timeout=0.3)
        off_tools = handle_rpc(offline_client, {"jsonrpc": "2.0", "id": 39, "method": "tools/list", "params": {}})
        off_names = {t["name"] for t in off_tools["result"]["tools"]}
        self.assertIn("gaku_status", off_names)
        self.assertIn("gaku_tools", off_names)
        self.assertIn("gaku_call", off_names)

        off_resp = handle_rpc(
            offline_client,
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "gaku_status", "arguments": {}}},
        )
        self.assertTrue(off_resp["result"]["isError"])
        off_payload = json.loads(off_resp["result"]["content"][0]["text"])
        self.assertEqual(off_payload["state"], "game_not_running")

        # Subprocess stdio end-to-end check (calling dynamic tool directly without prior tools/list)
        env = dict(os.environ)
        env["GAKU_AUTOTOOLS_URL"] = f"http://127.0.0.1:{self.port}"
        env["GAKU_AUTOTOOLS_TOKEN"] = "test-tok"
        proc = subprocess.Popen(
            [sys.executable, str(HERE / "gaku_mcp_server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        assert proc.stdin and proc.stdout
        reqs = (
            json.dumps({"jsonrpc": "2.0", "id": 10, "method": "initialize", "params": {}}) + "\n"
            + json.dumps({"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "gaku_motion_diag_physics", "arguments": {}}}) + "\n"
        ).encode("utf-8")
        out, err = proc.communicate(reqs, timeout=5)
        self.assertEqual(proc.returncode, 0, err.decode("utf-8", errors="replace"))
        lines = [json.loads(line) for line in out.decode("utf-8").splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        self.assertIn("solvedBones", lines[1]["result"]["content"][0]["text"])

    def test_configure_gakuloader_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ini = Path(tmp) / "gakuloader.ini"
            ini.write_text("[appearance]\ntheme=AppleLight\n[plugins]\nGakuVRify.dll=false\n", encoding="utf-8")
            configure_gakuloader_profile(ini, "hiro")
            txt = ini.read_text(encoding="utf-8")
            self.assertIn("GakuLocalify.dll=false", txt)
            self.assertIn("GakuAutoTools.dll=true", txt)
            self.assertTrue(ini.with_suffix(".ini.bak").is_file())
            configure_gakuloader_profile(ini, "debug")
            txt2 = ini.read_text(encoding="utf-8")
            self.assertIn("GakuLocalify.dll=true", txt2)
            self.assertIn("GakuMotion.dll=true", txt2)

            bom_ini = Path(tmp) / "gakuloader_bom.ini"
            bom_ini.write_text("[appearance]\ntheme=AppleLight\n[plugins]\nGakuVRify.dll=false\n", encoding="utf-8-sig")
            res_bom = configure_gakuloader_profile(bom_ini, "hiro")
            self.assertEqual(res_bom["plugins"]["GakuAutoTools.dll"], "true")
            self.assertIn("[appearance]", bom_ini.read_text(encoding="utf-8-sig"))

            dup_ini = Path(tmp) / "gakuloader_dup_bom.ini"
            dup_ini.write_bytes(
                b"\xef\xbb\xbf[appearance]\r\ntheme=AppleLight\r\n"
                b"[plugins]\r\nGakuAutoTools.dll=false\r\n"
                b"[appearance]\r\ntheme=PaperAndInk\r\nscale=100\r\n"
                b"[plugins]\r\nGakuAutoTools.dll=true\r\n"
            )
            res_dup = configure_gakuloader_profile(dup_ini, "debug")
            self.assertEqual(res_dup["plugins"]["GakuAutoTools.dll"], "true")
            dup_raw = dup_ini.read_bytes()
            self.assertFalse(dup_raw.startswith(b"\xef\xbb\xbf"))
            self.assertEqual(dup_raw.decode("utf-8").count("[appearance]"), 1)

    def test_native_game_state_and_live_wait(self) -> None:
        def call(name: str, arguments: dict) -> tuple[bool, dict]:
            result = handle_rpc(self.client, {
                "jsonrpc": "2.0", "id": 40, "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            })["result"]
            return result["isError"], json.loads(result["content"][0]["text"])

        failed, state = call("gaku_game_state", {})
        self.assertFalse(failed)
        self.assertEqual(state["mode"], "panorama_live")
        self.assertEqual(state["live"]["timelineSeconds"], 12.5)
        self.assertEqual(state["actors"][0]["index"], 0)

        failed, wait = call("gaku_wait_for", {"active_scene": "LiveScene", "live_state": "paused"})
        self.assertFalse(failed)
        self.assertEqual(wait["gameState"], state)
        self.assertEqual(self.state.game_state_reads, 2)
        self.assertEqual(self.state.ui_snapshot_reads, 0)
        self.assertEqual(self.state.taps, [])

        self.state.game_state_available = False
        failed, response = call("gaku_wait_for", {"live_state": "paused"})
        self.assertTrue(failed)
        self.assertIn("/game/state", response["error"])
        self.assertEqual(self.state.ui_snapshot_reads, 0)

    def test_compact_snapshot_tap_text_wait_diff_and_log(self) -> None:
        self.state.ui_503_once = True
        snap_resp = handle_rpc(
            self.client,
            {"jsonrpc": "2.0", "id": 20, "method": "tools/call", "params": {"name": "gaku_ui_snapshot", "arguments": {}}},
        )
        self.assertFalse(snap_resp["result"]["isError"])
        snap = json.loads(snap_resp["result"]["content"][0]["text"])
        self.assertTrue(snap["compact"])
        self.assertNotIn("buttons", snap)
        labels = [t["text"] for t in snap["texts"]]
        self.assertEqual(labels.count("拍摄"), 1)
        self.assertNotIn("OffscreenHidden", labels)
        self.assertNotIn("path", snap["texts"][0])
        self.assertEqual(snap["texts"][0]["node"], "StartButton/Text")

        tap_ok = handle_rpc(
            self.client,
            {
                "jsonrpc": "2.0",
                "id": 21,
                "method": "tools/call",
                "params": {"name": "gaku_tap_text", "arguments": {"text": "拍摄", "offset_y": -35}},
            },
        )
        self.assertFalse(tap_ok["result"]["isError"])
        self.assertEqual(self.state.taps[-1]["x"], 208)
        self.assertEqual(self.state.taps[-1]["y"], 547)

        tap_blocked = handle_rpc(
            self.client,
            {
                "jsonrpc": "2.0",
                "id": 22,
                "method": "tools/call",
                "params": {"name": "gaku_tap_text", "arguments": {"text": "宝石12300"}},
            },
        )
        self.assertTrue(tap_blocked["result"]["isError"])
        self.assertIn("Blocked", tap_blocked["result"]["content"][0]["text"])

        wait_resp = handle_rpc(
            self.client,
            {
                "jsonrpc": "2.0",
                "id": 23,
                "method": "tools/call",
                "params": {
                    "name": "gaku_wait_for",
                    "arguments": {"active_scene": "HomeScene", "ui_text": "拍摄", "motion_ready": True, "poll_ms": 50, "timeout_s": 2.0},
                },
            },
        )
        self.assertFalse(wait_resp["result"]["isError"])
        wait_payload = json.loads(wait_resp["result"]["content"][0]["text"])
        self.assertTrue(wait_payload["ok"])
        self.assertEqual(wait_payload["matchedText"]["center"], [208, 582])

        diff_resp = handle_rpc(
            self.client,
            {
                "jsonrpc": "2.0",
                "id": 24,
                "method": "tools/call",
                "params": {
                    "name": "gaku_capture_diff",
                    "arguments": {
                        "delay_ms": 0,
                        "threshold": 10,
                        "method": "present",
                        "rois": [
                            {"name": "still_left", "rect": [0, 0, 2, 2]},
                            {"name": "moving_right", "rect": [2, 0, 2, 2]},
                        ],
                    },
                },
            },
        )
        self.assertFalse(diff_resp["result"]["isError"])
        diff_payload = json.loads(diff_resp["result"]["content"][0]["text"])
        self.assertNotIn("paths", diff_payload)
        self.assertTrue(diff_payload["rois"][0]["identical"])
        self.assertEqual(diff_payload["rois"][1]["maxAbsDiff"], 25)
        self.assertEqual(diff_payload["rois"][1]["gtThresholdPct"], 100.0)

        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / "gakuloader.log"
            log_file.write_text("INFO Boot\nINFO [PhotoEnsembleSlot] built=1\nWARN noise\n", encoding="utf-8")
            log_resp = handle_rpc(
                self.client,
                {
                    "jsonrpc": "2.0",
                    "id": 25,
                    "method": "tools/call",
                    "params": {"name": "gaku_log_tail", "arguments": {"log_path": str(log_file), "pattern": "PhotoEnsembleSlot"}},
                },
            )
            self.assertFalse(log_resp["result"]["isError"])
            log_payload = json.loads(log_resp["result"]["content"][0]["text"])
            self.assertEqual(log_payload["returnedLines"], 1)
            self.assertIn("built=1", log_payload["lines"][0])

    def test_zero_dependency_stdlib_fallback_and_list_changed(self) -> None:
        # 1. Verify bare stdlib execution with numpy, PIL, and cv2 explicitly blocked via meta_path
        with tempfile.TemporaryDirectory() as tmp:
            script = (
                "import builtins, json, os, sys\n"
                "from pathlib import Path\n"
                "class _Blocker:\n"
                "    def find_spec(self, fullname, path=None, target=None):\n"
                "        root = fullname.split('.')[0]\n"
                "        if root in ('numpy', 'PIL', 'cv2'):\n"
                "            raise ImportError(f'blocked {fullname}')\n"
                "        return None\n"
                "sys.meta_path.insert(0, _Blocker())\n"
                f"sys.path.insert(0, {str(HERE)!r})\n"
                "import client, gaku_mcp_server\n"
                "c = client.GakuAutoToolsClient()\n"
                "cap = gaku_mcp_server.handle_rpc(c, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', "
                f"'params': {{'name': 'gaku_capture_window', 'arguments': {{'output_dir': {tmp!r}, 'name': 'stdlib.png', 'method': 'present'}}}}}})\n"
                "diff = gaku_mcp_server.handle_rpc(c, {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', "
                "'params': {'name': 'gaku_capture_diff', 'arguments': {'delay_ms': 0, 'threshold': 10, 'method': 'present', "
                "'rois': [{'name': 'left', 'rect': [0, 0, 2, 2]}, {'name': 'right', 'rect': [2, 0, 2, 2]}]}}})\n"
                "print(json.dumps({'cap': json.loads(cap['result']['content'][0]['text']), 'diff': json.loads(diff['result']['content'][0]['text'])}))\n"
            )
            env = dict(os.environ)
            env["GAKU_AUTOTOOLS_URL"] = f"http://127.0.0.1:{self.port}"
            env["GAKU_AUTOTOOLS_TOKEN"] = "test-tok"
            res = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, res.stderr)
            out = json.loads(res.stdout.strip())
            png_path = Path(out["cap"]["path"])
            self.assertTrue(png_path.is_file())
            self.assertTrue(png_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertTrue(out["diff"]["rois"][0]["identical"])
            self.assertEqual(out["diff"]["rois"][1]["maxAbsDiff"], 25)
            self.assertEqual(out["diff"]["rois"][1]["gtThresholdPct"], 100.0)

        # 2. Verify notifications/tools/list_changed emitted when dynamic tool set changes across calls
        saved_tools = list(self.state.dynamic_tools)
        self.state.dynamic_tools = [t for t in saved_tools if not t["name"].startswith("motion.")]
        env = dict(os.environ)
        env["GAKU_AUTOTOOLS_URL"] = f"http://127.0.0.1:{self.port}"
        env["GAKU_AUTOTOOLS_TOKEN"] = "test-tok"
        with subprocess.Popen(
            [sys.executable, str(HERE / "gaku_mcp_server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        ) as proc:
            assert proc.stdin and proc.stdout and proc.stderr
            proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n").encode("utf-8"))
            proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}) + "\n").encode("utf-8"))
            proc.stdin.flush()
            _init_line = json.loads(proc.stdout.readline().decode("utf-8"))
            _list_line = json.loads(proc.stdout.readline().decode("utf-8"))
            self.assertFalse(any(t["name"] == "gaku_motion_load" for t in _list_line["result"]["tools"]))

            # Simulate plugin registering motion tools after MCP client initialized
            self.state.dynamic_tools = saved_tools
            proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "gaku_status", "arguments": {}}}) + "\n").encode("utf-8"))
            proc.stdin.flush()
            _status_line = json.loads(proc.stdout.readline().decode("utf-8"))
            notif_line = json.loads(proc.stdout.readline().decode("utf-8"))
            self.assertEqual(notif_line.get("method"), "notifications/tools/list_changed")
            proc.stdin.close()
            proc.stdout.close()
            proc.stderr.close()
            proc.wait(timeout=5)

    def test_hardened_tap_text_safety_uniqueness_and_verification(self) -> None:
        # 1. Covers extended danger labels (清除全部缓存, 删除本地数据)
        for label in ("清除全部缓存", "删除本地数据"):
            with self.assertRaises(GakuProtocolError if False else Exception) as ctx:
                self.client.tap_text(label)
            self.assertIn("Blocked", str(ctx.exception))

        # 2. Exact match '确定' wins over body text '将拍摄准备内容全部随机设置。确定吗？'
        res_exact = self.client.tap_text("确定")
        self.assertTrue(res_exact["ok"])
        self.assertEqual(res_exact["matched"]["text"], "确定")
        self.assertEqual((self.state.taps[-1]["x"], self.state.taps[-1]["y"]), (290, 448))

        # 3. Ambiguous multi-match rejected cleanly when require_unique=True
        amb = self.client.tap_text("菜单", require_unique=True)
        self.assertFalse(amb["ok"])
        self.assertEqual(amb["matchCount"], 2)
        self.assertIn("Ambiguous", amb["error"])

        # 4. Precondition mismatch rejects without tapping
        pre_count = len(self.state.taps)
        pre_fail = self.client.tap_text("确定", expected_scene="Photography")
        self.assertFalse(pre_fail["ok"])
        self.assertIn("Precondition mismatch", pre_fail["error"])
        self.assertEqual(len(self.state.taps), pre_count)

        # 5. Post-tap verification reports verification state cleanly
        ver_ok = self.client.tap_text("确定", verify_after_ms=10, verify_text_gone=False)
        self.assertTrue(ver_ok["ok"])
        self.assertTrue(ver_ok["verification"]["verified"])
        ver_fail = self.client.tap_text("确定", verify_after_ms=10, verify_text_gone=True)
        self.assertFalse(ver_fail["ok"])
        self.assertFalse(ver_fail["verification"]["textGone"])

    def test_stage2_frame_metadata_doctor_and_repro_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # 1. save_window_png & capture_diff preserve frameSource / unityFrame / motionContext
            png_res = self.client.save_window_png(tmp_path / "shot.png", method="present")
            self.assertEqual(png_res["frameSource"], "present")
            self.assertGreater(png_res["unityFrame"], 70)

            diff_res = self.client.capture_diff(
                delay_ms=0,
                method="present",
                require_same_source=True,
                include_motion_context=True,
            )
            self.assertTrue(diff_res["sameSource"])
            self.assertEqual(len(diff_res["frames"]), 2)
            self.assertEqual(diff_res["frames"][0]["frameSource"], "present")
            self.assertGreater(diff_res["frames"][1]["unityFrame"], diff_res["frames"][0]["unityFrame"])
            self.assertIn("before", diff_res["motionContext"])
            self.assertEqual(diff_res["motionContext"]["after"]["motionStatus"]["loadedMotionKey"], "dance_jump")
            self.assertEqual(diff_res["motionContext"]["after"]["physics"]["solvedBones"], 12)

            # Mismatched source between frames triggers clear error when require_same_source=True
            self.state.frame_sources = ["screenshotmanager", "present"]
            with self.assertRaises(GakuClientError) as src_ctx:
                self.client.capture_diff(delay_ms=0, method="present", require_same_source=True)
            self.assertIn("source changed", str(src_ctx.exception))

            # 2. doctor.run_doctor checks fake game installation online and offline
            game_dir = tmp_path / "game"
            plugins_dir = game_dir / "GakuLoader" / "plugins"
            cfg_dir = game_dir / "GakuLoader" / "Configs"
            logs_dir = game_dir / "GakuLoader" / "Logs"
            plugins_dir.mkdir(parents=True)
            cfg_dir.mkdir(parents=True)
            logs_dir.mkdir(parents=True)
            (game_dir / "gakumas.exe").write_bytes(b"MZ")
            (game_dir / "version.dll").write_bytes(b"VER")
            (plugins_dir / "GakuAutoTools.dll").write_bytes(b"AUTO")
            (plugins_dir / "GakuMotion.dll").write_bytes(b"MOT")
            (plugins_dir / "ScreenshotManager.dll").write_bytes(b"SCR")
            ini_file = cfg_dir / "gakuloader.ini"
            ini_file.write_text(
                "[plugins]\nGakuAutoTools.dll = true\nGakuMotion.dll = true\nScreenshotManager.dll = true\n",
                encoding="utf-8",
            )
            log_file = logs_dir / "gakuloader.log"
            log_file.write_text("[info] GakuAutoTools initialized\n", encoding="utf-8")

            doc_online = run_doctor(self.client, game_root=game_dir, ini_path=ini_file, log_path=log_file)
            self.assertTrue(doc_online["summary"]["ok"])
            self.assertTrue(doc_online["summary"]["online"])
            self.assertEqual(doc_online["summary"]["errors"], 0)
            self.assertIn("gakumotion", doc_online["plugins"]["registeredOwners"])

            offline_client = GakuAutoToolsClient(base_url="http://127.0.0.1:1")
            doc_offline = run_doctor(offline_client, game_root=game_dir, ini_path=ini_file, log_path=log_file)
            self.assertFalse(doc_offline["summary"]["online"])
            self.assertTrue(doc_offline["summary"]["ok"])

            bom_ini_file = cfg_dir / "gakuloader_bom.ini"
            bom_ini_file.write_text(
                "[appearance]\ntheme=AppleLight\n[plugins]\nGakuAutoTools.dll = true\nGakuMotion.dll = true\n",
                encoding="utf-8-sig",
            )
            doc_bom = run_doctor(self.client, game_root=game_dir, ini_path=bom_ini_file, log_path=log_file)
            self.assertTrue(doc_bom["summary"]["ok"])
            self.assertEqual(doc_bom["plugins"]["ini"]["GakuAutoTools.dll"], "true")

            dup_ini_file = cfg_dir / "gakuloader_dup.ini"
            dup_ini_file.write_bytes(
                b"\xef\xbb\xbf[appearance]\r\ntheme=Dark\r\n"
                b"[plugins]\r\nGakuAutoTools.dll=true\r\n"
                b"[appearance]\r\ntheme=PaperAndInk\r\n"
            )
            doc_dup = run_doctor(self.client, game_root=game_dir, ini_path=dup_ini_file, log_path=log_file)
            self.assertTrue(doc_dup["summary"]["ok"])
            self.assertEqual(doc_dup["plugins"]["ini"]["GakuAutoTools.dll"], "true")

            # 3. collect_repro_bundle produces self-contained artifacts & replayCommand
            bundle = collect_repro_bundle(
                self.client,
                tmp_path / "bundles",
                name="jump_jitter",
                motion_key="dance_jump",
                time_seconds=1.5,
                slot_index=0,
                pause=True,
                delay_ms=0,
                method="present",
                rois=[{"name": "right", "rect": [2, 0, 2, 2]}],
                capture_3d=True,
                note="stage2 unit repro",
                settle_ms=0,
                game_root=game_dir,
                ini_path=ini_file,
                log_path=log_file,
            )
            self.assertTrue(bundle["ok"])
            evidence_path = Path(bundle["evidencePath"])
            summary_path = Path(bundle["summaryPath"])
            self.assertTrue(evidence_path.is_file())
            self.assertTrue(summary_path.is_file())
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            self.assertEqual(evidence["name"], "jump_jitter")
            self.assertIn("repro_bundle.py", evidence["replayCommand"])
            self.assertEqual(evidence["diagnostics"]["physics"]["solvedBones"], 12)
            self.assertEqual({a["role"] for a in bundle["artifacts"]}, {"window_t0", "window_t1", "capture_3d"})
            for art in bundle["artifacts"]:
                self.assertTrue(Path(art["path"]).is_file())
                self.assertEqual(len(art["sha256"]), 64)

            # 4. MCP static tools gaku_doctor, gaku_repro_bundle, and gaku_capture_diff extensions
            listed_tools = handle_rpc(self.client, {"jsonrpc": "2.0", "id": 10, "method": "tools/list", "params": {}})["result"]["tools"]
            listed_by_name = {t["name"]: t for t in listed_tools}
            self.assertIn("gaku_doctor", listed_by_name)
            self.assertIn("gaku_repro_bundle", listed_by_name)
            repro_props = listed_by_name["gaku_repro_bundle"]["inputSchema"]["properties"]
            for opt_key in ("game_root", "ini_path", "log_path"):
                self.assertIn(opt_key, repro_props)
                self.assertEqual(repro_props[opt_key]["type"], "string")

            mcp_diff = handle_rpc(
                self.client,
                {
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {
                        "name": "gaku_capture_diff",
                        "arguments": {"delay_ms": 0, "method": "present", "require_same_source": True, "include_motion_context": True},
                    },
                },
            )
            mcp_diff_payload = json.loads(mcp_diff["result"]["content"][0]["text"])
            self.assertTrue(mcp_diff_payload["sameSource"])
            self.assertIn("motionContext", mcp_diff_payload)

            mcp_doc = handle_rpc(
                self.client,
                {
                    "jsonrpc": "2.0",
                    "id": 12,
                    "method": "tools/call",
                    "params": {"name": "gaku_doctor", "arguments": {"game_root": str(game_dir), "ini_path": str(ini_file), "log_path": str(log_file)}},
                },
            )
            self.assertTrue(json.loads(mcp_doc["result"]["content"][0]["text"])["summary"]["online"])

            mcp_bundle = handle_rpc(
                self.client,
                {
                    "jsonrpc": "2.0",
                    "id": 13,
                    "method": "tools/call",
                    "params": {
                        "name": "gaku_repro_bundle",
                        "arguments": {
                            "output_dir": str(tmp_path / "mcp_bundles"),
                            "name": "mcp_repro",
                            "delay_ms": 0,
                            "settle_ms": 0,
                            "game_root": str(game_dir),
                            "ini_path": str(ini_file),
                            "log_path": str(log_file),
                        },
                    },
                },
            )
            mcp_bundle_payload = json.loads(mcp_bundle["result"]["content"][0]["text"])
            self.assertTrue(Path(mcp_bundle_payload["evidencePath"]).is_file())
            mcp_evidence = json.loads(Path(mcp_bundle_payload["evidencePath"]).read_text(encoding="utf-8"))
            self.assertEqual(mcp_evidence["doctorPaths"]["iniPath"], str(ini_file))
            self.assertEqual(mcp_evidence["doctorPaths"]["gameRoot"], str(game_dir))
            self.assertEqual(mcp_evidence["doctorPaths"]["logPath"], str(log_file))

            # Explicit JSON null arguments in gaku_repro_bundle must fall back to defaults cleanly
            import doctor as doctor_mod
            with mock.patch.object(doctor_mod, "discover_game_paths", return_value={}):
                mcp_null_bundle = handle_rpc(
                    self.client,
                    {
                        "jsonrpc": "2.0",
                        "id": 14,
                        "method": "tools/call",
                        "params": {
                            "name": "gaku_repro_bundle",
                            "arguments": {
                                "output_dir": str(tmp_path / "mcp_null_bundles"),
                                "name": None,
                                "motion_key": None,
                                "method": None,
                                "note": None,
                                "delay_ms": None,
                                "threshold": None,
                                "settle_ms": None,
                                "pause": None,
                                "capture_3d": None,
                                "include_face": None,
                                "include_burst": None,
                                "game_root": None,
                                "ini_path": None,
                                "log_path": None,
                            },
                        },
                    },
                )
            self.assertFalse(mcp_null_bundle["result"]["isError"])
            null_payload = json.loads(mcp_null_bundle["result"]["content"][0]["text"])
            self.assertTrue(null_payload["ok"])
            null_evidence = json.loads(Path(null_payload["evidencePath"]).read_text(encoding="utf-8"))
            self.assertEqual(null_evidence["name"], "motion_repro")
            self.assertEqual(null_evidence["note"], "")
            self.assertEqual(null_evidence["diff"]["delayMs"], 500)
            self.assertEqual(null_evidence["diff"]["threshold"], 10)
            self.assertEqual(null_evidence["diff"]["sources"], ["present", "present"])
            self.assertFalse(any(act.get("step") == "motion.load" for act in null_evidence["actions"]))
            self.assertNotEqual(null_evidence["doctorPaths"].get("gameRoot"), "None")
            self.assertNotEqual(null_evidence["doctorPaths"].get("iniPath"), "None")
            self.assertNotEqual(null_evidence["doctorPaths"].get("logPath"), "None")

            # 5. Pure-stdlib subprocess execution of doctor.main and repro_bundle.main with numpy/PIL/cv2 blocked
            stdlib_script = (
                "import importlib.abc, json, sys\n"
                "class _Blocker(importlib.abc.MetaPathFinder):\n"
                "    def find_spec(self, fullname, path=None, target=None):\n"
                "        if fullname.split('.')[0] in ('numpy', 'PIL', 'cv2'):\n"
                "            raise ImportError(f'blocked {fullname}')\n"
                "        return None\n"
                "sys.meta_path.insert(0, _Blocker())\n"
                f"sys.path.insert(0, {str(HERE)!r})\n"
                "import doctor, repro_bundle\n"
                f"rc_doc = doctor.main(['--game-root', {str(game_dir)!r}, '--ini', {str(ini_file)!r}, '--log', {str(log_file)!r}, '--json'])\n"
                f"rc_rep = repro_bundle.main(['--out', {str(tmp_path / 'cli_bundles')!r}, '--name', 'cli_pure', '--delay-ms', '0'])\n"
                "assert rc_doc == 0 and rc_rep == 0, (rc_doc, rc_rep)\n"
            )
            env = dict(os.environ)
            env["GAKU_AUTOTOOLS_URL"] = f"http://127.0.0.1:{self.port}"
            env["GAKU_AUTOTOOLS_TOKEN"] = "test-tok"
            env["GAKU_GAME_ROOT"] = str(game_dir)
            env["GAKU_LOADER_INI"] = str(ini_file)
            env["GAKU_LOADER_LOG"] = str(log_file)
            cli_res = subprocess.run([sys.executable, "-c", stdlib_script], env=env, capture_output=True, text=True, check=False)
            self.assertEqual(cli_res.returncode, 0, cli_res.stderr)

    def test_screenmanager_registry_cleanup_and_lifecycle_defaults(self) -> None:
        # 1. Clean portrait store -> no-op
        clean_store = {
            "Screenmanager Resolution Width_h182942802": (540, 4),
            "Screenmanager Resolution Height_h2627697771": (960, 4),
            "Screenmanager Resolution Window Width_h2524650974": (540, 4),
            "Screenmanager Resolution Window Height_h1684712807": (960, 4),
            "Screenmanager Fullscreen mode_h3630240806": (3, 4),
            "Screenmanager Resolution Use Native_h1405027254": (0, 4),
            "Screenmanager Resolution Width Default_h680557497": (720, 4),
            "UnityGraphicsQuality_h1669003810": (4, 4),
        }
        insp_clean = inspect_screenmanager_registry(_store=clean_store)
        self.assertTrue(insp_clean["clean"])
        self.assertEqual(insp_clean["anomalies"], [])
        noop = cleanup_screenmanager_registry(_store=clean_store)
        self.assertFalse(noop["cleaned"])
        self.assertEqual(noop["reason"], "already_clean")

        # 2. Stale landscape 960x540 + fullscreen mode residue -> repaired without touching unrelated keys
        dirty_store = {
            "Screenmanager Resolution Width_h182942802": (960, 4),
            "Screenmanager Resolution Height_h2627697771": (540, 4),
            "Screenmanager Resolution Window Width_h2524650974": (960, 4),
            "Screenmanager Resolution Window Height_h1684712807": (540, 4),
            "Screenmanager Fullscreen mode_h3630240806": (1, 4),
            "Screenmanager Resolution Use Native_h1405027254": (1, 4),
            "Screenmanager Resolution Width Default_h680557497": (720, 4),
            "UnityGraphicsQuality_h1669003810": (4, 4),
            "UUID_h2089085384": (b"keep-me\x00", 3),
        }
        insp_dirty = inspect_screenmanager_registry(_store=dirty_store)
        self.assertFalse(insp_dirty["clean"])
        self.assertIn("landscape_resolution", insp_dirty["anomalies"])
        self.assertIn("landscape_window_size", insp_dirty["anomalies"])
        self.assertIn("non_windowed_fullscreen_mode", insp_dirty["anomalies"])

        repaired = cleanup_screenmanager_registry(_store=dirty_store)
        self.assertTrue(repaired["ok"])
        self.assertTrue(repaired["cleaned"])
        self.assertTrue(repaired["after"]["clean"])
        self.assertEqual(dirty_store["Screenmanager Resolution Width_h182942802"], (540, 4))
        self.assertEqual(dirty_store["Screenmanager Resolution Height_h2627697771"], (960, 4))
        self.assertEqual(dirty_store["Screenmanager Fullscreen mode_h3630240806"], (3, 4))
        self.assertEqual(dirty_store["Screenmanager Resolution Use Native_h1405027254"], (0, 4))
        self.assertEqual(dirty_store["Screenmanager Resolution Width Default_h680557497"], (720, 4))
        self.assertEqual(dirty_store["UnityGraphicsQuality_h1669003810"], (4, 4))
        self.assertEqual(dirty_store["UUID_h2089085384"], (b"keep-me\x00", 3))

        # 3. MCP tool schema defaults for gaku_stop_game and gaku_launch_game
        listed = handle_rpc(self.client, {"jsonrpc": "2.0", "id": 30, "method": "tools/list", "params": {}})["result"]["tools"]
        by_name = {t["name"]: t for t in listed}
        stop_props = by_name["gaku_stop_game"]["inputSchema"]["properties"]
        launch_props = by_name["gaku_launch_game"]["inputSchema"]["properties"]
        self.assertFalse(stop_props["force"]["default"])
        self.assertTrue(stop_props["force_fallback"]["default"])
        self.assertTrue(stop_props["cleanup_registry"]["default"])
        self.assertTrue(launch_props["cleanup_registry"]["default"])

        # 4. stop_game graceful-first (no /F), fallback /F on hang, and explicit force=True
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(client_mod, "cleanup_screenmanager_registry", return_value={"ok": True, "cleaned": True}) as m_clean,
            mock.patch.object(client_mod.subprocess, "run", return_value=subprocess.CompletedProcess(["taskkill"], 0, "SUCCESS", "")) as m_run,
            mock.patch.object(self.client, "health", side_effect=[{"ok": True}, GakuOfflineError("offline")]),
        ):
            res_grace = self.client.stop_game(wait_s=2.0)
            self.assertTrue(res_grace["ok"])
            self.assertEqual(res_grace["mode"], "graceful")
            self.assertFalse(res_grace["forcedFallback"])
            self.assertEqual(m_run.call_args[0][0], ["taskkill", "/IM", "gakumas.exe"])
            m_clean.assert_called_once()

        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(client_mod, "cleanup_screenmanager_registry", return_value={"ok": True, "cleaned": False}) as m_clean2,
            mock.patch.object(client_mod.subprocess, "run", return_value=subprocess.CompletedProcess(["taskkill"], 0, "SUCCESS", "")) as m_run2,
            mock.patch.object(self.client, "health", side_effect=[{"ok": True}, {"ok": True}]),
            mock.patch.object(self.client, "_wait_for_offline", side_effect=[False, True]),
        ):
            res_fb = self.client.stop_game(wait_s=2.0)
            self.assertTrue(res_fb["ok"])
            self.assertEqual(res_fb["mode"], "graceful_then_forced")
            self.assertTrue(res_fb["forcedFallback"])
            self.assertEqual(m_run2.call_count, 2)
            self.assertEqual(m_run2.call_args_list[0][0][0], ["taskkill", "/IM", "gakumas.exe"])
            self.assertEqual(m_run2.call_args_list[1][0][0], ["taskkill", "/IM", "gakumas.exe", "/F"])
            m_clean2.assert_called_once()

        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(client_mod, "cleanup_screenmanager_registry", return_value={"ok": True, "cleaned": False}),
            mock.patch.object(client_mod.subprocess, "run", return_value=subprocess.CompletedProcess(["taskkill"], 0, "SUCCESS", "")) as m_run3,
            mock.patch.object(self.client, "health", side_effect=[{"ok": True}, GakuOfflineError("offline")]),
        ):
            res_force = self.client.stop_game(wait_s=2.0, force=True)
            self.assertTrue(res_force["ok"])
            self.assertEqual(res_force["mode"], "forced")
            self.assertEqual(m_run3.call_args[0][0], ["taskkill", "/IM", "gakumas.exe", "/F"])

        # 5. launch_game pre-launch registry cleanup and doctor screenmanager check
        with tempfile.TemporaryDirectory() as tmp:
            fake_exe = Path(tmp) / "gakumas.exe"
            fake_exe.write_bytes(b"MZ")
            with (
                mock.patch.object(sys, "platform", "win32"),
                mock.patch.object(client_mod, "cleanup_screenmanager_registry", return_value={"ok": True, "cleaned": True, "anomalies": ["landscape_resolution"]}) as m_lclean,
                mock.patch.object(client_mod.GakuAutoToolsClient, "_config_keep_bottom_hint", return_value=False),
                mock.patch.object(client_mod.subprocess, "Popen") as m_popen,
                mock.patch.object(self.client, "health", side_effect=[GakuOfflineError("offline"), {"ok": True}]),
            ):
                lres = self.client.launch_game(fake_exe, wait_s=5.0)
                self.assertTrue(lres["ok"])
                self.assertTrue(lres["registryCleanup"]["cleaned"])
                m_lclean.assert_called_once()
                m_popen.assert_called_once()

            # 6. launch_game(keep_bottom=True, mute=True) + MCP gaku_set_window_guard & gaku_set_mute
            self.assertIn("keep_bottom", launch_props)
            self.assertIn("mute", launch_props)
            self.assertIn("gaku_set_window_guard", by_name)
            self.assertIn("gaku_set_mute", by_name)

            with (
                mock.patch.object(sys, "platform", "win32"),
                mock.patch.object(client_mod, "cleanup_screenmanager_registry", return_value={"ok": True, "cleaned": False}),
                mock.patch.object(client_mod.subprocess, "Popen") as m_popen_bg,
                mock.patch.object(self.client, "health", side_effect=[GakuOfflineError("offline"), {"ok": True}]),
            ):
                fake_si = type("FakeSI", (), {"dwFlags": 0, "wShowWindow": 0})
                with (
                    mock.patch.object(client_mod.subprocess, "STARTUPINFO", fake_si, create=True),
                    mock.patch.object(client_mod.subprocess, "STARTF_USESHOWWINDOW", 1, create=True),
                ):
                    bg_res = self.client.launch_game(fake_exe, wait_s=5.0, keep_bottom=True, mute=True)
                self.assertTrue(bg_res["ok"])
                self.assertTrue(bg_res["windowGuard"]["keepBottom"])
                self.assertTrue(bg_res["windowGuard"]["sentToBottom"])
                self.assertTrue(bg_res["audioMute"]["muted"])
                kw = m_popen_bg.call_args.kwargs
                self.assertEqual(kw["env"]["GAKU_AUTOTOOLS_KEEP_BOTTOM"], "1")
                self.assertEqual(kw["env"]["GAKU_AUTOTOOLS_MUTE"], "1")
                self.assertEqual(kw["startupinfo"].wShowWindow, 4)

            wg_rpc = handle_rpc(
                self.client,
                {
                    "jsonrpc": "2.0",
                    "id": 31,
                    "method": "tools/call",
                    "params": {
                        "name": "gaku_set_window_guard",
                        "arguments": {"keep_bottom": False, "ensure_taskbar": True},
                    },
                },
            )
            wg_payload = json.loads(wg_rpc["result"]["content"][0]["text"])
            self.assertFalse(wg_payload["keepBottom"])
            self.assertTrue(wg_payload["taskbarRefreshed"])

            mute_rpc = handle_rpc(
                self.client,
                {
                    "jsonrpc": "2.0",
                    "id": 32,
                    "method": "tools/call",
                    "params": {"name": "gaku_set_mute", "arguments": {"muted": False}},
                },
            )
            mute_payload = json.loads(mute_rpc["result"]["content"][0]["text"])
            self.assertFalse(mute_payload["muted"])

        import doctor as doctor_mod
        with mock.patch.object(
            doctor_mod,
            "inspect_screenmanager_registry",
            return_value={
                "ok": True,
                "supported": True,
                "exists": True,
                "clean": False,
                "anomalies": ["landscape_resolution"],
                "values": {"width": 960, "height": 540, "fullscreenMode": 3},
            },
        ):
            doc_rep = run_doctor(GakuAutoToolsClient("http://127.0.0.1:1"))
            reg_checks = [c for c in doc_rep["checks"] if c["id"] == "screenmanager_registry"]
            self.assertEqual(len(reg_checks), 1)
            self.assertFalse(reg_checks[0]["ok"])
            self.assertEqual(reg_checks[0]["severity"], "warning")


if __name__ == "__main__":
    unittest.main()
