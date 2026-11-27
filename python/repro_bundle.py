"""Collect a self-contained, reproducible GakuMotion regression/inspection evidence bundle (pure stdlib)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from client import GakuAutoToolsClient, GakuClientError, compact_ui_snapshot  # noqa: E402
from doctor import run_doctor  # noqa: E402


def _slugify(text: str, fallback: str = "repro") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", (text or "").strip()).strip("._-")
    return cleaned[:48] if cleaned else fallback


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _best_effort_call(
    client: GakuAutoToolsClient,
    registered_names: set[str],
    name: str,
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if registered_names and name not in registered_names:
        return {"available": False, "skipped": True, "reason": f"Tool {name!r} not registered"}
    try:
        return client.call_tool(name, arguments or {})
    except GakuClientError as e:
        return {"available": False, "error": str(e)}


def _build_replay_command(
    *,
    name: str,
    motion_key: str,
    time_seconds: float | None,
    slot_index: int | None,
    pause: bool,
    delay_ms: int,
    threshold: int,
    method: str,
    rois: list[dict[str, Any]] | None,
    capture_3d: bool,
) -> str:
    parts = ["python", "python/repro_bundle.py"]
    if name:
        parts.extend(["--name", name])
    if motion_key:
        parts.extend(["--motion", motion_key])
    if time_seconds is not None:
        parts.extend(["--time", f"{float(time_seconds):.4f}"])
    if slot_index is not None:
        parts.extend(["--slot", str(int(slot_index))])
    if not pause:
        parts.append("--no-pause")
    parts.extend(["--delay-ms", str(int(delay_ms)), "--threshold", str(int(threshold)), "--method", method])
    if rois:
        parts.extend(["--rois", json.dumps(rois, ensure_ascii=False)])
    if not capture_3d:
        parts.append("--no-3d")
    return " ".join(shlex.quote(p) for p in parts)


def _format_summary_md(evidence: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# GakuAutoTools Repro Evidence: {evidence.get('name', 'repro')}")
    lines.append("")
    lines.append(f"- Captured At (UTC): `{evidence.get('capturedAtUtc', '')}`")
    if evidence.get("note"):
        lines.append(f"- Note: {evidence['note']}")
    status = evidence.get("status") or {}
    ui = evidence.get("ui") or {}
    lines.append(
        f"- Runtime: `GakuAutoTools v{status.get('version', '?')}` | "
        f"Scene: `{ui.get('activeScene', '')}` | Window: `{status.get('clientWidth', 0)}x{status.get('clientHeight', 0)}`"
    )

    m_diag = (evidence.get("diagnostics") or {}).get("motionStatus") or {}
    act = m_diag.get("actor") or {}
    clk = m_diag.get("clock") or {}
    lines.append("")
    lines.append("## Motion & Actor State")
    lines.append(
        f"- Track: `{m_diag.get('loadedMotionKey', '')}` | Time: `{m_diag.get('time', clk.get('currentTimeSeconds', ''))}` / "
        f"`{m_diag.get('duration', clk.get('timelineDurationSeconds', ''))}` | Playback: `{m_diag.get('playback', '')}` | "
        f"Formation: `{m_diag.get('formationActive', False)}`"
    )
    if act:
        lines.append(
            f"- Actor: `{act.get('character', '')}` ({act.get('displayName', '')}), "
            f"`actorToken={act.get('actorToken', '')}`, `face={act.get('faceName', '')}`"
        )

    diff = evidence.get("diff") or {}
    full = diff.get("fullFrame") or {}
    frames = diff.get("frames") or []
    lines.append("")
    lines.append("## Paired Frame Diff")
    lines.append(
        f"- Sources: `{diff.get('sources', [])}` | `sameSource={diff.get('sameSource')}` | "
        f"`delayMs={diff.get('delayMs')}` | `threshold={diff.get('threshold')}`"
    )
    if frames:
        f_desc = [f"t{idx}: source={fr.get('frameSource')} unityFrame={fr.get('unityFrame')}" for idx, fr in enumerate(frames)]
        lines.append(f"- Frames: {'; '.join(f_desc)}")
    if full:
        lines.append(
            f"- Full Frame: `meanAbsDiff={full.get('meanAbsDiff')}`, `maxAbsDiff={full.get('maxAbsDiff')}`, "
            f"`gtThresholdPct={full.get('gtThresholdPct')}%`, `identical={full.get('identical')}`"
        )
    for roi in diff.get("rois") or []:
        lines.append(
            f"- ROI `{roi.get('name')}` {roi.get('rect')}: `meanAbsDiff={roi.get('meanAbsDiff')}`, "
            f"`maxAbsDiff={roi.get('maxAbsDiff')}`, `gtThresholdPct={roi.get('gtThresholdPct')}%`"
        )

    lines.append("")
    lines.append("## Artifacts")
    for art in evidence.get("artifacts") or []:
        lines.append(f"- `{art.get('role')}`: `{Path(art.get('path', '')).name}` (`{art.get('sizeBytes', 0)} bytes`, `sha256={art.get('sha256', '')[:16]}...`)")

    lines.append("")
    lines.append("## Replay Command")
    lines.append("```powershell")
    lines.append(evidence.get("replayCommand", ""))
    lines.append("```")
    lines.append("")
    return "\n".join(lines)


def collect_repro_bundle(
    client: GakuAutoToolsClient,
    output_dir: str | Path,
    *,
    name: str = "",
    motion_key: str = "",
    time_seconds: float | None = None,
    slot_index: int | None = None,
    pause: bool = True,
    delay_ms: int = 500,
    threshold: int = 10,
    method: str = "present",
    rois: list[dict[str, Any]] | None = None,
    capture_3d: bool = True,
    include_face: bool = True,
    include_burst: bool = True,
    note: str = "",
    settle_ms: int = 400,
    game_root: str | Path | None = None,
    ini_path: str | Path | None = None,
    log_path: str | Path | None = None,
) -> dict[str, Any]:
    """Capture synchronized Motion/Physics/Face state + paired window diff + 3D render into a shareable folder."""
    captured_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    ts_tag = time.strftime("%Y%m%d_%H%M%S", time.localtime())
    slug = _slugify(name or motion_key or "motion_repro")
    bundle_dir = Path(output_dir) / f"{slug}_{ts_tag}"
    bundle_dir.mkdir(parents=True, exist_ok=True)

    warnings: list[str] = []
    doctor_report = run_doctor(client, game_root=game_root, ini_path=ini_path, log_path=log_path)
    status = client.status()
    tools_resp = client.list_tools()
    reg_names = {str(t.get("name")) for t in (tools_resp.get("tools") or []) if isinstance(t, dict) and t.get("name")}
    ui_snap = compact_ui_snapshot(client.ui_snapshot(include_buttons=False), limit=60)

    actions: list[dict[str, Any]] = []
    if motion_key:
        load_res = _best_effort_call(client, reg_names, "motion.load", {"motion_key": motion_key})
        actions.append({"step": "motion.load", "result": load_res})
        if load_res.get("ok") is False or load_res.get("available") is False:
            warnings.append(f"motion.load failed: {load_res.get('error', load_res.get('status', 'unknown'))}")
        time.sleep(0.25)

    if slot_index is not None:
        slot_res = _best_effort_call(
            client, reg_names, "motion.formation", {"action": "select_slot", "slot_index": int(slot_index)}
        )
        actions.append({"step": "motion.formation.select_slot", "result": slot_res})
        if slot_res.get("ok") is False:
            warnings.append(f"motion.formation select_slot failed: {slot_res.get('error', 'unknown')}")

    if time_seconds is not None:
        m_cur = _best_effort_call(client, reg_names, "motion.status")
        if int(m_cur.get("playback") or 0) == 0:
            play_res = _best_effort_call(client, reg_names, "motion.transport", {"action": "play"})
            actions.append({"step": "motion.transport.play", "result": play_res})
            time.sleep(0.15)
        seek_res = _best_effort_call(client, reg_names, "motion.transport", {"action": "seek", "value": float(time_seconds)})
        actions.append({"step": "motion.transport.seek", "result": seek_res})
        if seek_res.get("ok") is False:
            warnings.append(f"motion.transport seek failed: {seek_res.get('error', 'unknown')}")
        if pause:
            pause_res = _best_effort_call(client, reg_names, "motion.transport", {"action": "pause"})
            actions.append({"step": "motion.transport.pause", "result": pause_res})
        if settle_ms > 0:
            time.sleep(min(5.0, float(settle_ms) / 1000.0))

    diagnostics: dict[str, Any] = {
        "motionStatus": _best_effort_call(client, reg_names, "motion.status"),
        "motionFormation": _best_effort_call(client, reg_names, "motion.formation", {"action": "status"}),
        "physics": _best_effort_call(client, reg_names, "diag.physics"),
        "screenshotCapabilities": _best_effort_call(client, reg_names, "screenshot.capabilities"),
    }
    if include_face:
        diagnostics["face"] = _best_effort_call(
            client, reg_names, "diag.face", {"only_active": True, "only_diff": False, "limit": 64}
        )
    if include_burst:
        diagnostics["burst"] = _best_effort_call(client, reg_names, "diag.burst")

    diff_res = client.capture_diff(
        delay_ms=delay_ms,
        threshold=threshold,
        method=method,
        rois=rois,
        save_images=True,
        output_dir=bundle_dir,
        name_prefix="present",
        require_same_source=(method.strip().lower() in ("present", "auto")),
        include_motion_context=True,
    )

    artifacts: list[dict[str, Any]] = []
    for idx, p_str in enumerate(diff_res.get("paths") or []):
        p = Path(p_str)
        if p.is_file():
            artifacts.append(
                {
                    "role": f"window_t{idx}",
                    "path": str(p),
                    "sizeBytes": p.stat().st_size,
                    "sha256": _sha256_file(p),
                }
            )

    cap_3d_res: dict[str, Any] | None = None
    if capture_3d:
        cap_3d_path = bundle_dir / "capture_3d.png"
        cap_3d_res = _best_effort_call(
            client,
            reg_names,
            "screenshot.capture_3d",
            {"format": "png", "alpha_mode": "opaque", "path": str(cap_3d_path)},
        )
        if cap_3d_res.get("ok") and cap_3d_path.is_file():
            artifacts.append(
                {
                    "role": "capture_3d",
                    "path": str(cap_3d_path),
                    "sizeBytes": cap_3d_path.stat().st_size,
                    "sha256": _sha256_file(cap_3d_path),
                }
            )
        elif not cap_3d_res.get("skipped"):
            warnings.append(f"screenshot.capture_3d did not produce a file: {cap_3d_res.get('error', cap_3d_res)}")

    replay_cmd = _build_replay_command(
        name=name or slug,
        motion_key=motion_key or str((diagnostics["motionStatus"] or {}).get("loadedMotionKey") or ""),
        time_seconds=time_seconds if time_seconds is not None else (diagnostics["motionStatus"] or {}).get("time"),
        slot_index=slot_index,
        pause=pause,
        delay_ms=delay_ms,
        threshold=threshold,
        method=method,
        rois=rois,
        capture_3d=capture_3d,
    )

    evidence = {
        "schemaVersion": 1,
        "name": name or slug,
        "note": note,
        "capturedAtUtc": captured_utc,
        "bundleDir": str(bundle_dir),
        "replayCommand": replay_cmd,
        "status": status,
        "ui": ui_snap,
        "doctorSummary": doctor_report.get("summary"),
        "doctorPaths": doctor_report.get("paths"),
        "actions": actions,
        "diagnostics": diagnostics,
        "diff": diff_res,
        "capture3d": cap_3d_res,
        "artifacts": artifacts,
        "warnings": warnings,
    }

    evidence_path = bundle_dir / "evidence.json"
    summary_path = bundle_dir / "SUMMARY.md"
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    summary_path.write_text(_format_summary_md(evidence), encoding="utf-8")

    return {
        "ok": True,
        "bundleDir": str(bundle_dir),
        "evidencePath": str(evidence_path),
        "summaryPath": str(summary_path),
        "artifacts": artifacts,
        "diffSummary": {
            "width": diff_res.get("width"),
            "height": diff_res.get("height"),
            "sources": diff_res.get("sources"),
            "sameSource": diff_res.get("sameSource"),
            "frames": diff_res.get("frames"),
            "fullFrame": diff_res.get("fullFrame"),
            **({"rois": diff_res["rois"]} if "rois" in diff_res else {}),
        },
        "motion": {
            "loadedMotionKey": (diagnostics["motionStatus"] or {}).get("loadedMotionKey", ""),
            "time": (diagnostics["motionStatus"] or {}).get("time"),
            "playback": (diagnostics["motionStatus"] or {}).get("playback"),
            "formationActive": (diagnostics["motionStatus"] or {}).get("formationActive"),
        },
        "replayCommand": replay_cmd,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Collect a reproducible GakuMotion regression/inspection evidence bundle")
    ap.add_argument("--url", default=None)
    ap.add_argument("--token", default=None)
    ap.add_argument("--out", default=str(HERE.parent / "captures" / "repro_bundles"))
    ap.add_argument("--name", default="")
    ap.add_argument("--motion", default="")
    ap.add_argument("--time", type=float, default=None)
    ap.add_argument("--slot", type=int, default=None)
    ap.add_argument("--no-pause", action="store_true")
    ap.add_argument("--delay-ms", type=int, default=500)
    ap.add_argument("--threshold", type=int, default=10)
    ap.add_argument("--method", choices=("auto", "present", "maafw", "gdi"), default="present")
    ap.add_argument("--rois", default="", help="Optional JSON list of {name, rect:[x,y,w,h]}")
    ap.add_argument("--no-3d", action="store_true")
    ap.add_argument("--note", default="")
    args = ap.parse_args(argv)

    rois = json.loads(args.rois) if args.rois.strip() else None
    cli = GakuAutoToolsClient(base_url=args.url, token=args.token)
    res = collect_repro_bundle(
        cli,
        args.out,
        name=args.name,
        motion_key=args.motion,
        time_seconds=args.time,
        slot_index=args.slot,
        pause=not args.no_pause,
        delay_ms=args.delay_ms,
        threshold=args.threshold,
        method=args.method,
        rois=rois,
        capture_3d=not args.no_3d,
        note=args.note,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
