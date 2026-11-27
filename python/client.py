"""Out-of-process Python client for GakuAutoTools.dll + Win32/MaaFramework 2D fallback."""

from __future__ import annotations

import configparser
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np


DEFAULT_URL = "http://127.0.0.1:17170"
DANGER_KEYWORDS: tuple[str, ...] = (
    "ジュエル",
    "購入",
    "課金",
    "有償",
    "宝石",
    "破棄",
    "リタイア",
    "放弃",
    "重置",
    "清除缓存",
)


class GakuClientError(RuntimeError):
    """Base error for GakuAutoTools client."""


class GakuOfflineError(GakuClientError, ConnectionError):
    """Plugin HTTP endpoint is unreachable (game closed, restarting, or plugin disabled)."""


class GakuProtocolError(GakuClientError):
    """Plugin returned an HTTP error or invalid payload."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.message = message


def default_base_url() -> str:
    if url := os.environ.get("GAKU_AUTOTOOLS_URL", "").strip():
        return url.rstrip("/")
    port = os.environ.get("GAKU_AUTOTOOLS_PORT", "").strip()
    if port.isdigit():
        return f"http://127.0.0.1:{port}"
    return DEFAULT_URL


def default_token() -> str | None:
    tok = os.environ.get("GAKU_AUTOTOOLS_TOKEN", "").strip()
    return tok or None


def find_unity_window(title: str = "gakumas") -> int | None:
    u32 = ctypes.windll.user32
    hits: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _enum(hwnd: int, _lp: int) -> bool:
        cls = ctypes.create_unicode_buffer(256)
        u32.GetClassNameW(hwnd, cls, 256)
        if cls.value == "UnityWndClass":
            buf = ctypes.create_unicode_buffer(256)
            u32.GetWindowTextW(hwnd, buf, 256)
            hits.append((int(hwnd), buf.value))
        return True

    u32.EnumWindows(_enum, 0)
    if not hits:
        return None
    low = title.lower()
    for hwnd, text in hits:
        if low and low in text.lower():
            return hwnd
    return hits[0][0]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


def grab_window_gdi_bgr(hwnd: int | None = None, title: str = "gakumas") -> np.ndarray:
    """Capture Unity client area BGR via Screen DC BitBlt (fallback when Present/MaaFW unavailable)."""
    u32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    try:
        u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass

    target = hwnd or find_unity_window(title)
    if not target:
        raise GakuOfflineError("UnityWndClass window not found")

    rc = wt.RECT()
    if not u32.GetClientRect(target, ctypes.byref(rc)):
        raise GakuClientError("GetClientRect failed")
    w, h = int(rc.right - rc.left), int(rc.bottom - rc.top)
    if w <= 0 or h <= 0:
        raise GakuClientError(f"Window client area is empty or minimized ({w}x{h})")

    org = wt.POINT(0, 0)
    if not u32.ClientToScreen(target, ctypes.byref(org)):
        raise GakuClientError("ClientToScreen failed")

    hdc_src = u32.GetDC(None)
    if not hdc_src:
        raise GakuClientError("GetDC(NULL) failed")
    mem_dc = gdi32.CreateCompatibleDC(hdc_src)
    bmp = gdi32.CreateCompatibleBitmap(hdc_src, w, h)
    old = gdi32.SelectObject(mem_dc, bmp)
    try:
        SRCCOPY = 0x00CC0020
        if not gdi32.BitBlt(mem_dc, 0, 0, w, h, hdc_src, org.x, org.y, SRCCOPY):
            raise GakuClientError("BitBlt failed")
        bi = _BITMAPINFO()
        bi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bi.bmiHeader.biWidth = w
        bi.bmiHeader.biHeight = -h  # top-down
        bi.bmiHeader.biPlanes = 1
        bi.bmiHeader.biBitCount = 32
        raw = ctypes.create_string_buffer(w * h * 4)
        rows = gdi32.GetDIBits(mem_dc, bmp, 0, h, raw, ctypes.byref(bi), 0)
        if rows == 0:
            raise GakuClientError("GetDIBits failed")
        arr = np.frombuffer(raw.raw, dtype=np.uint8).reshape(h, w, 4)
        return np.ascontiguousarray(arr[:, :, :3])
    finally:
        gdi32.SelectObject(mem_dc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem_dc)
        u32.ReleaseDC(None, hdc_src)


def grab_window_maafw_bgr(hwnd: int | None = None, title: str = "gakumas") -> np.ndarray:
    """Capture Unity client area BGR via optional MaaFramework FramePool controller."""
    from maa.controller import Win32Controller
    from maa.define import MaaWin32InputMethodEnum as I
    from maa.define import MaaWin32ScreencapMethodEnum as S
    from maa.toolkit import Toolkit

    target = hwnd or find_unity_window(title)
    if not target:
        raise GakuOfflineError("UnityWndClass window not found")
    log_dir = os.path.join(os.environ.get("TEMP", "."), "gaku-autotools-maafw")
    os.makedirs(log_dir, exist_ok=True)
    Toolkit.init_option(log_dir)
    ctrl = Win32Controller(
        target,
        screencap_method=int(S.FramePool),
        mouse_method=int(I.SendMessage),
        keyboard_method=int(I.SendMessage),
    )
    ctrl.set_screenshot_use_raw_size(True)
    if not ctrl.post_connection().wait().succeeded:
        raise GakuClientError("MaaFramework FramePool connection failed")
    job = ctrl.post_screencap().wait()
    if not job.succeeded:
        raise GakuClientError("MaaFramework FramePool screencap failed")
    img = job.get()
    if img is None or not getattr(img, "size", 0):
        raise GakuClientError("MaaFramework returned empty frame")
    return np.ascontiguousarray(img)


def save_bgr_png(bgr: np.ndarray, output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image

        Image.fromarray(bgr[:, :, ::-1]).save(path, format="PNG")
        return path
    except ImportError:
        import cv2

        ok, enc = cv2.imencode(".png", bgr)
        if not ok:
            raise GakuClientError("cv2.imencode('.png') failed")
        path.write_bytes(enc.tobytes())
        return path


def configure_gakuloader_profile(ini_path: str | Path, mode: str) -> dict[str, Any]:
    """Toggle conflicting plugins in GakuLoader/Configs/gakuloader.ini for 'hiro' vs 'debug'."""
    mode_norm = mode.strip().lower()
    if mode_norm not in ("hiro", "debug"):
        raise ValueError(f"Unsupported profile mode: {mode!r}; expected 'hiro' or 'debug'")

    path = Path(ini_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        bak = path.with_suffix(path.suffix + ".bak")
        if not bak.exists():
            shutil.copy2(path, bak)

    cp = configparser.ConfigParser()
    cp.optionxform = str  # preserve exact DLL filename case
    if path.exists():
        cp.read(path, encoding="utf-8")
    if not cp.has_section("plugins"):
        cp.add_section("plugins")

    if mode_norm == "hiro":
        desired = {
            "GakuAutoTools.dll": "true",
            "GakuLocalify.dll": "false",
            "GakuMotion.dll": "false",
            "GakuVRify.dll": "false",
            "ScreenshotManager.dll": "false",
            "VideoExporter.dll": "false",
        }
    else:
        desired = {
            "GakuAutoTools.dll": "true",
            "GakuLocalify.dll": "true",
            "GakuMotion.dll": "true",
            "ScreenshotManager.dll": "true",
            "VideoExporter.dll": "true",
        }

    for key, val in desired.items():
        cp.set("plugins", key, val)

    with path.open("w", encoding="utf-8") as f:
        cp.write(f, space_around_delimiters=False)

    return {"ok": True, "mode": mode_norm, "iniPath": str(path), "plugins": dict(cp.items("plugins"))}


class GakuAutoToolsClient:
    """HTTP client for GakuAutoTools.dll local loopback server."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.base_url = (base_url or default_base_url()).rstrip("/")
        self.token = default_token() if token is None else (token or None)
        self.timeout = float(timeout)

    def _request(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        url = self.base_url + path
        if query:
            clean = {k: v for k, v in query.items() if v is not None and v != ""}
            if clean:
                url += "?" + urllib.parse.urlencode(clean)

        headers: dict[str, str] = {}
        if self.token:
            headers["X-Gaku-Token"] = self.token

        data: bytes | None = None
        if json_body is not None:
            data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return int(resp.status), hdrs, resp.read()
        except urllib.error.HTTPError as e:
            raw = e.read()
            msg = raw.decode("utf-8", errors="replace")
            try:
                parsed = json.loads(msg)
                if isinstance(parsed, dict) and parsed.get("error"):
                    msg = str(parsed["error"])
            except Exception:
                pass
            raise GakuProtocolError(int(e.code), msg) from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise GakuOfflineError(f"Cannot reach GakuAutoTools at {self.base_url}: {e}") from e

    def _json(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        _, _, raw = self._request(method, path, query=query, json_body=json_body, timeout=timeout)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise GakuProtocolError(500, "Expected JSON object response")
        return data

    def health(self) -> dict[str, Any]:
        return self._json("GET", "/health", timeout=2.0)

    def status(self) -> dict[str, Any]:
        return self._json("GET", "/status")

    def list_tools(self) -> dict[str, Any]:
        return self._json("GET", "/tools")

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return self._json(
            "POST",
            "/call",
            json_body={
                "name": str(name),
                "arguments": arguments if arguments is not None else {},
            },
            timeout=timeout,
        )

    def ui_snapshot(
        self,
        *,
        filter_text: str = "",
        include_buttons: bool = True,
        timeout_ms: int | None = None,
        retries: int = 2,
    ) -> dict[str, Any]:
        q: dict[str, Any] = {
            "filter": filter_text or None,
            "includeButtons": "1" if include_buttons else "0",
        }
        if timeout_ms is not None and timeout_ms > 0:
            q["timeoutMs"] = int(timeout_ms)
        attempts = max(1, int(retries) + 1)
        for attempt in range(attempts):
            try:
                return self._json("GET", "/ui/snapshot", query=q)
            except GakuProtocolError as e:
                if e.status == 503 and "main thread" in e.message.lower() and attempt + 1 < attempts:
                    time.sleep(0.4)
                    continue
                raise

    def tap(
        self,
        x: int,
        y: int,
        *,
        hold_ms: int = 60,
        activate: bool = False,
        wait_ms: int = 0,
    ) -> dict[str, Any]:
        res = self._json(
            "POST",
            "/input/tap",
            json_body={"x": int(x), "y": int(y), "holdMs": int(hold_ms), "activate": bool(activate)},
        )
        if wait_ms > 0:
            time.sleep(min(10.0, wait_ms / 1000.0))
            res["waitedMs"] = int(min(10000, wait_ms))
        return res

    def swipe(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        *,
        duration_ms: int = 300,
        hold_ms: int = 0,
        fps: int = 60,
        activate: bool = False,
    ) -> dict[str, Any]:
        return self._json(
            "POST",
            "/input/swipe",
            json_body={
                "x1": int(x1),
                "y1": int(y1),
                "x2": int(x2),
                "y2": int(y2),
                "durationMs": int(duration_ms),
                "holdMs": int(hold_ms),
                "fps": int(fps),
                "activate": bool(activate),
            },
        )

    def set_input_guard(self, enabled: bool) -> dict[str, Any]:
        return self._json("POST", "/input/guard", json_body={"enabled": bool(enabled)})

    def fit_window(self) -> dict[str, Any]:
        return self._json("POST", "/window/fit", json_body={})

    def resize_window(self, width: int, height: int) -> dict[str, Any]:
        return self._json("POST", "/window/resize", json_body={"width": int(width), "height": int(height)})

    def frame_bgr(self, *, width: int = 0, height: int = 0) -> tuple[np.ndarray, dict[str, str]]:
        q = {"width": width, "height": height}
        try:
            _, hdrs, raw = self._request("GET", "/frame.raw", query=q)
        except GakuProtocolError as e:
            if e.status != 404:
                raise
            _, hdrs, raw = self._request("GET", "/frame/bgr", query=q)
        w = int(hdrs.get("x-frame-width", "0"))
        h = int(hdrs.get("x-frame-height", "0"))
        if w <= 0 or h <= 0 or len(raw) != w * h * 3:
            raise GakuProtocolError(500, f"Malformed BGR frame ({w}x{h}, bytes={len(raw)})")
        img = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3).copy()
        return img, hdrs

    def capture_window_bgr(self, *, method: str = "auto", hwnd: int | None = None) -> tuple[np.ndarray, str]:
        m = method.strip().lower()
        if m in ("auto", "present"):
            try:
                img, _ = self.frame_bgr()
                return img, "present"
            except GakuClientError:
                if m == "present":
                    raise
        if m in ("auto", "maafw"):
            try:
                return grab_window_maafw_bgr(hwnd=hwnd), "maafw"
            except Exception:
                if m == "maafw":
                    raise
        return grab_window_gdi_bgr(hwnd=hwnd), "gdi"

    def save_window_png(
        self,
        output_dir: str | Path,
        *,
        name: str | None = None,
        method: str = "auto",
        hwnd: int | None = None,
    ) -> dict[str, Any]:
        bgr, source = self.capture_window_bgr(method=method, hwnd=hwnd)
        fname = name or f"window_{int(time.time() * 1000)}.png"
        if not fname.lower().endswith(".png"):
            fname += ".png"
        out_path = save_bgr_png(bgr, Path(output_dir) / fname)
        h, w = int(bgr.shape[0]), int(bgr.shape[1])
        return {"ok": True, "path": str(out_path), "width": w, "height": h, "source": source}

    def capture_diff(
        self,
        *,
        delay_ms: int = 1000,
        threshold: int = 10,
        method: str = "auto",
        rois: list[dict[str, Any]] | None = None,
        save_images: bool = False,
        output_dir: str | Path | None = None,
        name_prefix: str = "diff",
    ) -> dict[str, Any]:
        """Capture two frames separated by delay_ms and compute pixel-diff stats (no images saved by default)."""
        bgr_a, src_a = self.capture_window_bgr(method=method)
        sleep_s = max(0.0, min(15.0, float(delay_ms) / 1000.0))
        if sleep_s > 0:
            time.sleep(sleep_s)
        bgr_b, src_b = self.capture_window_bgr(method=method)

        if bgr_a.shape != bgr_b.shape:
            raise GakuClientError(f"Frame dimensions changed between captures: {bgr_a.shape} vs {bgr_b.shape}")

        h, w = int(bgr_a.shape[0]), int(bgr_a.shape[1])
        thresh = max(0, min(255, int(threshold)))

        def _metrics(arr_a: np.ndarray, arr_b: np.ndarray) -> dict[str, Any]:
            diff = np.abs(arr_a.astype(np.int16) - arr_b.astype(np.int16))
            pix_max = diff.max(axis=2)
            return {
                "meanAbsDiff": round(float(diff.mean()), 4),
                "maxAbsDiff": int(diff.max()),
                "gtThresholdPct": round(float((pix_max > thresh).mean() * 100.0), 4),
                "identical": bool(int(diff.max()) == 0),
            }

        res: dict[str, Any] = {
            "ok": True,
            "width": w,
            "height": h,
            "delayMs": int(max(0, min(15000, delay_ms))),
            "threshold": thresh,
            "sources": [src_a, src_b],
            "fullFrame": _metrics(bgr_a, bgr_b),
        }

        if rois:
            roi_results: list[dict[str, Any]] = []
            for idx, roi in enumerate(rois):
                rect = roi.get("rect") or []
                if not isinstance(rect, list) or len(rect) != 4:
                    continue
                rx, ry, rw, rh = (int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]))
                x0 = max(0, min(w, rx))
                y0 = max(0, min(h, ry))
                x1 = max(x0, min(w, rx + max(0, rw)))
                y1 = max(y0, min(h, ry + max(0, rh)))
                if x1 <= x0 or y1 <= y0:
                    roi_results.append({"name": str(roi.get("name") or f"roi_{idx}"), "rect": [rx, ry, rw, rh], "empty": True})
                    continue
                sub = _metrics(bgr_a[y0:y1, x0:x1], bgr_b[y0:y1, x0:x1])
                sub["name"] = str(roi.get("name") or f"roi_{idx}")
                sub["rect"] = [x0, y0, x1 - x0, y1 - y0]
                roi_results.append(sub)
            res["rois"] = roi_results

        if save_images and output_dir is not None:
            ts = int(time.time() * 1000)
            p_a = save_bgr_png(bgr_a, Path(output_dir) / f"{name_prefix}_{ts}_t0.png")
            p_b = save_bgr_png(bgr_b, Path(output_dir) / f"{name_prefix}_{ts}_t1.png")
            res["paths"] = [str(p_a), str(p_b)]

        return res

    def tap_text(
        self,
        text: str,
        *,
        exact: bool = False,
        index: int = 0,
        offset_x: int = 0,
        offset_y: int = 0,
        hold_ms: int = 60,
        activate: bool = False,
        wait_ms: int = 0,
        allow_danger: bool = False,
    ) -> dict[str, Any]:
        """Locate visible UI text via snapshot and tap its center (+ optional offset), blocking dangerous labels."""
        query = text.strip()
        if not query:
            raise ValueError("Field 'text' must be non-empty")

        snap = self.ui_snapshot(filter_text=query, include_buttons=True)
        cw = int(snap.get("clientWidth") or 0)
        ch = int(snap.get("clientHeight") or 0)
        q_low = query.lower()

        candidates: list[dict[str, Any]] = []
        for t in snap.get("texts") or []:
            label = str(t.get("text") or "")
            center = t.get("center")
            if not label or not isinstance(center, list) or len(center) != 2:
                continue
            cx, cy = int(center[0]), int(center[1])
            if cw > 0 and ch > 0 and (cx < 0 or cy < 0 or cx > cw or cy > ch):
                continue
            matched = (label.strip().lower() == q_low) if exact else (q_low in label.lower())
            if matched:
                candidates.append({"kind": "text", "text": label, "center": [cx, cy], "path": str(t.get("path") or "")})

        for b in snap.get("buttons") or []:
            label = str(b.get("label") or b.get("name") or "")
            center = b.get("center")
            if not label or not isinstance(center, list) or len(center) != 2:
                continue
            cx, cy = int(center[0]), int(center[1])
            if cw > 0 and ch > 0 and (cx < 0 or cy < 0 or cx > cw or cy > ch):
                continue
            matched = (label.strip().lower() == q_low) if exact else (q_low in label.lower())
            if matched:
                candidates.append({"kind": "button", "text": label, "center": [cx, cy], "path": str(b.get("path") or "")})

        if not candidates:
            return {
                "ok": False,
                "error": f"No visible UI element matching {text!r}",
                "activeScene": snap.get("activeScene", ""),
                "topScreen": snap.get("topScreen", ""),
            }

        idx = max(0, min(len(candidates) - 1, int(index)))
        chosen = candidates[idx]
        if not allow_danger:
            for kw in DANGER_KEYWORDS:
                if kw in chosen["text"] or kw in chosen["path"]:
                    raise GakuClientError(
                        f"Blocked potentially dangerous tap on {chosen['text']!r} (matched {kw!r}); "
                        "pass allow_danger=True only if explicitly intended."
                    )

        tx = int(chosen["center"][0]) + int(offset_x)
        ty = int(chosen["center"][1]) + int(offset_y)
        tap_res = self.tap(tx, ty, hold_ms=hold_ms, activate=activate, wait_ms=wait_ms)
        return {
            "ok": True,
            "matched": {"text": chosen["text"], "kind": chosen["kind"], "center": chosen["center"]},
            "matchCount": len(candidates),
            "tapped": {"x": tx, "y": ty, "holdMs": int(hold_ms)},
            "activeScene": snap.get("activeScene", ""),
            "topScreen": snap.get("topScreen", ""),
            **({"waitedMs": tap_res["waitedMs"]} if "waitedMs" in tap_res else {}),
        }

    def wait_for(
        self,
        *,
        active_scene: str = "",
        top_screen: str = "",
        ui_text: str = "",
        motion_ready: bool | None = None,
        actor_ready: bool | None = None,
        physics_ready: bool | None = None,
        delta_ticks: int = 0,
        timeout_s: float = 15.0,
        poll_ms: int = 400,
    ) -> dict[str, Any]:
        """Poll status / UI / physics until requested conditions hold or timeout expires."""
        deadline = time.monotonic() + max(0.5, min(60.0, float(timeout_s)))
        interval_s = max(0.1, min(2.0, float(poll_ms) / 1000.0))
        start = time.monotonic()
        base_ticks: int | None = None
        last_err: str = ""
        last_status: dict[str, Any] | None = None

        while True:
            try:
                st = self.status()
                last_status = st
                if base_ticks is None:
                    base_ticks = int(st.get("ticks") or 0)

                ok = True
                matched_text: dict[str, Any] | None = None

                if delta_ticks > 0 and (int(st.get("ticks") or 0) - base_ticks) < int(delta_ticks):
                    ok = False

                if ok and motion_ready is not None:
                    if "motion" in st:
                        m_ready = bool((st.get("motion") or {}).get("ready"))
                    else:
                        try:
                            m_res = self.call_tool("motion.status")
                            m_ready = bool(m_res.get("ready"))
                        except GakuProtocolError as e:
                            if e.status != 404:
                                raise
                            m_res = self.call_tool("motion.list")
                            m_ready = bool(m_res.get("available"))
                    if m_ready != bool(motion_ready):
                        ok = False

                if ok and actor_ready is not None:
                    if "actor" in st:
                        act = st.get("actor") or {}
                        a_ready = bool(act.get("actorToken", 0)) or (bool(act.get("activeTickRecent")) and int(st.get("actorTicks") or 0) > 0)
                    else:
                        a_ready = False
                        try:
                            m_st = self.call_tool("motion.status")
                            act = m_st.get("actor") or {}
                            a_ready = bool(act.get("actorToken", 0))
                        except GakuProtocolError as e:
                            if e.status != 404:
                                raise
                        if not a_ready:
                            a_ready = int(st.get("actorTicks") or 0) > 0
                    if a_ready != bool(actor_ready):
                        ok = False

                if ok and physics_ready:
                    try:
                        phys = self.call_tool("diag.physics")
                    except GakuProtocolError as e:
                        if e.status != 404:
                            raise
                        phys = self.call_tool("motion.diag_physics")
                    if not phys.get("available"):
                        ok = False

                if ok and (active_scene or top_screen or ui_text):
                    snap = self.ui_snapshot(filter_text=ui_text or "", include_buttons=False)
                    if active_scene and active_scene.lower() not in str(snap.get("activeScene") or "").lower():
                        ok = False
                    if ok and top_screen and top_screen.lower() not in str(snap.get("topScreen") or "").lower():
                        ok = False
                    if ok and ui_text:
                        hits = [
                            {"text": str(t.get("text") or ""), "center": t.get("center")}
                            for t in (snap.get("texts") or [])
                            if ui_text.lower() in str(t.get("text") or "").lower()
                        ]
                        if not hits:
                            ok = False
                        else:
                            matched_text = hits[0]

                if ok:
                    out: dict[str, Any] = {
                        "ok": True,
                        "elapsedMs": int((time.monotonic() - start) * 1000),
                        "status": st,
                    }
                    if matched_text is not None:
                        out["matchedText"] = matched_text
                    return out
            except GakuClientError as e:
                last_err = str(e)

            if time.monotonic() >= deadline:
                return {
                    "ok": False,
                    "error": f"Timed out after {timeout_s:.1f}s waiting for condition"
                    + (f" ({last_err})" if last_err else ""),
                    "elapsedMs": int((time.monotonic() - start) * 1000),
                    **({"lastStatus": last_status} if last_status is not None else {}),
                }
            time.sleep(interval_s)

    def stop_game(
        self,
        *,
        wait_s: float = 10.0,
        force: bool = True,
        process_name: str = "gakumas.exe",
    ) -> dict[str, Any]:
        """Stop the running game process and wait until GakuAutoTools goes offline."""
        if sys.platform != "win32":
            raise GakuClientError("stop_game is only supported on Windows")

        was_online = False
        try:
            was_online = bool(self.health().get("ok"))
        except GakuClientError:
            was_online = False

        cmd = ["taskkill", "/IM", process_name]
        if force:
            cmd.append("/F")
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        out_txt = (proc.stdout or "").strip()
        err_txt = (proc.stderr or "").strip()

        deadline = time.monotonic() + max(0.5, float(wait_s))
        while time.monotonic() < deadline:
            try:
                self.health()
                time.sleep(0.25)
            except GakuOfflineError:
                return {
                    "ok": True,
                    "processName": process_name,
                    "wasOnline": was_online,
                    "returncode": int(proc.returncode),
                    "message": out_txt or err_txt or "stopped",
                }
            except GakuClientError:
                time.sleep(0.25)

        return {
            "ok": False,
            "processName": process_name,
            "returncode": int(proc.returncode),
            "error": f"Game still reachable after {wait_s:.1f}s ({out_txt or err_txt})",
        }

    def launch_game(self, target_path: str | Path, *, wait_s: float = 60.0) -> dict[str, Any]:
        target = Path(target_path)
        if not target.exists():
            raise FileNotFoundError(f"Game launcher not found: {target}")

        if target.suffix.lower() == ".lnk":
            os.startfile(str(target))
        else:
            flags = 0
            if sys.platform == "win32":
                flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
                    subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
                )
            subprocess.Popen([str(target)], cwd=str(target.parent), creationflags=flags)

        deadline = time.monotonic() + max(1.0, wait_s)
        last_err: str = "waiting"
        while time.monotonic() < deadline:
            try:
                h = self.health()
                if h.get("ok"):
                    return {"ok": True, "launched": str(target), "health": h}
            except GakuClientError as e:
                last_err = str(e)
            time.sleep(0.5)
        return {"ok": False, "error": f"Timed out waiting {wait_s:.0f}s for GakuAutoTools: {last_err}"}


def compact_ui_snapshot(
    snap: dict[str, Any],
    *,
    limit: int = 80,
    include_paths: bool = False,
    include_rect: bool = False,
    include_offscreen: bool = False,
) -> dict[str, Any]:
    """Shrink UI snapshot JSON by removing verbose hierarchy paths, empty labels, and offscreen/duplicate entries."""
    cw = int(snap.get("clientWidth") or 0)
    ch = int(snap.get("clientHeight") or 0)
    max_items = max(1, int(limit))

    seen: set[tuple[str, int, int]] = set()
    compact_texts: list[dict[str, Any]] = []
    raw_texts = snap.get("texts") or []

    for t in raw_texts:
        txt = str(t.get("text") or "").strip()
        center = t.get("center")
        if not txt or not isinstance(center, list) or len(center) != 2:
            continue
        cx, cy = int(center[0]), int(center[1])
        if not include_offscreen and cw > 0 and ch > 0 and (cx < 0 or cy < 0 or cx > cw or cy > ch):
            continue
        key = (txt, cx, cy)
        if key in seen:
            continue
        seen.add(key)
        entry: dict[str, Any] = {"text": txt, "center": [cx, cy]}
        if include_rect and t.get("rect") is not None:
            entry["rect"] = t["rect"]
        if include_paths and t.get("path"):
            entry["path"] = t["path"]
        elif t.get("path"):
            parts = [p for p in str(t["path"]).split("/") if p]
            if len(parts) >= 2:
                entry["node"] = "/".join(parts[-2:])
        compact_texts.append(entry)

    truncated_by_limit = len(compact_texts) > max_items
    compact_texts = compact_texts[:max_items]

    out: dict[str, Any] = {
        "ok": bool(snap.get("ok")),
        "runtimeReady": bool(snap.get("runtimeReady")),
        "activeScene": snap.get("activeScene", ""),
        "topScreen": snap.get("topScreen", ""),
        "clientWidth": cw,
        "clientHeight": ch,
        "compact": True,
        "totalTexts": len(raw_texts),
        "returnedTexts": len(compact_texts),
        "truncated": bool(snap.get("truncated")) or truncated_by_limit,
        "texts": compact_texts,
    }
    if "buttons" in snap:
        compact_btns: list[dict[str, Any]] = []
        for b in (snap.get("buttons") or [])[:max_items]:
            entry_b: dict[str, Any] = {
                "name": b.get("name", ""),
                "label": b.get("label", ""),
                "interactable": bool(b.get("interactable", True)),
            }
            if b.get("center") is not None:
                entry_b["center"] = b["center"]
            if include_rect and b.get("rect") is not None:
                entry_b["rect"] = b["rect"]
            if include_paths and b.get("path"):
                entry_b["path"] = b["path"]
            compact_btns.append(entry_b)
        if compact_btns:
            out["buttons"] = compact_btns
    return out


def read_log_tail(log_path: str | Path, *, lines: int = 40, pattern: str = "") -> dict[str, Any]:
    """Read last N lines of a GakuLoader log file with optional case-insensitive regex/substring filter."""
    path = Path(log_path)
    if not path.is_file():
        return {"ok": False, "path": str(path), "error": f"Log file not found: {path}"}

    max_lines = max(1, min(300, int(lines)))
    raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if pattern:
        try:
            rx = re.compile(pattern, re.IGNORECASE)
            matched = [ln for ln in raw_lines if rx.search(ln)]
        except re.error:
            pat_low = pattern.lower()
            matched = [ln for ln in raw_lines if pat_low in ln.lower()]
    else:
        matched = raw_lines

    tail = matched[-max_lines:]
    return {
        "ok": True,
        "path": str(path),
        "totalMatched": len(matched),
        "returnedLines": len(tail),
        "lines": tail,
    }
