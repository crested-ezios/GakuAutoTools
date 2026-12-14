"""Out-of-process Python client for GakuAutoTools.dll + Win32/MaaFramework 2D fallback."""

from __future__ import annotations

import binascii
import configparser
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path
from typing import Any

_CLIENT_HERE = Path(__file__).resolve().parent
if str(_CLIENT_HERE) not in sys.path:
    sys.path.insert(0, str(_CLIENT_HERE))

from action_trace import ActionRecorder, resolve_ui_target_at_point  # noqa: E402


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
    "清除全部缓存",
    "删除本地数据",
    "データ削除",
)
DANGER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ジュエル"),
    re.compile(r"購入"),
    re.compile(r"課金"),
    re.compile(r"有償"),
    re.compile(r"破棄"),
    re.compile(r"リタイア"),
    re.compile(r"キャッシュ"),
    re.compile(r"データ削除"),
    re.compile(r"初期化"),
    re.compile(r"アカウント削除"),
    re.compile(r"宝石"),
    re.compile(r"购买"),
    re.compile(r"充值"),
    re.compile(r"付费"),
    re.compile(r"放弃"),
    re.compile(r"重置"),
    re.compile(r"清除.*缓存"),
    re.compile(r"删除.*数据"),
    re.compile(r"清除数据"),
    re.compile(r"注销"),
    re.compile(r"clear\s+cache", re.IGNORECASE),
    re.compile(r"delete\s+.*data", re.IGNORECASE),
    re.compile(r"reset\s+account", re.IGNORECASE),
)


def match_danger_label(text: str, path: str = "") -> str | None:
    """Return matched danger pattern/keyword if text or node path looks destructive/irreversible."""
    for target in (text or "", path or ""):
        if not target:
            continue
        for rx in DANGER_PATTERNS:
            m = rx.search(target)
            if m:
                return m.group(0)
        for kw in DANGER_KEYWORDS:
            if kw in target:
                return kw
    return None


def _get_numpy() -> Any | None:
    try:
        import numpy as np  # type: ignore

        return np
    except ImportError:
        return None


class BgrFrame:
    """Pure-stdlib BGR24 image buffer compatible with shape/tobytes callers when numpy is absent."""

    __slots__ = ("width", "height", "data")

    def __init__(self, width: int, height: int, data: bytes) -> None:
        w = int(width)
        h = int(height)
        raw = bytes(data)
        if w <= 0 or h <= 0 or len(raw) != w * h * 3:
            raise ValueError(f"Invalid BgrFrame dimensions {w}x{h} for {len(raw)} bytes")
        self.width = w
        self.height = h
        self.data = raw

    @property
    def shape(self) -> tuple[int, int, int]:
        return (self.height, self.width, 3)

    @property
    def size(self) -> int:
        return len(self.data)

    def tobytes(self) -> bytes:
        return self.data


def _unpack_bgr(img: Any) -> tuple[int, int, bytes]:
    if isinstance(img, BgrFrame):
        return img.width, img.height, img.data
    shape = getattr(img, "shape", None)
    if not shape or len(shape) != 3 or int(shape[2]) < 3:
        raise GakuClientError(f"Expected HxWx3 BGR frame, got shape={shape!r}")
    h, w = int(shape[0]), int(shape[1])
    np = _get_numpy()
    if np is not None and isinstance(img, np.ndarray):
        arr = np.ascontiguousarray(img[:, :, :3], dtype=np.uint8)
        return w, h, arr.tobytes()
    return w, h, bytes(img.tobytes())


def discover_game_paths(client: GakuAutoToolsClient | None = None) -> dict[str, str]:
    """Resolve game/loader/capture paths from env vars, live /status, or existing install dirs."""
    here = Path(__file__).resolve().parent
    env_game = os.environ.get("GAKU_GAME_ROOT", "").strip()
    env_local = os.environ.get("GAKU_LOADER_ROOT", "").strip()
    env_ini = os.environ.get("GAKU_LOADER_INI", "").strip()
    env_log = os.environ.get("GAKU_LOADER_LOG", "").strip()
    env_launcher = os.environ.get("GAKU_LAUNCHER_PATH", "").strip()
    env_captures = os.environ.get("GAKU_AUTOTOOLS_CAPTURES", "").strip()

    live_paths: dict[str, str] = {}
    if client is not None:
        try:
            st = client.status()
            if isinstance(st.get("paths"), dict):
                live_paths = {str(k): str(v) for k, v in st["paths"].items() if v}
        except GakuClientError:
            pass

    game_root = env_game or live_paths.get("gameRoot", "")
    if not game_root:
        candidates = [
            Path(r"F:\Games\gakumas"),
            Path(r"C:\Games\gakumas"),
            Path(r"D:\Games\gakumas"),
        ]
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app:
            candidates.append(Path(local_app) / "DMMGamePlayer" / "gakumas")
        for cand in candidates:
            if cand.is_dir() and ((cand / "gakumas.exe").is_file() or (cand / "GakuLoader").is_dir()):
                game_root = str(cand)
                break

    local_root = env_local or live_paths.get("localRoot", "")
    if not local_root and game_root:
        cand_local = Path(game_root) / "GakuLoader"
        if cand_local.is_dir():
            local_root = str(cand_local)

    plugins_root = live_paths.get("pluginsRoot", "")
    if not plugins_root and local_root:
        cand_plugins = Path(local_root) / "plugins"
        if cand_plugins.is_dir():
            plugins_root = str(cand_plugins)

    ini_path = env_ini
    if not ini_path and local_root:
        ini_path = str(Path(local_root) / "Configs" / "gakuloader.ini")

    log_path = env_log
    if not log_path and local_root:
        log_path = str(Path(local_root) / "Logs" / "gakuloader.log")

    launcher_path = env_launcher
    if not launcher_path and game_root:
        for fname in ("gakumas (bypass DMM).lnk", "gakumas.exe"):
            cand_launch = Path(game_root) / fname
            if cand_launch.exists():
                launcher_path = str(cand_launch)
                break

    capture_dir = env_captures or str(here.parent / "captures")
    return {
        "gameRoot": game_root,
        "localRoot": local_root,
        "pluginsRoot": plugins_root,
        "iniPath": ini_path,
        "logPath": log_path,
        "launcherPath": launcher_path,
        "captureDir": capture_dir,
    }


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


def grab_window_gdi_bgr(hwnd: int | None = None, title: str = "gakumas") -> Any:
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
        np = _get_numpy()
        if np is not None:
            arr = np.frombuffer(raw.raw, dtype=np.uint8).reshape(h, w, 4)
            return np.ascontiguousarray(arr[:, :, :3])
        src = raw.raw
        bgr = bytearray(w * h * 3)
        bgr[0::3] = src[0::4]
        bgr[1::3] = src[1::4]
        bgr[2::3] = src[2::4]
        return BgrFrame(w, h, bytes(bgr))
    finally:
        gdi32.SelectObject(mem_dc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem_dc)
        u32.ReleaseDC(None, hdc_src)


def grab_window_maafw_bgr(hwnd: int | None = None, title: str = "gakumas") -> Any:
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
    np = _get_numpy()
    if np is not None:
        return np.ascontiguousarray(img)
    return img


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = binascii.crc32(tag + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)


def _encode_png_bgr24_stdlib(w: int, h: int, bgr_bytes: bytes) -> bytes:
    """Pure-stdlib 8-bit RGB PNG encoder (zero Pillow/cv2/numpy dependencies)."""
    stride = w * 3
    if len(bgr_bytes) != stride * h:
        raise GakuClientError(f"Expected {stride * h} BGR bytes, got {len(bgr_bytes)}")
    raw_scanlines = bytearray(h * (1 + stride))
    src = memoryview(bgr_bytes)
    dst_stride = 1 + stride
    for y in range(h):
        src_off = y * stride
        dst_off = y * dst_stride
        raw_scanlines[dst_off] = 0  # filter type None
        row_b = src[src_off : src_off + stride]
        raw_scanlines[dst_off + 1 : dst_off + dst_stride : 3] = row_b[2::3]
        raw_scanlines[dst_off + 2 : dst_off + dst_stride : 3] = row_b[1::3]
        raw_scanlines[dst_off + 3 : dst_off + dst_stride : 3] = row_b[0::3]
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw_scanlines), level=6)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def save_bgr_png(bgr: Any, output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    np = _get_numpy()
    if np is not None and isinstance(bgr, np.ndarray):
        try:
            from PIL import Image

            Image.fromarray(bgr[:, :, ::-1]).save(path, format="PNG")
            return path
        except ImportError:
            try:
                import cv2

                ok, enc = cv2.imencode(".png", bgr)
                if ok:
                    path.write_bytes(enc.tobytes())
                    return path
            except ImportError:
                pass
    w, h, raw = _unpack_bgr(bgr)
    path.write_bytes(_encode_png_bgr24_stdlib(w, h, raw))
    return path


def read_ini_compat(ini_path: str | Path) -> configparser.ConfigParser:
    """Read an INI file with Win32-tolerant duplicate section/key semantics."""
    path = Path(ini_path)
    cp = configparser.ConfigParser(delimiters=("=",), interpolation=None, strict=False)
    cp.optionxform = str  # preserve exact DLL filename / key case
    if path.is_file():
        cp.read_string(path.read_text(encoding="utf-8-sig", errors="replace"), source=str(path))
    return cp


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

    cp = read_ini_compat(path)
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


UNITY_SCREENMANAGER_REG_PATH = r"Software\BANDAI NAMCO Entertainment Inc.\gakumas"

# Known Unity Screenmanager HKCU DWORD entries for gakumas.exe.
# Matching by prefix + "_h<hash>" keeps cleanup resilient while never touching
# unrelated Unity/DMM/game keys (quality, session IDs, videokit, etc.).
_SCREENMANAGER_KEY_SPECS: tuple[tuple[str, str, str, int | None], ...] = (
    ("width", "Screenmanager Resolution Width_h", "Screenmanager Resolution Width_h182942802", 540),
    ("height", "Screenmanager Resolution Height_h", "Screenmanager Resolution Height_h2627697771", 960),
    ("windowWidth", "Screenmanager Resolution Window Width_h", "Screenmanager Resolution Window Width_h2524650974", 540),
    ("windowHeight", "Screenmanager Resolution Window Height_h", "Screenmanager Resolution Window Height_h1684712807", 960),
    ("fullscreenMode", "Screenmanager Fullscreen mode_h", "Screenmanager Fullscreen mode_h3630240806", 3),
    ("useNative", "Screenmanager Resolution Use Native_h", "Screenmanager Resolution Use Native_h1405027254", 0),
    ("defaultWidth", "Screenmanager Resolution Width Default_h", "Screenmanager Resolution Width Default_h680557497", None),
    ("defaultHeight", "Screenmanager Resolution Height Default_h", "Screenmanager Resolution Height Default_h1380706816", None),
)


def _extract_screenmanager_fields(raw_items: dict[str, tuple[Any, int]]) -> tuple[dict[str, int], dict[str, str]]:
    values: dict[str, int] = {}
    raw_names: dict[str, str] = {}
    for key_name, (val, _typ) in raw_items.items():
        for field, prefix, _default_name, _target in _SCREENMANAGER_KEY_SPECS:
            if key_name.startswith(prefix) and key_name[len(prefix) :].isdigit():
                try:
                    values[field] = int(val)
                    raw_names[field] = key_name
                except (TypeError, ValueError):
                    pass
                break
    return values, raw_names


def _analyze_screenmanager_values(values: dict[str, int]) -> list[str]:
    anomalies: list[str] = []
    w = values.get("width")
    h = values.get("height")
    ww = values.get("windowWidth")
    wh = values.get("windowHeight")
    mode = values.get("fullscreenMode")

    if w is not None and h is not None:
        if w <= 0 or h <= 0 or w < 200 or h < 200:
            anomalies.append("degenerate_resolution")
        else:
            if w > h:
                anomalies.append("landscape_resolution")
            aspect = w / h
            if aspect < 0.35 or aspect > 2.8:
                anomalies.append("extreme_resolution_aspect")

    if ww is not None and wh is not None:
        if ww <= 0 or wh <= 0 or ww < 200 or wh < 200:
            anomalies.append("degenerate_window_size")
        elif ww > wh:
            anomalies.append("landscape_window_size")

    if w is not None and ww is not None and w != ww:
        anomalies.append("width_window_mismatch")
    if h is not None and wh is not None and h != wh:
        anomalies.append("height_window_mismatch")
    if mode is not None and mode != 3:
        anomalies.append("non_windowed_fullscreen_mode")
    return anomalies


def _read_registry_store(reg_path: str, _store: dict[str, tuple[Any, int]] | None) -> tuple[bool, dict[str, tuple[Any, int]]]:
    if _store is not None:
        return True, dict(_store)
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_READ) as key:
            items: dict[str, tuple[Any, int]] = {}
            idx = 0
            while True:
                try:
                    name, val, typ = winreg.EnumValue(key, idx)
                    items[name] = (val, int(typ))
                    idx += 1
                except OSError:
                    break
            return True, items
    except FileNotFoundError:
        return False, {}


def _write_registry_dwords(reg_path: str, updates: dict[str, int], _store: dict[str, tuple[Any, int]] | None) -> None:
    if _store is not None:
        for name, val in updates.items():
            _store[name] = (int(val), 4)
        return
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_SET_VALUE) as key:
        for name, val in updates.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, int(val))


def inspect_screenmanager_registry(
    *,
    reg_path: str = UNITY_SCREENMANAGER_REG_PATH,
    _store: dict[str, tuple[Any, int]] | None = None,
) -> dict[str, Any]:
    """Inspect Unity Screenmanager HKCU registry entries for landscape/aspect/size residue."""
    key_label = f"HKCU\\{reg_path}"
    if _store is None and sys.platform != "win32":
        return {
            "ok": True,
            "supported": False,
            "exists": False,
            "clean": True,
            "anomalies": [],
            "keyPath": key_label,
            "values": {},
            "rawKeyNames": {},
        }

    exists, raw_items = _read_registry_store(reg_path, _store)
    if not exists:
        return {
            "ok": True,
            "supported": True,
            "exists": False,
            "clean": True,
            "anomalies": [],
            "keyPath": key_label,
            "values": {},
            "rawKeyNames": {},
        }

    values, raw_names = _extract_screenmanager_fields(raw_items)
    anomalies = _analyze_screenmanager_values(values)
    return {
        "ok": True,
        "supported": True,
        "exists": True,
        "clean": len(anomalies) == 0,
        "anomalies": anomalies,
        "keyPath": key_label,
        "values": values,
        "rawKeyNames": raw_names,
    }


def cleanup_screenmanager_registry(
    *,
    force: bool = False,
    target_width: int = 540,
    target_height: int = 960,
    reg_path: str = UNITY_SCREENMANAGER_REG_PATH,
    _store: dict[str, tuple[Any, int]] | None = None,
) -> dict[str, Any]:
    """Reset stale/landscape Unity Screenmanager HKCU resolution entries back to Portrait windowed defaults."""
    tw = int(target_width)
    th = int(target_height)
    if tw < 200 or th < 200 or tw >= th:
        raise ValueError(f"Expected portrait target dimensions >=200 with width < height, got {tw}x{th}")

    before = inspect_screenmanager_registry(reg_path=reg_path, _store=_store)
    if not before.get("supported", True):
        return {
            "ok": True,
            "supported": False,
            "exists": False,
            "cleaned": False,
            "reason": "unsupported_platform",
            "before": before,
            "after": before,
        }
    if not before.get("exists"):
        return {
            "ok": True,
            "supported": True,
            "exists": False,
            "cleaned": False,
            "reason": "registry_key_missing",
            "before": before,
            "after": before,
        }
    if before.get("clean") and not force:
        return {
            "ok": True,
            "supported": True,
            "exists": True,
            "cleaned": False,
            "reason": "already_clean",
            "before": before,
            "after": before,
        }

    target_by_field = {
        "width": tw,
        "height": th,
        "windowWidth": tw,
        "windowHeight": th,
        "fullscreenMode": 3,
        "useNative": 0,
    }
    raw_names = before.get("rawKeyNames") or {}
    updates: dict[str, int] = {}
    for field, _prefix, fallback_name, default_val in _SCREENMANAGER_KEY_SPECS:
        if default_val is None:
            continue
        reg_name = str(raw_names.get(field) or fallback_name)
        updates[reg_name] = int(target_by_field.get(field, default_val))

    _write_registry_dwords(reg_path, updates, _store)
    after = inspect_screenmanager_registry(reg_path=reg_path, _store=_store)
    return {
        "ok": bool(after.get("clean")),
        "supported": True,
        "exists": True,
        "cleaned": True,
        "reason": "forced" if (force and before.get("clean")) else "anomalies_repaired",
        "anomalies": list(before.get("anomalies") or []),
        "updatedKeys": updates,
        "before": before,
        "after": after,
    }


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
        self.recorder = ActionRecorder()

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
        res = self._json("GET", "/status")
        self.recorder.update_scene_hint(res)
        return res

    def game_state(self) -> dict[str, Any]:
        res = self._json("GET", "/game/state")
        self.recorder.update_scene_hint(res)
        return res

    def list_tools(self) -> dict[str, Any]:
        return self._json("GET", "/tools")

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        args = arguments if arguments is not None else {}
        t0 = time.monotonic()
        try:
            res = self._json(
                "POST",
                "/call",
                json_body={"name": str(name), "arguments": args},
                timeout=timeout,
            )
        except GakuClientError as e:
            if not self.recorder.in_internal_probe:
                self.recorder.record(
                    "call_tool",
                    {"name": str(name), "arguments": args},
                    ok=False,
                    elapsed_ms=int((time.monotonic() - t0) * 1000),
                    error=str(e),
                )
            raise
        if not self.recorder.in_internal_probe:
            self.recorder.record(
                "call_tool",
                {"name": str(name), "arguments": args},
                ok=(res.get("ok") is not False),
                elapsed_ms=int((time.monotonic() - t0) * 1000),
                error=str(res.get("error") or ""),
            )
        return res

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
                res = self._json("GET", "/ui/snapshot", query=q)
                self.recorder.update_scene_hint(res)
                return res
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
        trace_ctx: dict[str, Any] | None = None
        if not self.recorder.in_internal_probe:
            if self.recorder.capture_snapshots:
                try:
                    with self.recorder.internal_probe():
                        snap = self.ui_snapshot(include_buttons=True)
                    trace_ctx = resolve_ui_target_at_point(snap, int(x), int(y))
                except GakuClientError:
                    trace_ctx = None
            if trace_ctx is None:
                sz = self.recorder.last_client_size()
                if sz and sz[0] > 0 and sz[1] > 0:
                    trace_ctx = {
                        "clientSize": [sz[0], sz[1]],
                        "ratio": [round(int(x) / float(sz[0]), 5), round(int(y) / float(sz[1]), 5)],
                    }

        t0 = time.monotonic()
        res = self._json(
            "POST",
            "/input/tap",
            json_body={"x": int(x), "y": int(y), "holdMs": int(hold_ms), "activate": bool(activate)},
        )
        if wait_ms > 0:
            time.sleep(min(10.0, wait_ms / 1000.0))
            res["waitedMs"] = int(min(10000, wait_ms))
        if not self.recorder.in_internal_probe:
            self.recorder.record(
                "tap",
                {
                    "x": int(x),
                    "y": int(y),
                    "hold_ms": int(hold_ms),
                    "activate": bool(activate),
                    "wait_ms": int(wait_ms),
                },
                ok=bool(res.get("ok", True)),
                elapsed_ms=int((time.monotonic() - t0) * 1000),
                active_scene=trace_ctx.get("activeScene") if trace_ctx and "activeScene" in trace_ctx else None,
                top_screen=trace_ctx.get("topScreen") if trace_ctx and "topScreen" in trace_ctx else None,
                context=trace_ctx,
            )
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
        t0 = time.monotonic()
        res = self._json(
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
        if not self.recorder.in_internal_probe:
            sz = self.recorder.last_client_size()
            ctx: dict[str, Any] | None = None
            if sz and sz[0] > 0 and sz[1] > 0:
                ctx = {
                    "clientSize": [sz[0], sz[1]],
                    "ratios": [
                        round(int(x1) / float(sz[0]), 5),
                        round(int(y1) / float(sz[1]), 5),
                        round(int(x2) / float(sz[0]), 5),
                        round(int(y2) / float(sz[1]), 5),
                    ],
                }
            self.recorder.record(
                "swipe",
                {
                    "x1": int(x1),
                    "y1": int(y1),
                    "x2": int(x2),
                    "y2": int(y2),
                    "duration_ms": int(duration_ms),
                    "hold_ms": int(hold_ms),
                    "fps": int(fps),
                    "activate": bool(activate),
                },
                ok=bool(res.get("ok", True)),
                elapsed_ms=int((time.monotonic() - t0) * 1000),
                context=ctx,
            )
        return res

    def set_input_guard(self, enabled: bool) -> dict[str, Any]:
        res = self._json("POST", "/input/guard", json_body={"enabled": bool(enabled)})
        if not self.recorder.in_internal_probe:
            self.recorder.record("set_input_guard", {"enabled": bool(enabled)}, ok=bool(res.get("ok", True)))
        return res

    def set_window_guard(
        self,
        *,
        keep_bottom: bool | None = None,
        send_to_bottom: bool = False,
        focus: bool = False,
        ensure_taskbar: bool = False,
        target: str = "game",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if keep_bottom is not None:
            payload["keepBottom"] = bool(keep_bottom)
        if send_to_bottom:
            payload["sendToBottom"] = True
        if focus:
            payload["focus"] = True
        if ensure_taskbar:
            payload["ensureTaskbar"] = True
        if target:
            payload["target"] = str(target)
        res = self._json("POST", "/window/guard", json_body=payload)
        if not self.recorder.in_internal_probe:
            self.recorder.record("set_window_guard", payload, ok=bool(res.get("ok", True)))
        return res

    def set_mute(self, muted: bool) -> dict[str, Any]:
        res = self._json("POST", "/audio/mute", json_body={"muted": bool(muted)})
        if not self.recorder.in_internal_probe:
            self.recorder.record("set_mute", {"muted": bool(muted)}, ok=bool(res.get("ok", True)))
        return res

    def fit_window(self) -> dict[str, Any]:
        res = self._json("POST", "/window/fit", json_body={})
        if not self.recorder.in_internal_probe:
            self.recorder.record("fit_window", {}, ok=bool(res.get("ok", True)))
        return res

    def resize_window(self, width: int, height: int) -> dict[str, Any]:
        res = self._json("POST", "/window/resize", json_body={"width": int(width), "height": int(height)})
        if not self.recorder.in_internal_probe:
            self.recorder.record(
                "resize_window",
                {"width": int(width), "height": int(height)},
                ok=bool(res.get("ok", True)),
            )
        return res

    def frame_bgr(self, *, width: int = 0, height: int = 0) -> tuple[Any, dict[str, str]]:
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
        np = _get_numpy()
        if np is not None:
            img: Any = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3).copy()
        else:
            img = BgrFrame(w, h, raw)
        return img, hdrs

    def _read_motion_context_snapshot(self) -> dict[str, Any]:
        ctx: dict[str, Any] = {}
        for tool_name, key in (("motion.status", "motionStatus"), ("diag.physics", "physics")):
            try:
                ctx[key] = self.call_tool(tool_name, {})
            except GakuClientError as e:
                ctx[key] = {"available": False, "error": str(e)}
        return ctx

    def capture_window_frame(self, *, method: str = "auto", hwnd: int | None = None) -> tuple[Any, dict[str, Any]]:
        m = method.strip().lower()
        captured_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if m in ("auto", "present"):
            try:
                img, hdrs = self.frame_bgr()
                w, h, _ = _unpack_bgr(img)
                raw_uf = str(hdrs.get("x-unity-frame", "")).strip()
                unity_frame = int(raw_uf) if raw_uf.isdigit() else None
                frame_source = str(hdrs.get("x-frame-source") or "present").strip()
                return img, {
                    "methodRequested": m,
                    "backend": "present",
                    "frameSource": frame_source,
                    "unityFrame": unity_frame,
                    "width": w,
                    "height": h,
                    "format": str(hdrs.get("x-frame-format") or "bgr24"),
                    "capturedAtUtc": captured_utc,
                }
            except GakuClientError:
                if m == "present":
                    raise
        if m in ("auto", "maafw"):
            try:
                img = grab_window_maafw_bgr(hwnd=hwnd)
                w, h, _ = _unpack_bgr(img)
                return img, {
                    "methodRequested": m,
                    "backend": "maafw",
                    "frameSource": "maafw",
                    "unityFrame": None,
                    "width": w,
                    "height": h,
                    "format": "bgr24",
                    "capturedAtUtc": captured_utc,
                }
            except Exception:
                if m == "maafw":
                    raise
        img = grab_window_gdi_bgr(hwnd=hwnd)
        w, h, _ = _unpack_bgr(img)
        return img, {
            "methodRequested": m,
            "backend": "gdi",
            "frameSource": "gdi",
            "unityFrame": None,
            "width": w,
            "height": h,
            "format": "bgr24",
            "capturedAtUtc": captured_utc,
        }

    def capture_window_bgr(self, *, method: str = "auto", hwnd: int | None = None) -> tuple[Any, str]:
        img, meta = self.capture_window_frame(method=method, hwnd=hwnd)
        return img, str(meta["backend"])

    def save_window_png(
        self,
        output_dir: str | Path,
        *,
        name: str | None = None,
        method: str = "auto",
        hwnd: int | None = None,
    ) -> dict[str, Any]:
        bgr, meta = self.capture_window_frame(method=method, hwnd=hwnd)
        fname = name or f"window_{int(time.time() * 1000)}.png"
        if not fname.lower().endswith(".png"):
            fname += ".png"
        out_path = save_bgr_png(bgr, Path(output_dir) / fname)
        return {
            "ok": True,
            "path": str(out_path),
            "width": int(meta["width"]),
            "height": int(meta["height"]),
            "source": str(meta["backend"]),
            "frameSource": str(meta["frameSource"]),
            "unityFrame": meta["unityFrame"],
        }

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
        require_same_source: bool = False,
        include_motion_context: bool = False,
    ) -> dict[str, Any]:
        """Capture two frames separated by delay_ms and compute pixel-diff stats (preserving frame provenance metadata)."""
        with self.recorder.internal_probe():
            mc_before = self._read_motion_context_snapshot() if include_motion_context else None
            bgr_a, meta_a = self.capture_window_frame(method=method)
            sleep_s = max(0.0, min(15.0, float(delay_ms) / 1000.0))
            if sleep_s > 0:
                time.sleep(sleep_s)
            bgr_b, meta_b = self.capture_window_frame(method=method)
            mc_after = self._read_motion_context_snapshot() if include_motion_context else None

        same_source = (
            meta_a.get("backend") == meta_b.get("backend")
            and meta_a.get("frameSource") == meta_b.get("frameSource")
        )
        if require_same_source and not same_source:
            raise GakuClientError(
                "Frame capture source changed between t0 and t1: "
                f"{meta_a.get('backend')}/{meta_a.get('frameSource')} vs "
                f"{meta_b.get('backend')}/{meta_b.get('frameSource')}"
            )

        w, h, raw_a = _unpack_bgr(bgr_a)
        w_b, h_b, raw_b = _unpack_bgr(bgr_b)
        if (w, h) != (w_b, h_b):
            raise GakuClientError(f"Frame dimensions changed between captures: {(h, w, 3)} vs {(h_b, w_b, 3)}")

        thresh = max(0, min(255, int(threshold)))
        np = _get_numpy()

        def _metrics_rect(x0: int, y0: int, x1: int, y1: int) -> dict[str, Any]:
            if np is not None and isinstance(bgr_a, np.ndarray) and isinstance(bgr_b, np.ndarray):
                sub_a = bgr_a[y0:y1, x0:x1]
                sub_b = bgr_b[y0:y1, x0:x1]
                diff = np.abs(sub_a.astype(np.int16) - sub_b.astype(np.int16))
                pix_max = diff.max(axis=2)
                return {
                    "meanAbsDiff": round(float(diff.mean()), 4),
                    "maxAbsDiff": int(diff.max()),
                    "gtThresholdPct": round(float((pix_max > thresh).mean() * 100.0), 4),
                    "identical": bool(int(diff.max()) == 0),
                }
            # Pure-stdlib BGR pixel diff
            total_abs = 0
            max_abs = 0
            gt_pixels = 0
            pixel_count = (x1 - x0) * (y1 - y0)
            row_stride = w * 3
            mv_a = memoryview(raw_a)
            mv_b = memoryview(raw_b)
            for y in range(y0, y1):
                base = y * row_stride
                for x in range(x0, x1):
                    idx = base + x * 3
                    d0 = abs(mv_a[idx] - mv_b[idx])
                    d1 = abs(mv_a[idx + 1] - mv_b[idx + 1])
                    d2 = abs(mv_a[idx + 2] - mv_b[idx + 2])
                    pmax = d0 if d0 >= d1 and d0 >= d2 else (d1 if d1 >= d2 else d2)
                    total_abs += d0 + d1 + d2
                    if pmax > max_abs:
                        max_abs = pmax
                    if pmax > thresh:
                        gt_pixels += 1
            mean_abs = total_abs / (pixel_count * 3) if pixel_count > 0 else 0.0
            gt_pct = (gt_pixels / pixel_count) * 100.0 if pixel_count > 0 else 0.0
            return {
                "meanAbsDiff": round(mean_abs, 4),
                "maxAbsDiff": int(max_abs),
                "gtThresholdPct": round(gt_pct, 4),
                "identical": max_abs == 0,
            }

        res: dict[str, Any] = {
            "ok": True,
            "width": w,
            "height": h,
            "delayMs": int(max(0, min(15000, delay_ms))),
            "threshold": thresh,
            "sources": [str(meta_a["backend"]), str(meta_b["backend"])],
            "sameSource": same_source,
            "frames": [meta_a, meta_b],
            "fullFrame": _metrics_rect(0, 0, w, h),
        }
        if include_motion_context:
            res["motionContext"] = {"before": mc_before, "after": mc_after}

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
                sub = _metrics_rect(x0, y0, x1, y1)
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
        require_unique: bool = False,
        expected_scene: str = "",
        expected_top_screen: str = "",
        verify_after_ms: int = 0,
        verify_text_gone: bool = False,
        verify_scene_change: bool = False,
    ) -> dict[str, Any]:
        """Locate visible UI text via snapshot, verify safety/uniqueness, tap, and optionally verify post-state."""
        query = text.strip()
        if not query:
            raise ValueError("Field 'text' must be non-empty")

        t0 = time.monotonic()
        with self.recorder.internal_probe():
            snap = self.ui_snapshot(filter_text=query, include_buttons=True)
        before_scene = str(snap.get("activeScene") or "")
        before_top = str(snap.get("topScreen") or "")
        if expected_scene and expected_scene.lower() not in before_scene.lower():
            res = {
                "ok": False,
                "error": f"Precondition mismatch: expected activeScene containing {expected_scene!r}, got {before_scene!r}",
                "activeScene": before_scene,
                "topScreen": before_top,
            }
            if not self.recorder.in_internal_probe:
                self.recorder.record("tap_text", {"text": query, "expected_scene": expected_scene}, ok=False, elapsed_ms=int((time.monotonic() - t0) * 1000), active_scene=before_scene, top_screen=before_top, error=res["error"])
            return res
        if expected_top_screen and expected_top_screen.lower() not in before_top.lower():
            res = {
                "ok": False,
                "error": f"Precondition mismatch: expected topScreen containing {expected_top_screen!r}, got {before_top!r}",
                "activeScene": before_scene,
                "topScreen": before_top,
            }
            if not self.recorder.in_internal_probe:
                self.recorder.record("tap_text", {"text": query, "expected_top_screen": expected_top_screen}, ok=False, elapsed_ms=int((time.monotonic() - t0) * 1000), active_scene=before_scene, top_screen=before_top, error=res["error"])
            return res

        cw = int(snap.get("clientWidth") or 0)
        ch = int(snap.get("clientHeight") or 0)
        q_low = query.lower()

        exact_hits: list[dict[str, Any]] = []
        partial_hits: list[dict[str, Any]] = []
        seen_coords: set[tuple[str, str, int, int]] = set()

        def _consider(kind: str, label: str, center: Any, path: str) -> None:
            if not label or not isinstance(center, list) or len(center) != 2:
                return
            cx, cy = int(center[0]), int(center[1])
            if cw > 0 and ch > 0 and (cx < 0 or cy < 0 or cx > cw or cy > ch):
                return
            lbl_norm = label.strip().lower()
            is_exact = lbl_norm == q_low
            if exact and not is_exact:
                return
            if not is_exact and q_low not in lbl_norm:
                return
            dedup_key = (kind, label.strip(), cx, cy)
            if dedup_key in seen_coords:
                return
            seen_coords.add(dedup_key)
            item = {
                "kind": kind,
                "text": label,
                "center": [cx, cy],
                "path": path,
                "exactMatch": is_exact,
            }
            if is_exact:
                exact_hits.append(item)
            else:
                partial_hits.append(item)

        for t in snap.get("texts") or []:
            _consider("text", str(t.get("text") or ""), t.get("center"), str(t.get("path") or ""))
        for b in snap.get("buttons") or []:
            _consider("button", str(b.get("label") or b.get("name") or ""), b.get("center"), str(b.get("path") or ""))

        candidates = exact_hits if exact_hits else partial_hits
        if not candidates:
            return {
                "ok": False,
                "error": f"No visible UI element matching {text!r}",
                "activeScene": before_scene,
                "topScreen": before_top,
            }

        if require_unique and len(candidates) > 1:
            return {
                "ok": False,
                "error": f"Ambiguous UI target for {text!r} ({len(candidates)} matches); pass index or exact=True",
                "matchCount": len(candidates),
                "candidates": [{"text": c["text"], "kind": c["kind"], "center": c["center"]} for c in candidates[:10]],
                "activeScene": before_scene,
                "topScreen": before_top,
            }

        idx = max(0, min(len(candidates) - 1, int(index)))
        chosen = candidates[idx]
        if not allow_danger:
            matched_danger = match_danger_label(chosen["text"], chosen["path"])
            if matched_danger:
                raise GakuClientError(
                    f"Blocked potentially dangerous tap on {chosen['text']!r} (matched {matched_danger!r}); "
                    "pass allow_danger=True only if explicitly intended."
                )

        tx = int(chosen["center"][0]) + int(offset_x)
        ty = int(chosen["center"][1]) + int(offset_y)
        with self.recorder.internal_probe():
            tap_res = self.tap(tx, ty, hold_ms=hold_ms, activate=activate, wait_ms=wait_ms)

        out: dict[str, Any] = {
            "ok": True,
            "matched": {"text": chosen["text"], "kind": chosen["kind"], "center": chosen["center"], "exactMatch": chosen["exactMatch"]},
            "matchCount": len(candidates),
            "tapped": {"x": tx, "y": ty, "holdMs": int(hold_ms)},
            "activeScene": before_scene,
            "topScreen": before_top,
            **({"waitedMs": tap_res["waitedMs"]} if "waitedMs" in tap_res else {}),
        }

        should_verify = (int(verify_after_ms) > 0) or bool(verify_text_gone) or bool(verify_scene_change)
        if should_verify:
            settle_ms = max(0, min(5000, int(verify_after_ms) if int(verify_after_ms) > 0 else 250))
            if settle_ms > 0:
                time.sleep(settle_ms / 1000.0)
            with self.recorder.internal_probe():
                after_snap = self.ui_snapshot(filter_text="", include_buttons=True)
            after_scene = str(after_snap.get("activeScene") or "")
            after_top = str(after_snap.get("topScreen") or "")
            scene_changed = (after_scene != before_scene) or (after_top != before_top)
            still_present = False
            for t in after_snap.get("texts") or []:
                lbl = str(t.get("text") or "").strip().lower()
                if (lbl == chosen["text"].strip().lower()) if chosen["exactMatch"] else (q_low in lbl):
                    c = t.get("center")
                    if isinstance(c, list) and len(c) == 2 and (cw <= 0 or (0 <= int(c[0]) <= cw and 0 <= int(c[1]) <= ch)):
                        still_present = True
                        break
            verified = True
            if verify_text_gone and still_present:
                verified = False
            if verify_scene_change and not scene_changed:
                verified = False
            out["ok"] = verified
            out["verification"] = {
                "verified": verified,
                "sceneChanged": scene_changed,
                "textGone": not still_present,
                "afterScene": after_scene,
                "afterTopScreen": after_top,
            }
        if not self.recorder.in_internal_probe:
            ratio = [round(tx / float(cw), 5), round(ty / float(ch), 5)] if (cw > 0 and ch > 0) else None
            self.recorder.record(
                "tap_text",
                {
                    "text": query,
                    "exact": bool(exact),
                    "index": int(index),
                    "offset_x": int(offset_x),
                    "offset_y": int(offset_y),
                    "hold_ms": int(hold_ms),
                    "wait_ms": int(wait_ms),
                    "require_unique": bool(require_unique),
                    "expected_scene": expected_scene,
                    "expected_top_screen": expected_top_screen,
                    "verify_after_ms": int(verify_after_ms),
                    "verify_text_gone": bool(verify_text_gone),
                    "verify_scene_change": bool(verify_scene_change),
                },
                ok=bool(out.get("ok")),
                elapsed_ms=int((time.monotonic() - t0) * 1000),
                active_scene=before_scene,
                top_screen=before_top,
                matched={**out["matched"], "path": chosen.get("path", "")},
                context={"clientSize": [cw, ch], **({"ratio": ratio} if ratio else {})},
            )
        return out

    def wait_for(
        self,
        *,
        active_scene: str = "",
        top_screen: str = "",
        ui_text: str = "",
        live_state: str = "",
        motion_ready: bool | None = None,
        actor_ready: bool | None = None,
        physics_ready: bool | None = None,
        delta_ticks: int = 0,
        timeout_s: float = 15.0,
        poll_ms: int = 400,
    ) -> dict[str, Any]:
        """Poll native game state, status, or UI until requested conditions hold."""
        deadline = time.monotonic() + max(0.5, min(300.0, float(timeout_s)))
        interval_s = max(0.1, min(2.0, float(poll_ms) / 1000.0))
        start = time.monotonic()
        base_ticks: int | None = None
        last_err: str = ""
        last_status: dict[str, Any] | None = None
        last_snap: dict[str, Any] | None = None
        last_game_state: dict[str, Any] | None = None
        native_state_supported = True

        def _rec_wait(res: dict[str, Any]) -> dict[str, Any]:
            if not self.recorder.in_internal_probe:
                w_args: dict[str, Any] = {}
                if active_scene:
                    w_args["active_scene"] = active_scene
                if top_screen:
                    w_args["top_screen"] = top_screen
                if ui_text:
                    w_args["ui_text"] = ui_text
                if live_state:
                    w_args["live_state"] = live_state
                if motion_ready is not None:
                    w_args["motion_ready"] = bool(motion_ready)
                if actor_ready is not None:
                    w_args["actor_ready"] = bool(actor_ready)
                if physics_ready is not None:
                    w_args["physics_ready"] = bool(physics_ready)
                if delta_ticks:
                    w_args["delta_ticks"] = int(delta_ticks)
                w_args["timeout_s"] = float(timeout_s)
                self.recorder.record(
                    "wait_for",
                    w_args,
                    ok=bool(res.get("ok")),
                    elapsed_ms=int(res.get("elapsedMs", 0)),
                    active_scene=str((last_snap or last_game_state or {}).get("activeScene") or ""),
                    top_screen=str((last_snap or last_game_state or {}).get("topScreen") or ""),
                    matched=res.get("matchedText"),
                    error=str(res.get("error") or ""),
                )
            return res

        while True:
            wait_result: dict[str, Any] | None = None
            try:
                with self.recorder.internal_probe():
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

                    game_state = None
                    if ok and (live_state or (native_state_supported and not ui_text and (active_scene or top_screen))):
                        try:
                            game_state = self.game_state()
                            last_game_state = game_state
                        except GakuProtocolError as e:
                            if e.status != 404:
                                raise
                            if live_state:
                                return _rec_wait({"ok": False, "error": "The plugin does not expose /game/state"})
                            native_state_supported = False
                        if live_state:
                            ok = (game_state or {}).get("live", {}).get("state") == live_state

                    if ok and (active_scene or top_screen or ui_text):
                        snap = game_state
                        if ui_text or not snap or not snap.get("ok"):
                            snap = self.ui_snapshot(filter_text=ui_text or "", include_buttons=False)
                        last_snap = snap
                        if active_scene and active_scene.lower() not in str(snap.get("activeScene") or "").lower():
                            ok = False
                        if ok and top_screen and top_screen.lower() not in str(snap.get("topScreen") or "").lower():
                            ok = False
                        if ok and ui_text:
                            hits = [
                                {"text": str(t.get("text") or ""), "center": t.get("center"), "path": str(t.get("path") or "")}
                                for t in (snap.get("texts") or [])
                                if ui_text.lower() in str(t.get("text") or "").lower()
                            ]
                            if not hits:
                                ok = False
                            else:
                                matched_text = hits[0]

                    if ok:
                        wait_result = {
                            "ok": True,
                            "elapsedMs": int((time.monotonic() - start) * 1000),
                            "status": st,
                        }
                        if game_state is not None:
                            wait_result["gameState"] = game_state
                        if matched_text is not None:
                            wait_result["matchedText"] = matched_text
            except GakuClientError as e:
                last_err = str(e)

            if wait_result is not None:
                return _rec_wait(wait_result)

            if time.monotonic() >= deadline:
                return _rec_wait(
                    {
                        "ok": False,
                        "error": f"Timed out after {timeout_s:.1f}s waiting for condition"
                        + (f" ({last_err})" if last_err else ""),
                        "elapsedMs": int((time.monotonic() - start) * 1000),
                        **({"lastStatus": last_status} if last_status is not None else {}),
                        **({"lastGameState": last_game_state} if last_game_state is not None else {}),
                    }
                )
            time.sleep(interval_s)

    def _wait_for_offline(self, deadline: float) -> bool:
        while time.monotonic() < deadline:
            try:
                self.health()
                time.sleep(0.25)
            except GakuOfflineError:
                return True
            except GakuClientError:
                time.sleep(0.25)
        try:
            self.health()
            return False
        except GakuOfflineError:
            return True
        except GakuClientError:
            return False

    def stop_game(
        self,
        *,
        wait_s: float = 10.0,
        force: bool = False,
        force_fallback: bool = True,
        cleanup_registry: bool = True,
        process_name: str = "gakumas.exe",
    ) -> dict[str, Any]:
        """Stop the running game process (graceful WM_CLOSE first by default) and optionally clean Screenmanager residue."""
        if sys.platform != "win32":
            raise GakuClientError("stop_game is only supported on Windows")

        was_online = False
        try:
            was_online = bool(self.health().get("ok"))
        except GakuClientError:
            was_online = False

        total_wait = max(0.5, float(wait_s))
        overall_deadline = time.monotonic() + total_wait

        forced_fallback_used = False
        mode = "forced" if force else "graceful"
        cmd = ["taskkill", "/IM", process_name]
        if force:
            cmd.append("/F")
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        out_txt = (proc.stdout or "").strip()
        err_txt = (proc.stderr or "").strip()

        if force:
            grace_deadline = overall_deadline
        elif force_fallback:
            grace_budget = min(total_wait, max(0.5, total_wait * 0.6))
            grace_deadline = time.monotonic() + grace_budget
        else:
            grace_deadline = overall_deadline

        # If process wasn't running at all and endpoint is already offline, return quickly.
        not_found = (not was_online) and (proc.returncode != 0) and ("not found" in err_txt.lower() or "找不到" in err_txt)
        went_offline = self._wait_for_offline(time.monotonic() + 0.01 if not_found else grace_deadline)

        if (not went_offline) and (not force) and force_fallback and time.monotonic() < overall_deadline:
            forced_fallback_used = True
            mode = "graceful_then_forced"
            proc_f = subprocess.run(["taskkill", "/IM", process_name, "/F"], capture_output=True, text=True, check=False)
            f_out = (proc_f.stdout or "").strip()
            f_err = (proc_f.stderr or "").strip()
            if f_out or f_err:
                out_txt = f"{out_txt} | fallback: {f_out or f_err}".strip(" |")
            proc = proc_f
            went_offline = self._wait_for_offline(overall_deadline)

        if went_offline:
            reg_cleanup = (
                cleanup_screenmanager_registry()
                if cleanup_registry
                else {"ok": True, "cleaned": False, "reason": "disabled"}
            )
            return {
                "ok": True,
                "processName": process_name,
                "wasOnline": was_online,
                "mode": mode,
                "forcedFallback": forced_fallback_used,
                "returncode": int(proc.returncode),
                "message": out_txt or err_txt or "stopped",
                "registryCleanup": reg_cleanup,
            }

        return {
            "ok": False,
            "processName": process_name,
            "mode": mode,
            "forcedFallback": forced_fallback_used,
            "returncode": int(proc.returncode),
            "error": f"Game still reachable after {total_wait:.1f}s ({out_txt or err_txt})",
        }

    @staticmethod
    def _resolve_shortcut_win32(lnk_path: Path) -> tuple[Path, str, Path] | None:
        if sys.platform != "win32":
            return None
        ps_cmd = (
            "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:GAKU_LNK_PATH); "
            "[pscustomobject]@{t=$s.TargetPath;a=$s.Arguments;w=$s.WorkingDirectory} | "
            "ConvertTo-Json -Compress"
        )
        env = dict(os.environ)
        env["GAKU_LNK_PATH"] = str(lnk_path)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        try:
            cp = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
                env=env,
                capture_output=True,
                text=True,
                timeout=5.0,
                creationflags=flags,
                check=False,
            )
            if cp.returncode != 0 or not cp.stdout.strip():
                return None
            data = json.loads(cp.stdout.strip())
            tgt = str(data.get("t") or "").strip()
            if not tgt:
                return None
            args = str(data.get("a") or "").strip()
            wd = str(data.get("w") or "").strip()
            tgt_path = Path(tgt)
            work_dir = Path(wd) if wd else tgt_path.parent
            return tgt_path, args, work_dir
        except Exception:
            return None

    @staticmethod
    def _collect_pid_tree(root_pid: int) -> set[int]:
        pids: set[int] = {int(root_pid)}
        if sys.platform != "win32" or root_pid <= 0:
            return pids
        try:
            k32 = ctypes.windll.kernel32

            class PROCESSENTRY32W(ctypes.Structure):
                _fields_ = [
                    ("dwSize", wt.DWORD),
                    ("cntUsage", wt.DWORD),
                    ("th32ProcessID", wt.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wt.DWORD),
                    ("cntThreads", wt.DWORD),
                    ("th32ParentProcessID", wt.DWORD),
                    ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wt.DWORD),
                    ("szExeFile", wt.WCHAR * 260),
                ]

            snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)
            if not snap or snap == ctypes.c_void_p(-1).value:
                return pids
            try:
                pe = PROCESSENTRY32W()
                pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
                edges: list[tuple[int, int]] = []
                if k32.Process32FirstW(snap, ctypes.byref(pe)):
                    while True:
                        edges.append((int(pe.th32ProcessID), int(pe.th32ParentProcessID)))
                        if not k32.Process32NextW(snap, ctypes.byref(pe)):
                            break
                grew = True
                while grew:
                    grew = False
                    for pid, ppid in edges:
                        if ppid in pids and pid not in pids:
                            pids.add(pid)
                            grew = True
            finally:
                k32.CloseHandle(snap)
        except Exception:
            pass
        return pids

    @classmethod
    def _suppress_pid_windows_to_bottom(cls, root_pid: int, restore_fg: int = 0) -> int:
        if sys.platform != "win32" or root_pid <= 0:
            return 0
        try:
            u32 = ctypes.windll.user32
            owned_pids = cls._collect_pid_tree(root_pid)
            pushed = 0
            fg = int(u32.GetForegroundWindow() or 0)
            fg_owned = False

            HWND_BOTTOM = wt.HWND(1)
            SWP_NOSIZE = 0x0001
            SWP_NOMOVE = 0x0002
            SWP_NOACTIVATE = 0x0010
            SW_SHOWNOACTIVATE = 4

            @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
            def _enum(hwnd: int, _lp: int) -> bool:
                nonlocal pushed, fg_owned
                if not u32.IsWindowVisible(hwnd):
                    return True
                pid = wt.DWORD(0)
                u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if int(pid.value) in owned_pids:
                    if int(hwnd) == fg:
                        fg_owned = True
                    if u32.IsIconic(hwnd):
                        u32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                    if u32.SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE):
                        pushed += 1
                return True

            u32.EnumWindows(_enum, 0)
            if fg_owned and restore_fg and u32.IsWindow(wt.HWND(restore_fg)):
                restore_pid = wt.DWORD(0)
                u32.GetWindowThreadProcessId(wt.HWND(restore_fg), ctypes.byref(restore_pid))
                if int(restore_pid.value) not in owned_pids:
                    u32.SetForegroundWindow(wt.HWND(restore_fg))
            return pushed
        except Exception:
            return 0

    @classmethod
    def _config_keep_bottom_hint(cls) -> bool:
        env_raw = os.environ.get("GAKU_AUTOTOOLS_KEEP_BOTTOM", "").strip().lower()
        if env_raw in ("1", "true", "yes", "on"):
            return True
        if env_raw in ("0", "false", "no", "off"):
            return False
        try:
            local_root = discover_game_paths().get("localRoot") or ""
            if local_root:
                cfg_path = Path(local_root) / "Configs" / "gaku.autotools" / "config.json"
                if cfg_path.is_file():
                    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                    if isinstance(cfg, dict):
                        return bool(cfg.get("keepBottomOnStartup", False))
        except Exception:
            pass
        return False

    def launch_game(
        self,
        target_path: str | Path,
        *,
        wait_s: float = 60.0,
        cleanup_registry: bool = True,
        keep_bottom: bool | None = None,
        mute: bool | None = None,
    ) -> dict[str, Any]:
        target = Path(target_path)
        if not target.exists():
            raise FileNotFoundError(f"Game launcher not found: {target}")

        already_online = False
        try:
            already_online = bool(self.health().get("ok"))
        except GakuClientError:
            already_online = False

        if not cleanup_registry:
            reg_cleanup: dict[str, Any] = {"ok": True, "cleaned": False, "reason": "disabled"}
        elif already_online:
            reg_cleanup = {"ok": True, "cleaned": False, "reason": "skipped_game_already_online"}
        else:
            reg_cleanup = cleanup_screenmanager_registry()

        effective_pre_bottom = bool(keep_bottom) if keep_bottom is not None else self._config_keep_bottom_hint()

        child_env = dict(os.environ)
        if keep_bottom is not None:
            child_env["GAKU_AUTOTOOLS_KEEP_BOTTOM"] = "1" if keep_bottom else "0"
        if mute is not None:
            child_env["GAKU_AUTOTOOLS_MUTE"] = "1" if mute else "0"

        prev_fg = 0
        if sys.platform == "win32" and effective_pre_bottom:
            try:
                prev_fg = int(ctypes.windll.user32.GetForegroundWindow() or 0)
            except Exception:
                prev_fg = 0

        launched_pid = 0
        if not already_online:
            resolved_shortcut = (
                self._resolve_shortcut_win32(target)
                if (target.suffix.lower() == ".lnk" and (effective_pre_bottom or mute is not None))
                else None
            )
            if target.suffix.lower() == ".lnk" and resolved_shortcut is None:
                os.startfile(str(target))
            else:
                flags = 0
                startupinfo = None
                if sys.platform == "win32":
                    flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
                        subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
                    )
                    if effective_pre_bottom:
                        startupinfo = subprocess.STARTUPINFO()
                        startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0x00000001)
                        startupinfo.wShowWindow = 4  # SW_SHOWNOACTIVATE

                if resolved_shortcut is not None:
                    exe_path, raw_args, work_dir = resolved_shortcut
                    cmd: Any = f'"{exe_path}" {raw_args}'.strip()
                    proc = subprocess.Popen(
                        cmd,
                        cwd=str(work_dir),
                        env=child_env,
                        startupinfo=startupinfo,
                        creationflags=flags,
                    )
                else:
                    proc = subprocess.Popen(
                        [str(target)],
                        cwd=str(target.parent),
                        env=child_env,
                        startupinfo=startupinfo,
                        creationflags=flags,
                    )
                raw_pid = getattr(proc, "pid", None)
                if isinstance(raw_pid, int) and raw_pid > 0:
                    launched_pid = raw_pid

        deadline = time.monotonic() + max(1.0, wait_s)
        pre_guard_until = time.monotonic() + 4.0
        last_err: str = "waiting"
        while time.monotonic() < deadline:
            if effective_pre_bottom and launched_pid > 0 and time.monotonic() < pre_guard_until:
                self._suppress_pid_windows_to_bottom(launched_pid, restore_fg=prev_fg)
            try:
                h = self.health()
                if h.get("ok"):
                    win_res = None
                    mute_res = None
                    if keep_bottom is not None:
                        win_res = self.set_window_guard(
                            keep_bottom=bool(keep_bottom),
                            send_to_bottom=bool(keep_bottom),
                        )
                    if mute is not None:
                        mute_res = self.set_mute(bool(mute))
                    out: dict[str, Any] = {
                        "ok": True,
                        "launched": str(target),
                        "alreadyOnline": already_online,
                        "health": h,
                        "registryCleanup": reg_cleanup,
                    }
                    if win_res is not None:
                        out["windowGuard"] = win_res
                    if mute_res is not None:
                        out["audioMute"] = mute_res
                    return out
            except GakuClientError as e:
                last_err = str(e)
            time.sleep(0.08 if (effective_pre_bottom and time.monotonic() < pre_guard_until) else 0.5)
        return {
            "ok": False,
            "error": f"Timed out waiting {wait_s:.0f}s for GakuAutoTools: {last_err}",
            "registryCleanup": reg_cleanup,
        }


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
