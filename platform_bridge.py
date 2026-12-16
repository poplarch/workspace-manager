import os
import sys
import subprocess
import configparser
import xml.etree.ElementTree as ET
from urllib.parse import unquote, urlparse
from typing import List, Tuple


def is_macos() -> bool:
    return sys.platform == "darwin"


def open_macos_accessibility_settings() -> None:
    """Prompt macOS Accessibility registration for the current binary and open System Settings."""
    if is_macos():
        try:
            from hotkey_manager import prompt_macos_accessibility
            prompt_macos_accessibility()
        except Exception:
            pass
        subprocess.Popen([
            "open",
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
        ])


def browse_files_and_folders_macos() -> List[str]:
    """Open native macOS NSOpenPanel allowing Cmd+A selection of both files and folders."""
    if not is_macos():
        return []
    try:
        import AppKit
        ns_app = AppKit.NSApplication.sharedApplication()
        main_menu = ns_app.mainMenu()
        temp_edit_item = None
        if main_menu is not None:
            temp_edit_item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("编辑", None, "")
            edit_menu = AppKit.NSMenu.alloc().initWithTitle_("编辑")
            for title, sel, key in [
                ("剪切", "cut:", "x"),
                ("复制", "copy:", "c"),
                ("粘贴", "paste:", "v"),
                ("全选", "selectAll:", "a"),
            ]:
                edit_menu.addItem_(
                    AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, sel, key)
                )
            temp_edit_item.setSubmenu_(edit_menu)
            main_menu.addItem_(temp_edit_item)

        try:
            panel = AppKit.NSOpenPanel.openPanel()
            panel.setTitle_("选择要添加到工作区的文件或文件夹")
            panel.setCanChooseFiles_(True)
            panel.setCanChooseDirectories_(True)
            panel.setAllowsMultipleSelection_(True)
            if panel.runModal() == AppKit.NSModalResponseOK:
                return [str(u.path()) for u in panel.URLs() if u.path()]
        finally:
            if main_menu is not None and temp_edit_item is not None:
                main_menu.removeItem_(temp_edit_item)
    except Exception:
        pass
    return []


def get_clipboard_file_paths_macos() -> List[str]:
    """Read copied Finder file/folder POSIX paths from NSPasteboard (resolving /.file/id= URLs)."""
    if not is_macos():
        return []
    paths: List[str] = []
    try:
        import AppKit
        pb_mac = AppKit.NSPasteboard.generalPasteboard()
        urls = pb_mac.readObjectsForClasses_options_([AppKit.NSURL], None)
        if urls:
            for u in urls:
                try:
                    fp = u.filePathURL() if hasattr(u, "filePathURL") else u
                    p = str(fp.path()) if fp and fp.path() else ""
                    if p and os.path.exists(p) and p not in paths:
                        paths.append(p)
                except Exception:
                    pass
        if not paths:
            names = pb_mac.propertyListForType_("NSFilenamesPboardType")
            if names:
                for p in names:
                    sp = str(p)
                    if sp and os.path.exists(sp) and sp not in paths:
                        paths.append(sp)
    except Exception:
        pass
    return paths


def is_windows() -> bool:
    return sys.platform == "win32"


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def get_os_display_name() -> str:
    if is_macos():
        return "macOS"
    if is_windows():
        return "Windows"
    return "统信 UOS / Linux"


def fmt_shortcut(seq: str) -> str:
    """Format a Qt shortcut string into an OS-appropriate human-readable label."""
    if not is_macos():
        return (
            seq.replace("Return", "Enter")
               .replace("Up", "↑")
               .replace("Down", "↓")
        )
    parts = seq.split("+")
    mapping = {
        "Ctrl": "⌘",
        "Shift": "⇧",
        "Alt": "⌥",
        "Meta": "^",
        "Return": "↩",
        "Delete": "⌫",
        "Up": "↑",
        "Down": "↓",
    }
    out = [mapping.get(p, p) for p in parts]
    # Keep modifiers before key cleanly without '+' on macOS
    if len(out) > 1 and all(x in ("⌘", "⇧", "⌥", "^") for x in out[:-1]):
        return "".join(out)
    return "+".join(out)


def open_file(path: str) -> Tuple[bool, str]:
    """Open a file or folder with the OS default application. Returns (ok, err_msg)."""
    if not os.path.exists(path):
        return False, f"文件不存在: {path}"
    try:
        if is_windows():
            os.startfile(path)
            return True, ""
        if is_macos():
            res = subprocess.run(["open", path], capture_output=True, text=True, timeout=5)
            if res.returncode != 0:
                err = (res.stderr or res.stdout or f"exit {res.returncode}").strip()
                return False, err
            return True, ""
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, ""
    except Exception as e:
        return False, str(e)


def get_reveal_action_label() -> str:
    if is_macos():
        return "在访达中定位"
    if is_windows():
        return "在文件资源管理器中定位"
    return "在文件管理器中定位"


def reveal_in_file_manager(paths: List[str]) -> None:
    """Highlight files in Explorer (Windows), Finder (macOS), or DDE File Manager (UOS/Linux)."""
    valid = [os.path.abspath(p) for p in paths if os.path.exists(p)]
    if not valid:
        return
    if is_windows():
        for p in valid[:5]:
            subprocess.Popen(["explorer", "/select,", p])
        return
    if is_macos():
        for p in valid[:5]:
            subprocess.Popen(["open", "-R", p])
        return

    uris = []
    for p in valid:
        try:
            from pathlib import Path
            uris.append(Path(p).as_uri())
        except Exception:
            uris.append(f"file://{p}")
    try:
        subprocess.Popen([
            "dbus-send", "--session", "--dest=org.freedesktop.FileManager1",
            "--type=method_call", "/org/freedesktop/FileManager1",
            "org.freedesktop.FileManager1.ShowItems",
            f"array:string:{','.join(uris)}", "string:"
        ])
    except Exception:
        parent = os.path.dirname(valid[0])
        if os.path.isdir(parent):
            subprocess.Popen(["xdg-open", parent])


def _autostart_file_path() -> str:
    if is_macos():
        return os.path.expanduser("~/Library/LaunchAgents/com.workspacemanager.pro.plist")
    return os.path.expanduser("~/.config/autostart/workspace-manager.desktop")


def is_in_autostart() -> bool:
    if is_windows():
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0, winreg.KEY_READ
            ) as key:
                winreg.QueryValueEx(key, "WorkspaceManagerPro")
                return True
        except Exception:
            return False
    return os.path.exists(_autostart_file_path())


def toggle_autostart(main_script_path: str) -> Tuple[bool, str]:
    """Toggle OS autostart across Windows, macOS, and UOS/Linux."""
    abs_script = os.path.abspath(main_script_path)

    if is_windows():
        import winreg
        run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
        if is_in_autostart():
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, "WorkspaceManagerPro")
            return False, "已关闭开机自启"
        if getattr(sys, "frozen", False):
            cmd = f'"{sys.executable}"'
        else:
            pythonw = sys.executable.replace("python.exe", "pythonw.exe")
            if not os.path.exists(pythonw):
                pythonw = sys.executable
            cmd = f'"{pythonw}" "{abs_script}"'
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "WorkspaceManagerPro", 0, winreg.REG_SZ, cmd)
        return True, "已开启开机自启"

    target = _autostart_file_path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if os.path.exists(target):
        os.remove(target)
        return False, "已关闭开机自启"

    python_exe = sys.executable
    work_dir = os.path.dirname(abs_script)
    is_frozen = getattr(sys, "frozen", False)
    prog_args = [python_exe] if is_frozen else [python_exe, abs_script]

    if is_macos():
        args_xml = "\n".join(f"        <string>{a}</string>" for a in prog_args)
        plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.workspacemanager.pro</string>
    <key>ProgramArguments</key>
    <array>
{args_xml}
    </array>
    <key>WorkingDirectory</key>
    <string>{work_dir}</string>
    <key>RunAtLoad</key>
    <true/>
</dict>
</plist>
"""
        with open(target, "w", encoding="utf-8") as f:
            f.write(plist)
    else:
        exec_cmd = f'"{python_exe}"' if is_frozen else f'"{python_exe}" "{abs_script}"'
        desktop = f"""[Desktop Entry]
Type=Application
Name=工作区管理器 Pro
Exec={exec_cmd}
Path={work_dir}
X-GNOME-Autostart-enabled=true
Terminal=false
"""
        with open(target, "w", encoding="utf-8") as f:
            f.write(desktop)

    return True, "已开启开机自启"


def _scan_windows_wps_recent(max_scan: int) -> List[str]:
    """Read WPS Office recent files from Windows Registry (matching AHK GetCleanRecentFiles)."""
    results = []
    try:
        import winreg
        for app_type in ("wps", "et", "wpp"):
            base_key = rf"Software\Kingsoft\Office\6.0\{app_type}\RecentFiles\files"
            for idx in range(max_scan):
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{base_key}\\{idx}") as k:
                        val, _ = winreg.QueryValueEx(k, "path")
                        p = str(val).strip()
                        if p and not p.startswith("~") and not os.path.basename(p).startswith("~"):
                            if os.path.isfile(p):
                                results.append(p)
                except OSError:
                    continue
    except Exception:
        pass
    if len(results) < max_scan:
        seen = set(results)
        for folder in ["Desktop", "Documents", "Downloads"]:
            d = os.path.expanduser(f"~/{folder}")
            if not os.path.isdir(d):
                continue
            try:
                for entry in os.scandir(d):
                    if entry.is_file() and not entry.name.startswith((".", "~")):
                        if entry.path not in seen:
                            seen.add(entry.path)
                            results.append(entry.path)
                            if len(results) >= max_scan:
                                return results
            except Exception:
                pass
    return results


def _scan_xbel_recent(max_scan: int) -> List[str]:
    """Read freedesktop.org recently-used.xbel on Linux/UOS."""
    xbel_path = os.path.expanduser("~/.local/share/recently-used.xbel")
    if not os.path.exists(xbel_path):
        return []
    results = []
    try:
        tree = ET.parse(xbel_path)
        root = tree.getroot()
        bookmarks = root.findall("bookmark")
        bookmarks.sort(key=lambda b: b.attrib.get("modified", b.attrib.get("visited", "")), reverse=True)
        for bm in bookmarks:
            href = bm.attrib.get("href", "")
            if href.startswith("file://"):
                local_path = unquote(urlparse(href).path)
                if os.path.exists(local_path) and not os.path.basename(local_path).startswith("~"):
                    results.append(local_path)
                    if len(results) >= max_scan:
                        break
    except Exception:
        pass
    if len(results) < max_scan:
        seen = set(results)
        for folder in ["Desktop", "Documents", "Downloads"]:
            d = os.path.expanduser(f"~/{folder}")
            if not os.path.isdir(d):
                continue
            try:
                for entry in os.scandir(d):
                    if entry.is_file() and not entry.name.startswith((".", "~")):
                        if entry.path not in seen:
                            seen.add(entry.path)
                            results.append(entry.path)
                            if len(results) >= max_scan:
                                return results
            except Exception:
                pass
    return results


def _scan_wps_linux_conf(max_scan: int) -> List[str]:
    """Read WPS Office for Linux recent files from ~/.config/Kingsoft/Office.conf."""
    conf_path = os.path.expanduser("~/.config/Kingsoft/Office.conf")
    if not os.path.exists(conf_path):
        return []
    results = []
    try:
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(conf_path, encoding="utf-8")
        for section in cp.sections():
            if "RecentFiles" in section:
                for key, val in cp.items(section):
                    if "path" in key.lower() or os.path.isabs(val.strip()):
                        p = val.strip().strip('"')
                        if os.path.exists(p) and not os.path.basename(p).startswith("~"):
                            results.append(p)
                            if len(results) >= max_scan:
                                return results
    except Exception:
        pass
    if len(results) < max_scan:
        seen = set(results)
        for folder in ["Desktop", "Documents", "Downloads"]:
            d = os.path.expanduser(f"~/{folder}")
            if not os.path.isdir(d):
                continue
            try:
                for entry in os.scandir(d):
                    if entry.is_file() and not entry.name.startswith((".", "~")):
                        if entry.path not in seen:
                            seen.add(entry.path)
                            results.append(entry.path)
                            if len(results) >= max_scan:
                                return results
            except Exception:
                pass
    return results


_MACOS_EXCLUDE_PARTS = ("/Library/", "/.", "/build/", "/dist/", "/.venv/", "/node_modules/", "/__pycache__/", ".iconset/")


def _scan_macos_recent(max_scan: int) -> List[str]:
    """Scan recently used or modified documents on macOS via Spotlight (mdfind)."""
    results = []
    seen = set()
    try:
        cmd = [
            "mdfind",
            "-onlyin", os.path.expanduser("~"),
            "(kMDItemLastUsedDate >= $time.today(-30) || kMDItemFSContentChangeDate >= $time.today(-14)) "
            "&& kMDItemContentTypeTree == 'public.content'"
        ]
        out = subprocess.check_output(cmd, text=True, timeout=4, stderr=subprocess.DEVNULL)
        for line in out.splitlines():
            p = line.strip()
            if not p or any(part in p for part in _MACOS_EXCLUDE_PARTS):
                continue
            name = os.path.basename(p)
            if name.startswith("~") or name.startswith("."):
                continue
            if p not in seen and os.path.isfile(p):
                seen.add(p)
                results.append(p)
                if len(results) >= max_scan * 2:
                    break
    except Exception:
        pass

    if len(results) < max_scan:
        for folder in ["Desktop", "Documents", "Downloads"]:
            d = os.path.expanduser(f"~/{folder}")
            if not os.path.isdir(d):
                continue
            try:
                for entry in os.scandir(d):
                    if entry.is_file() and not entry.name.startswith((".", "~")):
                        if entry.path not in seen:
                            seen.add(entry.path)
                            results.append(entry.path)
            except Exception:
                pass
    return results[:max_scan]


def scan_recent_files(max_scan: int = 40) -> List[str]:
    """Return a deduplicated list of recently used file paths sorted by mtime desc."""
    seen = set()
    candidates = []
    if is_windows():
        raw = _scan_windows_wps_recent(max_scan)
    elif is_macos():
        raw = _scan_macos_recent(max_scan)
    else:
        raw = _scan_wps_linux_conf(max_scan) + _scan_xbel_recent(max_scan)

    for p in raw:
        if p not in seen and os.path.isfile(p):
            seen.add(p)
            candidates.append(p)

    candidates.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True)
    return candidates[:max_scan]


def get_trash_name() -> str:
    return "废纸篓" if is_macos() else "回收站"


def get_trash_action_label() -> str:
    return f"移到{get_trash_name()}"


def move_to_trash(path: str) -> Tuple[bool, str]:
    """Move a file or folder to the OS Trash / Recycle Bin without permanent deletion."""
    if not os.path.exists(path):
        return False, "文件或文件夹不存在"
    try:
        from PyQt5.QtCore import QFile
        if QFile.moveToTrash(path):
            return True, ""
    except Exception as e:
        return False, str(e)
    return False, f"无法移到{get_trash_name()}，请检查权限或是否正被其他程序占用"


def is_system_dark_mode() -> bool:
    """Detect whether the host OS is currently in Dark Mode (macOS / Windows / UOS)."""
    if is_macos():
        try:
            import AppKit
            style = AppKit.NSUserDefaults.standardUserDefaults().stringForKey_("AppleInterfaceStyle")
            return str(style).lower() == "dark"
        except Exception:
            try:
                out = subprocess.check_output(
                    ["defaults", "read", "-g", "AppleInterfaceStyle"],
                    text=True, timeout=1, stderr=subprocess.DEVNULL,
                ).strip()
                return out.lower() == "dark"
            except Exception:
                return False
    if is_windows():
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as k:
                val, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
                return int(val) == 0
        except Exception:
            return False
    # Linux / 统信 UOS v20
    for schema, key in (
        ("com.deepin.dde.appearance", "gtk-theme"),
        ("org.gnome.desktop.interface", "color-scheme"),
        ("org.gnome.desktop.interface", "gtk-theme"),
    ):
        try:
            out = subprocess.check_output(
                ["gsettings", "get", schema, key],
                text=True, timeout=1, stderr=subprocess.DEVNULL,
            ).strip().lower()
            if "dark" in out:
                return True
        except Exception:
            continue
    return False
