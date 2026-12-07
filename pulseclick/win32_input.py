"""Windows DPI, cursor, silent-click, and global hotkey helpers."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import time
from typing import Callable, Optional, Tuple

user32 = ctypes.windll.user32

# Mouse event flags
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

# Virtual screen metrics
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

# Hotkey modifiers
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

# Virtual key map
VK_MAP = {
    **{f"F{i}": 0x70 + i - 1 for i in range(1, 13)},
    **{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
    **{str(d): ord(str(d)) for d in range(0, 10)},
    "SPACE": 0x20,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "ENTER": 0x0D,
    "TAB": 0x09,
    "PAUSE": 0x13,
    "HOME": 0x24,
    "END": 0x23,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
}


def enable_dpi_awareness() -> None:
    """Enable Windows Per-Monitor V2 DPI awareness before Qt initialization."""
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


def get_virtual_screen_rect() -> Tuple[int, int, int, int]:
    """Return (left, top, width, height) of the entire virtual desktop in physical pixels."""
    left = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    top = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    width = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    height = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    return int(left), int(top), int(width), int(height)


def get_cursor_pos() -> Tuple[int, int]:
    """Return current cursor position (x, y) in physical screen pixels."""
    pt = ctypes.wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def set_cursor_pos(x: int, y: int) -> None:
    """Move cursor to (x, y) in physical screen pixels."""
    user32.SetCursorPos(int(x), int(y))


def set_window_topmost(hwnd: int, topmost: bool) -> bool:
    """Toggle window topmost Z-order via Win32 SetWindowPos without recreating the HWND."""
    HWND_TOPMOST = ctypes.wintypes.HWND(-1)
    HWND_NOTOPMOST = ctypes.wintypes.HWND(-2)
    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOACTIVATE = 0x0010
    z_after = HWND_TOPMOST if topmost else HWND_NOTOPMOST
    return bool(
        user32.SetWindowPos(
            ctypes.wintypes.HWND(hwnd),
            z_after,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        )
    )


def silent_click(
    x: int, y: int, pre_delay: float = 0.03, restore_cursor: bool = True
) -> Tuple[int, int]:
    """Click at physical (x, y) and optionally restore the user's original cursor position.

    Returns the original (old_x, old_y) coordinates.
    """
    old_x, old_y = get_cursor_pos()
    delay = max(0.0, float(pre_delay))
    try:
        set_cursor_pos(int(x), int(y))
        if delay > 0:
            time.sleep(delay)
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.015)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.01)
    finally:
        if restore_cursor:
            set_cursor_pos(old_x, old_y)
    return old_x, old_y


def set_windows_autostart(enabled: bool, app_name: str = "PulseClick") -> bool:
    """Enable or disable Windows startup launch via HKCU Run registry key."""
    import sys
    import winreg

    run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}"'
                else:
                    from pathlib import Path

                    main_py = Path(__file__).resolve().parent.parent / "main.py"
                    cmd = f'"{sys.executable}" "{main_py}"'
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False


def parse_hotkey(hotkey_str: str) -> Optional[Tuple[int, int]]:
    """Parse a hotkey string like 'F8' or 'Ctrl+Shift+S' into (modifiers, vk_code).

    Returns None if the string is invalid.
    """
    if not hotkey_str or not isinstance(hotkey_str, str):
        return None
    parts = [p.strip().upper() for p in hotkey_str.split("+") if p.strip()]
    if not parts:
        return None

    mods = 0
    key_part = None
    for part in parts:
        if part in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif part == "ALT":
            mods |= MOD_ALT
        elif part == "SHIFT":
            mods |= MOD_SHIFT
        elif part in ("WIN", "SUPER"):
            mods |= MOD_WIN
        else:
            if key_part is not None:
                return None
            key_part = part

    if key_part is None or key_part not in VK_MAP:
        return None
    return mods | MOD_NOREPEAT, VK_MAP[key_part]


def register_global_hotkey(hwnd: int, hotkey_id: int, hotkey_str: str) -> bool:
    """Register a system-wide hotkey on the given window handle."""
    parsed = parse_hotkey(hotkey_str)
    if parsed is None:
        return False
    mods, vk = parsed
    return bool(user32.RegisterHotKey(ctypes.wintypes.HWND(hwnd), int(hotkey_id), mods, vk))


def unregister_global_hotkey(hwnd: int, hotkey_id: int) -> None:
    """Unregister a previously registered system-wide hotkey."""
    try:
        user32.UnregisterHotKey(ctypes.wintypes.HWND(hwnd), int(hotkey_id))
    except Exception:
        pass
