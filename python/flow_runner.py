"""Declarative pure-stdlib JSON Flow Runner and validator for GakuAutoTools."""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from client import (  # noqa: E402
    GakuAutoToolsClient,
    GakuClientError,
    GakuProtocolError,
    compact_ui_snapshot,
    discover_game_paths,
    match_danger_label,
)
from repro_bundle import collect_repro_bundle  # noqa: E402


SUPPORTED_ACTIONS: frozenset[str] = frozenset(
    {
        "wait_for",
        "tap_text",
        "tap_node",
        "tap_ratio",
        "tap",
        "swipe_ratio",
        "swipe",
        "call_tool",
        "set_input_guard",
        "fit_window",
        "resize_window",
        "capture_window",
        "capture_diff",
        "repro_bundle",
        "assert",
        "sleep",
    }
)

_PLACEHOLDER_RE = re.compile(r"\$\{([a-zA-Z0-9_.-]+)\}")


def _workspace_agents_dirs() -> list[Path]:
    dirs: list[Path] = []
    env_dir = os.environ.get("GAKU_AGENTS_DIR", "").strip()
    if env_dir:
        p = Path(env_dir)
        if p.is_dir():
            dirs.append(p)
    cur = HERE.parent
    for _ in range(4):
        cand = cur / ".agents"
        if cand.is_dir() and cand not in dirs:
            dirs.append(cand)
        if cur.parent == cur:
            break
        cur = cur.parent
    return dirs


def default_flows_roots() -> list[Path]:
    roots: list[Path] = []
    env_flows = os.environ.get("GAKU_FLOWS_DIR", "").strip()
    if env_flows:
        roots.append(Path(env_flows))
    roots.append(HERE.parent / "flows")
    for ag in _workspace_agents_dirs():
        roots.append(ag / "flows")
        skills_dir = ag / "skills"
        if skills_dir.is_dir():
            for sk in sorted(skills_dir.iterdir()):
                fl = sk / "flows"
                if fl.is_dir():
                    roots.append(fl)
    seen: set[str] = set()
    unique: list[Path] = []
    for r in roots:
        key = str(r.resolve()) if r.exists() else str(r)
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


def discover_flows(roots: list[Path] | None = None) -> list[dict[str, Any]]:
    """List discoverable *.flow.json files with summary metadata."""
    out: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for root in (roots if roots is not None else default_flows_roots()):
        if not root.is_dir():
            continue
        for fpath in sorted(root.glob("*.flow.json")):
            rkey = str(fpath.resolve())
            if rkey in seen_paths:
                continue
            seen_paths.add(rkey)
            try:
                doc = json.loads(fpath.read_text(encoding="utf-8"))
                out.append(
                    {
                        "name": str(doc.get("name") or fpath.stem.removesuffix(".flow")),
                        "description": str(doc.get("description") or ""),
                        "path": str(fpath),
                        "params": doc.get("params") or {},
                        "stepCount": len(doc.get("steps") or []),
                        "modalGuardCount": len(doc.get("on_modals") or []),
                    }
                )
            except Exception as e:  # noqa: BLE001
                out.append({"name": fpath.stem, "path": str(fpath), "error": str(e)})
    return out


def resolve_flow_path(flow_ref: str | Path, *, roots: list[Path] | None = None) -> Path:
    ref_str = str(flow_ref).strip()
    if not ref_str:
        raise FileNotFoundError("Flow name or path must be non-empty")
    direct = Path(ref_str)
    if direct.is_file():
        return direct
    wanted = ref_str.removesuffix(".flow.json")
    for item in discover_flows(roots=roots):
        p = Path(str(item.get("path") or ""))
        if str(item.get("name") or "") == wanted or p.stem.removesuffix(".flow") == wanted:
            return p
    raise FileNotFoundError(f"Flow not found: {flow_ref!r}")


def _coerce_param(val: Any, spec: dict[str, Any], name: str) -> Any:
    ptype = str(spec.get("type") or "any").strip().lower()
    if val is None:
        return None
    if ptype == "string":
        return str(val)
    if ptype == "int":
        return int(val)
    if ptype == "float":
        return float(val)
    if ptype == "bool":
        if isinstance(val, bool):
            return val
        s = str(val).strip().lower()
        if s in ("1", "true", "yes", "on"):
            return True
        if s in ("0", "false", "no", "off", ""):
            return False
        raise ValueError(f"Parameter {name!r} cannot be parsed as bool: {val!r}")
    return val


def resolve_flow_params(flow: dict[str, Any], provided: dict[str, Any] | None = None) -> dict[str, Any]:
    schema = flow.get("params") or {}
    if not isinstance(schema, dict):
        raise ValueError("Flow 'params' must be an object")
    raw = dict(provided or {})
    resolved: dict[str, Any] = {}
    for pname, spec in schema.items():
        if not isinstance(spec, dict):
            resolved[pname] = raw.get(pname, spec)
            continue
        if pname in raw and raw[pname] is not None:
            resolved[pname] = _coerce_param(raw[pname], spec, pname)
        elif "default" in spec:
            resolved[pname] = _coerce_param(spec["default"], spec, pname)
        elif spec.get("required"):
            raise ValueError(f"Missing required flow parameter: {pname!r}")
    for k, v in raw.items():
        if k not in resolved:
            resolved[k] = v
    return resolved


def substitute_placeholders(obj: Any, params: dict[str, Any]) -> Any:
    """Recursively substitute ${param} placeholders in strings, lists, and dicts."""
    if isinstance(obj, str):
        full_m = _PLACEHOLDER_RE.fullmatch(obj.strip())
        if full_m and obj.strip() == obj:
            key = full_m.group(1)
            if key in params:
                return copy.deepcopy(params[key])
            raise ValueError(f"Unbound parameter placeholder: ${{{key}}}")

        def _rep(m: re.Match[str]) -> str:
            key = m.group(1)
            if key not in params:
                raise ValueError(f"Unbound parameter placeholder: ${{{key}}}")
            val = params[key]
            return "" if val is None else str(val)

        return _PLACEHOLDER_RE.sub(_rep, obj)
    if isinstance(obj, list):
        return [substitute_placeholders(v, params) for v in obj]
    if isinstance(obj, dict):
        return {k: substitute_placeholders(v, params) for k, v in obj.items()}
    return obj


def _validate_step_list(steps: Any, label: str) -> list[str]:
    errs: list[str] = []
    if not isinstance(steps, list):
        return [f"{label} must be a list"]
    for idx, st in enumerate(steps):
        if not isinstance(st, dict):
            errs.append(f"{label}[{idx}] must be an object")
            continue
        act = str(st.get("action") or "").strip()
        if act not in SUPPORTED_ACTIONS:
            errs.append(f"{label}[{idx}] unsupported action {act!r}")
    return errs


def validate_flow(flow: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    if not isinstance(flow, dict):
        return ["Flow root must be a JSON object"]
    steps = flow.get("steps")
    errs.extend(_validate_step_list(steps, "steps"))
    if isinstance(steps, list) and len(steps) == 0:
        errs.append("Flow must contain at least one step")
    modals = flow.get("on_modals") or []
    if not isinstance(modals, list):
        errs.append("on_modals must be a list")
    else:
        for i, m in enumerate(modals):
            if not isinstance(m, dict):
                errs.append(f"on_modals[{i}] must be an object")
                continue
            if not isinstance(m.get("when"), dict) or not m.get("when"):
                errs.append(f"on_modals[{i}] requires non-empty 'when' condition")
            errs.extend(_validate_step_list(m.get("actions") or [], f"on_modals[{i}].actions"))
    return errs


def _text_matches(snap: dict[str, Any], queries: list[str], *, exact: bool = False) -> list[dict[str, Any]]:
    cw = int(snap.get("clientWidth") or 0)
    ch = int(snap.get("clientHeight") or 0)
    hits: list[dict[str, Any]] = []
    q_norms = [q.strip().lower() for q in queries if str(q).strip()]
    if not q_norms:
        return hits

    def _scan(kind: str, label: str, item: dict[str, Any]) -> None:
        lbl = label.strip()
        if not lbl:
            return
        center = item.get("center")
        if isinstance(center, list) and len(center) == 2 and cw > 0 and ch > 0:
            cx, cy = int(center[0]), int(center[1])
            if cx < 0 or cy < 0 or cx > cw or cy > ch:
                return
        lbl_low = lbl.lower()
        for q_low in q_norms:
            matched = (lbl_low == q_low) if exact else (q_low in lbl_low)
            if matched:
                hits.append(
                    {
                        "kind": kind,
                        "text": lbl,
                        "center": center,
                        "path": str(item.get("path") or item.get("node") or ""),
                        "exactMatch": lbl_low == q_low,
                    }
                )
                break

    for t in snap.get("texts") or []:
        _scan("text", str(t.get("text") or ""), t)
    for b in snap.get("buttons") or []:
        _scan("button", str(b.get("label") or b.get("name") or ""), b)
    return hits


def _as_str_list(val: Any) -> list[str]:
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    s = str(val or "").strip()
    return [s] if s else []


def _check_condition(
    client: GakuAutoToolsClient,
    cond: dict[str, Any],
    params: dict[str, Any],
    *,
    snap: dict[str, Any] | None = None,
    prev_step_status: str = "",
    step_statuses: dict[str, str] | None = None,
) -> tuple[bool, str, dict[str, Any] | None]:
    if not cond:
        return True, "", snap

    if "prev_step_status" in cond:
        expected_prev = str(cond["prev_step_status"] or "").strip()
        if expected_prev and prev_step_status != expected_prev:
            return False, f"prev_step_status {prev_step_status!r} != {expected_prev!r}", snap

    if "step_status" in cond and isinstance(cond["step_status"], dict):
        ss_spec = cond["step_status"]
        target_id = str(ss_spec.get("id") or "").strip()
        expected_st = str(ss_spec.get("status") or "").strip()
        actual_st = (step_statuses or {}).get(target_id, "")
        if target_id and expected_st and actual_st != expected_st:
            return False, f"step {target_id!r} status {actual_st!r} != {expected_st!r}", snap

    if "param_truthy" in cond:
        p = str(cond["param_truthy"])
        if not bool(params.get(p)):
            return False, f"param {p!r} is falsy", snap

    if "param_equals" in cond and isinstance(cond["param_equals"], dict):
        for k, expected in cond["param_equals"].items():
            if params.get(k) != expected:
                return False, f"param {k!r} != {expected!r}", snap

    need_ui = any(
        k in cond
        for k in ("active_scene", "active_scene_not", "top_screen", "top_screen_not", "ui_text", "ui_text_any", "ui_text_none")
    )
    if need_ui and snap is None:
        snap = client.ui_snapshot(include_buttons=True)

    if need_ui and snap is not None:
        scene = str(snap.get("activeScene") or "")
        top = str(snap.get("topScreen") or "")
        asc = str(cond.get("active_scene") or "").strip()
        if asc and asc.lower() not in scene.lower():
            return False, f"activeScene {scene!r} does not contain {asc!r}", snap
        asc_not = str(cond.get("active_scene_not") or "").strip()
        if asc_not and asc_not.lower() in scene.lower():
            return False, f"activeScene {scene!r} matched excluded {asc_not!r}", snap
        ts = str(cond.get("top_screen") or "").strip()
        if ts and ts.lower() not in top.lower():
            return False, f"topScreen {top!r} does not contain {ts!r}", snap
        ts_not = str(cond.get("top_screen_not") or "").strip()
        if ts_not and ts_not.lower() in top.lower():
            return False, f"topScreen {top!r} matched excluded {ts_not!r}", snap

        any_list = _as_str_list(cond.get("ui_text_any")) + _as_str_list(cond.get("ui_text"))
        if any_list and not _text_matches(snap, any_list, exact=bool(cond.get("exact", False))):
            return False, f"none of ui_text {any_list!r} visible", snap

        none_list = _as_str_list(cond.get("ui_text_none"))
        if none_list and _text_matches(snap, none_list, exact=bool(cond.get("exact", False))):
            return False, f"forbidden ui_text {none_list!r} still visible", snap

    if "motion_ready" in cond and cond["motion_ready"] is not None:
        wanted_ready = bool(cond["motion_ready"])
        st = client.status()
        if "motion" in st:
            m_ready = bool((st.get("motion") or {}).get("ready"))
        else:
            try:
                m_ready = bool(client.call_tool("motion.status").get("ready"))
            except GakuClientError:
                m_ready = False
        if m_ready != wanted_ready:
            return False, f"motion_ready={m_ready} != {wanted_ready}", snap

    return True, "", snap


def _scale_ratio_point(
    rx: float,
    ry: float,
    cw: int,
    ch: int,
) -> tuple[int, int]:
    tx = max(0, min(max(0, cw - 1), int(round(float(rx) * cw))))
    ty = max(0, min(max(0, ch - 1), int(round(float(ry) * ch))))
    return tx, ty


def _get_client_size(client: GakuAutoToolsClient, fallback: tuple[int, int] = (540, 960)) -> tuple[int, int]:
    sz = client.recorder.last_client_size()
    if sz and sz[0] > 0 and sz[1] > 0:
        return sz
    try:
        st = client.status()
        cw = int(st.get("clientWidth") or 0)
        ch = int(st.get("clientHeight") or 0)
        if cw > 0 and ch > 0:
            return (cw, ch)
    except GakuClientError:
        pass
    return fallback


class FlowExecutor:
    """Executes validated JSON flows with retries, modal guards, and diagnostics."""

    def __init__(
        self,
        client: GakuAutoToolsClient,
        flow: dict[str, Any],
        params: dict[str, Any],
        *,
        capture_dir: Path | None = None,
        capture_on_fail: bool = True,
    ) -> None:
        self.client = client
        self.flow = flow
        self.params = params
        self.capture_dir = capture_dir or Path(discover_game_paths(client).get("captureDir") or (HERE.parent / "captures"))
        self.capture_on_fail = capture_on_fail
        base = flow.get("baseSize") or [540, 960]
        self.base_size = (
            max(1, int(base[0])) if isinstance(base, list) and len(base) >= 2 else 540,
            max(1, int(base[1])) if isinstance(base, list) and len(base) >= 2 else 960,
        )
        self.modal_counts: dict[int, int] = {}
        self.modals_handled: list[dict[str, Any]] = []

    def _run_wait_for(self, step: dict[str, Any]) -> dict[str, Any]:
        ui_texts = _as_str_list(step.get("ui_texts") or step.get("ui_text"))
        gone_texts = _as_str_list(step.get("ui_text_gone"))
        active_scene = str(step.get("active_scene") or "").strip()
        top_screen = str(step.get("top_screen") or "").strip()
        live_state = str(step.get("live_state") or "").strip()
        motion_ready = step.get("motion_ready")
        actor_ready = step.get("actor_ready")
        physics_ready = step.get("physics_ready")
        delta_ticks = int(step.get("delta_ticks") or 0)
        modal_enabled = bool(step.get("modal_check", True))
        has_modals = bool(self.flow.get("on_modals"))

        # Fast-path delegate when single plain wait_for condition fits client.wait_for
        # and no flow-level modal guards need mid-wait polling.
        if len(ui_texts) <= 1 and not gone_texts and not (modal_enabled and has_modals):
            return self.client.wait_for(
                active_scene=active_scene,
                top_screen=top_screen,
                ui_text=ui_texts[0] if ui_texts else "",
                live_state=live_state,
                motion_ready=bool(motion_ready) if motion_ready is not None else None,
                actor_ready=bool(actor_ready) if actor_ready is not None else None,
                physics_ready=bool(physics_ready) if physics_ready is not None else None,
                delta_ticks=delta_ticks,
                timeout_s=float(step.get("timeout_s", 15.0)),
                poll_ms=int(step.get("poll_ms", 400)),
            )

        timeout_s = float(step.get("timeout_s", 15.0))
        poll_s = max(0.1, min(2.0, float(step.get("poll_ms", 400)) / 1000.0))
        deadline = time.monotonic() + max(0.5, min(300.0, timeout_s))
        start = time.monotonic()
        last_reason = ""
        base_ticks: int | None = None

        cond: dict[str, Any] = {}
        if active_scene:
            cond["active_scene"] = active_scene
        if top_screen:
            cond["top_screen"] = top_screen
        if ui_texts:
            cond["ui_text_any"] = ui_texts
        if gone_texts:
            cond["ui_text_none"] = gone_texts
        if motion_ready is not None:
            cond["motion_ready"] = bool(motion_ready)
        if step.get("exact") is not None:
            cond["exact"] = bool(step.get("exact"))

        need_ui = bool(active_scene or top_screen or ui_texts or gone_texts)
        need_status = bool(delta_ticks > 0 or (modal_enabled and has_modals))

        while True:
            ok_cond = True
            reason = ""
            snap: dict[str, Any] | None = None
            st: dict[str, Any] | None = None
            try:
                with self.client.recorder.internal_probe():
                    if need_status:
                        st = self.client.status()
                        if base_ticks is None:
                            base_ticks = int(st.get("ticks") or 0)
                        if delta_ticks > 0 and (int(st.get("ticks") or 0) - base_ticks) < delta_ticks:
                            ok_cond = False
                            reason = f"ticks delta {(int(st.get('ticks') or 0) - base_ticks)} < {delta_ticks}"

                    can_check_modals = bool(
                        modal_enabled
                        and has_modals
                        and (need_ui or (st is not None and bool(st.get("runtimeReady"))))
                    )
                    if need_ui or can_check_modals:
                        snap = self.client.ui_snapshot(include_buttons=True)

                    if ok_cond and cond:
                        ok_cond, reason, snap = _check_condition(self.client, cond, self.params, snap=snap)

                    if ok_cond and live_state:
                        live = self.client.game_state().get("live", {})
                        ok_cond = live.get("state") == live_state
                        if not ok_cond:
                            reason = f"Live state {live.get('state', 'unknown')} != {live_state}"

                    if ok_cond and (actor_ready is not None or physics_ready):
                        sub_res = self.client.wait_for(
                            actor_ready=bool(actor_ready) if actor_ready is not None else None,
                            physics_ready=bool(physics_ready) if physics_ready is not None else None,
                            timeout_s=0.5,
                            poll_ms=150,
                        )
                        ok_cond = bool(sub_res.get("ok"))
                        if not ok_cond:
                            reason = str(sub_res.get("error") or "status condition false")

                if ok_cond:
                    return {
                        "ok": True,
                        "elapsedMs": int((time.monotonic() - start) * 1000),
                        "activeScene": str((snap or {}).get("activeScene") or ""),
                        "topScreen": str((snap or {}).get("topScreen") or ""),
                    }

                if can_check_modals and snap is not None:
                    handled, _ = self._try_handle_modals(snap=snap)
                    if handled:
                        time.sleep(0.25)
                        continue
            except GakuClientError as e:
                ok_cond = False
                reason = str(e)

            last_reason = reason
            if time.monotonic() >= deadline:
                return {
                    "ok": False,
                    "error": f"Timed out after {timeout_s:.1f}s ({last_reason})",
                    "elapsedMs": int((time.monotonic() - start) * 1000),
                }
            time.sleep(poll_s)

    def _run_tap_text(self, step: dict[str, Any]) -> dict[str, Any]:
        aliases = _as_str_list(step.get("text") or step.get("texts"))
        if not aliases:
            return {"ok": False, "error": "tap_text step requires non-empty 'text'"}

        chosen_alias = aliases[0]
        if len(aliases) > 1:
            with self.client.recorder.internal_probe():
                snap = self.client.ui_snapshot(include_buttons=True)
            hits = _text_matches(snap, aliases, exact=bool(step.get("exact", False)))
            if not hits:
                return {
                    "ok": False,
                    "error": f"No visible UI element matching any alias {aliases!r}",
                    "activeScene": str(snap.get("activeScene") or ""),
                    "topScreen": str(snap.get("topScreen") or ""),
                }
            exact_hits = [h for h in hits if h.get("exactMatch")]
            chosen_alias = (exact_hits[0] if exact_hits else hits[0])["text"]

        return self.client.tap_text(
            chosen_alias,
            exact=bool(step.get("exact", False)),
            index=int(step.get("index", 0)),
            offset_x=int(step.get("offset_x", 0)),
            offset_y=int(step.get("offset_y", 0)),
            hold_ms=int(step.get("hold_ms", 60)),
            activate=bool(step.get("activate", False)),
            wait_ms=int(step.get("wait_ms", 0)),
            allow_danger=bool(step.get("allow_danger", False)),
            require_unique=bool(step.get("require_unique", False)),
            expected_scene=str(step.get("expected_scene") or ""),
            expected_top_screen=str(step.get("expected_top_screen") or ""),
            verify_after_ms=int(step.get("verify_after_ms", 0)),
            verify_text_gone=bool(step.get("verify_text_gone", False)),
            verify_scene_change=bool(step.get("verify_scene_change", False)),
        )

    def _run_tap_node(self, step: dict[str, Any]) -> dict[str, Any]:
        node_pat = str(step.get("path") or step.get("node") or "").strip().lower()
        if not node_pat:
            return {"ok": False, "error": "tap_node requires 'path' or 'node'"}
        label_aliases = [x.lower() for x in _as_str_list(step.get("label") or step.get("label_any"))]

        with self.client.recorder.internal_probe():
            snap = self.client.ui_snapshot(include_buttons=True)
        before_scene = str(snap.get("activeScene") or "")
        before_top = str(snap.get("topScreen") or "")
        exp_scene = str(step.get("expected_scene") or "")
        if exp_scene and exp_scene.lower() not in before_scene.lower():
            return {"ok": False, "error": f"Precondition mismatch: expected activeScene {exp_scene!r}, got {before_scene!r}"}

        cw = int(snap.get("clientWidth") or 0)
        ch = int(snap.get("clientHeight") or 0)
        matches: list[dict[str, Any]] = []
        for kind, raw_list in (("button", snap.get("buttons") or []), ("text", snap.get("texts") or [])):
            for item in raw_list:
                path = str(item.get("path") or item.get("node") or "")
                if node_pat not in path.lower():
                    continue
                center = item.get("center")
                if not isinstance(center, list) or len(center) != 2:
                    continue
                cx, cy = int(center[0]), int(center[1])
                if cw > 0 and ch > 0 and (cx < 0 or cy < 0 or cx > cw or cy > ch):
                    continue
                lbl = str(item.get("label") or item.get("text") or item.get("name") or "").strip()
                if label_aliases and not any(a in lbl.lower() for a in label_aliases):
                    continue
                matches.append({"kind": kind, "text": lbl, "path": path, "center": [cx, cy]})

        if not matches:
            return {"ok": False, "error": f"No visible UI node matching {node_pat!r}", "activeScene": before_scene}

        chosen = matches[max(0, min(len(matches) - 1, int(step.get("index", 0))))]
        if not bool(step.get("allow_danger", False)):
            hit_danger = match_danger_label(chosen["text"], chosen["path"])
            if hit_danger:
                raise GakuClientError(f"Blocked potentially dangerous tap_node on {chosen['path']!r} (matched {hit_danger!r})")

        tx = int(chosen["center"][0]) + int(step.get("offset_x", 0))
        ty = int(chosen["center"][1]) + int(step.get("offset_y", 0))
        res = self.client.tap(
            tx,
            ty,
            hold_ms=int(step.get("hold_ms", 60)),
            activate=bool(step.get("activate", False)),
            wait_ms=int(step.get("wait_ms", 0)),
        )
        return {
            "ok": bool(res.get("ok", True)),
            "matched": chosen,
            "tapped": {"x": tx, "y": ty},
            "activeScene": before_scene,
            "topScreen": before_top,
        }

    def _run_step_once(self, step: dict[str, Any]) -> dict[str, Any]:
        action = str(step.get("action") or "").strip()
        if action == "wait_for":
            return self._run_wait_for(step)
        if action == "tap_text":
            return self._run_tap_text(step)
        if action == "tap_node":
            return self._run_tap_node(step)
        if action in ("tap_ratio", "tap"):
            cw, ch = _get_client_size(self.client, self.base_size)
            if action == "tap_ratio" or ("rx" in step and "ry" in step):
                tx, ty = _scale_ratio_point(float(step["rx"]), float(step["ry"]), cw, ch)
            else:
                tx, ty = int(step["x"]), int(step["y"])
                if step.get("scale_from_base", True) and self.base_size != (cw, ch):
                    tx = int(round(tx * (cw / float(self.base_size[0]))))
                    ty = int(round(ty * (ch / float(self.base_size[1]))))
            return self.client.tap(
                tx,
                ty,
                hold_ms=int(step.get("hold_ms", 60)),
                activate=bool(step.get("activate", False)),
                wait_ms=int(step.get("wait_ms", 0)),
            )
        if action in ("swipe_ratio", "swipe"):
            cw, ch = _get_client_size(self.client, self.base_size)
            if action == "swipe_ratio" or all(k in step for k in ("rx1", "ry1", "rx2", "ry2")):
                x1, y1 = _scale_ratio_point(float(step["rx1"]), float(step["ry1"]), cw, ch)
                x2, y2 = _scale_ratio_point(float(step["rx2"]), float(step["ry2"]), cw, ch)
            else:
                x1, y1, x2, y2 = int(step["x1"]), int(step["y1"]), int(step["x2"]), int(step["y2"])
                if step.get("scale_from_base", True) and self.base_size != (cw, ch):
                    sx = cw / float(self.base_size[0])
                    sy = ch / float(self.base_size[1])
                    x1, y1, x2, y2 = int(round(x1 * sx)), int(round(y1 * sy)), int(round(x2 * sx)), int(round(y2 * sy))
            return self.client.swipe(
                x1,
                y1,
                x2,
                y2,
                duration_ms=int(step.get("duration_ms", 300)),
                hold_ms=int(step.get("hold_ms", 0)),
                fps=int(step.get("fps", 60)),
                activate=bool(step.get("activate", False)),
            )
        if action == "call_tool":
            tool_name = str(step.get("tool") or step.get("name") or "").strip()
            if not tool_name:
                return {"ok": False, "error": "call_tool step requires 'tool'"}
            try:
                res = self.client.call_tool(tool_name, dict(step.get("arguments") or {}))
                return {"ok": res.get("ok") is not False, "result": res}
            except GakuProtocolError as e:
                if e.status == 404 and bool(step.get("ignore_not_found", False)):
                    return {"ok": True, "skipped": True, "reason": str(e)}
                return {"ok": False, "error": str(e)}
        if action == "set_input_guard":
            return self.client.set_input_guard(bool(step.get("enabled", True)))
        if action == "fit_window":
            return self.client.fit_window()
        if action == "resize_window":
            return self.client.resize_window(int(step["width"]), int(step["height"]))
        if action == "capture_window":
            out_dir = Path(step.get("output_dir") or self.capture_dir)
            return self.client.save_window_png(out_dir, name=step.get("name"), method=str(step.get("method", "auto")))
        if action == "capture_diff":
            out_dir = Path(step.get("output_dir") or self.capture_dir)
            return self.client.capture_diff(
                delay_ms=int(step.get("delay_ms", 500)),
                threshold=int(step.get("threshold", 10)),
                method=str(step.get("method", "present")),
                rois=step.get("rois"),
                save_images=bool(step.get("save_images", False)),
                output_dir=out_dir,
                name_prefix=str(step.get("name_prefix", "flow_diff")),
                require_same_source=bool(step.get("require_same_source", False)),
                include_motion_context=bool(step.get("include_motion_context", False)),
            )
        if action == "repro_bundle":
            out_dir = Path(step.get("output_dir") or (self.capture_dir / "repro_bundles"))
            return collect_repro_bundle(
                self.client,
                out_dir,
                name=str(step.get("name") or self.flow.get("name") or "flow_repro"),
                motion_key=str(step.get("motion_key") or ""),
                time_seconds=float(step["time_seconds"]) if step.get("time_seconds") is not None else None,
                slot_index=int(step["slot_index"]) if step.get("slot_index") is not None else None,
                pause=bool(step.get("pause", True)),
                delay_ms=int(step.get("delay_ms", 500)),
                threshold=int(step.get("threshold", 10)),
                method=str(step.get("method", "present")),
                rois=step.get("rois"),
                capture_3d=bool(step.get("capture_3d", True)),
                include_face=bool(step.get("include_face", True)),
                include_burst=bool(step.get("include_burst", True)),
                note=str(step.get("note") or ""),
                settle_ms=int(step.get("settle_ms", 400)),
            )
        if action == "assert":
            cond = {k: v for k, v in step.items() if k not in ("id", "action", "description", "when", "optional", "retry", "retry_delay_ms", "post_wait_ms", "modal_check")}
            ok_c, reason, snap = _check_condition(self.client, cond, self.params)
            return {
                "ok": ok_c,
                **({"error": f"Assertion failed: {reason}"} if not ok_c else {}),
                **({"activeScene": snap.get("activeScene"), "topScreen": snap.get("topScreen")} if snap else {}),
            }
        if action == "sleep":
            ms = max(0, min(30000, int(step.get("ms", 300))))
            time.sleep(ms / 1000.0)
            return {"ok": True, "sleptMs": ms}
        return {"ok": False, "error": f"Unsupported action: {action!r}"}

    def _try_handle_modals(
        self,
        *,
        depth: int = 0,
        snap: dict[str, Any] | None = None,
    ) -> tuple[bool, list[dict[str, Any]]]:
        if depth >= 2:
            return False, []
        modals = self.flow.get("on_modals") or []
        if not modals:
            return False, []
        if snap is None:
            try:
                with self.client.recorder.internal_probe():
                    snap = self.client.ui_snapshot(include_buttons=True)
            except GakuClientError:
                return False, []

        handled_records: list[dict[str, Any]] = []
        for idx, rule in enumerate(modals):
            max_trig = int(rule.get("max_triggers", 3))
            used = self.modal_counts.get(idx, 0)
            if used >= max_trig:
                continue
            cond = substitute_placeholders(rule.get("when") or {}, self.params)
            ok_match, _, _ = _check_condition(self.client, cond, self.params, snap=snap)
            if not ok_match:
                continue

            self.modal_counts[idx] = used + 1
            rule_name = str(rule.get("name") or f"modal_{idx}")
            action_results: list[dict[str, Any]] = []
            all_ok = True
            for sub in rule.get("actions") or []:
                resolved_sub = substitute_placeholders(sub, self.params)
                r = self._run_step_once(resolved_sub)
                action_results.append({"action": resolved_sub.get("action"), "ok": bool(r.get("ok", True)), "result": r})
                if not r.get("ok", True):
                    all_ok = False
                    break
            rec = {"name": rule_name, "ok": all_ok, "actions": action_results}
            self.modals_handled.append(rec)
            handled_records.append(rec)
            return all_ok, handled_records
        return False, []

    def run(self) -> dict[str, Any]:
        started = time.monotonic()
        step_results: list[dict[str, Any]] = []
        step_statuses: dict[str, str] = {}
        prev_step_status = ""

        for idx, raw_step in enumerate(self.flow.get("steps") or []):
            step = substitute_placeholders(raw_step, self.params)
            step_id = str(step.get("id") or f"step_{idx + 1}")
            action = str(step.get("action") or "")

            if "when" in step and isinstance(step["when"], dict):
                ok_when, why_skip, _ = _check_condition(
                    self.client,
                    step["when"],
                    self.params,
                    prev_step_status=prev_step_status,
                    step_statuses=step_statuses,
                )
                if not ok_when:
                    step_results.append({"id": step_id, "action": action, "status": "skipped", "reason": why_skip})
                    step_statuses[step_id] = "skipped"
                    prev_step_status = "skipped"
                    continue

            max_retries = max(0, int(step.get("retry", 0)))
            retry_delay_s = max(0.05, min(10.0, float(step.get("retry_delay_ms", 400)) / 1000.0))
            modal_enabled = bool(step.get("modal_check", True))

            t_step = time.monotonic()
            attempts = 0
            modal_retries = 0
            last_res: dict[str, Any] = {"ok": False, "error": "not executed"}

            while True:
                attempts += 1
                try:
                    last_res = self._run_step_once(step)
                except GakuClientError as e:
                    # Danger guard blocks must fail immediately without modal dismissal or retries.
                    if "Blocked potentially dangerous" in str(e):
                        raise
                    last_res = {"ok": False, "error": str(e)}

                if last_res.get("ok", True):
                    break

                if modal_enabled and modal_retries < int(step.get("max_modal_retries", 5)):
                    handled, _ = self._try_handle_modals()
                    if handled:
                        modal_retries += 1
                        time.sleep(0.25)
                        continue

                if attempts <= max_retries:
                    time.sleep(retry_delay_s)
                    continue
                break

            elapsed_ms = int((time.monotonic() - t_step) * 1000)
            ok_step = bool(last_res.get("ok", True))
            if ok_step and int(step.get("post_wait_ms", 0)) > 0:
                time.sleep(min(15.0, int(step["post_wait_ms"]) / 1000.0))

            step_status = "ok" if ok_step else ("optional_failed" if step.get("optional") else "failed")
            rec: dict[str, Any] = {
                "id": step_id,
                "action": action,
                "status": step_status,
                "attempts": attempts,
                "elapsedMs": elapsed_ms,
                "detail": last_res,
            }
            step_results.append(rec)
            step_statuses[step_id] = step_status
            prev_step_status = step_status

            if not ok_step and not step.get("optional"):
                fail_out: dict[str, Any] = {
                    "ok": False,
                    "flow": str(self.flow.get("name") or ""),
                    "failedStep": step_id,
                    "error": str(last_res.get("error") or f"Step {step_id} failed"),
                    "elapsedMs": int((time.monotonic() - started) * 1000),
                    "params": self.params,
                    "modalsHandled": self.modals_handled,
                    "steps": step_results,
                }
                try:
                    with self.client.recorder.internal_probe():
                        fail_snap = compact_ui_snapshot(self.client.ui_snapshot(include_buttons=False), limit=40)
                    fail_out["failureSnapshot"] = fail_snap
                except GakuClientError:
                    pass
                if self.capture_on_fail:
                    try:
                        slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(self.flow.get("name") or "flow")).strip("_") or "flow"
                        cap = self.client.save_window_png(
                            self.capture_dir,
                            name=f"fail_{slug}_{int(time.time())}.png",
                            method="auto",
                        )
                        fail_out["failureCapturePath"] = cap.get("path", "")
                    except Exception:  # noqa: BLE001
                        pass
                return fail_out

        return {
            "ok": True,
            "flow": str(self.flow.get("name") or ""),
            "elapsedMs": int((time.monotonic() - started) * 1000),
            "params": self.params,
            "modalsHandled": self.modals_handled,
            "steps": step_results,
        }


def run_flow(
    client: GakuAutoToolsClient,
    flow_or_path: str | Path | dict[str, Any],
    *,
    params: dict[str, Any] | None = None,
    capture_dir: str | Path | None = None,
    capture_on_fail: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Load, validate, resolve parameters, and execute (or dry-run) a declarative Flow."""
    source_path = ""
    if isinstance(flow_or_path, dict):
        flow_doc = copy.deepcopy(flow_or_path)
    else:
        fpath = resolve_flow_path(flow_or_path)
        source_path = str(fpath)
        flow_doc = json.loads(fpath.read_text(encoding="utf-8"))

    errs = validate_flow(flow_doc)
    if errs:
        return {"ok": False, "error": "; ".join(errs), "validationErrors": errs, **({"path": source_path} if source_path else {})}

    resolved_params = resolve_flow_params(flow_doc, params)
    # Pre-validate placeholders during dry-run as well as live run
    resolved_steps = [substitute_placeholders(s, resolved_params) for s in flow_doc.get("steps") or []]
    if dry_run:
        return {
            "ok": True,
            "dryRun": True,
            "flow": str(flow_doc.get("name") or ""),
            **({"path": source_path} if source_path else {}),
            "params": resolved_params,
            "steps": resolved_steps,
        }

    executor = FlowExecutor(
        client,
        flow_doc,
        resolved_params,
        capture_dir=Path(capture_dir) if capture_dir else None,
        capture_on_fail=capture_on_fail,
    )
    res = executor.run()
    if source_path:
        res["path"] = source_path
    return res


def _parse_kv_params(pairs: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for item in pairs:
        if "=" not in item:
            raise ValueError(f"Expected KEY=VALUE for --param, got {item!r}")
        k, v = item.split("=", 1)
        out[k.strip()] = v
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run or list GakuAutoTools declarative JSON flows")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="List discoverable .flow.json files")
    p_list.add_argument("--json", action="store_true")

    p_run = sub.add_parser("run", help="Execute a .flow.json file or flow name")
    p_run.add_argument("flow", help="Flow name or path to .flow.json")
    p_run.add_argument("--url", default=None)
    p_run.add_argument("--token", default=None)
    p_run.add_argument("--param", action="append", default=[], help="KEY=VALUE parameter override (repeatable)")
    p_run.add_argument("--params-json", default="", help="JSON object of parameters")
    p_run.add_argument("--no-fail-capture", action="store_true")
    p_run.add_argument("--dry-run", action="store_true")
    p_run.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "list":
        flows = discover_flows()
        if args.json:
            print(json.dumps({"ok": True, "flows": flows}, ensure_ascii=False, indent=2))
        else:
            for fl in flows:
                print(f"- {fl.get('name')}: {fl.get('description', '')} ({fl.get('path')})")
        return 0

    cli = GakuAutoToolsClient(base_url=args.url, token=args.token)
    p_obj: dict[str, Any] = {}
    if args.params_json.strip():
        loaded = json.loads(args.params_json)
        if not isinstance(loaded, dict):
            raise SystemExit("--params-json must be a JSON object")
        p_obj.update(loaded)
    if args.param:
        p_obj.update(_parse_kv_params(args.param))

    res = run_flow(
        cli,
        args.flow,
        params=p_obj,
        capture_on_fail=not args.no_fail_capture,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
