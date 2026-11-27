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
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from client import (  # noqa: E402
    GakuAutoToolsClient,
    GakuOfflineError,
    GakuProtocolError,
    configure_gakuloader_profile,
)
import gaku_mcp_server  # noqa: E402
from gaku_mcp_server import handle_rpc, registry_name_to_mcp_name  # noqa: E402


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
        self.frame_seq: int = 0
        self.status_calls: int = 0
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
            self.send_header("X-Unity-Frame", str(70 + state.frame_seq))
            self.send_header("X-Frame-Source", "present")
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
                        "ticks": 100 + state.status_calls * 5,
                        "actorTicks": 200,
                        "toolCount": len(state.dynamic_tools),
                        "frameProvider": {"registered": False},
                        "presentCapture": {"hookInstalled": False},
                    },
                )
            elif u.path == "/tools":
                self._send_json(200, {"ok": True, "tools": state.dynamic_tools})
            elif u.path == "/ui/snapshot":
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
            elif self.path == "/call":
                tname = body.get("name", "")
                targs = body.get("arguments") or {}
                state.tool_calls.append({"name": tname, "arguments": targs})
                if tname == "motion.status":
                    self._send_json(200, {"ok": True, "ready": state.status_calls >= 2})
                elif tname == "motion.load":
                    self._send_json(200, {"ok": True, "loaded": targs.get("motionKey", "")})
                elif tname == "motion.scene_nodes":
                    self._send_json(200, {"ok": True, "nodes": [{"name": "StageBackdrop", "active": True}]})
                elif tname == "diag.physics":
                    self._send_json(200, {"ok": True, "available": True, "solvedBones": 12})
                elif tname == "motion.diag_physics":
                    self._send_json(200, {"ok": True, "available": True, "solvedBones": 12})
                elif tname == "screenshot.capture_3d":
                    self._send_json(200, {"ok": True, "path": "C:/mock/3d.png", "width": 1280, "height": 720})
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


if __name__ == "__main__":
    unittest.main()
