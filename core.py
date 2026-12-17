import os
import ntpath
import sys
import json
import logging
import logging.handlers
import configparser
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Dict, Tuple
from urllib.parse import unquote, urlparse

APP_VERSION = "1.0.0"


def default_global_hotkey() -> str:
    """Return platform-appropriate default global wake hotkey."""
    return "Ctrl+Cmd+W" if sys.platform == "darwin" else "Ctrl+Alt+W"


LOG_LEVEL_MAP = {
    "silent": logging.CRITICAL + 10,
    "error": logging.ERROR,
    "info": logging.INFO,
    "debug": logging.DEBUG,
}


def configure_logging(data_dir: str, level_name: str = "silent") -> logging.Logger:
    """Configure application logger. Default 'silent' emits nothing and creates no log file."""
    logger = logging.getLogger("WorkspaceManagerPro")
    for h in list(logger.handlers):
        logger.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass

    norm_level = (level_name or "silent").strip().lower()
    if norm_level not in LOG_LEVEL_MAP:
        norm_level = "silent"

    if norm_level == "silent":
        logger.setLevel(LOG_LEVEL_MAP["silent"])
        logger.addHandler(logging.NullHandler())
        logger.propagate = False
        return logger

    os.makedirs(data_dir, exist_ok=True)
    log_file = os.path.join(data_dir, "workspace_manager.log")
    handler = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=1024 * 1024, backupCount=2, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
    logger.setLevel(LOG_LEVEL_MAP[norm_level])
    logger.addHandler(handler)
    logger.propagate = False
    return logger

CHANGELOG_ENTRIES = [
    (
        "1.0.0",
        "2026-12-16",
        [
            "跨平台支持：统一适配 MacOS、Windows 10/11 与统信 UOS v20（GitHub Actions 自动产出 .dmg、Windows 便携 .zip 与离线自包含 .deb）。",
            "双主题与自适应切换：内置 GitHub 浅色与 JetBrains IDEA 深色主题，支持跟随系统、按时间段切换（如 19:00 至次日 07:00）与手动锁定。",
            "工作区管理：置顶分组分隔与右对齐计数徽章、导入导出（兼容 Windows UTF-8 BOM / UTF-16 / GBK / 引号与超长路径）、逐级父目录回退断链修复（不自动打开）、表头排序预览、拖拽重排与跨区默认移动/按住 Option(Ctrl) 复制、Delete 移除后 Cmd/Ctrl+Z 撤销恢复、文件简短备注（单色微胶囊+拼音检索）、安全移入废纸篓/回收站。",
            "最近历史与高效归档：定时自动刷新近期文档与静默快照备份、拖动文件自动弹出工作区栏并在松手后收回、支持选中或过滤后按 Cmd/Ctrl+S 一键保存为新工作区、Word→Excel→PPT→PDF 分类限流恢复及文件名列宽自适应。",
            "Everything 风格检索与全键盘流：支持列表直接打字过滤、全拼/首字母、空格(与)/|(或)/!(排除)、ext: 按扩展名精准筛选（如 ext:pdf、ext:doc,wps）及 path: 查路径。",
            "全键盘与可观测性：支持按压录制全局热键（MacOS 默认 Ctrl+Cmd+W，Windows/UOS 默认 Ctrl+Alt+W）与冲突探测、F2/Fn+F2 重命名、选中文件按 Space 快速预览（MacOS 原生 Quick Look、Win/UOS 轻量零依赖速览）、记忆窗口与侧边栏尺寸、MacOS 动态标题与 Dock 点击重开、居中双栏设置及可调运行日志级别（默认 Silent）。",
        ],
    ),
]

try:
    from pypinyin import lazy_pinyin, Style
    _HAS_PYPINYIN = True
except ImportError:
    _HAS_PYPINYIN = False


def _build_pinyin_tokens(text: str) -> Tuple[str, str]:
    """Return (full_pinyin_joined, initials_joined) in lowercase."""
    if not _HAS_PYPINYIN or not text:
        return "", ""
    full = "".join(lazy_pinyin(text, style=Style.NORMAL)).lower()
    initials = "".join(lazy_pinyin(text, style=Style.FIRST_LETTER)).lower()
    return full, initials


def resolve_data_dir(app_dir: str) -> str:
    """Use portable app_dir if writable & already initialized (or portable.flag exists),
    otherwise fall back to OS-standard user data directory for system-wide installs."""
    portable_flag = os.path.join(app_dir, "portable.flag")
    local_sessions = os.path.join(app_dir, "Sessions")
    if os.path.exists(portable_flag) or (os.path.isdir(local_sessions) and os.access(app_dir, os.W_OK)):
        return app_dir

    if sys.platform == "win32":
        base = os.environ.get("APPDATA", os.path.expanduser("~"))
        return os.path.join(base, "WorkspaceManagerPro")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/WorkspaceManagerPro")
    xdg_data = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
    return os.path.join(xdg_data, "WorkspaceManagerPro")


def _win_fs_path(path: str) -> str:
    """Use Windows extended-length prefix (\\\\?\\) when path approaches MAX_PATH (260 chars)."""
    if sys.platform != "win32" or not path:
        return path
    norm = ntpath.normpath(path)
    if len(norm) >= 248 and not norm.startswith("\\\\?\\") and ntpath.isabs(norm):
        if norm.startswith("\\\\"):
            return "\\\\?\\UNC\\" + norm[2:]
        return "\\\\?\\" + norm
    return path


def _clean_imported_path(line: str) -> str:
    """Normalize a line read from a workspace .txt file (strip BOM, quotes, file:// URI)."""
    clean = line.lstrip("\ufeff").strip()
    if len(clean) >= 2 and ((clean[0] == '"' and clean[-1] == '"') or (clean[0] == "'" and clean[-1] == "'")):
        clean = clean[1:-1].strip()
    if clean.lower().startswith("file://"):
        parsed = urlparse(clean)
        decoded = unquote(parsed.path or "")
        if sys.platform == "win32" and len(decoded) >= 3 and decoded[0] == "/" and decoded[2] == ":":
            decoded = decoded[1:]
        if decoded:
            clean = ntpath.normpath(decoded) if sys.platform == "win32" else decoded
    elif sys.platform == "win32" and "/" in clean and not clean.startswith("\\\\"):
        clean = ntpath.normpath(clean)
    return clean


@dataclass
class FileEntry:
    path: str
    name: str
    size_bytes: int
    size_str: str
    mtime: float
    time_str: str
    sort_key: str
    exists: bool = True
    note: str = ""
    name_blob: str = field(default="", repr=False)
    path_blob: str = field(default="", repr=False)
    note_blob: str = field(default="", repr=False)

    def _score_term(self, term: str) -> int:
        if not term:
            return 1
        if term.startswith("ext:"):
            raw = term[4:].strip()
            if not raw:
                return 1
            if self.size_str == "<文件夹>":
                return 0
            _, file_ext = os.path.splitext(self.name.lower())
            if not file_ext:
                return 0
            targets = {("." + p.lstrip(".")) for p in raw.split(",") if p.strip()}
            return 90 if file_ext in targets else 0
        if term.startswith("path:"):
            sub = term[5:].replace("\\", "/")
            if not sub:
                return 1
            return 40 if sub in self.path_blob else 0
        if "/" in term or "\\" in term:
            sub = term.replace("\\", "/")
            return 40 if sub in self.path_blob else 0

        # Everything-style: default to matching filename only (avoid parent dir noise)
        name_low = self.name.lower()
        if name_low.startswith(term):
            return 100
        if term in name_low:
            return 80
        if term in self.name_blob:
            return 50
        if self.note_blob and term in self.note_blob:
            return 45
        return 0

    def match_score(self, query: str) -> int:
        """Return relevance score (>0 if matched, 0 if not). Supports space(AND), |(OR), !(NOT), ext:, and / or path:."""
        kw = query.strip().lower()
        if not kw:
            return 1
        total = 0
        for token in kw.split():
            if token.startswith("!") and len(token) > 1:
                if self._score_term(token[1:]) > 0:
                    return 0
                total += 1
            elif "|" in token:
                alts = [s for s in token.split("|") if s]
                if not alts:
                    continue
                best = max(self._score_term(s) for s in alts)
                if best == 0:
                    return 0
                total += best
            else:
                sc = self._score_term(token)
                if sc == 0:
                    return 0
                total += sc
        return total if total > 0 else 1

    def matches(self, query: str) -> bool:
        return self.match_score(query) > 0

    @classmethod
    def from_path(cls, path: str, note: str = "") -> "FileEntry":
        path = _clean_imported_path(path)
        name = os.path.basename(path) or path
        fs_path = _win_fs_path(path)
        exists = os.path.exists(fs_path)
        if exists:
            try:
                is_dir = os.path.isdir(fs_path)
                stat = os.stat(fs_path)
                size_bytes = 0 if is_dir else stat.st_size
                mtime = stat.st_mtime
                if is_dir:
                    # Shallow scan (direct children only, max 200) for accurate folder activity time
                    try:
                        with os.scandir(fs_path) as it:
                            for idx, child in enumerate(it):
                                if idx >= 200:
                                    break
                                try:
                                    cm = child.stat(follow_symlinks=False).st_mtime
                                    if cm > mtime:
                                        mtime = cm
                                except OSError:
                                    pass
                    except OSError:
                        pass
                time_str = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")
                size_str = "<文件夹>" if is_dir else format_size(size_bytes)
            except OSError:
                size_bytes, mtime, time_str, size_str = 0, 0.0, "-", "-"
        else:
            size_bytes, mtime, time_str, size_str = 0, 0.0, "文件不存在", "-"

        name_py, name_init = _build_pinyin_tokens(name)
        path_py, path_init = _build_pinyin_tokens(path)
        name_blob = f"{name.lower()} {name_py} {name_init}"
        path_blob = f"{path.lower().replace(chr(92), '/')} {path_py} {path_init}"
        clean_note = (note or "").strip()
        if clean_note:
            note_py, note_init = _build_pinyin_tokens(clean_note)
            note_blob = f"{clean_note.lower()} {note_py} {note_init}"
        else:
            note_blob = ""

        return cls(
            path=path,
            name=name,
            size_bytes=size_bytes,
            size_str=size_str,
            mtime=mtime,
            time_str=time_str,
            sort_key=get_sort_key(path),
            exists=exists,
            note=clean_note,
            name_blob=name_blob,
            path_blob=path_blob,
            note_blob=note_blob,
        )


def format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    if size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.2f} MB"
    return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"


def get_file_type_group(ext: str) -> str:
    ext = ext.lower().lstrip(".")
    if ext in {"doc", "docx", "wps", "rtf"}:
        return "DOC"
    if ext in {"xls", "xlsx", "et", "csv"}:
        return "XLS"
    if ext in {"ppt", "pptx", "dps"}:
        return "PPT"
    if ext == "pdf":
        return "PDF"
    if ext in {"png", "jpg", "jpeg", "gif", "bmp", "svg", "webp"}:
        return "IMG"
    if ext in {"py", "js", "ts", "ahk", "c", "cpp", "h", "java", "go", "rs", "json", "xml", "md", "txt"}:
        return "CODE"
    if ext in {"zip", "rar", "7z", "tar", "gz"}:
        return "ZIP"
    return "OTHER"


def get_sort_key(path: str) -> str:
    if os.path.isdir(path):
        return f"00_DIR_{os.path.basename(path)}"
    _, ext = os.path.splitext(path)
    group = get_file_type_group(ext)
    return f"{group}_{ext.lower().lstrip('.')}_{os.path.basename(path)}"


class WorkspaceRepo:
    """Manages Sessions/*.txt and workspace_manager_config.ini (compatible with AHK format)."""

    def __init__(self, app_dir: str):
        self.app_dir = app_dir
        self.base_dir = resolve_data_dir(app_dir)
        os.makedirs(self.base_dir, exist_ok=True)
        self.session_dir = os.path.join(self.base_dir, "Sessions")
        self.autosave_file = os.path.join(self.session_dir, "AutoSave.txt")
        self.ini_file = os.path.join(self.base_dir, "workspace_manager_config.ini")
        self.notes_file = os.path.join(self.base_dir, "file_notes.json")
        self.file_notes: Dict[str, str] = {}
        os.makedirs(self.session_dir, exist_ok=True)

        self.config: Dict[str, object] = {
            "autoSaveInterval": 1,
            "restoreWpsCount": 3,
            "restoreEtCount": 3,
            "restoreWppCount": 3,
            "restorePdfCount": 3,
            "maxScanFiles": 40,
            "fontSize": 14,
            "lastWorkspace": "",
            "winW": 1180,
            "winH": 740,
            "sidebarWidth": 250,
            "pinnedWorkspaces": [],
            "workspaceOrder": [],
            "globalHotkey": default_global_hotkey(),
            "hideAfterLaunch": False,
            "minimizeOnClose": True,
            "themeMode": "system",
            "darkStartHour": 19,
            "darkEndHour": 7,
            "logLevel": "silent",
        }
        self.load_config()
        self.load_file_notes()

    @staticmethod
    def _note_key(path: str) -> str:
        clean = _clean_imported_path(path)
        return os.path.normcase(os.path.normpath(clean)) if clean else ""

    def load_file_notes(self) -> None:
        if not os.path.exists(self.notes_file):
            self.file_notes = {}
            return
        try:
            with open(self.notes_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.file_notes = {str(k): str(v).strip() for k, v in data.items() if str(k) and str(v).strip()}
        except Exception:
            self.file_notes = {}

    def save_file_notes(self) -> None:
        try:
            with open(self.notes_file, "w", encoding="utf-8") as f:
                json.dump(self.file_notes, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def get_note(self, path: str) -> str:
        key = self._note_key(path)
        return self.file_notes.get(key, "") if key else ""

    def set_notes(self, paths: List[str], note: str) -> None:
        clean = (note or "").strip()
        changed = False
        for p in paths:
            key = self._note_key(p)
            if not key:
                continue
            if clean:
                if self.file_notes.get(key) != clean:
                    self.file_notes[key] = clean
                    changed = True
            else:
                if key in self.file_notes:
                    del self.file_notes[key]
                    changed = True
        if changed:
            self.save_file_notes()

    def rename_note(self, old_path: str, new_path: str) -> None:
        old_key = self._note_key(old_path)
        new_key = self._note_key(new_path)
        if old_key and new_key and old_key in self.file_notes:
            val = self.file_notes.pop(old_key)
            self.file_notes[new_key] = val
            self.save_file_notes()

    def load_config(self) -> None:
        if not os.path.exists(self.ini_file):
            return
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read(self.ini_file, encoding="utf-8")
            if cp.has_section("Settings"):
                s = cp["Settings"]
                self.config["autoSaveInterval"] = s.getint("AutoSaveInterval", 1)
                self.config["restoreWpsCount"] = s.getint("RestoreWpsCount", 3)
                self.config["restoreEtCount"] = s.getint("RestoreEtCount", 3)
                self.config["restoreWppCount"] = s.getint("RestoreWppCount", 3)
                self.config["restorePdfCount"] = s.getint("RestorePdfCount", 3)
                self.config["maxScanFiles"] = s.getint("MaxScanFiles", 40)
                self.config["fontSize"] = s.getint("FontSize", 14)
                self.config["globalHotkey"] = s.get("GlobalHotkey", default_global_hotkey())
                self.config["hideAfterLaunch"] = s.getboolean("HideAfterLaunch", False)
                self.config["minimizeOnClose"] = s.getboolean("MinimizeOnClose", True)
                self.config["themeMode"] = s.get("ThemeMode", "system")
                self.config["darkStartHour"] = s.getint("DarkStartHour", 19)
                self.config["darkEndHour"] = s.getint("DarkEndHour", 7)
                self.config["logLevel"] = s.get("LogLevel", "silent").strip().lower() or "silent"
            if cp.has_section("State"):
                self.config["lastWorkspace"] = cp["State"].get("LastWorkspace", "")
                pinned_raw = cp["State"].get("PinnedWorkspaces", "")
                self.config["pinnedWorkspaces"] = [x for x in pinned_raw.split("|") if x]
                order_raw = cp["State"].get("WorkspaceOrder", "")
                self.config["workspaceOrder"] = [x for x in order_raw.split("|") if x]
            if cp.has_section("UI"):
                self.config["winW"] = cp["UI"].getint("w", 1180)
                self.config["winH"] = cp["UI"].getint("h", 740)
                self.config["sidebarWidth"] = cp["UI"].getint("sidebarWidth", 250)
        except Exception:
            pass

    def save_config(self) -> None:
        cp = configparser.ConfigParser(interpolation=None)
        cp["Settings"] = {
            "AutoSaveInterval": str(self.config["autoSaveInterval"]),
            "RestoreWpsCount": str(self.config["restoreWpsCount"]),
            "RestoreEtCount": str(self.config["restoreEtCount"]),
            "RestoreWppCount": str(self.config["restoreWppCount"]),
            "RestorePdfCount": str(self.config.get("restorePdfCount", 3)),
            "MaxScanFiles": str(self.config["maxScanFiles"]),
            "FontSize": str(self.config["fontSize"]),
            "GlobalHotkey": str(self.config.get("globalHotkey", default_global_hotkey())),
            "HideAfterLaunch": str(self.config.get("hideAfterLaunch", False)),
            "MinimizeOnClose": str(self.config.get("minimizeOnClose", True)),
            "ThemeMode": str(self.config.get("themeMode", "system")),
            "DarkStartHour": str(self.config.get("darkStartHour", 19)),
            "DarkEndHour": str(self.config.get("darkEndHour", 7)),
            "LogLevel": str(self.config.get("logLevel", "silent")),
        }
        cp["State"] = {
            "LastWorkspace": str(self.config["lastWorkspace"]),
            "PinnedWorkspaces": "|".join(self.config.get("pinnedWorkspaces", [])),
            "WorkspaceOrder": "|".join(self.config.get("workspaceOrder", [])),
        }
        cp["UI"] = {
            "w": str(self.config["winW"]),
            "h": str(self.config["winH"]),
            "sidebarWidth": str(self.config.get("sidebarWidth", 250)),
        }
        with open(self.ini_file, "w", encoding="utf-8") as f:
            cp.write(f)

    def is_pinned(self, name: str) -> bool:
        return name in self.config.get("pinnedWorkspaces", [])

    def toggle_pin(self, name: str) -> bool:
        pinned = list(self.config.get("pinnedWorkspaces", []))
        if name in pinned:
            pinned.remove(name)
            result = False
        else:
            pinned.append(name)
            result = True
        self.config["pinnedWorkspaces"] = pinned
        self.save_config()
        return result

    def rename_pinned(self, old_name: str, new_name: str) -> None:
        pinned = list(self.config.get("pinnedWorkspaces", []))
        if old_name in pinned:
            pinned = [new_name if x == old_name else x for x in pinned]
            self.config["pinnedWorkspaces"] = pinned
            self.save_config()

    def remove_pinned(self, name: str) -> None:
        pinned = list(self.config.get("pinnedWorkspaces", []))
        if name in pinned:
            pinned.remove(name)
            self.config["pinnedWorkspaces"] = pinned
            self.save_config()

    def set_workspace_order(self, names: List[str]) -> None:
        seen = set()
        cleaned = []
        for n in names:
            if n and n not in seen:
                seen.add(n)
                cleaned.append(n)
        self.config["workspaceOrder"] = cleaned
        self.save_config()

    def prepend_workspace_order(self, name: str) -> None:
        if not name:
            return
        order = [x for x in self.config.get("workspaceOrder", []) if x != name]
        order.insert(0, name)
        self.config["workspaceOrder"] = order
        self.save_config()

    def rename_workspace_order(self, old_name: str, new_name: str) -> None:
        order = list(self.config.get("workspaceOrder", []))
        if old_name in order:
            order = [new_name if x == old_name else x for x in order]
            self.config["workspaceOrder"] = order
            self.save_config()

    def remove_workspace_order(self, name: str) -> None:
        order = list(self.config.get("workspaceOrder", []))
        if name in order:
            order.remove(name)
            self.config["workspaceOrder"] = order
            self.save_config()

    def sort_workspaces_by_mtime(self) -> List[str]:
        """Sort all workspaces by mtime desc (pinned first) and persist as workspaceOrder."""
        pinned_set = set(self.config.get("pinnedWorkspaces", []))
        pinned_items = []
        normal_items = []
        for fn in os.listdir(self.session_dir):
            if fn.endswith(".txt") and fn != "AutoSave.txt":
                name = fn[:-4]
                mtime = os.path.getmtime(os.path.join(self.session_dir, fn))
                if name in pinned_set:
                    pinned_items.append((name, mtime))
                else:
                    normal_items.append((name, mtime))
        pinned_items.sort(key=lambda x: x[1], reverse=True)
        normal_items.sort(key=lambda x: x[1], reverse=True)
        ordered = [n for n, _ in pinned_items] + [n for n, _ in normal_items]
        self.set_workspace_order(ordered)
        return ordered

    def list_workspaces(self) -> List[Tuple[str, float, bool]]:
        """Return [(name, mtime, is_pinned)] with pinned first, preserving custom workspaceOrder (new items first by mtime)."""
        pinned_set = set(self.config.get("pinnedWorkspaces", []))
        order = list(self.config.get("workspaceOrder", []))
        order_idx = {n: i for i, n in enumerate(order)}
        pinned_items = []
        normal_items = []
        for fn in os.listdir(self.session_dir):
            if fn.endswith(".txt") and fn != "AutoSave.txt":
                name = fn[:-4]
                full = os.path.join(self.session_dir, fn)
                mtime = os.path.getmtime(full)
                if name in pinned_set:
                    pinned_items.append((name, mtime, True))
                else:
                    normal_items.append((name, mtime, False))

        def _sort_key(item):
            name, mtime, _ = item
            if name in order_idx:
                return (1, order_idx[name], 0.0)
            return (0, 0, -mtime)

        pinned_items.sort(key=_sort_key)
        normal_items.sort(key=_sort_key)
        return pinned_items + normal_items

    def ws_path(self, name: str) -> str:
        return os.path.join(self.session_dir, f"{name}.txt")

    def load_file_list(self, file_path: str) -> List[str]:
        fs_path = _win_fs_path(file_path)
        if not os.path.exists(fs_path):
            return []
        with open(fs_path, "rb") as f:
            raw = f.read()
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = raw.decode("utf-16", errors="replace")
        else:
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                try:
                    text = raw.decode("gb18030")
                except UnicodeDecodeError:
                    text = raw.decode("utf-8", errors="replace")
        result = []
        for line in text.splitlines():
            clean = _clean_imported_path(line)
            if clean:
                result.append(clean)
        return result

    def save_file_list(self, file_path: str, paths: List[str]) -> None:
        with open(file_path, "w", encoding="utf-8") as f:
            for p in paths:
                f.write(p + "\n")

    def build_ordered_restore_list(self, paths: List[str]) -> Tuple[List[str], Dict[str, int]]:
        """Port of RestoreAutoSavedSessionWithLimits: Word -> Excel -> PPT -> PDF -> Other."""
        limits = {
            "DOC": int(self.config["restoreWpsCount"]),
            "XLS": int(self.config["restoreEtCount"]),
            "PPT": int(self.config["restoreWppCount"]),
            "PDF": int(self.config.get("restorePdfCount", 3)),
            "OTHER": 5,
        }
        buckets: Dict[str, List[str]] = {"DOC": [], "XLS": [], "PPT": [], "PDF": [], "OTHER": []}

        for p in paths:
            if not os.path.exists(p):
                continue
            _, ext = os.path.splitext(p)
            grp = get_file_type_group(ext)
            key = grp if grp in ("DOC", "XLS", "PPT", "PDF") else "OTHER"
            if len(buckets[key]) < limits[key]:
                buckets[key].append(p)

        ordered = buckets["DOC"] + buckets["XLS"] + buckets["PPT"] + buckets["PDF"] + buckets["OTHER"]
        counts = {k: len(v) for k, v in buckets.items()}
        return ordered, counts


def resolve_effective_theme(
    mode: str,
    dark_start: int = 19,
    dark_end: int = 7,
    system_is_dark_fn=None,
    now_hour: int = None,
) -> str:
    """Resolve 'light' or 'dark' from themeMode ('system', 'schedule', 'light', 'dark')."""
    m = (mode or "system").strip().lower()
    if m == "dark":
        return "dark"
    if m == "light":
        return "light"
    if m == "schedule":
        hr = datetime.now().hour if now_hour is None else int(now_hour) % 24
        s = int(dark_start) % 24
        e = int(dark_end) % 24
        if s > e:
            return "dark" if (hr >= s or hr < e) else "light"
        if s < e:
            return "dark" if (s <= hr < e) else "light"
        return "light"
    if system_is_dark_fn is not None:
        return "dark" if system_is_dark_fn() else "light"
    return "light"


_PREVIEW_TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".py", ".js", ".ts", ".jsx", ".tsx", ".json",
    ".yaml", ".yml", ".toml", ".ini", ".conf", ".cfg", ".log", ".csv", ".tsv",
    ".html", ".htm", ".xml", ".css", ".scss", ".sql", ".sh", ".bash", ".zsh",
    ".bat", ".ps1", ".cmd", ".c", ".cpp", ".h", ".hpp", ".java", ".go", ".rs",
    ".vue", ".env", ".gitignore", ".spec",
}
_PREVIEW_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".ico", ".svg"}


def _decode_text_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def extract_quick_preview(path: str, max_chars: int = 16000) -> Tuple[str, str]:
    """Extract zero-dependency lightweight preview (kind, content) for Windows/Linux Quick Look."""
    fs_path = _win_fs_path(path)
    if not fs_path or not os.path.exists(fs_path):
        return "missing", f"文件或目录不存在：\n{path}"

    if os.path.isdir(fs_path):
        try:
            entries = sorted(
                os.listdir(fs_path),
                key=lambda n: (not os.path.isdir(os.path.join(fs_path, n)), n.lower()),
            )
            lines = []
            for name in entries[:60]:
                full = os.path.join(fs_path, name)
                prefix = "[目录] " if os.path.isdir(full) else "       "
                lines.append(f"{prefix}{name}")
            if len(entries) > 60:
                lines.append(f"\n... 另有 {len(entries) - 60} 项未展开")
            return "dir", "\n".join(lines) if lines else "(空目录)"
        except Exception as e:
            return "dir", f"无法读取目录内容：{e}"

    ext = os.path.splitext(fs_path)[1].lower()
    if ext in _PREVIEW_IMAGE_EXTS:
        return "image", path

    if ext in _PREVIEW_TEXT_EXTS:
        try:
            with open(fs_path, "rb") as f:
                raw = f.read(65536)
            txt = _decode_text_bytes(raw)
            if len(txt) > max_chars:
                txt = txt[:max_chars] + "\n\n... (内容过长，仅展示前段预览)"
            return "text", txt or "(空文件)"
        except Exception as e:
            return "text", f"读取失败：{e}"

    if ext == ".docx":
        import zipfile
        import xml.etree.ElementTree as ET
        try:
            with zipfile.ZipFile(fs_path, "r") as zf:
                if "word/document.xml" in zf.namelist():
                    root = ET.fromstring(zf.read("word/document.xml"))
                    paras = []
                    for p in root.iter():
                        if p.tag.endswith("}p"):
                            texts = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
                            if texts:
                                paras.append("".join(texts))
                            if sum(len(x) for x in paras) >= max_chars:
                                break
                    out = "\n".join(paras)
                    return "docx", (out[:max_chars] if out else "(Word 文档无纯文本内容)")
        except Exception:
            pass

    if ext == ".xlsx":
        import zipfile
        import xml.etree.ElementTree as ET
        try:
            with zipfile.ZipFile(fs_path, "r") as zf:
                shared = []
                if "xl/sharedStrings.xml" in zf.namelist():
                    sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                    for si in sroot.iter():
                        if si.tag.endswith("}si"):
                            shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))
                sheets = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
                if sheets:
                    wroot = ET.fromstring(zf.read(sheets[0]))
                    rows_out = []
                    for row_el in wroot.iter():
                        if row_el.tag.endswith("}row"):
                            cells = []
                            for c_el in row_el:
                                if not c_el.tag.endswith("}c"):
                                    continue
                                ctype = c_el.attrib.get("t", "")
                                val = ""
                                for child in c_el:
                                    if child.tag.endswith("}v") and child.text is not None:
                                        val = child.text
                                    elif child.tag.endswith("}is"):
                                        val = "".join(t.text or "" for t in child.iter() if t.tag.endswith("}t"))
                                if ctype == "s" and val.isdigit() and int(val) < len(shared):
                                    val = shared[int(val)]
                                if val:
                                    cells.append(val)
                            if cells:
                                rows_out.append("  |  ".join(cells[:12]))
                            if len(rows_out) >= 120:
                                break
                    out = "\n".join(rows_out)
                    return "xlsx", (out[:max_chars] if out else "(Excel 表格为空)")
        except Exception:
            pass

    if ext == ".pdf":
        import shutil
        import subprocess
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            try:
                kwargs = {"capture_output": True, "timeout": 2}
                if sys.platform == "win32":
                    kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                res = subprocess.run([pdftotext, "-f", "1", "-l", "3", fs_path, "-"], **kwargs)
                if res.returncode == 0 and res.stdout:
                    txt = _decode_text_bytes(res.stdout).strip()
                    if txt:
                        if len(txt) > max_chars:
                            txt = txt[:max_chars] + "\n\n... (仅展示前 3 页纯文本)"
                        return "pdf", txt
            except Exception:
                pass

    try:
        st = os.stat(fs_path)
        size_s = format_size(st.st_size)
        mtime_s = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        size_s, mtime_s = "-", "-"
    return "binary", (
        f"文件名：{os.path.basename(path)}\n"
        f"类型：{ext or '未知'}\n"
        f"大小：{size_s}\n"
        f"修改时间：{mtime_s}\n"
        f"路径：{path}\n\n"
        "该格式暂不支持纯文本速览，按 Enter 可直接使用系统默认程序打开。"
    )
