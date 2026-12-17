import sys
import ctypes
from typing import Tuple
from PyQt5.QtCore import QObject, pyqtSignal

_pynput_kb = None
_PYNPUT_ERR = ""
if sys.platform != "darwin":
    try:
        from pynput import keyboard as _pynput_kb
        _HAS_PYNPUT = True
    except Exception as _e:
        _HAS_PYNPUT = False
        _PYNPUT_ERR = str(_e)
else:
    _HAS_PYNPUT = False


# macOS virtual key codes (HIToolbox/Events.h) - invariant across Ctrl/Alt/IME
_MACOS_KEYCODES = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7,
    "c": 8, "v": 9, "b": 11, "q": 12, "w": 13, "e": 14, "r": 15,
    "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22,
    "5": 23, "9": 25, "7": 26, "8": 28, "0": 29, "o": 31, "u": 32,
    "i": 34, "p": 35, "enter": 36, "return": 36, "l": 37, "j": 38,
    "k": 40, "n": 45, "m": 46, "tab": 48, "space": 49,
    "f5": 96, "f6": 97, "f7": 98, "f3": 99, "f8": 100, "f9": 101,
    "f11": 103, "f10": 109, "f12": 111, "f4": 118, "f2": 120, "f1": 122,
    "left": 123, "right": 124, "down": 125, "up": 126,
}


def to_pynput_hotkey(hotkey_str: str) -> str:
    """Convert human-readable hotkey like 'Alt+W' or 'Ctrl+Shift+Space' to pynput format."""
    if not hotkey_str or hotkey_str.strip() in ("", "禁用", "None"):
        return ""
    tokens = [t.strip() for t in hotkey_str.split("+") if t.strip()]
    mod_map = {
        "ctrl": "<ctrl>",
        "control": "<ctrl>",
        "alt": "<alt>",
        "option": "<alt>",
        "shift": "<shift>",
        "cmd": "<cmd>",
        "command": "<cmd>",
        "win": "<cmd>",
        "meta": "<cmd>",
        "space": "<space>",
        "tab": "<tab>",
        "enter": "<enter>",
        "return": "<enter>",
        "esc": "<esc>",
    }
    converted = []
    for t in tokens:
        low = t.lower()
        if low in mod_map:
            converted.append(mod_map[low])
        elif low.startswith("f") and low[1:].isdigit():
            converted.append(f"<{low}>")
        elif len(low) == 1:
            converted.append(low)
        else:
            converted.append(f"<{low}>")
    return "+".join(converted)


def check_hotkey_conflict(hotkey_str: str) -> Tuple[str, str]:
    """Check for known OS-reserved or in-app shortcut conflicts.
    Returns (level, message) where level is 'ok', 'warn', or 'error'.
    """
    if not hotkey_str or hotkey_str.strip() in ("", "禁用", "None"):
        return "ok", "已禁用全局唤醒"

    norm = "+".join(p.strip().capitalize() for p in hotkey_str.split("+") if p.strip())
    low = norm.lower()

    if sys.platform == "darwin":
        os_conflicts = {
            "cmd+space": "与 MacOS 聚焦搜索 (Spotlight) 冲突",
            "cmd+q": "与 MacOS 系统退出应用快捷键冲突",
            "cmd+w": "与 MacOS 关闭窗口快捷键冲突",
            "cmd+h": "与 MacOS 隐藏窗口快捷键冲突",
            "cmd+m": "与 MacOS 最小化快捷键冲突",
            "cmd+tab": "与 MacOS 切换应用快捷键冲突",
            "ctrl+space": "可能与 MacOS 输入法切换快捷键冲突",
        }
    elif sys.platform == "win32":
        os_conflicts = {
            "win+l": "与 Windows 锁屏快捷键冲突",
            "win+d": "与 Windows 显示桌面快捷键冲突",
            "win+e": "与 Windows 打开资源管理器冲突",
            "win+r": "与 Windows 运行窗口冲突",
            "alt+tab": "与 Windows 切换窗口冲突",
            "alt+f4": "与 Windows 关闭窗口冲突",
            "ctrl+space": "可能与 Windows 中文输入法切换冲突",
        }
    else:
        os_conflicts = {
            "ctrl+alt+t": "与统信 UOS 打开终端快捷键冲突",
            "ctrl+alt+l": "与统信 UOS 锁屏快捷键冲突",
            "alt+tab": "与系统切换窗口快捷键冲突",
            "alt+f4": "与系统关闭窗口快捷键冲突",
            "ctrl+space": "可能与输入法切换快捷键冲突",
        }

    if low in os_conflicts:
        return "error", f"系统冲突：{os_conflicts[low]}"

    app_shortcuts = {
        "f1", "f2", "f5", "ctrl+f", "ctrl+o", "ctrl+s", "ctrl+r",
        "ctrl+b", "ctrl+l", "ctrl+c", "ctrl+v", "ctrl+a", "ctrl+q",
        "cmd+f", "cmd+o", "cmd+s", "cmd+r", "cmd+b", "cmd+l",
        "cmd+c", "cmd+v", "cmd+a",
    }
    if low in app_shortcuts:
        return "warn", "提示：与软件内部快捷键相同，建议加上 Shift 或改用 Alt"

    if sys.platform == "win32":
        if not _probe_windows_hotkey(norm):
            return "error", "系统冲突：该快捷键已被其他程序占用"

    return "ok", f"可用：{hotkey_str}"


def _probe_windows_hotkey(hotkey_str: str) -> bool:
    """Probe Windows user32.RegisterHotKey to detect live conflicts with other running apps."""
    try:
        user32 = ctypes.windll.user32
        tokens = [t.strip().lower() for t in hotkey_str.split("+") if t.strip()]
        if not tokens:
            return True
        mods = 0x4000
        for t in tokens[:-1]:
            if t == "alt":
                mods |= 0x0001
            elif t in ("ctrl", "control"):
                mods |= 0x0002
            elif t == "shift":
                mods |= 0x0004
            elif t in ("win", "cmd", "meta"):
                mods |= 0x0008
        key_t = tokens[-1]
        if len(key_t) == 1 and key_t.isalnum():
            vk = ord(key_t.upper())
        elif key_t == "space":
            vk = 0x20
        elif key_t.startswith("f") and key_t[1:].isdigit():
            vk = 0x6F + int(key_t[1:])
        else:
            return True
        probe_id = 0xBFFF
        ok = user32.RegisterHotKey(None, probe_id, mods, vk)
        if ok:
            user32.UnregisterHotKey(None, probe_id)
            return True
        return False
    except Exception:
        return True


def _parse_carbon_combo(hotkey_str: str) -> Tuple[int, int]:
    """Parse 'Ctrl+Cmd+W' into (Carbon modifier mask, macOS virtual keyCode)."""
    tokens = [t.strip().lower() for t in hotkey_str.split("+") if t.strip()]
    if not tokens:
        return 0, -1
    mods = 0
    for t in tokens[:-1]:
        if t in ("cmd", "command", "win", "meta"):
            mods |= 1 << 8   # cmdKey
        elif t == "shift":
            mods |= 1 << 9   # shiftKey
        elif t in ("alt", "option"):
            mods |= 1 << 11  # optionKey
        elif t in ("ctrl", "control"):
            mods |= 1 << 12  # controlKey
    keycode = _MACOS_KEYCODES.get(tokens[-1], -1)
    return mods, keycode


class _EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


class _EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


class GlobalHotkeyManager(QObject):
    """Cross-platform global hotkey listener emitting triggered on the Qt main thread."""

    triggered = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._listener = None
        self._carbon = None
        self._carbon_handler_ref = None
        self._carbon_hotkey_ref = None
        self._carbon_cb_ref = None
        self._current_spec = ""

    def _ensure_carbon(self):
        if self._carbon is not None:
            return self._carbon
        c = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Carbon.framework/Carbon")
        c.GetApplicationEventTarget.restype = ctypes.c_void_p
        c.GetApplicationEventTarget.argtypes = []
        c.InstallEventHandler.restype = ctypes.c_int32
        c.InstallEventHandler.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32,
            ctypes.POINTER(_EventTypeSpec), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
        ]
        c.RegisterEventHotKey.restype = ctypes.c_int32
        c.RegisterEventHotKey.argtypes = [
            ctypes.c_uint32, ctypes.c_uint32, _EventHotKeyID,
            ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p),
        ]
        c.UnregisterEventHotKey.restype = ctypes.c_int32
        c.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
        c.RemoveEventHandler.restype = ctypes.c_int32
        c.RemoveEventHandler.argtypes = [ctypes.c_void_p]
        self._carbon = c
        return c

    def register(self, hotkey_str: str) -> tuple:
        """Register or update the global hotkey. Returns (ok, message)."""
        self.unregister()
        if not hotkey_str or hotkey_str.strip() in ("", "禁用", "None"):
            return True, "全局快捷键已禁用"

        if sys.platform == "darwin":
            mods, keycode = _parse_carbon_combo(hotkey_str)
            if keycode < 0:
                return False, f"不支持的快捷键按键：{hotkey_str}"
            try:
                c = self._ensure_carbon()
                target = c.GetApplicationEventTarget()
                handler_type = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)

                def _on_hotkey(next_handler, the_event, user_data):
                    self.triggered.emit()
                    return 0

                self._carbon_cb_ref = handler_type(_on_hotkey)
                spec = _EventTypeSpec(0x6B657962, 6)  # kEventClassKeyboard, kEventHotKeyPressed
                handler_ref = ctypes.c_void_p()
                err1 = c.InstallEventHandler(target, self._carbon_cb_ref, 1, ctypes.byref(spec), None, ctypes.byref(handler_ref))
                if err1 != 0:
                    return False, f"注册事件处理器失败 (code {err1})"

                hk_id = _EventHotKeyID(0x57534D50, 1)  # 'WSMP'
                hk_ref = ctypes.c_void_p()
                err2 = c.RegisterEventHotKey(keycode, mods, hk_id, target, 0, ctypes.byref(hk_ref))
                if err2 != 0:
                    c.RemoveEventHandler(handler_ref)
                    return False, f"快捷键可能已被系统或其他软件占用 (code {err2})"

                self._carbon_handler_ref = handler_ref
                self._carbon_hotkey_ref = hk_ref
                self._current_spec = hotkey_str
                return True, f"全局快捷键已启用：{hotkey_str}"
            except Exception as e:
                self.unregister()
                return False, f"全局快捷键注册失败（{e}）"

        spec = to_pynput_hotkey(hotkey_str)
        global _pynput_kb, _HAS_PYNPUT, _PYNPUT_ERR
        if not _HAS_PYNPUT or _pynput_kb is None:
            try:
                from pynput import keyboard as _kb
                _pynput_kb = _kb
                _HAS_PYNPUT = True
                _PYNPUT_ERR = ""
            except Exception as _e:
                _HAS_PYNPUT = False
                _PYNPUT_ERR = str(_e)
        if not _HAS_PYNPUT or _pynput_kb is None:
            detail = _PYNPUT_ERR or "未安装 pynput"
            return False, f"全局快捷键不可用（{detail}，仍支持 --toggle 命令行唤醒）"

        try:
            self._listener = _pynput_kb.GlobalHotKeys({
                spec: lambda: self.triggered.emit()
            })
            self._listener.start()
            self._current_spec = hotkey_str
            return True, f"全局快捷键已启用：{hotkey_str}"
        except Exception as e:
            self._listener = None
            return False, f"全局快捷键注册失败（{e}）"

    def unregister(self):
        if self._carbon is not None:
            if self._carbon_hotkey_ref is not None:
                try:
                    self._carbon.UnregisterEventHotKey(self._carbon_hotkey_ref)
                except Exception:
                    pass
                self._carbon_hotkey_ref = None
            if self._carbon_handler_ref is not None:
                try:
                    self._carbon.RemoveEventHandler(self._carbon_handler_ref)
                except Exception:
                    pass
                self._carbon_handler_ref = None
            self._carbon_cb_ref = None
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None
        self._current_spec = ""
