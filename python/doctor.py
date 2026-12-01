"""Installation and runtime self-check CLI for GakuAutoTools (pure stdlib)."""

from __future__ import annotations

import argparse
import configparser
import hashlib
import importlib.util
import json
import os
import platform
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from client import (  # noqa: E402
    GakuAutoToolsClient,
    GakuClientError,
    discover_game_paths,
    inspect_screenmanager_registry,
    read_log_tail,
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _check_entry(
    check_id: str,
    ok: bool,
    severity: str,
    message: str,
    *,
    detail: dict[str, Any] | None = None,
    hint: str = "",
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": check_id,
        "ok": bool(ok),
        "severity": severity,
        "message": message,
    }
    if detail is not None:
        out["detail"] = detail
    if hint:
        out["hint"] = hint
    return out


def _pkg_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def run_doctor(
    client: GakuAutoToolsClient | None = None,
    *,
    game_root: str | Path | None = None,
    ini_path: str | Path | None = None,
    log_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run local installation, GakuLoader config, HTTP/plugin health, and MCP readiness diagnostics."""
    cli = client or GakuAutoToolsClient()
    checks: list[dict[str, Any]] = []

    # 1. Python runtime & optional accelerator packages
    opt_pkgs = {pkg: _pkg_available(pkg) for pkg in ("numpy", "PIL", "cv2")}
    checks.append(
        _check_entry(
            "python_runtime",
            sys.version_info >= (3, 10),
            "info" if sys.version_info >= (3, 10) else "error",
            f"Python {platform.python_version()} ({'bare stdlib OK' if not any(opt_pkgs.values()) else 'accelerators available'})",
            detail={"pythonVersion": platform.python_version(), "executable": sys.executable, "optionalPackages": opt_pkgs},
            hint="" if sys.version_info >= (3, 10) else "Use Python 3.10+ for GakuAutoTools tools.",
        )
    )

    # 2. HTTP endpoint / live runtime probe first so path discovery can also use /status
    live_health: dict[str, Any] | None = None
    live_status: dict[str, Any] | None = None
    http_err = ""
    try:
        live_health = cli.health()
        live_status = cli.status()
    except GakuClientError as e:
        http_err = str(e)

    paths = discover_game_paths(None)
    if live_status and isinstance(live_status.get("paths"), dict):
        for k, v in live_status["paths"].items():
            if v and not os.environ.get(
                {"gameRoot": "GAKU_GAME_ROOT", "localRoot": "GAKU_LOADER_ROOT"}.get(str(k), ""), ""
            ):
                paths[str(k)] = str(v)

    if game_root:
        gr = Path(game_root)
        paths["gameRoot"] = str(gr)
        paths["localRoot"] = str(gr / "GakuLoader")
        paths["pluginsRoot"] = str(gr / "GakuLoader" / "plugins")
        if not ini_path:
            paths["iniPath"] = str(gr / "GakuLoader" / "Configs" / "gakuloader.ini")
        if not log_path:
            paths["logPath"] = str(gr / "GakuLoader" / "Logs" / "gakuloader.log")
    if ini_path:
        paths["iniPath"] = str(ini_path)
    if log_path:
        paths["logPath"] = str(log_path)

    if not paths.get("iniPath") and paths.get("localRoot"):
        paths["iniPath"] = str(Path(paths["localRoot"]) / "Configs" / "gakuloader.ini")
    if not paths.get("logPath") and paths.get("localRoot"):
        paths["logPath"] = str(Path(paths["localRoot"]) / "Logs" / "gakuloader.log")

    # 3. Game & plugin installation paths
    game_dir = Path(paths["gameRoot"]) if paths.get("gameRoot") else None
    plugins_dir = Path(paths["pluginsRoot"]) if paths.get("pluginsRoot") else None
    version_dll = (game_dir / "version.dll") if game_dir else None
    autotools_dll = (plugins_dir / "GakuAutoTools.dll") if plugins_dir else None
    dll_sha256 = _sha256_file(autotools_dll) if (autotools_dll and autotools_dll.is_file()) else ""
    paths_ok = bool(game_dir and game_dir.is_dir() and version_dll and version_dll.is_file() and autotools_dll and autotools_dll.is_file())
    checks.append(
        _check_entry(
            "game_paths",
            paths_ok,
            "info" if paths_ok else "error",
            "GakuLoader + GakuAutoTools.dll installation found" if paths_ok else "Game/GakuLoader/GakuAutoTools.dll path incomplete",
            detail={
                "gameRoot": paths.get("gameRoot", ""),
                "versionDllExists": bool(version_dll and version_dll.is_file()),
                "autotoolsDllExists": bool(autotools_dll and autotools_dll.is_file()),
                "autotoolsDllSha256": dll_sha256,
                "iniExists": bool(paths.get("iniPath") and Path(paths["iniPath"]).is_file()),
                "logExists": bool(paths.get("logPath") and Path(paths["logPath"]).is_file()),
            },
            hint="" if paths_ok else "Set GAKU_GAME_ROOT or deploy GakuAutoTools.dll into <game>/GakuLoader/plugins/ and ensure GakuLoader version.dll is present.",
        )
    )

    # 4. gakuloader.ini plugin toggles
    ini_file = Path(paths["iniPath"]) if paths.get("iniPath") else None
    ini_plugins: dict[str, str] = {}
    if ini_file and ini_file.is_file():
        cp = configparser.ConfigParser()
        cp.optionxform = str
        cp.read_string(ini_file.read_text(encoding="utf-8-sig", errors="replace"), source=str(ini_file))
        if cp.has_section("plugins"):
            ini_plugins = dict(cp.items("plugins"))
        at_enabled = ini_plugins.get("GakuAutoTools.dll", "true").strip().lower() not in ("0", "false", "no")
        checks.append(
            _check_entry(
                "gakuloader_ini",
                at_enabled,
                "info" if at_enabled else "error",
                "gakuloader.ini enables GakuAutoTools.dll" if at_enabled else "gakuloader.ini disables GakuAutoTools.dll",
                detail={"iniPath": str(ini_file), "plugins": ini_plugins},
                hint="" if at_enabled else "Set GakuAutoTools.dll=true in [plugins] inside gakuloader.ini and restart the game.",
            )
        )
    else:
        checks.append(
            _check_entry(
                "gakuloader_ini",
                False,
                "warning",
                "gakuloader.ini not found (default GakuLoader plugin loading applies)",
                detail={"iniPath": str(ini_file) if ini_file else ""},
                hint="Start the game once with GakuLoader or set GAKU_LOADER_INI if using a non-default directory.",
            )
        )

    # 5. Live HTTP endpoint status
    if live_status is not None and live_health is not None:
        rt_ready = bool(live_status.get("runtimeReady"))
        win_found = bool(live_status.get("windowFound"))
        fp = live_status.get("frameProvider") or {}
        pc = live_status.get("presentCapture") or {}
        endpoint_ok = bool(live_status.get("ok")) and rt_ready and win_found
        checks.append(
            _check_entry(
                "http_endpoint",
                endpoint_ok,
                "info" if endpoint_ok else "warning",
                (
                    f"GakuAutoTools v{live_status.get('version', '?')} online "
                    f"({live_status.get('clientWidth', 0)}x{live_status.get('clientHeight', 0)}, runtimeReady={rt_ready})"
                ),
                detail={
                    "url": cli.base_url,
                    "version": live_status.get("version", ""),
                    "runtimeReady": rt_ready,
                    "windowFound": win_found,
                    "clientWidth": live_status.get("clientWidth", 0),
                    "clientHeight": live_status.get("clientHeight", 0),
                    "frameProvider": fp,
                    "presentCapture": pc,
                    "toolCount": live_status.get("toolCount", 0),
                },
                hint="" if endpoint_ok else "Wait until game finishes Unity runtime initialization before invoking IL2CPP/UI tools.",
            )
        )
    else:
        checks.append(
            _check_entry(
                "http_endpoint",
                False,
                "warning",
                f"GakuAutoTools HTTP endpoint unreachable at {cli.base_url}",
                detail={"url": cli.base_url, "error": http_err},
                hint="Launch gakumas.exe with GakuLoader enabled, verify GAKU_AUTOTOOLS_PORT / X-Gaku-Token, and check gakuloader.log.",
            )
        )

    # 6. Registered tools by owner plugin
    tools_by_owner: dict[str, list[str]] = {}
    if live_status is not None:
        try:
            t_resp = cli.list_tools()
            for item in t_resp.get("tools") or []:
                if not isinstance(item, dict):
                    continue
                owner = str(item.get("owner") or "unknown")
                name = str(item.get("name") or "")
                if name:
                    tools_by_owner.setdefault(owner, []).append(name)
            expected_sets = {
                "gaku.autotools": "Base tools (base.*)",
                "gakumotion": "Motion & physics/face diagnostics (motion.*, diag.*)",
                "screenshotmanager": "3D offscreen screenshot & Present frame provider (screenshot.*)",
                "videoexporter": "Lockstep video export control (video.*)",
            }
            missing_owners = [desc for owner_id, desc in expected_sets.items() if owner_id not in tools_by_owner]
            checks.append(
                _check_entry(
                    "registered_tools",
                    "gaku.autotools" in tools_by_owner,
                    "info" if not missing_owners else "warning",
                    (
                        f"Discovered {sum(len(v) for v in tools_by_owner.values())} tools across {len(tools_by_owner)} plugin(s)"
                        if not missing_owners
                        else f"Discovered tools from {sorted(tools_by_owner.keys())}; optional sets absent: {len(missing_owners)}"
                    ),
                    detail={"owners": {k: sorted(v) for k, v in tools_by_owner.items()}, "missingOptionalSets": missing_owners},
                    hint=(
                        "If an MCP client initialized before the game started, ensure it handles notifications/tools/list_changed or refresh tools/list."
                        if not missing_owners
                        else "Enable missing plugin DLLs in gakuloader.ini if Motion/Screenshot/Video capabilities are needed."
                    ),
                )
            )
        except GakuClientError as e:
            checks.append(
                _check_entry(
                    "registered_tools",
                    False,
                    "error",
                    f"Failed to query /tools: {e}",
                )
            )
    else:
        checks.append(
            _check_entry(
                "registered_tools",
                False,
                "warning",
                "Skipped /tools discovery while game is offline",
                hint="Start the game and re-run doctor to verify registered plugin tools.",
            )
        )

    # 7. Recent GakuLoader log inspection
    log_file = Path(paths["logPath"]) if paths.get("logPath") else None
    if log_file and log_file.is_file():
        at_tail = read_log_tail(log_file, lines=20, pattern=r"GakuAutoTools|gaku\.autotools|ERROR")
        lines = at_tail.get("lines") or []
        err_lines = [ln for ln in lines if "ERROR" in ln]
        checks.append(
            _check_entry(
                "loader_log",
                len(err_lines) == 0,
                "info" if len(err_lines) == 0 else "warning",
                f"Checked gakuloader.log ({len(lines)} matching lines, {len(err_lines)} ERROR lines)",
                detail={"logPath": str(log_file), "recentRelevantLines": lines[-10:]},
                hint="" if not err_lines else "Inspect ERROR lines in gakuloader.log for plugin initialization issues.",
            )
        )
    else:
        checks.append(
            _check_entry(
                "loader_log",
                False,
                "warning",
                "gakuloader.log not found",
                detail={"logPath": str(log_file) if log_file else ""},
                hint="Verify GakuLoader has run at least once or set GAKU_LOADER_LOG.",
            )
        )

    # 8. Unity Screenmanager registry residue check (Windows)
    reg_info = inspect_screenmanager_registry()
    if reg_info.get("supported") and reg_info.get("exists"):
        vals = reg_info.get("values") or {}
        w_val = vals.get("width", "?")
        h_val = vals.get("height", "?")
        mode_val = vals.get("fullscreenMode", "?")
        anomalies = list(reg_info.get("anomalies") or [])
        reg_ok = bool(reg_info.get("clean"))
        checks.append(
            _check_entry(
                "screenmanager_registry",
                reg_ok,
                "info" if reg_ok else "warning",
                (
                    f"Unity Screenmanager registry clean ({w_val}x{h_val}, fullscreenMode={mode_val})"
                    if reg_ok
                    else f"Unity Screenmanager registry residue detected: {', '.join(anomalies)} ({w_val}x{h_val}, fullscreenMode={mode_val})"
                ),
                detail=reg_info,
                hint="" if reg_ok else "Launch via gaku_launch_game (auto-cleans) or call cleanup_screenmanager_registry() before starting the game.",
            )
        )

    errors = sum(1 for c in checks if not c["ok"] and c["severity"] == "error")
    warnings = sum(1 for c in checks if not c["ok"] and c["severity"] == "warning")
    return {
        "ok": errors == 0 and (live_status is None or bool(live_status.get("ok"))),
        "summary": {
            "ok": errors == 0,
            "online": live_status is not None,
            "errors": errors,
            "warnings": warnings,
            "totalChecks": len(checks),
        },
        "paths": paths,
        "plugins": {"ini": ini_plugins, "registeredOwners": {k: len(v) for k, v in tools_by_owner.items()}},
        "registry": reg_info,
        "live": live_status,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="GakuAutoTools installation and runtime self-check")
    ap.add_argument("--url", default=None, help="Plugin HTTP URL (default: http://127.0.0.1:17170)")
    ap.add_argument("--token", default=None, help="Optional X-Gaku-Token")
    ap.add_argument("--game-root", default=None, help="Explicit game directory containing gakumas.exe / GakuLoader")
    ap.add_argument("--ini", default=None, help="Explicit path to gakuloader.ini")
    ap.add_argument("--log", default=None, help="Explicit path to gakuloader.log")
    ap.add_argument("--json", action="store_true", help="Emit full JSON report")
    args = ap.parse_args(argv)

    cli = GakuAutoToolsClient(base_url=args.url, token=args.token)
    report = run_doctor(cli, game_root=args.game_root, ini_path=args.ini, log_path=args.log)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        s = report["summary"]
        print(f"GakuAutoTools Doctor: online={s['online']} errors={s['errors']} warnings={s['warnings']}")
        for c in report["checks"]:
            tag = "OK" if c["ok"] else c["severity"].upper()
            print(f"  [{tag}] {c['id']}: {c['message']}")
            if c.get("hint"):
                print(f"         hint: {c['hint']}")
    return 0 if report["summary"]["errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
