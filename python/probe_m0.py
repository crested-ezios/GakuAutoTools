"""M0 live probe CLI for verifying GakuAutoTools.dll against a running gakumas process."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from client import GakuAutoToolsClient, configure_gakuloader_profile, discover_game_paths  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="GakuAutoTools M0 live probe")
    ap.add_argument("--url", default=None, help="Plugin HTTP URL (default: http://127.0.0.1:17170)")
    ap.add_argument("--token", default=None, help="Optional X-Gaku-Token")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status")
    p_ui = sub.add_parser("ui")
    p_ui.add_argument("--filter", default="")
    p_ui.add_argument("--no-buttons", action="store_true")

    p_tap = sub.add_parser("tap")
    p_tap.add_argument("x", type=int)
    p_tap.add_argument("y", type=int)
    p_tap.add_argument("--hold-ms", type=int, default=60)
    p_tap.add_argument("--activate", action="store_true")

    p_sw = sub.add_parser("swipe")
    p_sw.add_argument("x1", type=int)
    p_sw.add_argument("y1", type=int)
    p_sw.add_argument("x2", type=int)
    p_sw.add_argument("y2", type=int)
    p_sw.add_argument("--duration-ms", type=int, default=300)
    p_sw.add_argument("--hold-ms", type=int, default=300)
    p_sw.add_argument("--activate", action="store_true")

    p_cap = sub.add_parser("capture")
    p_cap.add_argument("--out", default="captures/m0_window.png")
    p_cap.add_argument("--method", choices=("auto", "present", "maafw", "gdi"), default="auto")

    p_fit = sub.add_parser("fit")
    p_fit.add_argument("--width", type=int, default=0)
    p_fit.add_argument("--height", type=int, default=0)

    p_guard = sub.add_parser("guard")
    p_guard.add_argument("state", choices=("on", "off"))

    p_bot = sub.add_parser("bottom")
    p_bot.add_argument("mode", choices=("on", "off", "now", "focus", "taskbar"))
    p_bot.add_argument("--target", choices=("game", "panel", "console"), default="game")

    p_mute = sub.add_parser("mute")
    p_mute.add_argument("state", choices=("on", "off"))

    p_launch = sub.add_parser("launch")
    p_launch.add_argument("--target", default="")
    p_launch.add_argument("--wait-s", type=float, default=60.0)
    p_launch.add_argument("--keep-bottom", action="store_true")
    p_launch.add_argument("--no-keep-bottom", action="store_true")
    p_launch.add_argument("--mute", action="store_true")
    p_launch.add_argument("--no-mute", action="store_true")

    p_prof = sub.add_parser("profile")
    p_prof.add_argument("mode", choices=("debug", "hiro"))
    p_prof.add_argument("--ini", default="", help="Path to gakuloader.ini (auto-discovered if omitted)")

    args = ap.parse_args(argv)
    client = GakuAutoToolsClient(base_url=args.url, token=args.token)

    if args.cmd == "status":
        out = client.status()
    elif args.cmd == "ui":
        out = client.ui_snapshot(filter_text=args.filter, include_buttons=not args.no_buttons)
    elif args.cmd == "tap":
        out = client.tap(args.x, args.y, hold_ms=args.hold_ms, activate=args.activate)
    elif args.cmd == "swipe":
        out = client.swipe(
            args.x1,
            args.y1,
            args.x2,
            args.y2,
            duration_ms=args.duration_ms,
            hold_ms=args.hold_ms,
            activate=args.activate,
        )
    elif args.cmd == "capture":
        p = Path(args.out)
        out = client.save_window_png(p.parent, name=p.name, method=args.method)
    elif args.cmd == "fit":
        out = client.resize_window(args.width, args.height) if (args.width and args.height) else client.fit_window()
    elif args.cmd == "guard":
        out = client.set_input_guard(args.state == "on")
    elif args.cmd == "bottom":
        if args.mode == "on":
            out = client.set_window_guard(keep_bottom=True, send_to_bottom=True)
        elif args.mode == "off":
            out = client.set_window_guard(keep_bottom=False)
        elif args.mode == "now":
            out = client.set_window_guard(send_to_bottom=True)
        elif args.mode == "focus":
            out = client.set_window_guard(focus=True, target=args.target)
        else:
            out = client.set_window_guard(ensure_taskbar=True)
    elif args.cmd == "mute":
        out = client.set_mute(args.state == "on")
    elif args.cmd == "launch":
        tgt = args.target.strip() or discover_game_paths().get("launcherPath") or ""
        if not tgt:
            raise FileNotFoundError("Could not auto-discover game launcher; pass --target or set GAKU_LAUNCHER_PATH")
        kb = True if args.keep_bottom else (False if args.no_keep_bottom else None)
        mt = True if args.mute else (False if args.no_mute else None)
        out = client.launch_game(tgt, wait_s=args.wait_s, keep_bottom=kb, mute=mt)
    elif args.cmd == "profile":
        ini_path = args.ini.strip() or discover_game_paths().get("iniPath") or ""
        if not ini_path:
            raise FileNotFoundError("Could not auto-discover gakuloader.ini; pass --ini explicitly or set GAKU_LOADER_INI")
        out = configure_gakuloader_profile(ini_path, args.mode)
    else:
        raise ValueError(args.cmd)

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
