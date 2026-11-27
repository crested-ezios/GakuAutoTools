"""Lightweight Action Trace ring buffer + optional JSONL recorder for GakuAutoTools (pure stdlib)."""

from __future__ import annotations

from collections import deque
from contextlib import contextmanager
import json
import threading
import time
from pathlib import Path
from typing import Any, Iterator


_READ_ONLY_TOOLS: frozenset[str] = frozenset(
    {
        "base.status",
        "base.health",
        "motion.status",
        "motion.list",
        "diag.physics",
        "diag.face",
        "diag.burst",
        "motion.diag_physics",
        "screenshot.capabilities",
        "video.status",
    }
)


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def resolve_ui_target_at_point(
    snap: dict[str, Any],
    x: int,
    y: int,
    *,
    max_distance: float = 95.0,
) -> dict[str, Any] | None:
    """Resolve raw client coords (x, y) against a UI snapshot to text/node/offset + normalized ratio."""
    cw = int(snap.get("clientWidth") or 0)
    ch = int(snap.get("clientHeight") or 0)

    def _ratio_of(px: int, py: int) -> list[float] | None:
        if cw > 0 and ch > 0:
            return [round(px / float(cw), 5), round(py / float(ch), 5)]
        return None

    best_rect_hit: tuple[int, dict[str, Any]] | None = None
    best_near: tuple[float, dict[str, Any]] | None = None

    def _consider(kind: str, label: str, item: dict[str, Any]) -> None:
        nonlocal best_rect_hit, best_near
        center = item.get("center")
        if not isinstance(center, list) or len(center) != 2:
            return
        cx, cy = int(center[0]), int(center[1])
        if cw > 0 and ch > 0 and (cx < 0 or cy < 0 or cx > cw or cy > ch):
            return
        dx, dy = int(x - cx), int(y - cy)
        dist = (dx * dx + dy * dy) ** 0.5
        path = str(item.get("path") or item.get("node") or "")
        rect = item.get("rect")
        candidate = {
            "kind": kind,
            "text": label.strip(),
            "path": path,
            "center": [cx, cy],
            "offset": [dx, dy],
            "distance": round(dist, 2),
        }
        if isinstance(rect, list) and len(rect) == 4:
            rx, ry, rw, rh = int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])
            if rw > 0 and rh > 0 and rx <= x <= rx + rw and ry <= y <= ry + rh:
                area = rw * rh
                if best_rect_hit is None or area < best_rect_hit[0]:
                    best_rect_hit = (area, candidate)
        if dist <= max_distance:
            # Prefer labeled items slightly when distances tie
            score = dist - (6.0 if label.strip() else 0.0)
            if best_near is None or score < best_near[0]:
                best_near = (score, candidate)

    for b in snap.get("buttons") or []:
        lbl = str(b.get("label") or "")
        _consider("button", lbl, b)
    for t in snap.get("texts") or []:
        lbl = str(t.get("text") or "")
        if lbl.strip():
            _consider("text", lbl, t)

    chosen = best_rect_hit[1] if best_rect_hit is not None else (best_near[1] if best_near is not None else None)
    ratio = _ratio_of(int(x), int(y))
    if chosen is None and ratio is None:
        return None
    out: dict[str, Any] = {
        "activeScene": str(snap.get("activeScene") or ""),
        "topScreen": str(snap.get("topScreen") or ""),
        "clientSize": [cw, ch],
    }
    if ratio is not None:
        out["ratio"] = ratio
    if chosen is not None:
        out["candidate"] = chosen
    return out


class ActionRecorder:
    """Thread-safe Action Trace buffer + optional explicit JSONL session recorder."""

    def __init__(self, *, maxlen: int = 200) -> None:
        self._lock = threading.Lock()
        self._events: deque[dict[str, Any]] = deque(maxlen=max(20, int(maxlen)))
        self._seq: int = 0
        self._active: bool = False
        self._session_name: str = ""
        self._log_path: Path | None = None
        self._started_at: str = ""
        self._capture_snapshots: bool = False
        self._internal_depth = threading.local()
        self._last_client_size: tuple[int, int] | None = None
        self._last_scene: str = ""
        self._last_top_screen: str = ""

    @contextmanager
    def internal_probe(self) -> Iterator[None]:
        """Suppress recording of nested status/ui probes launched by wait_for/tap_text/capture_diff."""
        cur = int(getattr(self._internal_depth, "count", 0))
        self._internal_depth.count = cur + 1
        try:
            yield
        finally:
            self._internal_depth.count = cur

    @property
    def in_internal_probe(self) -> bool:
        return int(getattr(self._internal_depth, "count", 0)) > 0

    @property
    def active(self) -> bool:
        with self._lock:
            return self._active

    @property
    def capture_snapshots(self) -> bool:
        with self._lock:
            return self._active and self._capture_snapshots

    def update_scene_hint(self, snap_or_status: dict[str, Any]) -> None:
        if not isinstance(snap_or_status, dict):
            return
        with self._lock:
            cw = int(snap_or_status.get("clientWidth") or 0)
            ch = int(snap_or_status.get("clientHeight") or 0)
            if cw > 0 and ch > 0:
                self._last_client_size = (cw, ch)
            if "activeScene" in snap_or_status:
                self._last_scene = str(snap_or_status.get("activeScene") or "")
            if "topScreen" in snap_or_status:
                self._last_top_screen = str(snap_or_status.get("topScreen") or "")

    def last_client_size(self) -> tuple[int, int] | None:
        with self._lock:
            return self._last_client_size

    def start(
        self,
        *,
        log_path: str | Path | None = None,
        session_name: str = "trace",
        capture_snapshots: bool = True,
        clear_buffer: bool = False,
    ) -> dict[str, Any]:
        ts_tag = time.strftime("%Y%m%d_%H%M%S", time.localtime())
        clean_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in (session_name or "trace")).strip("._-") or "trace"
        resolved_path: Path | None = Path(log_path) if log_path else None
        if resolved_path is not None:
            resolved_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            if clear_buffer:
                self._events.clear()
            self._active = True
            self._session_name = clean_name
            self._log_path = resolved_path
            self._started_at = _utc_now()
            self._capture_snapshots = bool(capture_snapshots)
            self._meta_ts = ts_tag
        return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._active = False
        return self.status()

    def clear(self) -> dict[str, Any]:
        with self._lock:
            self._events.clear()
        return self.status()

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "ok": True,
                "active": self._active,
                "captureSnapshots": self._capture_snapshots,
                "sessionName": self._session_name,
                "startedAtUtc": self._started_at,
                "logPath": str(self._log_path) if self._log_path else "",
                "bufferedEvents": len(self._events),
                "lastClientSize": list(self._last_client_size) if self._last_client_size else None,
            }

    def record(
        self,
        op: str,
        args: dict[str, Any],
        *,
        ok: bool = True,
        elapsed_ms: int = 0,
        active_scene: str | None = None,
        top_screen: str | None = None,
        matched: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
        error: str = "",
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if op == "call_tool" and str(args.get("name") or "") in _READ_ONLY_TOOLS:
            return {}
        with self._lock:
            self._seq += 1
            entry: dict[str, Any] = {
                "seq": self._seq,
                "tsUtc": _utc_now(),
                "op": op,
                "args": dict(args),
                "ok": bool(ok),
                "elapsedMs": int(max(0, elapsed_ms)),
                "activeScene": active_scene if active_scene is not None else self._last_scene,
                "topScreen": top_screen if top_screen is not None else self._last_top_screen,
            }
            if matched:
                entry["matched"] = matched
            if context:
                entry["context"] = context
            if error:
                entry["error"] = error
            if extra:
                entry.update(extra)
            if self._last_client_size is not None and "clientSize" not in entry:
                entry["clientSize"] = list(self._last_client_size)
            self._events.append(entry)
            log_file = self._log_path if self._active else None
        if log_file is not None:
            with log_file.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def recent(self, *, limit: int = 50, include_errors: bool = True) -> list[dict[str, Any]]:
        n = max(1, min(200, int(limit)))
        with self._lock:
            items = list(self._events)
        if not include_errors:
            items = [e for e in items if e.get("ok", True)]
        return items[-n:]


def load_trace_jsonl(path: str | Path, *, limit: int | None = None) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Trace file not found: {p}")
    rows: list[dict[str, Any]] = []
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
        s = ln.strip()
        if not s:
            continue
        obj = json.loads(s)
        if isinstance(obj, dict):
            rows.append(obj)
    if limit is not None and limit > 0:
        return rows[-int(limit):]
    return rows
