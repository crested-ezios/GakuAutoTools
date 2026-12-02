"""Unit tests for Action Trace, Flow Runner, Flow Exporter, and MCP integration (pure stdlib)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from action_trace import load_trace_jsonl  # noqa: E402
from client import GakuAutoToolsClient, GakuClientError  # noqa: E402
from flow_export import export_trace_bundle  # noqa: E402
from flow_runner import main as flow_runner_main, run_flow  # noqa: E402
import gaku_mcp_server  # noqa: E402
from gaku_mcp_server import handle_rpc  # noqa: E402


class _FlowMockState:
    def __init__(self) -> None:
        self.scene = "TitleScene"
        self.top_screen = ""
        self.modal_open = False
        self.modal_dismissed = False
        self.client_w = 540
        self.client_h = 960
        self.taps: list[dict] = []
        self.swipes: list[dict] = []
        self.tool_calls: list[dict] = []
        self.ticks = 100
        self.frame_seq = 0
        self.tools = [
            {"owner": "gaku.autotools", "name": "base.status", "description": "Base status", "inputSchema": {"type": "object"}},
            {"owner": "gakumotion", "name": "motion.status", "description": "Motion status", "inputSchema": {"type": "object"}},
            {"owner": "gakumotion", "name": "motion.load", "description": "Load motion", "inputSchema": {"type": "object"}},
            {"owner": "gakumotion", "name": "diag.physics", "description": "Physics diag", "inputSchema": {"type": "object"}},
            {"owner": "screenshotmanager", "name": "screenshot.capabilities", "description": "Caps", "inputSchema": {"type": "object"}},
        ]


def _make_handler(state: _FlowMockState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def _send_json(self, code: int, obj: dict) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):  # noqa: N802
            u = urlparse(self.path)
            if u.path == "/health":
                self._send_json(200, {"ok": True, "clientWidth": state.client_w, "clientHeight": state.client_h})
            elif u.path == "/status":
                state.ticks += 5
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "ticks": state.ticks,
                        "clientWidth": state.client_w,
                        "clientHeight": state.client_h,
                        "runtimeReady": True,
                        "windowFound": True,
                        "motion": {"ready": state.scene == "DanceRoomScene"},
                    },
                )
            elif u.path == "/tools":
                self._send_json(200, {"ok": True, "tools": state.tools})
            elif u.path == "/frame.raw":
                state.frame_seq += 1
                pix = b"\x10\x20\x30" * 8
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(pix)))
                self.send_header("X-Frame-Width", "4")
                self.send_header("X-Frame-Height", "2")
                self.send_header("X-Frame-Format", "bgr24")
                self.send_header("X-Unity-Frame", str(100 + state.frame_seq))
                self.send_header("X-Frame-Source", "present")
                self.end_headers()
                self.wfile.write(pix)
            elif u.path == "/ui/snapshot":
                texts = []
                buttons = []
                if state.scene == "TitleScene":
                    texts.append(
                        {
                            "text": "TAP TO START",
                            "path": "Canvas/Title/StartButton/Text",
                            "rect": [120, 700, 300, 60],
                            "center": [270, 730],
                        }
                    )
                elif state.scene == "HomeScene":
                    if state.modal_open:
                        texts.extend(
                            [
                                {"text": "初回撮影設定の確認", "path": "Canvas/Modal/Title", "center": [270, 360]},
                                {"text": "OK", "path": "Canvas/Modal/ConfirmBtn/Label", "rect": [220, 580, 100, 44], "center": [270, 602]},
                            ]
                        )
                    else:
                        texts.append(
                            {
                                "text": "撮影",
                                "path": "Canvas/Home/MenuGrid/PhotoBtn/Label",
                                "rect": [180, 570, 60, 24],
                                "center": [210, 582],
                            }
                        )
                        buttons.append(
                            {
                                "name": "StudioIconBtn",
                                "label": "",
                                "path": "Canvas/Home/MenuGrid/PhotoBtn",
                                "rect": [175, 515, 70, 70],
                                "center": [210, 547],
                                "interactable": True,
                            }
                        )
                elif state.scene == "DanceRoomScene":
                    texts.append({"text": "ダンスレッスン室", "path": "Canvas/Studio/Header/Title", "center": [200, 80]})
                    texts.append({"text": "清除全部缓存", "path": "Canvas/Studio/DangerBtn", "center": [200, 220]})

                self._send_json(
                    200,
                    {
                        "ok": True,
                        "runtimeReady": True,
                        "activeScene": state.scene,
                        "topScreen": state.top_screen,
                        "clientWidth": state.client_w,
                        "clientHeight": state.client_h,
                        "texts": texts,
                        "buttons": buttons,
                    },
                )
            else:
                self._send_json(404, {"ok": False, "error": "not found"})

        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            if self.path == "/input/tap":
                state.taps.append(body)
                x, y = int(body.get("x", 0)), int(body.get("y", 0))
                if state.scene == "TitleScene" and 100 <= x <= 420 and 690 <= y <= 780:
                    state.scene = "HomeScene"
                    if not state.modal_dismissed:
                        state.modal_open = True
                        state.top_screen = "FirstSetupPopup"
                elif state.scene == "HomeScene" and state.modal_open and 200 <= x <= 340 and 560 <= y <= 640:
                    state.modal_open = False
                    state.modal_dismissed = True
                    state.top_screen = "HomeTop"
                elif state.scene == "HomeScene" and not state.modal_open and 170 <= x <= 260 and 500 <= y <= 610:
                    state.scene = "DanceRoomScene"
                    state.top_screen = "StudioTop"
                self._send_json(200, {"ok": True, **body})
            elif self.path == "/input/swipe":
                state.swipes.append(body)
                self._send_json(200, {"ok": True, **body})
            elif self.path == "/call":
                tname = str(body.get("name") or "")
                targs = body.get("arguments") or {}
                state.tool_calls.append({"name": tname, "arguments": targs})
                if tname == "motion.status":
                    self._send_json(200, {"ok": True, "ready": state.scene == "DanceRoomScene", "loadedMotionKey": "jump"})
                elif tname == "motion.load":
                    self._send_json(200, {"ok": True, "loaded": targs.get("motion_key", "")})
                elif tname == "diag.physics":
                    self._send_json(200, {"ok": True, "available": True, "solvedBones": 8})
                else:
                    self._send_json(404, {"ok": False, "error": f"Unknown tool: {tname}"})
            else:
                self._send_json(404, {"ok": False, "error": "not found"})

    return Handler


class FlowAndTraceTests(unittest.TestCase):
    def setUp(self) -> None:
        gaku_mcp_server._DYNAMIC_TOOL_MAP.clear()
        self.state = _FlowMockState()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self.state))
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.client = GakuAutoToolsClient(base_url=f"http://127.0.0.1:{self.port}", token="")

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def test_action_trace_and_debrittle_skill_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            trace_file = tmp_path / "session.jsonl"

            # Start explicit tracing with UI snapshot semantic resolution
            st = self.client.recorder.start(log_path=trace_file, session_name="demo", capture_snapshots=True)
            self.assertTrue(st["active"])

            # Wait/status polls inside wait_for should record only 1 wait_for, zero raw status/ui spam
            w = self.client.wait_for(active_scene="TitleScene", timeout_s=2.0, poll_ms=100)
            self.assertTrue(w["ok"])

            # Tap Title via raw coords (recorder must resolve 'TAP TO START' from pre-tap snapshot)
            self.client.tap(270, 730)
            # Dismiss modal on Home via raw coords over OK button
            self.state.modal_open = True
            self.client.tap(270, 602)
            # Tap Home Photo icon slightly above label '拍摄' (icon rect [175, 515, 70, 70] vs label center [210, 582])
            self.client.tap(210, 547)
            # Load motion via call_tool
            self.client.call_tool("motion.load", {"motion_key": "jump_01"})
            self.client.recorder.stop()

            rows = load_trace_jsonl(trace_file)
            ops = [r["op"] for r in rows]
            self.assertEqual(ops, ["wait_for", "tap", "tap", "tap", "call_tool"])
            self.assertEqual(rows[1]["context"]["candidate"]["text"], "TAP TO START")
            self.assertIn("PhotoBtn", rows[3]["context"]["candidate"]["path"])

            # Export trace into .flow.json + portable Antigravity Skill directory
            exported = export_trace_bundle(
                trace_file,
                name="dance_demo",
                description="Go from Title to Dance Room",
                export_skill=True,
                skill_root_dir=tmp_path / "skills",
            )
            self.assertTrue(exported["ok"])
            self.assertGreaterEqual(exported["debrittleReport"]["convertedTapToText"], 2)
            self.assertGreaterEqual(exported["debrittleReport"]["convertedTapToNode"], 1)
            skill_path = Path(exported["skillPath"])
            script_path = Path(exported["scriptPath"])
            flow_path = Path(exported["flowPath"])
            self.assertTrue(skill_path.is_file())
            self.assertTrue(script_path.is_file())
            self.assertTrue(flow_path.is_file())
            self.assertIn("name: gakumas-dance-demo", skill_path.read_text(encoding="utf-8"))

            # Reset mock game back to Title (popup won't re-open since modal_dismissed=True; exported when/optional skips OK cleanly!)
            self.state.scene = "TitleScene"
            self.state.modal_open = False
            self.state.modal_dismissed = True
            self.state.top_screen = ""
            cli_env = dict(os.environ)
            cli_env["GAKU_AUTOTOOLS_CAPTURES"] = str(tmp_path / "cli_caps")
            res_cli = subprocess.run(
                [sys.executable, str(script_path), "--url", f"http://127.0.0.1:{self.port}"],
                env=cli_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_cli.returncode, 0, res_cli.stderr + res_cli.stdout)
            self.assertEqual(self.state.scene, "DanceRoomScene")

    def test_flow_modals_params_scaling_and_fail_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            flow = {
                "schemaVersion": 1,
                "name": "studio_entry",
                "baseSize": [540, 960],
                "params": {
                    "motion_key": {"type": "string", "default": "beyond_the_way"},
                    "skip_optional": {"type": "bool", "default": False},
                },
                "on_modals": [
                    {
                        "name": "dismiss_first_setup",
                        "when": {"ui_text_any": ["OK", "確定"]},
                        "actions": [{"action": "tap_text", "text": ["OK", "確定"], "exact": True}],
                        "max_triggers": 2,
                    }
                ],
                "steps": [
                    {"id": "wait_title", "action": "wait_for", "active_scene": "TitleScene", "timeout_s": 2.0},
                    {"id": "enter_home", "action": "tap_text", "text": ["TAP TO START", "タップ"]},
                    # Now modal_open is True on HomeScene! tap_text for Photo should fail once, trigger on_modals, then succeed!
                    {"id": "enter_studio", "action": "tap_text", "text": ["拍摄", "撮影"], "exact": True, "offset_y": -35},
                    {"id": "wait_studio", "action": "wait_for", "active_scene": "DanceRoomScene", "motion_ready": True, "timeout_s": 3.0},
                    {
                        "id": "optional_skipped",
                        "action": "sleep",
                        "ms": 10,
                        "when": {"param_truthy": "skip_optional"},
                    },
                    {"id": "load_song", "action": "call_tool", "tool": "motion.load", "arguments": {"motion_key": "${motion_key}"}},
                    # Verify tap_ratio adapts cleanly if window scales to 1080x1920
                    {"id": "ratio_tap", "action": "tap_ratio", "rx": 0.5, "ry": 0.5},
                    {"id": "assert_done", "action": "assert", "active_scene": "DanceRoomScene", "ui_text": "ダンスレッスン室"},
                ],
            }

            # Dry-run resolves params without executing
            dry = run_flow(self.client, flow, params={"motion_key": "jump_param"}, dry_run=True)
            self.assertTrue(dry["ok"])
            self.assertEqual(dry["params"]["motion_key"], "jump_param")
            self.assertEqual(dry["steps"][5]["arguments"]["motion_key"], "jump_param")

            # Live run should dismiss FirstSetupPopup via on_modals and finish on DanceRoomScene
            self.state.client_w, self.state.client_h = 1080, 1920
            res = run_flow(self.client, flow, params={"motion_key": "jump_param"}, capture_dir=tmp_path)
            self.assertTrue(res["ok"], res)
            self.assertEqual(len(res["modalsHandled"]), 1)
            self.assertEqual(res["modalsHandled"][0]["name"], "dismiss_first_setup")
            skipped = [s for s in res["steps"] if s["id"] == "optional_skipped"][0]
            self.assertEqual(skipped["status"], "skipped")
            self.assertEqual((self.state.taps[-1]["x"], self.state.taps[-1]["y"]), (540, 960))
            self.assertEqual(self.state.tool_calls[-1]["arguments"]["motion_key"], "jump_param")

            # Failing flow emits failureSnapshot + failureCapturePath
            bad_flow = {
                "schemaVersion": 1,
                "name": "failing_flow",
                "steps": [{"id": "missing_btn", "action": "tap_text", "text": "不存在的按钮"}],
            }
            fail_res = run_flow(self.client, bad_flow, capture_dir=tmp_path, capture_on_fail=True)
            self.assertFalse(fail_res["ok"])
            self.assertEqual(fail_res["failedStep"], "missing_btn")
            self.assertIn("failureSnapshot", fail_res)
            self.assertTrue(Path(fail_res["failureCapturePath"]).is_file())

            # Safety guard still blocks destructive labels inside flows
            danger_flow = {
                "schemaVersion": 1,
                "name": "danger_flow",
                "steps": [{"action": "tap_text", "text": "清除全部缓存"}],
            }
            with self.assertRaises(GakuClientError) as dctx:
                run_flow(self.client, danger_flow, capture_dir=tmp_path, capture_on_fail=False)
            self.assertIn("Blocked", str(dctx.exception))

    def test_mcp_trace_and_flow_tools_pure_stdlib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            env = dict(os.environ)
            env["GAKU_AUTOTOOLS_URL"] = f"http://127.0.0.1:{self.port}"
            env["GAKU_AUTOTOOLS_TOKEN"] = ""
            env["GAKU_AUTOTOOLS_CAPTURES"] = str(tmp_path / "caps")
            env["GAKU_FLOWS_DIR"] = str(tmp_path / "flows")

            # Seed one flow file in GAKU_FLOWS_DIR
            flows_dir = tmp_path / "flows"
            flows_dir.mkdir(parents=True)
            (flows_dir / "title_only.flow.json").write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "name": "title_only",
                        "steps": [{"action": "wait_for", "active_scene": "TitleScene", "timeout_s": 2.0}],
                    }
                ),
                encoding="utf-8",
            )

            # Verify MCP tool listing includes our 4 new tools
            tools_resp = handle_rpc(self.client, {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
            tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
            for required_tool in ("gaku_trace", "gaku_flow_list", "gaku_flow_run", "gaku_flow_export"):
                self.assertIn(required_tool, tool_names)

            # Pure-stdlib subprocess blocking numpy/PIL/cv2 runs gaku_trace -> gaku_tap -> gaku_flow_export -> gaku_flow_run
            script = (
                "import importlib.abc, json, os, sys\n"
                "class _Blocker(importlib.abc.MetaPathFinder):\n"
                "    def find_spec(self, fullname, path=None, target=None):\n"
                "        if fullname.split('.')[0] in ('numpy', 'PIL', 'cv2'):\n"
                "            raise ImportError(f'blocked {fullname}')\n"
                "        return None\n"
                "sys.meta_path.insert(0, _Blocker())\n"
                f"sys.path.insert(0, {str(HERE)!r})\n"
                "import client, gaku_mcp_server\n"
                "c = client.GakuAutoToolsClient()\n"
                "def call(n, a):\n"
                "    r = gaku_mcp_server.handle_rpc(c, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': n, 'arguments': a}})\n"
                "    assert not r['result']['isError'], r\n"
                "    return json.loads(r['result']['content'][0]['text'])\n"
                "lst = call('gaku_flow_list', {})\n"
                "assert lst['count'] >= 1\n"
                "call('gaku_trace', {'action': 'start', 'session_name': 'mcp_sub'})\n"
                "call('gaku_tap', {'x': 270, 'y': 730})\n"
                "rec = call('gaku_trace', {'action': 'recent', 'limit': 10})\n"
                "assert rec['count'] == 1\n"
                f"exp = call('gaku_flow_export', {{'name': 'sub_flow', 'output_flow_path': {str(tmp_path / 'flows' / 'sub.flow.json')!r}}})\n"
                "assert [s['action'] for s in exp['flow']['steps']] == ['wait_for', 'tap_text'], exp\n"
                "assert exp['flow']['steps'][1]['text'] == 'TAP TO START'\n"
                "run_res = call('gaku_flow_run', {'flow': 'title_only', 'dry_run': True})\n"
                "assert run_res['dryRun'] is True\n"
            )
            res = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)

            # Verify CLI list/dry-run works cleanly
            rc = flow_runner_main(["run", str(flows_dir / "title_only.flow.json"), "--dry-run", "--json"])
            self.assertEqual(rc, 0)

    def test_title_to_home_retries_title_tap_and_handles_timeout_modal_during_wait(self) -> None:
        title_state = {
            "scene": "Title",
            "top_screen": "",
            "ticks": 200,
            "tap_count": 0,
            "snapshot_calls": 0,
            "error_modal": False,
            "error_retried": False,
            "transient_503": True,
            "promo_open": False,
            "taps": [],
        }

        class TitleHandler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def _send_json(self, code: int, obj: dict) -> None:
                raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):  # noqa: N802
                u = urlparse(self.path)
                if u.path == "/health":
                    self._send_json(200, {"ok": True, "clientWidth": 541, "clientHeight": 961})
                elif u.path == "/status":
                    title_state["ticks"] += 5
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "ticks": title_state["ticks"],
                            "clientWidth": 541,
                            "clientHeight": 961,
                            "runtimeReady": True,
                            "windowFound": True,
                        },
                    )
                elif u.path == "/ui/snapshot":
                    title_state["snapshot_calls"] += 1
                    if title_state["scene"] == "Title" and title_state["error_modal"] and title_state["transient_503"]:
                        title_state["transient_503"] = False
                        self._send_json(503, {"ok": False, "error": "Timed out waiting for Unity main thread"})
                        return
                    texts = []
                    if title_state["scene"] == "Title":
                        if title_state["error_modal"]:
                            texts.extend(
                                [
                                    {"text": "通信错误", "path": "SheetRoot/Title", "center": [270, 704]},
                                    {"text": "是否重试？\n( FBR_ERR_TIMEOUT )", "path": "ContentRoot/Description", "center": [270, 778]},
                                    {"text": "取消", "path": "Cancel/Main/Text", "center": [180, 870]},
                                    {"text": "是", "path": "Execute/Main/Text", "center": [393, 870]},
                                ]
                            )
                        elif title_state["tap_count"] < 2:
                            # Blinking TAP TO START: drop every 2nd snapshot on Title to mimic CanvasGroup alpha blink
                            if title_state["snapshot_calls"] % 2 == 1:
                                texts.append(
                                    {
                                        "text": "TAP TO START ",
                                        "path": "Canvas/TapToStartArea/TapStartBase/TapLabel",
                                        "rect": [120, 763, 300, 27],
                                        "center": [270, 776],
                                    }
                                )
                    elif title_state["scene"] == "Home":
                        if title_state["promo_open"]:
                            texts.append({"text": "前往扭蛋", "path": "Banner/Button/Label", "center": [270, 820]})
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "runtimeReady": True,
                            "activeScene": title_state["scene"],
                            "topScreen": title_state["top_screen"],
                            "clientWidth": 541,
                            "clientHeight": 961,
                            "texts": texts,
                            "buttons": [],
                        },
                    )
                else:
                    self._send_json(404, {"ok": False, "error": "not found"})

            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
                if self.path == "/input/tap":
                    title_state["taps"].append(body)
                    x, y = int(body.get("x", 0)), int(body.get("y", 0))
                    if title_state["scene"] == "Title" and not title_state["error_modal"]:
                        if 100 <= x <= 440 and 740 <= y <= 820:
                            title_state["tap_count"] += 1
                            if title_state["tap_count"] >= 2:
                                title_state["error_modal"] = True
                    elif title_state["scene"] == "Title" and title_state["error_modal"]:
                        if 340 <= x <= 450 and 840 <= y <= 900:
                            title_state["error_modal"] = False
                            title_state["error_retried"] = True
                            title_state["scene"] = "Home"
                            title_state["top_screen"] = "HomeTopScreenPresenter"
                            title_state["promo_open"] = True
                    elif title_state["scene"] == "Home" and title_state["promo_open"]:
                        if 200 <= x <= 340 and 880 <= y <= 950:
                            title_state["promo_open"] = False
                    self._send_json(200, {"ok": True, **body})
                else:
                    self._send_json(404, {"ok": False, "error": "not found"})

        srv = ThreadingHTTPServer(("127.0.0.1", 0), TitleHandler)
        thr = threading.Thread(target=srv.serve_forever, daemon=True)
        thr.start()
        try:
            cli = GakuAutoToolsClient(base_url=f"http://127.0.0.1:{srv.server_port}", token="")
            flow_doc = json.loads((HERE.parent / "flows" / "title_to_home.flow.json").read_text(encoding="utf-8"))
            # Shrink sleep waits for fast unit execution while keeping exact step structure
            for st in flow_doc["steps"]:
                if "wait_ms" in st:
                    st["wait_ms"] = 50
                if st["id"] in ("wait_runtime_alive", "wait_title_if_not_home", "wait_home_scene"):
                    st["timeout_s"] = 5.0
                    st["poll_ms"] = 100
                elif st["id"].startswith("check_title_still_idle"):
                    st["timeout_s"] = 1.0
                    st["poll_ms"] = 100
            for m in flow_doc["on_modals"]:
                for act in m["actions"]:
                    if "wait_ms" in act:
                        act["wait_ms"] = 50

            res = run_flow(cli, flow_doc, capture_on_fail=False)
            self.assertTrue(res["ok"], res)
            self.assertTrue(title_state["error_retried"])
            self.assertGreaterEqual(title_state["tap_count"], 2)
            self.assertEqual([m["name"] for m in res["modalsHandled"]], ["retry_network_error"])
            self.assertTrue(all(t.get("activate") is True for t in title_state["taps"]))
            self.assertEqual(title_state["scene"], "Home")
            self.assertFalse(title_state["promo_open"])
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
