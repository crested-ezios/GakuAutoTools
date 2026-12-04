"""De-brittle Action Trace exporter: converts recorded actions into .flow.json + Antigravity Skill bundles (pure stdlib)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from action_trace import load_trace_jsonl


def slugify_name(name: str, fallback: str = "custom_flow") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", (name or "").strip().lower()).strip("_-")
    return cleaned[:48] if cleaned else fallback


def skill_dir_name(name: str, fallback: str = "gakumas-custom-flow") -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", (name or "").strip().lower()).strip("-")
    if not cleaned:
        return fallback
    return cleaned if cleaned.startswith("gakumas-") else f"gakumas-{cleaned}"


def _convert_raw_tap(ev: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Convert raw tap(x, y) using recorded snapshot context into semantic step + provenance mode."""
    args = ev.get("args") or {}
    ctx = ev.get("context") or {}
    cand = ctx.get("candidate") if isinstance(ctx, dict) else None
    scene = str(ev.get("activeScene") or "")

    if isinstance(cand, dict):
        txt = str(cand.get("text") or "").strip()
        path = str(cand.get("path") or "").strip()
        offset = cand.get("offset") or [0, 0]
        ox = int(offset[0]) if len(offset) >= 2 else 0
        oy = int(offset[1]) if len(offset) >= 2 else 0

        if txt:
            step: dict[str, Any] = {
                "action": "tap_text",
                "text": txt,
                "exact": True,
                "require_unique": True,
            }
            if abs(ox) > 4:
                step["offset_x"] = ox
            if abs(oy) > 4:
                step["offset_y"] = oy
            if scene:
                step["expected_scene"] = scene
            if int(args.get("wait_ms") or 0) > 0:
                step["wait_ms"] = int(args["wait_ms"])
            return step, "tap_text"

        if path:
            step = {
                "action": "tap_node",
                "path": path,
            }
            if abs(ox) > 4:
                step["offset_x"] = ox
            if abs(oy) > 4:
                step["offset_y"] = oy
            if scene:
                step["expected_scene"] = scene
            if int(args.get("wait_ms") or 0) > 0:
                step["wait_ms"] = int(args["wait_ms"])
            return step, "tap_node"

    ratio = ctx.get("ratio") if isinstance(ctx, dict) else None
    if isinstance(ratio, list) and len(ratio) == 2:
        step = {
            "action": "tap_ratio",
            "rx": float(ratio[0]),
            "ry": float(ratio[1]),
            "rawCoordinateFallback": True,
        }
        if int(args.get("hold_ms") or 60) != 60:
            step["hold_ms"] = int(args["hold_ms"])
        if int(args.get("wait_ms") or 0) > 0:
            step["wait_ms"] = int(args["wait_ms"])
        return step, "tap_ratio"

    return {
        "action": "tap",
        "x": int(args.get("x", 0)),
        "y": int(args.get("y", 0)),
        "rawCoordinateFallback": True,
    }, "tap_pixel"


_MODAL_DISMISS_LABELS: frozenset[str] = frozenset({"ok", "確定", "确定", "确认", "はい", "閉じる", "关闭"})


def _apply_modal_optional_guard(step: dict[str, Any], top_screen: str) -> None:
    """If a tap dismissed a modal/first-time popup, guard it with when:{ui_text} so replays don't fail when absent."""
    if step.get("action") != "tap_text":
        return
    lbl = str(step.get("text") or "").strip()
    top_low = top_screen.lower()
    in_popup = any(tok in top_low for tok in ("popup", "modal", "dialog"))
    if in_popup or lbl.lower() in _MODAL_DISMISS_LABELS:
        step["optional"] = True
        step["when"] = {"ui_text": lbl, "exact": bool(step.get("exact", True))}


def _default_modal_guards() -> list[dict[str, Any]]:
    return [
        {
            "name": "dismiss_confirm_ok",
            "when": {"ui_text_any": ["确认", "确定", "OK", "はい", "閉じる", "关闭"]},
            "actions": [
                {"action": "tap_text", "text": ["确定", "确认", "OK", "はい", "关闭", "閉じる"], "exact": True, "verify_after_ms": 250}
            ],
            "max_triggers": 2,
        }
    ]


def build_flow_from_trace(
    events: list[dict[str, Any]],
    *,
    name: str,
    description: str = "",
    include_errors: bool = False,
    insert_scene_waits: bool = True,
    include_default_modals: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Transform recorded Action Trace events into a normalized, de-brittled Flow dictionary."""
    slug = slugify_name(name)
    steps: list[dict[str, Any]] = []
    report: dict[str, Any] = {
        "inputEvents": len(events),
        "keptSteps": 0,
        "convertedTapToText": 0,
        "convertedTapToNode": 0,
        "rawCoordinateFallbacks": 0,
        "insertedSceneWaits": 0,
    }

    last_scene = ""
    base_size: list[int] = [540, 960]
    for ev in events:
        cs = ev.get("clientSize")
        if isinstance(cs, list) and len(cs) == 2 and int(cs[0]) > 0 and int(cs[1]) > 0:
            base_size = [int(cs[0]), int(cs[1])]
            break

    for ev in events:
        if not include_errors and not ev.get("ok", True):
            continue
        op = str(ev.get("op") or "").strip()
        args = ev.get("args") or {}
        ev_scene = str(ev.get("activeScene") or "").strip()

        if insert_scene_waits and ev_scene and ev_scene != last_scene and op in ("tap", "tap_text", "call_tool", "swipe"):
            prev_is_same_wait = bool(
                steps
                and steps[-1].get("action") == "wait_for"
                and str(steps[-1].get("active_scene") or "") == ev_scene
            )
            if not prev_is_same_wait:
                steps.append(
                    {
                        "id": f"wait_scene_{len(steps) + 1}",
                        "action": "wait_for",
                        "active_scene": ev_scene,
                        "timeout_s": 15.0,
                    }
                )
                report["insertedSceneWaits"] += 1
        if ev_scene:
            last_scene = ev_scene

        step: dict[str, Any] | None = None
        if op == "tap_text":
            step = {
                "action": "tap_text",
                "text": str(args.get("text") or (ev.get("matched") or {}).get("text") or ""),
                "exact": bool(args.get("exact", True)),
            }
            for opt_k in ("offset_x", "offset_y", "wait_ms", "require_unique", "expected_scene", "verify_after_ms", "verify_text_gone", "verify_scene_change"):
                val = args.get(opt_k)
                if val not in (None, False, 0, ""):
                    step[opt_k] = val
            if ev_scene and "expected_scene" not in step:
                step["expected_scene"] = ev_scene
        elif op == "tap":
            step, mode = _convert_raw_tap(ev)
            if mode == "tap_text":
                report["convertedTapToText"] += 1
            elif mode == "tap_node":
                report["convertedTapToNode"] += 1
            else:
                report["rawCoordinateFallbacks"] += 1
        elif op == "swipe":
            ctx = ev.get("context") or {}
            ratios = ctx.get("ratios") if isinstance(ctx, dict) else None
            if isinstance(ratios, list) and len(ratios) == 4:
                step = {
                    "action": "swipe_ratio",
                    "rx1": float(ratios[0]),
                    "ry1": float(ratios[1]),
                    "rx2": float(ratios[2]),
                    "ry2": float(ratios[3]),
                    "duration_ms": int(args.get("duration_ms", 300)),
                    "hold_ms": int(args.get("hold_ms", 0)),
                }
            else:
                step = {
                    "action": "swipe",
                    "x1": int(args.get("x1", 0)),
                    "y1": int(args.get("y1", 0)),
                    "x2": int(args.get("x2", 0)),
                    "y2": int(args.get("y2", 0)),
                    "duration_ms": int(args.get("duration_ms", 300)),
                    "hold_ms": int(args.get("hold_ms", 0)),
                }
        elif op == "wait_for":
            step = {"action": "wait_for"}
            for k in ("active_scene", "top_screen", "ui_text", "live_state", "motion_ready", "actor_ready", "physics_ready", "delta_ticks", "timeout_s"):
                if k in args and args[k] not in (None, "", 0, False):
                    step[k] = args[k]
                elif k in ("motion_ready", "actor_ready", "physics_ready") and k in args:
                    step[k] = args[k]
        elif op == "call_tool":
            step = {
                "action": "call_tool",
                "tool": str(args.get("name") or ""),
                "arguments": dict(args.get("arguments") or {}),
            }
        elif op == "set_input_guard":
            step = {"action": "set_input_guard", "enabled": bool(args.get("enabled", True))}
        elif op == "fit_window":
            step = {"action": "fit_window"}

        if step is not None:
            _apply_modal_optional_guard(step, str(ev.get("topScreen") or ""))
            step_numbered = {"id": f"step_{len(steps) + 1}", **step}
            steps.append(step_numbered)

    report["keptSteps"] = len(steps)
    flow_doc: dict[str, Any] = {
        "schemaVersion": 1,
        "name": slug,
        "description": description or f"Exported de-brittled GakuAutoTools flow ({slug})",
        "baseSize": base_size,
        "params": {},
        "on_modals": _default_modal_guards() if include_default_modals else [],
        "steps": steps,
    }
    return flow_doc, report


def _render_skill_md(skill_name: str, flow_doc: dict[str, Any], flow_rel_path: str, script_rel_path: str, report: dict[str, Any]) -> str:
    desc = str(flow_doc.get("description") or f"Deterministic GakuAutoTools flow skill for {skill_name}").replace('"', "'")
    lines = [
        "---",
        f"name: {skill_name}",
        f'description: "{desc}"',
        "---",
        "",
        f"# {skill_name}",
        "",
        "## Overview",
        desc,
        "",
        "## Preferred Invocation (Single Command / MCP)",
        "1. **MCP**: Call `gaku_flow_run(flow=\"{flow}\")` directly.".format(flow=flow_doc["name"]),
        f"2. **CLI**: Run `python {script_rel_path}` (zero third-party Python dependencies).",
        "",
        "## Flow & Safety Notes",
        f"- Flow definition: `{flow_rel_path}` (`{len(flow_doc.get('steps') or [])}` steps).",
        f"- De-brittle summary: `{report.get('convertedTapToText', 0)}` tap(s) converted to `tap_text`, "
        f"`{report.get('convertedTapToNode', 0)}` to `tap_node`, "
        f"`{report.get('rawCoordinateFallbacks', 0)}` ratio/pixel fallback(s).",
        "- Never bypass destructive-action guards (`ジュエル`, `購入`, `清除全部缓存`, `删除本地数据`, `リタイア`).",
    ]
    if report.get("rawCoordinateFallbacks", 0) > 0:
        lines.append("- **Review TODO**: Replace any `rawCoordinateFallback: true` steps with `tap_text` + `offset_y` or `tap_node` if reliable UI anchors exist.")
    return "\n".join(lines) + "\n"


def _render_wrapper_py(flow_name: str, flow_rel: str, gaku_python_dir: Path) -> str:
    return f'''"""Zero-dependency CLI runner for {flow_name}."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FLOW_PATH = HERE.parent / "{flow_rel}"

def _locate_gaku_python() -> Path | None:
    env_p = os.environ.get("GAKU_AUTOTOOLS_PYTHON", "").strip()
    if env_p and Path(env_p).is_dir():
        return Path(env_p)
    cur = HERE
    for _ in range(6):
        for rel in ("git-work/GakuAutoTools/python", "GakuAutoTools/python"):
            cand = cur / rel
            if (cand / "flow_runner.py").is_file():
                return cand
        if cur.parent == cur:
            break
        cur = cur.parent
    fallback = Path(r"{str(gaku_python_dir)}")
    return fallback if fallback.is_dir() else None

_gp = _locate_gaku_python()
if _gp is not None and str(_gp) not in sys.path:
    sys.path.insert(0, str(_gp))

from client import GakuAutoToolsClient  # noqa: E402
from flow_runner import run_flow  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run {flow_name} flow")
    ap.add_argument("--url", default=None)
    ap.add_argument("--token", default=None)
    ap.add_argument("--param", action="append", default=[], help="KEY=VALUE override")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    params = {{}}
    for item in args.param:
        k, v = item.split("=", 1)
        params[k.strip()] = v

    res = run_flow(GakuAutoToolsClient(base_url=args.url, token=args.token), FLOW_PATH, params=params, dry_run=args.dry_run)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
'''


def export_trace_bundle(
    events_or_path: list[dict[str, Any]] | str | Path,
    *,
    name: str,
    description: str = "",
    output_flow_path: str | Path | None = None,
    export_skill: bool = False,
    skill_root_dir: str | Path | None = None,
    include_errors: bool = False,
    gaku_python_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Export Action Trace events to a de-brittled .flow.json file and optional Antigravity Skill directory."""
    if isinstance(events_or_path, (str, Path)):
        events = load_trace_jsonl(events_or_path)
    else:
        events = list(events_or_path)

    slug = slugify_name(name)
    flow_doc, report = build_flow_from_trace(events, name=slug, description=description, include_errors=include_errors)

    py_dir = Path(gaku_python_dir) if gaku_python_dir else Path(__file__).resolve().parent
    repo_root = py_dir.parent

    result: dict[str, Any] = {
        "ok": True,
        "name": slug,
        "debrittleReport": report,
        "flow": flow_doc,
    }

    if export_skill:
        sname = skill_dir_name(slug)
        if skill_root_dir:
            sdir = Path(skill_root_dir) / sname
        else:
            ws_agents = repo_root.parent.parent / ".agents" / "skills"
            sdir = (ws_agents if ws_agents.parent.is_dir() else (repo_root / "skills")) / sname
        flow_file = sdir / "flows" / f"{slug}.flow.json"
        script_file = sdir / "scripts" / f"run_{slug}.py"
        skill_file = sdir / "SKILL.md"
        flow_file.parent.mkdir(parents=True, exist_ok=True)
        script_file.parent.mkdir(parents=True, exist_ok=True)
        flow_file.write_text(json.dumps(flow_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        script_file.write_text(_render_wrapper_py(slug, f"flows/{slug}.flow.json", py_dir), encoding="utf-8")
        skill_file.write_text(
            _render_skill_md(sname, flow_doc, f"flows/{slug}.flow.json", f"scripts/run_{slug}.py", report),
            encoding="utf-8",
        )
        result["skillDir"] = str(sdir)
        result["skillPath"] = str(skill_file)
        result["scriptPath"] = str(script_file)
        result["flowPath"] = str(output_flow_path or flow_file)
        if output_flow_path and Path(output_flow_path).resolve() != flow_file.resolve():
            out_p = Path(output_flow_path)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(json.dumps(flow_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        out_p = Path(output_flow_path) if output_flow_path else (repo_root / "flows" / f"{slug}.flow.json")
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(flow_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result["flowPath"] = str(out_p)

    return result
