import os
import sys
import json
import time
import subprocess
from typing import List, Dict

from PyQt5.QtCore import Qt, QUrl, QTimer, QMimeData, QFileInfo, QRectF, QPointF, QPoint, QModelIndex, QItemSelectionModel, QSize, QEvent, pyqtSignal
from PyQt5.QtGui import QKeySequence, QColor, QIcon, QPixmap, QPainter, QLinearGradient, QBrush, QPen, QDrag, QFont, QCursor
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QStackedWidget,
    QSplitter,
    QListWidget,
    QListWidgetItem,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QPushButton,
    QLineEdit,
    QLabel,
    QFileDialog,
    QMessageBox,
    QInputDialog,
    QMenu,
    QSystemTrayIcon,
    QShortcut,
    QFileIconProvider,
    QDialog,
    QFormLayout,
    QSpinBox,
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialogButtonBox,
    QTextBrowser,
    QFrame,
    QButtonGroup,
    QAction,
    QStyle,
    QProxyStyle,
    QStyleOptionButton,
)

from core import (
    WorkspaceRepo,
    FileEntry,
    APP_VERSION,
    CHANGELOG_ENTRIES,
    resolve_effective_theme,
    default_global_hotkey,
    configure_logging,
    _win_fs_path,
)
from styles import build_stylesheet, get_theme_tokens
from hotkey_manager import GlobalHotkeyManager, check_hotkey_conflict
from icons import make_icon, make_file_type_icon
from ui.widgets import (
    NumericTableItem,
    FileNameNoteDelegate,
    AlignedCellDelegate,
    _MIME_WS_ROWS,
    _is_copy_drag,
    FilterLineEdit,
    DropFileTable,
    WorkspaceListWidget,
    EmptyDropZone,
    HotkeyRecorderEdit,
    CleanComboBox,
    CleanCheckBox,
    NumericStepper,
)
from ui.dialogs import (
    _center_dialog_on_parent,
    SettingsDialog,
    QuickPreviewDialog,
    show_help_dialog as _show_help_dialog,
    show_changelog_dialog as _show_changelog_dialog,
)
import platform_bridge as pb


class WorkspaceManagerWindow(QMainWindow):
    def __init__(self, base_dir: str):
        super().__init__()
        self.repo = WorkspaceRepo(base_dir)
        self.logger = configure_logging(self.repo.base_dir, str(self.repo.config.get("logLevel", "silent")))
        self.logger.info("Starting WorkspaceManager Pro v%s (data_dir=%s)", APP_VERSION, self.repo.base_dir)
        self.icon_provider = QFileIconProvider()
        self.current_ws_name: str = ""
        self.current_ws_files: List[FileEntry] = []
        self.all_recent_files: List[FileEntry] = []
        self.filtered_recent_files: List[FileEntry] = []
        self._force_quit: bool = False
        self._tray_notified: bool = False
        self._ws_undo_stack: List[Tuple[str, List[str]]] = []
        self._ql_proc = None
        self._ql_path: str = ""

        self.setWindowTitle("工作区管理器 Pro")
        self.resize(int(self.repo.config["winW"]), int(self.repo.config["winH"]))
        self._resize_save_timer = QTimer(self)
        self._resize_save_timer.setSingleShot(True)
        self._resize_save_timer.timeout.connect(self._save_window_size)

        self._seed_demo_if_empty()
        self._init_ui()
        self._init_shortcuts()
        self._init_tray()
        self._apply_theme()
        self._load_initial_state()
        self._update_window_title()
        if QApplication.instance() is not None:
            QApplication.instance().installEventFilter(self)

        self.hotkey_mgr = GlobalHotkeyManager(self)
        self.hotkey_mgr.triggered.connect(self.toggle_main_window)
        self._register_global_hotkey()

        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self._on_auto_refresh_tick)
        self.autosave_timer.start(int(self.repo.config["autoSaveInterval"]) * 60 * 1000)

        self._theme_timer = QTimer(self)
        self._theme_timer.timeout.connect(self._check_auto_theme_switch)
        self._theme_timer.start(15000)

    def _schedule_once(self, ms: int, fn):
        t = QTimer(self)
        t.setSingleShot(True)
        t.timeout.connect(fn)
        t.timeout.connect(t.deleteLater)
        t.start(ms)
        return t

    def _current_theme(self) -> str:
        return resolve_effective_theme(
            str(self.repo.config.get("themeMode", "system")),
            int(self.repo.config.get("darkStartHour", 19)),
            int(self.repo.config.get("darkEndHour", 7)),
            system_is_dark_fn=pb.is_system_dark_mode,
        )

    def _check_auto_theme_switch(self):
        desired = self._current_theme()
        if desired != getattr(self, "_applied_theme", "light"):
            self._apply_theme()

    def _apply_theme(self):
        fsize = int(self.repo.config.get("fontSize", 14))
        if fsize < 12 or fsize > 20:
            fsize = 14
        theme = self._current_theme()
        self._applied_theme = theme
        t = get_theme_tokens(theme)
        QApplication.instance().setStyleSheet(build_stylesheet(fsize, theme))
        row_h = max(36, fsize * 2 + 10)
        if hasattr(self, "ws_table"):
            self.ws_table.verticalHeader().setDefaultSectionSize(row_h)
            self._refresh_ws_view()
        if hasattr(self, "hist_table"):
            self.hist_table.verticalHeader().setDefaultSectionSize(row_h)
            if self.all_recent_files:
                self.filter_history()
        if hasattr(self, "ws_list"):
            self.ws_list.set_theme(self._applied_theme)
        for tbl_name in ("ws_table", "hist_table"):
            tbl = getattr(self, tbl_name, None)
            if tbl is not None:
                d = tbl.itemDelegateForColumn(1)
                if isinstance(d, FileNameNoteDelegate):
                    d.theme = self._applied_theme
        if hasattr(self, "btn_help"):
            self.btn_help.setIcon(make_icon("help", t["icon"], 15))
        if hasattr(self, "btn_settings"):
            self.btn_settings.setIcon(make_icon("settings", t["icon"], 15))
        if hasattr(self, "btn_toggle_sidebar"):
            self.btn_toggle_sidebar.setIcon(self._build_sidebar_icon())
        if hasattr(self, "sort_preview_bar"):
            self.sort_preview_bar.setStyleSheet(
                f"QFrame {{ background-color: {t['sort_bar_bg']}; border: 1px solid {t['sort_bar_border']}; border-radius: 8px; }}"
            )
            self.sort_preview_label.setStyleSheet(
                f"border: none; background: transparent; color: {t['sort_bar_text']}; font-weight: 500;"
            )
            self.btn_save_sort.setStyleSheet(
                f"QPushButton {{ background-color: {t['accent']}; color: #FFFFFF; border: none; border-radius: 5px; padding: 0 10px; font-weight: 600; }}"
                f"QPushButton:hover {{ background-color: {t['accent_hover']}; }}"
            )
            self.btn_restore_sort.setStyleSheet(
                f"QPushButton {{ background-color: {t['bg_card']}; color: {t['text']}; border: 1px solid {t['border']}; border-radius: 5px; padding: 0 10px; }}"
                f"QPushButton:hover {{ background-color: {t['bg_hover']}; }}"
            )
        self.refresh_tray_menu()

    def _seed_demo_if_empty(self):
        if not self.repo.list_workspaces():
            self.repo.save_file_list(self.repo.ws_path("示例工作区"), [])

    def _init_ui(self):
        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.setCentralWidget(root)

        # ---------------- Top Navigation Bar ----------------
        nav_bar = QFrame()
        nav_bar.setObjectName("TopNavBar")
        nav_bar.setFixedHeight(44)
        nav_layout = QHBoxLayout(nav_bar)
        nav_layout.setContentsMargins(14, 0, 14, 0)
        nav_layout.setSpacing(6)

        self.btn_toggle_sidebar = QPushButton()
        self.btn_toggle_sidebar.setObjectName("IconBtn")
        self.btn_toggle_sidebar.setIcon(self._build_sidebar_icon())
        self.btn_toggle_sidebar.setToolTip(f"收起/展开侧边栏 ({pb.fmt_shortcut('Ctrl+B')})")
        self.btn_toggle_sidebar.clicked.connect(self.toggle_sidebar)

        nav_div = QFrame()
        nav_div.setObjectName("TopNavDivider")
        nav_div.setFrameShape(QFrame.NoFrame)

        self.nav_group = QButtonGroup(self)
        self.btn_nav_ws = QPushButton("工作区管理")
        self.btn_nav_ws.setObjectName("SegBtn")
        self.btn_nav_ws.setCheckable(True)
        self.btn_nav_ws.setChecked(True)

        self.btn_nav_hist = QPushButton("最近历史")
        self.btn_nav_hist.setObjectName("SegBtn")
        self.btn_nav_hist.setCheckable(True)

        self.nav_group.addButton(self.btn_nav_ws, 0)
        self.nav_group.addButton(self.btn_nav_hist, 1)
        self.nav_group.buttonClicked[int].connect(self.switch_page)

        self.btn_help = QPushButton(" 帮助")
        self.btn_help.setObjectName("GhostBtn")
        self.btn_help.setIcon(make_icon("help", "#4B5563", 15))
        self.btn_help.setIconSize(QSize(15, 15))
        self.btn_help.setToolTip(f"查看快捷键与使用说明 ({pb.fmt_shortcut('F1')})")
        self.btn_help.clicked.connect(self.show_help_dialog)

        self.btn_settings = QPushButton(" 设置")
        self.btn_settings.setObjectName("GhostBtn")
        self.btn_settings.setIcon(make_icon("settings", "#4B5563", 15))
        self.btn_settings.setIconSize(QSize(15, 15))
        self.btn_settings.setToolTip(f"打开设置选项 ({pb.fmt_shortcut('Ctrl+,')})")
        self.btn_settings.clicked.connect(self.show_settings_dialog)

        nav_layout.addWidget(self.btn_toggle_sidebar)
        nav_layout.addSpacing(4)
        nav_layout.addWidget(nav_div)
        nav_layout.addSpacing(4)
        nav_layout.addWidget(self.btn_nav_ws)
        nav_layout.addWidget(self.btn_nav_hist)
        nav_layout.addStretch()
        nav_layout.addWidget(self.btn_help)
        nav_layout.addWidget(self.btn_settings)
        root_layout.addWidget(nav_bar)

        # ---------------- Main Split Container (Sidebar + Pages) ----------------
        self._ws_sidebar_visible = True
        self._hist_sidebar_visible = False

        content_wrap = QWidget()
        content_layout = QVBoxLayout(content_wrap)
        content_layout.setContentsMargins(14, 10, 14, 12)
        root_layout.addWidget(content_wrap, 1)

        self.splitter = QSplitter(Qt.Horizontal)
        content_layout.addWidget(self.splitter)

        self.pages = QStackedWidget()

        # Left Sidebar Card
        self.left_card = QFrame()
        self.left_card.setObjectName("CardPanel")
        left_layout = QVBoxLayout(self.left_card)
        left_layout.setContentsMargins(12, 12, 12, 12)
        left_layout.setSpacing(8)

        left_header = QLabel("工作区列表")
        left_header.setObjectName("SectionLabel")
        left_layout.addWidget(left_header)

        self.ws_list = WorkspaceListWidget(
            on_drop_to_ws=self.handle_drop_to_workspace,
            on_enter_key=self.launch_selected_workspaces,
            on_paste_files=self.paste_files_to_workspace,
            on_reorder_ws=self.on_reorder_workspaces,
        )
        self.ws_list.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.ws_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.ws_list.itemSelectionChanged.connect(self.on_ws_selected)
        self.ws_list.itemDoubleClicked.connect(lambda _: self.launch_selected_workspaces())
        self.ws_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.ws_list.customContextMenuRequested.connect(self.show_ws_list_context_menu)
        left_layout.addWidget(self.ws_list)

        new_ws_row = QHBoxLayout()
        new_ws_row.setSpacing(6)
        self.ws_name_edit = QLineEdit()
        self.ws_name_edit.setFixedHeight(34)
        self.ws_name_edit.setPlaceholderText("新工作区名称...")
        self.ws_name_edit.returnPressed.connect(self.create_workspace)
        self.btn_new_ws = QPushButton("新建")
        self.btn_new_ws.setFixedHeight(34)
        self.btn_new_ws.clicked.connect(self.create_workspace)
        new_ws_row.addWidget(self.ws_name_edit, alignment=Qt.AlignVCenter)
        new_ws_row.addWidget(self.btn_new_ws, alignment=Qt.AlignVCenter)
        left_layout.addLayout(new_ws_row)

        # Right Workspace Content Card
        right_card = QFrame()
        right_card.setObjectName("CardPanel")
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(14, 12, 14, 12)
        right_layout.setSpacing(10)

        top_bar = QHBoxLayout()
        self.ws_title_label = QLabel("未选择工作区")
        self.ws_title_label.setStyleSheet("font-weight: 600; font-size: 14px;")

        self.ws_count_badge = QLabel("0 项")
        self.ws_count_badge.setObjectName("BadgeLabel")

        self.ws_missing_badge = QPushButton("")
        self.ws_missing_badge.setObjectName("WarnBadgeBtn")
        self.ws_missing_badge.setToolTip("点击修复或清理缺失的文件记录")
        self.ws_missing_badge.setVisible(False)
        self.ws_missing_badge.clicked.connect(self.handle_missing_badge_click)

        self.ws_filter_edit = FilterLineEdit(
            on_down=lambda: self._focus_table_first_row(self.ws_table),
            on_enter=lambda: self._open_first_or_selected(self.ws_table, self.open_selected_ws_files),
            on_escape=lambda cleared: self.ws_table.setFocus() if cleared else self._hide_to_background(),
        )
        self.ws_filter_edit.setObjectName("InlineFilter")
        self.ws_filter_edit.setClearButtonEnabled(True)
        self.ws_filter_edit.setFixedWidth(260)
        self.ws_filter_edit.setPlaceholderText("过滤文件名（全拼 / 首字母）...")
        self.ws_filter_edit.setToolTip("支持全拼、首字母、空格(与)、|(或)、!(排除)、ext:扩展名；含 / 或 path: 按完整路径过滤")
        self.ws_filter_edit.textChanged.connect(self._refresh_ws_view)

        top_bar.addWidget(self.ws_title_label)
        top_bar.addWidget(self.ws_count_badge)
        top_bar.addWidget(self.ws_missing_badge)
        top_bar.addStretch()
        top_bar.addWidget(self.ws_filter_edit)
        right_layout.addLayout(top_bar)

        # Inline sort preview bar (shown when user clicks a column header in ws_table)
        self.sort_preview_bar = QFrame()
        self.sort_preview_bar.setVisible(False)
        self.sort_preview_bar.setStyleSheet(
            "QFrame { background-color: #EFF6FF; border: 1px solid #BFDBFE; border-radius: 8px; }"
        )
        sp_layout = QHBoxLayout(self.sort_preview_bar)
        sp_layout.setContentsMargins(12, 6, 10, 6)
        sp_layout.setSpacing(8)
        self.sort_preview_label = QLabel("当前为预览排序（未改变原手工顺序）")
        self.sort_preview_label.setStyleSheet("border: none; background: transparent; color: #1E40AF; font-weight: 500;")
        self.btn_save_sort = QPushButton("保存此排序")
        self.btn_save_sort.setFixedHeight(26)
        self.btn_save_sort.setStyleSheet(
            "QPushButton { background-color: #2563EB; color: #FFFFFF; border: none; border-radius: 5px; padding: 0 10px; font-weight: 600; }"
            "QPushButton:hover { background-color: #1D4ED8; }"
        )
        self.btn_save_sort.clicked.connect(self.save_preview_sort_order)
        self.btn_restore_sort = QPushButton("恢复原顺序")
        self.btn_restore_sort.setFixedHeight(26)
        self.btn_restore_sort.setStyleSheet(
            "QPushButton { background-color: #FFFFFF; color: #374151; border: 1px solid #D1D5DB; border-radius: 5px; padding: 0 10px; }"
            "QPushButton:hover { background-color: #F9FAFB; }"
        )
        self.btn_restore_sort.clicked.connect(self.restore_manual_sort_order)
        sp_layout.addWidget(self.sort_preview_label)
        sp_layout.addStretch()
        sp_layout.addWidget(self.btn_save_sort)
        sp_layout.addWidget(self.btn_restore_sort)
        right_layout.addWidget(self.sort_preview_bar)

        # Stacked table / empty state
        self.ws_content_stack = QStackedWidget()
        self.ws_table = DropFileTable(
            on_drop_paths=self.add_paths_to_current_ws,
            on_reorder_rows=self.reorder_ws_rows,
            on_delete_key=self.remove_selected_ws_files,
            on_enter_key=self.open_selected_ws_files,
            on_type_to_filter=lambda ch: self._start_type_to_filter(self.ws_filter_edit, ch),
            on_copy_files=self.copy_selected_file_objects,
            on_copy_paths=self.copy_selected_paths,
            on_paste_files=self.paste_files_to_workspace,
            on_reveal_files=self.open_selected_folders,
            on_preview_key=lambda: self.preview_selected_file(self.ws_table),
        )
        self._setup_file_table(self.ws_table)
        self.ws_table.horizontalHeader().sectionClicked.connect(self._on_ws_header_sorted)
        self.ws_table.itemDoubleClicked.connect(lambda _: self.open_selected_ws_files())
        self.ws_table.customContextMenuRequested.connect(self.show_ws_table_context_menu)
        self.ws_table.itemSelectionChanged.connect(lambda: self._update_selection_status(self.ws_table))

        self.empty_zone = EmptyDropZone(
            on_drop_paths=self.add_paths_to_current_ws,
            on_browse=self.browse_and_add_files,
        )
        self.ws_content_stack.addWidget(self.ws_table)
        self.ws_content_stack.addWidget(self.empty_zone)
        right_layout.addWidget(self.ws_content_stack)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_add = QPushButton("+ 添加文件")
        self.btn_add.setFixedHeight(34)
        self.btn_add.setToolTip(f"添加文件到当前工作区 ({pb.fmt_shortcut('Ctrl+O')} / Insert)")
        self.btn_add.clicked.connect(self.browse_and_add_files)

        self.btn_remove = QPushButton("移除")
        self.btn_remove.setFixedHeight(34)
        self.btn_remove.setObjectName("DangerBtn")
        self.btn_remove.setToolTip(f"从工作区移除记录，不会删除磁盘文件 ({pb.fmt_shortcut('Delete')})")
        self.btn_remove.clicked.connect(self.remove_selected_ws_files)

        self.btn_up = QPushButton("↑ 上移")
        self.btn_up.setFixedHeight(34)
        self.btn_up.setToolTip(f"上移选中文件 ({pb.fmt_shortcut('Alt+Up')})")
        self.btn_up.clicked.connect(lambda: self.move_ws_rows(up=True))

        self.btn_down = QPushButton("↓ 下移")
        self.btn_down.setFixedHeight(34)
        self.btn_down.setToolTip(f"下移选中文件 ({pb.fmt_shortcut('Alt+Down')})")
        self.btn_down.clicked.connect(lambda: self.move_ws_rows(up=False))

        self.btn_launch = QPushButton("▶ 启动工作区")
        self.btn_launch.setFixedHeight(34)
        self.btn_launch.setObjectName("PrimaryBtn")
        self.btn_launch.setToolTip(f"批量打开当前工作区文件，支持断链智能修复 ({pb.fmt_shortcut('Return')})")
        self.btn_launch.clicked.connect(self.launch_selected_workspaces)

        btn_row.addWidget(self.btn_add, alignment=Qt.AlignVCenter)
        btn_row.addWidget(self.btn_remove, alignment=Qt.AlignVCenter)
        btn_row.addWidget(self.btn_up, alignment=Qt.AlignVCenter)
        btn_row.addWidget(self.btn_down, alignment=Qt.AlignVCenter)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_launch, alignment=Qt.AlignVCenter)
        right_layout.addLayout(btn_row)

        # Page 0: 工作区管理 (right_card)
        self.pages.addWidget(right_card)

        # Page 1: 最近历史 (hist_card)
        hist_card = QFrame()
        hist_card.setObjectName("CardPanel")
        hist_layout = QVBoxLayout(hist_card)
        hist_layout.setContentsMargins(14, 12, 14, 12)
        hist_layout.setSpacing(10)

        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.search_edit = FilterLineEdit(
            on_down=lambda: self._focus_table_first_row(self.hist_table),
            on_enter=lambda: self._open_first_or_selected(self.hist_table, self.restore_selected_history),
            on_escape=lambda cleared: self.hist_table.setFocus() if cleared else self._hide_to_background(),
        )
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setPlaceholderText(
            f"搜索文件名、全拼/首字母（空格=与  |=或  !=排除  /=查路径，{pb.fmt_shortcut('Ctrl+F')}）..."
        )
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.timeout.connect(self.filter_history)
        self.search_edit.textChanged.connect(lambda: self.search_timer.start(150))

        self.hist_count_badge = QLabel("0 项")
        self.hist_count_badge.setObjectName("BadgeLabel")

        self.btn_refresh_hist = QPushButton("刷新列表")
        self.btn_refresh_hist.setToolTip("重新扫描最近文件 (F5)")
        self.btn_refresh_hist.clicked.connect(self.refresh_history_tab)

        self.btn_restore_sess = QPushButton("⚡ 恢复会话")
        self.btn_restore_sess.setToolTip(f"按分类限流顺序恢复最近文档 ({pb.fmt_shortcut('Ctrl+R')})")
        self.btn_restore_sess.clicked.connect(self.restore_autosaved_session)

        search_row.addWidget(self.search_edit)
        search_row.addWidget(self.hist_count_badge)
        search_row.addWidget(self.btn_refresh_hist)
        search_row.addWidget(self.btn_restore_sess)
        hist_layout.addLayout(search_row)

        self.hist_table = DropFileTable(
            on_enter_key=self.restore_selected_history,
            on_type_to_filter=lambda ch: self._start_type_to_filter(self.search_edit, ch),
            on_copy_files=self.copy_selected_file_objects,
            on_copy_paths=self.copy_selected_paths,
            on_reveal_files=self.open_selected_folders,
            on_preview_key=lambda: self.preview_selected_file(self.hist_table),
            copy_only_drag=True,
            accept_drops=False,
            on_drag_state=self._on_hist_drag_state,
        )
        self._setup_file_table(self.hist_table)
        self.hist_table.itemDoubleClicked.connect(lambda _: self.restore_selected_history())
        self.hist_table.customContextMenuRequested.connect(self.show_hist_context_menu)
        self.hist_table.itemSelectionChanged.connect(lambda: self._update_selection_status(self.hist_table))
        hist_layout.addWidget(self.hist_table)

        t2_bottom = QHBoxLayout()
        t2_bottom.setSpacing(8)
        self.btn_restore_sel = QPushButton("打开选中文件")
        self.btn_restore_sel.setObjectName("PrimaryBtn")
        self.btn_restore_sel.clicked.connect(self.restore_selected_history)
        self.btn_add_to_ws = QPushButton("+ 添加到当前工作区")
        self.btn_add_to_ws.clicked.connect(self.add_history_to_current_ws)
        t2_bottom.addWidget(self.btn_restore_sel)
        t2_bottom.addWidget(self.btn_add_to_ws)
        t2_bottom.addStretch()
        hist_layout.addLayout(t2_bottom)

        self.pages.addWidget(hist_card)

        self.splitter.addWidget(self.left_card)
        self.splitter.addWidget(self.pages)
        sw = max(160, min(600, int(self.repo.config.get("sidebarWidth", 250))))
        self.splitter.setSizes([sw, max(400, self.width() - sw)])
        self.splitter.splitterMoved.connect(lambda _pos, _idx: self._resize_save_timer.start(400))

        if pb.is_macos():
            mb = self.menuBar()
            app_menu = mb.addMenu("应用")
            quit_act = QAction("退出 工作区管理器 Pro", self)
            quit_act.setMenuRole(QAction.QuitRole)
            quit_act.setShortcut(QKeySequence.Quit)
            quit_act.triggered.connect(self.quit_app)
            app_menu.addAction(quit_act)

        self.statusBar().showMessage(
            f"就绪 ({pb.get_os_display_name()}) | 按 {pb.fmt_shortcut('F1')} 查看帮助 | "
            f"支持拖拽文件或 {pb.fmt_shortcut('Ctrl+V')} 粘贴路径"
        )

    def switch_page(self, index: int):
        self.pages.setCurrentIndex(index)
        self.btn_toggle_sidebar.setEnabled(True)
        if index == 0:
            self.btn_nav_ws.setChecked(True)
            self.left_card.setVisible(self._ws_sidebar_visible)
            self._schedule_once(0, lambda: self._auto_fit_columns(self.ws_table))
        else:
            self.btn_nav_hist.setChecked(True)
            self.left_card.setVisible(self._hist_sidebar_visible)
            self._schedule_once(0, lambda: self._auto_fit_columns(self.hist_table))
        self._update_window_title()

    def _update_window_title(self):
        if pb.is_macos():
            if self.pages.currentIndex() == 0:
                self.setWindowTitle(self.current_ws_name or "工作区管理")
            else:
                self.setWindowTitle("最近历史")
        else:
            self.setWindowTitle("工作区管理器 Pro")

    def _setup_file_table(self, table: QTableWidget):
        table.setColumnCount(5)
        table.setHorizontalHeaderLabels(["类型", "文件名", "大小", "修改时间", "路径"])
        header_aligns = (
            Qt.AlignCenter,
            Qt.AlignLeft | Qt.AlignVCenter,
            Qt.AlignRight | Qt.AlignVCenter,
            Qt.AlignCenter,
            Qt.AlignLeft | Qt.AlignVCenter,
        )
        for col_idx, align in enumerate(header_aligns):
            h_item = table.horizontalHeaderItem(col_idx)
            if h_item is not None:
                h_item.setTextAlignment(align)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSortingEnabled(True)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.setTextElideMode(Qt.ElideMiddle)
        table.setIconSize(QSize(18, 18))
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(36)
        table.setContextMenuPolicy(Qt.CustomContextMenu)

        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        table.setColumnWidth(0, 48)
        header.setSectionResizeMode(1, QHeaderView.Interactive)
        header.setSectionResizeMode(2, QHeaderView.Interactive)
        header.setSectionResizeMode(3, QHeaderView.Interactive)
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        header.setStretchLastSection(True)
        table.setItemDelegateForColumn(1, FileNameNoteDelegate(table))
        cell_delegate = AlignedCellDelegate(table)
        table.setItemDelegateForColumn(2, cell_delegate)
        table.setItemDelegateForColumn(3, cell_delegate)
        table.setItemDelegateForColumn(4, cell_delegate)

    def _init_shortcuts(self):
        QShortcut(QKeySequence("Ctrl+F"), self, self.focus_search)
        QShortcut(QKeySequence("Ctrl+O"), self, self.browse_and_add_files)
        QShortcut(QKeySequence("Insert"), self, self.browse_and_add_files)
        QShortcut(QKeySequence("Ctrl+S"), self, self.handle_ctrl_s)
        QShortcut(QKeySequence("Ctrl+R"), self, self.restore_autosaved_session)
        QShortcut(QKeySequence("Ctrl+,"), self, self.show_settings_dialog)
        QShortcut(QKeySequence("Ctrl+B"), self, self.toggle_sidebar)
        QShortcut(QKeySequence("Ctrl+L"), self, lambda: (self.switch_page(0), self.ws_table.setFocus()))
        QShortcut(QKeySequence("Ctrl+1"), self, lambda: self.switch_page(0))
        QShortcut(QKeySequence("Ctrl+2"), self, lambda: self.switch_page(1))
        QShortcut(QKeySequence("Ctrl+Tab"), self, lambda: self.switch_page(1 - self.pages.currentIndex()))
        QShortcut(QKeySequence("Ctrl+Shift+Tab"), self, lambda: self.switch_page(1 - self.pages.currentIndex()))
        if pb.is_macos():
            QShortcut(QKeySequence("Meta+Tab"), self, lambda: self.switch_page(1 - self.pages.currentIndex()))
            QShortcut(QKeySequence("Meta+Shift+Tab"), self, lambda: self.switch_page(1 - self.pages.currentIndex()))
        QShortcut(QKeySequence("Alt+Up"), self, lambda: self.move_ws_rows(up=True))
        QShortcut(QKeySequence("Alt+Down"), self, lambda: self.move_ws_rows(up=False))
        QShortcut(QKeySequence("Ctrl+Q"), self, self.quit_app)
        QShortcut(QKeySequence("Escape"), self, self.handle_escape_key)
        QShortcut(QKeySequence("Ctrl+V"), self.empty_zone, self.paste_files_to_workspace, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+Z"), self.ws_table, self.undo_last_ws_action, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+Z"), self.ws_list, self.undo_last_ws_action, context=Qt.WidgetWithChildrenShortcut)

    def _register_global_hotkey(self):
        hk = str(self.repo.config.get("globalHotkey", default_global_hotkey()))
        ok, msg = self.hotkey_mgr.register(hk)
        self.statusBar().showMessage(msg)

    def restart_app(self):
        import subprocess
        self._force_quit = True
        self.hotkey_mgr.unregister()
        self._stop_quick_look()
        self.auto_save_session()
        self.repo.save_config()
        QLocalServer.removeServer("WorkspaceManagerPro_SingleInstance")
        if pb.is_macos() and getattr(sys, "frozen", False):
            app_bundle = os.path.abspath(os.path.join(os.path.dirname(sys.executable), "..", ".."))
            subprocess.Popen(["open", "-n", app_bundle])
        elif getattr(sys, "frozen", False):
            subprocess.Popen([sys.executable] + sys.argv[1:])
        else:
            subprocess.Popen([sys.executable] + sys.argv)
        QApplication.quit()

    def _build_sidebar_icon(self) -> QIcon:
        pix = QPixmap(32, 32)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        t = get_theme_tokens(getattr(self, "_applied_theme", "light"))
        p.setPen(QPen(QColor(t["icon"]), 2.2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(4, 6, 24, 20), 4, 4)
        p.drawLine(12, 6, 12, 26)
        p.end()
        return QIcon(pix)

    def _build_app_icon(self) -> QIcon:
        bundled = os.path.join(self.repo.app_dir, "assets", "app_icon.png")
        if os.path.exists(bundled):
            return QIcon(bundled)
        assets_dir = os.path.join(self.repo.base_dir, "assets")
        os.makedirs(assets_dir, exist_ok=True)
        icon_path = os.path.join(assets_dir, "app_icon.png")

        pix = QPixmap(128, 128)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)

        grad = QLinearGradient(0, 0, 128, 128)
        grad.setColorAt(0.0, QColor("#3B82F6"))
        grad.setColorAt(1.0, QColor("#1D4ED8"))
        p.setBrush(QBrush(grad))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(8, 8, 112, 112), 26, 26)

        # Back layered card
        p.setBrush(QColor(255, 255, 255, 110))
        p.drawRoundedRect(QRectF(28, 28, 72, 22), 6, 6)

        # Front workspace window card
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(QRectF(24, 42, 80, 58), 10, 10)

        # Sidebar & content lines inside the card
        p.setBrush(QColor("#DBEAFE"))
        p.drawRoundedRect(QRectF(31, 50, 20, 42), 4, 4)

        p.setBrush(QColor("#2563EB"))
        p.drawRoundedRect(QRectF(57, 52, 38, 8), 4, 4)
        p.setBrush(QColor("#93C5FD"))
        p.drawRoundedRect(QRectF(57, 66, 30, 7), 3.5, 3.5)
        p.drawRoundedRect(QRectF(57, 79, 34, 7), 3.5, 3.5)

        p.end()
        pix.save(icon_path, "PNG")
        return QIcon(pix)

    def _build_tray_icon(self) -> QIcon:
        """Build a monochrome template icon on macOS, or full-color icon on Windows/UOS taskbars."""
        if not pb.is_macos():
            return self._build_app_icon()
        pix = QPixmap(36, 36)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)

        color = QColor("#111827") if pb.is_macos() else QColor("#374151")
        p.setPen(QPen(color, 2.6))
        p.setBrush(Qt.NoBrush)
        # Outer workspace window frame
        p.drawRoundedRect(QRectF(4, 7, 28, 22), 5, 5)
        # Sidebar divider
        p.drawLine(13, 7, 13, 29)
        # File lines in content area
        p.setPen(QPen(color, 2.2, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(17, 14, 27, 14)
        p.drawLine(17, 20, 25, 20)
        p.end()

        icon = QIcon(pix)
        if pb.is_macos():
            icon.setIsMask(True)
        return icon

    def _init_tray(self):
        app_icon = self._build_app_icon()
        self.setWindowIcon(app_icon)
        if QApplication.instance() is not None:
            QApplication.instance().setWindowIcon(app_icon)
        if QApplication.platformName() == "offscreen":
            self.tray = None
            return
        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(self._build_tray_icon())
        self.tray.setToolTip("工作区管理器 Pro")
        self.tray.activated.connect(self._on_tray_activated)
        self._tray_menu = QMenu(self)
        self.tray.setContextMenu(self._tray_menu)
        self.refresh_tray_menu()
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.toggle_main_window()

    def refresh_tray_menu(self):
        if getattr(self, "tray", None) is None:
            return
        if getattr(self, "_tray_menu", None) is None:
            self._tray_menu = QMenu(self)
            self.tray.setContextMenu(self._tray_menu)
        menu = self._tray_menu
        if menu.isVisible():
            menu.close()
        for act in list(menu.actions()):
            sub = act.menu()
            if sub is not None:
                sub.clear()
                sub.deleteLater()
        menu.clear()

        t = get_theme_tokens(getattr(self, "_applied_theme", "light"))
        ic = t["icon"]

        def _menu_icon(name: str) -> QIcon:
            if pb.is_macos():
                icon = QIcon(make_icon(name, "#000000"))
                icon.setIsMask(True)
                return icon
            return make_icon(name, ic)

        hk = str(self.repo.config.get("globalHotkey", default_global_hotkey())).strip()
        hk_label = f" ({hk})" if hk and hk != "禁用" else ""
        act_toggle = menu.addAction(_menu_icon("open"), "显示 / 隐藏主界面", self.toggle_main_window)
        if hk_label:
            act_toggle.setToolTip(f"全局热键{hk_label}")
        menu.addSeparator()

        ws_items = self.repo.list_workspaces()
        quick_menu = menu.addMenu(_menu_icon("play"), f"快速启动工作区 ({len(ws_items)})")
        if ws_items:
            for name, _, is_pinned in ws_items:
                count = len(self.repo.load_file_list(self.repo.ws_path(name)))
                prefix = "📌 " if is_pinned else ""
                act = quick_menu.addAction(f"{prefix}{name}  ({count} 项)")
                act.triggered.connect(lambda checked=False, n=name: self.launch_workspace_by_name(n))
        else:
            empty_act = quick_menu.addAction("(无可用工作区)")
            empty_act.setEnabled(False)

        menu.addAction(_menu_icon("import"), "恢复最近会话", self.restore_autosaved_session)
        menu.addSeparator()

        menu.addAction(_menu_icon("settings"), "设置...", self.show_settings_dialog)
        more_menu = menu.addMenu(_menu_icon("folder"), "更多选项")
        more_menu.addAction(_menu_icon("folder"), "打开数据目录", lambda: pb.open_file(self.repo.session_dir))
        act_auto = more_menu.addAction("开机自启动")
        act_auto.setCheckable(True)
        act_auto.setChecked(pb.is_in_autostart())
        act_auto.triggered.connect(self._toggle_autostart_from_tray)
        more_menu.addSeparator()
        more_menu.addAction("重启应用", self.restart_app)

        menu.addSeparator()
        menu.addAction(_menu_icon("clear"), "退出软件", self.quit_app)

    def _toggle_autostart_from_tray(self):
        _, msg = pb.toggle_autostart(os.path.abspath(__file__))
        self.statusBar().showMessage(msg)
        self.refresh_tray_menu()

    def _load_initial_state(self):
        self.refresh_workspace_list()
        last_ws = str(self.repo.config.get("lastWorkspace", ""))
        matched_row = 0
        for i in range(self.ws_list.count()):
            if self.ws_list.item(i).data(Qt.UserRole) == last_ws:
                matched_row = i
                break
        if self.ws_list.count() > 0:
            self.ws_list.setCurrentRow(matched_row)
        self.refresh_history_tab()

    # ---------------- Workspace Operations ----------------
    def refresh_workspace_list(self):
        current = self.current_ws_name
        self.ws_list.blockSignals(True)
        self.ws_list.clear()
        ws_entries = self.repo.list_workspaces()
        pinned_indices = [idx for idx, (_, _, pin) in enumerate(ws_entries) if pin]
        has_normal = any(not pin for _, _, pin in ws_entries)
        last_pinned_idx = pinned_indices[-1] if (pinned_indices and has_normal) else -1

        for idx, (name, _, is_pinned) in enumerate(ws_entries):
            count = len(self.repo.load_file_list(self.repo.ws_path(name)))
            item = QListWidgetItem(name)
            item.setData(Qt.UserRole, name)
            item.setData(Qt.UserRole + 1, is_pinned)
            item.setData(Qt.UserRole + 2, count)
            item.setData(Qt.UserRole + 3, idx == last_pinned_idx)
            item.setToolTip(f"{name} ({count} 项)")
            self.ws_list.addItem(item)
        self.ws_list.blockSignals(False)

        if current:
            for i in range(self.ws_list.count()):
                if self.ws_list.item(i).data(Qt.UserRole) == current:
                    self.ws_list.setCurrentRow(i)
                    break
        self.refresh_tray_menu()

    def update_workspace_counts_in_place(self):
        """Update item counts in the sidebar without reordering items mid-workflow."""
        pinned_set = set(self.repo.config.get("pinnedWorkspaces", []))
        total = self.ws_list.count()
        pinned_indices = [
            i for i in range(total)
            if self.ws_list.item(i).data(Qt.UserRole) in pinned_set
        ]
        has_normal = len(pinned_indices) < total
        last_pinned_idx = pinned_indices[-1] if (pinned_indices and has_normal) else -1
        for i in range(total):
            item = self.ws_list.item(i)
            name = item.data(Qt.UserRole)
            is_pinned = name in pinned_set
            count = len(self.repo.load_file_list(self.repo.ws_path(name)))
            item.setText(name)
            item.setData(Qt.UserRole + 1, is_pinned)
            item.setData(Qt.UserRole + 2, count)
            item.setData(Qt.UserRole + 3, i == last_pinned_idx)
            item.setToolTip(f"{name} ({count} 项)")
        self.ws_list.viewport().update()
        self.refresh_tray_menu()

    def on_ws_selected(self):
        items = self.ws_list.selectedItems()
        if not items:
            return
        name = items[0].data(Qt.UserRole)
        switched = name != self.current_ws_name
        self.current_ws_name = name
        self.repo.config["lastWorkspace"] = name
        raw_paths = self.repo.load_file_list(self.repo.ws_path(name))
        self.current_ws_files = [self._make_entry(p) for p in raw_paths]
        if switched and hasattr(self, "ws_filter_edit") and self.ws_filter_edit.text():
            self.ws_filter_edit.blockSignals(True)
            self.ws_filter_edit.clear()
            self.ws_filter_edit.blockSignals(False)
        self._clear_ws_sort_preview()
        self._refresh_ws_view()
        self._update_window_title()
        if switched and hasattr(self, "ws_table"):
            self.ws_table.blockSignals(True)
            self.ws_table.clearSelection()
            self.ws_table.scrollToTop()
            if self.ws_table.rowCount() > 0:
                self.ws_table.selectRow(0)
            self.ws_table.blockSignals(False)
        self.statusBar().showMessage(f"已加载工作区 [{name}]（共 {len(self.current_ws_files)} 个条目）")

    def _clear_ws_sort_preview(self):
        if hasattr(self, "ws_table"):
            self.ws_table.horizontalHeader().setSortIndicator(-1, Qt.AscendingOrder)
        if hasattr(self, "sort_preview_bar"):
            self.sort_preview_bar.setVisible(False)

    def _on_ws_header_sorted(self, col: int):
        if self.ws_table.rowCount() == 0:
            return
        headers = ["类型", "文件名", "大小", "修改时间", "路径"]
        col_name = headers[col] if 0 <= col < len(headers) else "列"
        order = self.ws_table.horizontalHeader().sortIndicatorOrder()
        order_str = "升序" if order == Qt.AscendingOrder else "降序"
        self.sort_preview_label.setText(f"当前为按「{col_name} {order_str}」预览排序（未改变原手工顺序）")
        self.sort_preview_bar.setVisible(True)

    def save_preview_sort_order(self):
        if not self.current_ws_name:
            return
        if hasattr(self, "ws_filter_edit") and self.ws_filter_edit.text().strip():
            self.statusBar().showMessage("请先清空过滤框后再保存排序")
            return
        paths = [self.ws_table.item(r, 4).text() for r in range(self.ws_table.rowCount()) if self.ws_table.item(r, 4)]
        self.current_ws_files = [self._make_entry(p) for p in paths]
        self._clear_ws_sort_preview()
        self._refresh_ws_view()
        self._update_window_title()
        self.save_current_ws()
        self.statusBar().showMessage("已保存当前排序为工作区默认顺序")

    def restore_manual_sort_order(self):
        self._clear_ws_sort_preview()
        self._refresh_ws_view()
        self._update_window_title()
        self.statusBar().showMessage("已恢复工作区原手工顺序")

    def _start_type_to_filter(self, filter_edit: QLineEdit, ch: str):
        filter_edit.setFocus()
        filter_edit.setText(filter_edit.text() + ch)
        filter_edit.setCursorPosition(len(filter_edit.text()))

    def _select_table_rows(self, table: QTableWidget, rows: List[int]):
        table.clearSelection()
        sel_model = table.selectionModel()
        model = table.model()
        valid = [r for r in rows if 0 <= r < table.rowCount()]
        for r in valid:
            sel_model.select(model.index(r, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
        if valid:
            sel_model.setCurrentIndex(model.index(valid[0], 0), QItemSelectionModel.NoUpdate)

    def _focus_table_first_row(self, table: QTableWidget):
        if table.rowCount() == 0:
            return
        table.setFocus()
        if not table.selectionModel().selectedRows():
            table.selectRow(0)

    def _open_first_or_selected(self, table: QTableWidget, open_fn):
        if table.rowCount() == 0:
            return
        if not table.selectionModel().selectedRows():
            table.selectRow(0)
        open_fn()

    def handle_escape_key(self):
        if self.pages.currentIndex() == 0 and self.ws_filter_edit.text().strip():
            self.ws_filter_edit.clear()
            self.ws_table.setFocus()
            return
        if self.pages.currentIndex() == 1 and self.search_edit.text().strip():
            self.search_edit.clear()
            self.hist_table.setFocus()
            return
        self._hide_to_background()

    def _refresh_ws_view(self):
        self.ws_title_label.setText(self.current_ws_name or "未选择工作区")
        total = len(self.current_ws_files)
        missing = sum(1 for f in self.current_ws_files if not f.exists)
        self.ws_count_badge.setText(f"{total} 项")
        if missing > 0:
            self.ws_missing_badge.setText(f"{missing} 项缺失")
            self.ws_missing_badge.setVisible(True)
        else:
            self.ws_missing_badge.setVisible(False)

        if total == 0:
            self.empty_zone.set_no_workspace_mode(not bool(self.current_ws_name))
            self.ws_content_stack.setCurrentIndex(1)
        else:
            kw = self.ws_filter_edit.text().strip() if hasattr(self, "ws_filter_edit") else ""
            if kw:
                scored = [(f.match_score(kw), f) for f in self.current_ws_files]
                visible_files = [f for sc, f in sorted((x for x in scored if x[0] > 0), key=lambda x: x[0], reverse=True)]
            else:
                visible_files = self.current_ws_files
            self._populate_table(self.ws_table, visible_files)
            self.ws_content_stack.setCurrentIndex(0)

    def _make_entry(self, path: str) -> FileEntry:
        return FileEntry.from_path(path, note=self.repo.get_note(path))

    def _get_file_icon(self, entry: FileEntry) -> QIcon:
        is_dir = entry.size_str == "<文件夹>" or os.path.isdir(entry.path)
        ext = os.path.splitext(entry.name)[1].lower()
        if not sys.platform.startswith("linux"):
            icon = self.icon_provider.icon(QFileInfo(entry.path))
            if not icon.isNull() and icon.availableSizes():
                return icon
        return make_file_type_icon(ext, is_dir=is_dir)

    def _populate_table(self, table: QTableWidget, entries: List[FileEntry]):
        was_sorting = table.isSortingEnabled()
        table.setSortingEnabled(False)
        table.setRowCount(len(entries))

        t = get_theme_tokens(getattr(self, "_applied_theme", "light"))
        primary_color = QColor(t["text"])
        secondary_color = QColor(t["text_sec"])
        missing_color = QColor(t["danger"])

        for row, entry in enumerate(entries):
            parent_dir = os.path.dirname(entry.path) or entry.path
            if entry.exists:
                kind_info = "文件夹" if entry.size_str == "<文件夹>" else entry.size_str
                row_tip = f"{entry.name}\n{kind_info} · {entry.time_str}\n位置: {parent_dir}"
            else:
                row_tip = f"[缺失] {entry.name}\n状态: 原文件不存在（双击或点击缺失徽章可修复）\n原位置: {parent_dir}"
            if entry.note:
                row_tip = f"备注：{entry.note}\n{row_tip}"

            icon = self._get_file_icon(entry)
            type_item = NumericTableItem("", entry.sort_key)
            type_item.setIcon(icon)
            type_item.setToolTip(row_tip)

            name_item = NumericTableItem(entry.name, entry.name.lower())
            name_item.setData(Qt.UserRole + 10, entry.note)
            name_item.setToolTip(row_tip)
            if not entry.exists:
                name_item.setForeground(missing_color)
                name_item.setText(f"[缺失] {entry.name}")
            else:
                name_item.setForeground(primary_color)

            size_item = NumericTableItem(entry.size_str, entry.size_bytes)
            size_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            size_item.setForeground(secondary_color)
            size_item.setToolTip(row_tip)

            time_item = NumericTableItem(entry.time_str, entry.mtime)
            time_item.setTextAlignment(Qt.AlignCenter)
            time_item.setForeground(missing_color if not entry.exists else secondary_color)
            time_item.setToolTip(row_tip)

            path_item = NumericTableItem(entry.path, entry.path.lower())
            path_item.setToolTip(row_tip)
            path_item.setForeground(secondary_color)

            table.setItem(row, 0, type_item)
            table.setItem(row, 1, name_item)
            table.setItem(row, 2, size_item)
            table.setItem(row, 3, time_item)
            table.setItem(row, 4, path_item)

        table.setSortingEnabled(was_sorting)
        self._auto_fit_columns(table)

    def _auto_fit_columns(self, table: QTableWidget):
        """Adapt column widths to content while reserving generous space for the path column."""
        table.resizeColumnToContents(1)
        table.resizeColumnToContents(2)
        table.resizeColumnToContents(3)

        vp_w = table.viewport().width()
        max_name_w = min(310, max(210, int(vp_w * 0.34))) if vp_w > 200 else 300
        name_w = max(160, min(table.columnWidth(1) + 16, max_name_w))
        size_w = max(76, table.columnWidth(2) + 16)
        time_w = max(155, table.columnWidth(3) + 16)

        table.setColumnWidth(1, name_w)
        table.setColumnWidth(2, size_w)
        table.setColumnWidth(3, time_w)

    def create_workspace(self):
        name = self.ws_name_edit.text().strip()
        if not name:
            QMessageBox.information(self, "提示", "请输入工作区名称。")
            return
        if os.path.exists(self.repo.ws_path(name)):
            QMessageBox.warning(self, "提示", f"工作区 [{name}] 已存在。")
            return
        self.repo.save_file_list(self.repo.ws_path(name), [])
        self.repo.prepend_workspace_order(name)
        self.ws_name_edit.clear()
        self.current_ws_name = name
        self.refresh_workspace_list()
        self.on_ws_selected()
        self.statusBar().showMessage(f"已创建工作区：{name}")

    def _smart_f2_rename(self):
        if self.pages.currentIndex() != 0:
            return
        fw = QApplication.focusWidget()
        if fw is self.ws_table or (fw is not None and self.ws_table.isAncestorOf(fw)):
            if self.ws_table.selectionModel().hasSelection():
                self.rename_disk_file()
                return
        self.rename_current_workspace()

    def eventFilter(self, obj, event):
        if (
            pb.is_macos()
            and obj is QApplication.instance()
            and event.type() == QEvent.ApplicationActivate
            and not self.isVisible()
            and not self._force_quit
            and time.monotonic() >= getattr(self, "_suppress_reopen_until", 0.0)
        ):
            self._schedule_once(0, self._bring_to_front)
        if event.type() == QEvent.KeyPress and self.isActiveWindow():
            clean_mods = event.modifiers() & ~Qt.KeypadModifier
            key = event.key()
            if key == Qt.Key_F2 and clean_mods == Qt.NoModifier:
                self._smart_f2_rename()
                return True
            if key == Qt.Key_F1 and clean_mods == Qt.NoModifier:
                self.show_help_dialog()
                return True
            if key == Qt.Key_F5 and clean_mods == Qt.NoModifier:
                self.refresh_current_view()
                return True
            if pb.is_macos() and key == Qt.Key_Q and clean_mods == Qt.ControlModifier:
                self.quit_app()
                return True
        return super().eventFilter(obj, event)

    def rename_current_workspace(self):
        if not self.current_ws_name:
            return
        new_name, ok = QInputDialog.getText(self, "重命名工作区", "输入新名称:", text=self.current_ws_name)
        if not ok or not new_name.strip() or new_name.strip() == self.current_ws_name:
            return
        new_name = new_name.strip()
        if os.path.exists(self.repo.ws_path(new_name)):
            QMessageBox.warning(self, "错误", "目标工作区名称已存在。")
            return
        os.rename(self.repo.ws_path(self.current_ws_name), self.repo.ws_path(new_name))
        self.repo.rename_pinned(self.current_ws_name, new_name)
        self.repo.rename_workspace_order(self.current_ws_name, new_name)
        self.current_ws_name = new_name
        self.refresh_workspace_list()
        self.on_ws_selected()

    def duplicate_current_workspace(self):
        if not self.current_ws_name:
            return
        new_name, ok = QInputDialog.getText(
            self, "复制工作区", "输入新工作区名称:", text=f"{self.current_ws_name}_副本"
        )
        if not ok or not new_name.strip():
            return
        new_name = new_name.strip()
        if os.path.exists(self.repo.ws_path(new_name)):
            QMessageBox.warning(self, "错误", "目标工作区已存在。")
            return
        paths = self.repo.load_file_list(self.repo.ws_path(self.current_ws_name))
        self.repo.save_file_list(self.repo.ws_path(new_name), paths)
        self.repo.prepend_workspace_order(new_name)
        self.current_ws_name = new_name
        self.refresh_workspace_list()
        self.on_ws_selected()
        self.statusBar().showMessage(f"已复制为新工作区：{new_name}")

    def clear_current_workspace(self):
        if not self.current_ws_name:
            return
        if QMessageBox.question(self, "清空确认", f"确定清空 [{self.current_ws_name}] 中的所有文件记录吗？") != QMessageBox.Yes:
            return
        self.repo.save_file_list(self.repo.ws_path(self.current_ws_name), [])
        self.current_ws_files = []
        self._refresh_ws_view()
        self.refresh_workspace_list()
        self.statusBar().showMessage(f"已清空工作区 [{self.current_ws_name}]")

    def delete_selected_workspaces(self):
        items = self.ws_list.selectedItems()
        if not items:
            return
        names = [i.data(Qt.UserRole) for i in items]
        preview = "、".join(names[:3]) + (" 等" if len(names) > 3 else "")
        if QMessageBox.question(
            self,
            "删除工作区确认",
            f"确定删除选中的 {len(names)} 个工作区 [{preview}] 吗？\n（仅移除工作区列表配置，不会删除磁盘原文件）",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        old_row = self.ws_list.currentRow()
        for n in names:
            p = self.repo.ws_path(n)
            if os.path.exists(p):
                os.remove(p)
            self.repo.remove_pinned(n)
            self.repo.remove_workspace_order(n)
        self.current_ws_name = ""
        self.current_ws_files = []
        self.refresh_workspace_list()
        if self.ws_list.count() > 0:
            target_row = min(max(0, old_row), self.ws_list.count() - 1)
            self.ws_list.setCurrentRow(target_row)
            self.on_ws_selected()
        else:
            self._refresh_ws_view()
            self._update_window_title()

    def on_reorder_workspaces(self, ordered_names: List[str]):
        self.repo.set_workspace_order(ordered_names)
        self.refresh_workspace_list()
        self.statusBar().showMessage("已更新工作区排列顺序")

    def sort_workspaces_by_recent(self):
        self.repo.sort_workspaces_by_mtime()
        self.refresh_workspace_list()
        self.statusBar().showMessage("已按最近修改时间重新排列工作区")

    def save_current_ws(self):
        if not self.current_ws_name:
            return
        paths = [f.path for f in self.current_ws_files]
        self.repo.save_file_list(self.repo.ws_path(self.current_ws_name), paths)
        self.update_workspace_counts_in_place()

    def browse_and_add_files(self):
        if not self.current_ws_name:
            QMessageBox.information(self, "提示", "请先选择或新建一个工作区。")
            return
        if pb.is_macos():
            files = pb.browse_files_and_folders_macos()
        else:
            files, _ = QFileDialog.getOpenFileNames(self, "选择要添加到工作区的文件")
        if files:
            self.add_paths_to_current_ws(files)

    def browse_and_add_folder(self):
        if not self.current_ws_name:
            QMessageBox.information(self, "提示", "请先选择或新建一个工作区。")
            return
        folder = QFileDialog.getExistingDirectory(self, "选择要添加到工作区的文件夹")
        if folder:
            self.add_paths_to_current_ws([folder])

    def add_paths_to_current_ws(self, paths: List[str]):
        if not self.current_ws_name:
            QMessageBox.information(self, "提示", "请先在左侧选择或新建一个工作区。")
            return
        existing = {f.path for f in self.current_ws_files}
        new_entries = []
        dup_paths = []
        for p in paths:
            if not os.path.exists(p):
                continue
            if p in existing:
                if p not in dup_paths:
                    dup_paths.append(p)
            else:
                new_entries.append(self._make_entry(p))
                existing.add(p)

        if new_entries:
            # Prepend newly added batch (sorted by mtime desc) to the top for immediate visual feedback
            new_entries.sort(key=lambda e: e.mtime, reverse=True)
            self.current_ws_files = new_entries + self.current_ws_files
            self._refresh_ws_view()
            self._select_table_rows(self.ws_table, list(range(min(len(new_entries), self.ws_table.rowCount()))))
            self.ws_table.scrollToTop()
            self.ws_table.setFocus()
            self.save_current_ws()
            if dup_paths:
                self.statusBar().showMessage(
                    f"已添加 {len(new_entries)} 个条目到顶部（已跳过 {len(dup_paths)} 个重复项）"
                )
            else:
                self.statusBar().showMessage(f"已添加 {len(new_entries)} 个条目到 [{self.current_ws_name}] 顶部")
        elif dup_paths:
            # Highlight and scroll to existing duplicate entries so the user gets clear visual feedback
            if hasattr(self, "ws_filter_edit") and self.ws_filter_edit.text().strip():
                self.ws_filter_edit.clear()
            dup_set = set(dup_paths)
            dup_rows = [r for r in range(self.ws_table.rowCount()) if self.ws_table.item(r, 4).text() in dup_set]
            self._select_table_rows(self.ws_table, dup_rows)
            if dup_rows:
                self.ws_table.scrollToItem(self.ws_table.item(dup_rows[0], 1), QAbstractItemView.PositionAtCenter)
            self.ws_table.setFocus()
            self.statusBar().showMessage(f"所选 {len(dup_paths)} 个条目已存在于工作区中，已为你定位高亮")

    def paste_files_to_workspace(self):
        if self.pages.currentIndex() != 0 or self.ws_name_edit.hasFocus() or self.ws_filter_edit.hasFocus():
            return
        paths = []
        if pb.is_macos():
            paths = pb.get_clipboard_file_paths_macos()
        if not paths:
            cb = QApplication.clipboard()
            mime = cb.mimeData()
            if mime.hasUrls():
                paths = [u.toLocalFile() for u in mime.urls() if u.toLocalFile() and os.path.exists(u.toLocalFile())]
            elif mime.hasText():
                for line in mime.text().splitlines():
                    clean = line.strip().strip('"').strip("'")
                    if clean and os.path.isabs(clean) and os.path.exists(clean):
                        paths.append(clean)
        if paths:
            self.add_paths_to_current_ws(paths)

    def remove_selected_ws_files(self):
        rows = sorted({idx.row() for idx in self.ws_table.selectionModel().selectedRows()}, reverse=True)
        if not rows:
            return
        if self.current_ws_name:
            self._ws_undo_stack.append((self.current_ws_name, [f.path for f in self.current_ws_files]))
            if len(self._ws_undo_stack) > 20:
                self._ws_undo_stack.pop(0)
        to_remove = {self.ws_table.item(r, 4).text() for r in rows}
        self.current_ws_files = [f for f in self.current_ws_files if f.path not in to_remove]
        self._refresh_ws_view()
        self.save_current_ws()
        self.statusBar().showMessage(f"已从列表移除 {len(rows)} 项（按 {pb.fmt_shortcut('Ctrl+Z')} 可撤销）")

    def undo_last_ws_action(self):
        if self.pages.currentIndex() != 0:
            return
        if self.ws_filter_edit.hasFocus() or self.ws_name_edit.hasFocus() or self.search_edit.hasFocus():
            return
        if not self._ws_undo_stack:
            self.statusBar().showMessage("没有可撤销的移除操作")
            return
        ws_name, prev_paths = self._ws_undo_stack.pop()
        if ws_name != self.current_ws_name:
            self.repo.save_file_list(self.repo.ws_path(ws_name), prev_paths)
            self.refresh_workspace_list()
            for i in range(self.ws_list.count()):
                if self.ws_list.item(i).data(Qt.UserRole) == ws_name:
                    self.ws_list.setCurrentRow(i)
                    break
            self.statusBar().showMessage(f"已撤销删除并恢复工作区 [{ws_name}] 的列表")
            return
        cur_set = {f.path for f in self.current_ws_files}
        self.current_ws_files = [self._make_entry(p) for p in prev_paths]
        if self.ws_filter_edit.text().strip():
            self.ws_filter_edit.clear()
        self._refresh_ws_view()
        restored_rows = [
            r for r in range(self.ws_table.rowCount())
            if self.ws_table.item(r, 4).text() not in cur_set
        ]
        if restored_rows:
            self._select_table_rows(self.ws_table, restored_rows)
            self.ws_table.scrollToItem(self.ws_table.item(restored_rows[0], 1), QAbstractItemView.PositionAtCenter)
        self.ws_table.setFocus()
        self.save_current_ws()
        self.statusBar().showMessage(f"已撤销删除，恢复 {len(restored_rows)} 个条目")

    def find_other_workspaces_containing(self, paths: List[str]) -> List[str]:
        """Return names of other workspaces that also reference any path in paths."""
        path_set = set(paths)
        affected = []
        for ws_name, _, _ in self.repo.list_workspaces():
            if ws_name == self.current_ws_name:
                continue
            ws_paths = self.repo.load_file_list(self.repo.ws_path(ws_name))
            if any(p in path_set for p in ws_paths):
                affected.append(ws_name)
        return affected

    def trash_paths_across_workspaces(self, paths: List[str], trash_fn=None):
        """Move paths to Trash/Recycle Bin and remove them from all workspaces referencing them."""
        if trash_fn is None:
            trash_fn = pb.move_to_trash
        trashed = []
        failed = []
        for p in paths:
            if not os.path.exists(p):
                trashed.append(p)
                continue
            ok, err = trash_fn(p)
            if ok:
                trashed.append(p)
            else:
                failed.append((os.path.basename(p) or p, err))

        trashed_set = set(trashed)
        updated_workspaces = []
        if trashed_set:
            if self.current_ws_name:
                self.current_ws_files = [f for f in self.current_ws_files if f.path not in trashed_set]
                self.repo.save_file_list(
                    self.repo.ws_path(self.current_ws_name),
                    [f.path for f in self.current_ws_files],
                )
                updated_workspaces.append(self.current_ws_name)

            for ws_name, _, _ in self.repo.list_workspaces():
                if ws_name == self.current_ws_name:
                    continue
                ws_file = self.repo.ws_path(ws_name)
                ws_paths = self.repo.load_file_list(ws_file)
                filtered = [p for p in ws_paths if p not in trashed_set]
                if len(filtered) != len(ws_paths):
                    self.repo.save_file_list(ws_file, filtered)
                    updated_workspaces.append(ws_name)

            if hasattr(self, "all_recent_files") and self.all_recent_files:
                self.all_recent_files = [f for f in self.all_recent_files if f.path not in trashed_set]
                self.filter_history()

            self._refresh_ws_view()
            self.update_workspace_counts_in_place()
        return trashed, updated_workspaces, failed

    def trash_selected_ws_files(self):
        paths = self._get_selected_paths(self.ws_table)
        if not paths:
            return
        trash_name = pb.get_trash_name()
        other_affected = self.find_other_workspaces_containing(paths)

        dlg = QDialog(self)
        dlg.setWindowTitle(f"移到{trash_name}")
        dlg.setFixedWidth(400)
        root = QVBoxLayout(dlg)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        body = QHBoxLayout()
        body.setSpacing(14)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(self.style().standardIcon(self.style().SP_MessageBoxWarning).pixmap(34, 34))
        icon_lbl.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        body.addWidget(icon_lbl)

        text_col = QVBoxLayout()
        text_col.setSpacing(6)
        if len(paths) == 1:
            single_name = os.path.basename(paths[0]) or paths[0]
            title_text = f"确定将「{single_name}」移到{trash_name}吗？"
        else:
            title_text = f"确定将所选 {len(paths)} 项移到{trash_name}吗？"
        t = get_theme_tokens(getattr(self, "_applied_theme", "light"))
        title_lbl = QLabel(title_text)
        title_lbl.setWordWrap(True)
        title_lbl.setStyleSheet(f"font-weight: 600; color: {t['text_strong']};")
        text_col.addWidget(title_lbl)

        if len(paths) > 1:
            names = [os.path.basename(p) or p for p in paths[:3]]
            if len(paths) > 3:
                names.append(f"等 {len(paths)} 项")
            list_lbl = QLabel("、".join(names))
            list_lbl.setWordWrap(True)
            list_lbl.setStyleSheet(f"color: {t['text_sec']};")
            text_col.addWidget(list_lbl)

        if other_affected:
            ws_str = "、".join(other_affected[:3]) + (" 等" if len(other_affected) > 3 else "")
            desc_html = (
                f"文件将移入{trash_name}（可还原），并同步从当前及"
                f"<span style='color:{t['danger']}; font-weight:600;'>「{ws_str}」</span>移除。"
            )
        else:
            desc_html = f"文件将移入{trash_name}（可还原），并从当前工作区移除。"
        desc_lbl = QLabel(desc_html)
        desc_lbl.setTextFormat(Qt.RichText)
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet(f"color: {t['text_sec']};")
        text_col.addWidget(desc_lbl)
        body.addLayout(text_col, 1)
        root.addLayout(body)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        btn_cancel = QPushButton("取消")
        btn_cancel.setFixedHeight(32)
        btn_cancel.setMinimumWidth(96)
        btn_cancel.setDefault(True)
        btn_cancel.setAutoDefault(True)
        btn_cancel.setStyleSheet(
            f"QPushButton {{ background-color: {t['bg_card']}; color: {t['text']}; border: 1px solid {t['border']}; "
            "border-radius: 6px; padding: 0 14px; font-weight: 500; }"
            f"QPushButton:hover {{ background-color: {t['bg_hover']}; }}"
            f"QPushButton:focus {{ border: 1.5px solid {t['accent']}; }}"
        )
        btn_confirm = QPushButton(f"移到{trash_name}")
        btn_confirm.setFixedHeight(32)
        btn_confirm.setMinimumWidth(96)
        btn_confirm.setAutoDefault(False)
        btn_confirm.setStyleSheet(
            "QPushButton { background-color: #DC2626; color: #FFFFFF; border: 1px solid #DC2626; "
            "border-radius: 6px; padding: 0 14px; font-weight: 600; }"
            "QPushButton:hover { background-color: #B91C1C; border-color: #B91C1C; }"
            "QPushButton:focus { border: 1.5px solid #991B1B; }"
        )
        btn_cancel.clicked.connect(dlg.reject)
        btn_confirm.clicked.connect(dlg.accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_confirm)
        root.addLayout(btn_row)

        btn_cancel.setFocus()
        if dlg.exec_() != QDialog.Accepted:
            return

        trashed, updated_ws, failed = self.trash_paths_across_workspaces(paths)
        if trashed:
            if len(updated_ws) > 1:
                self.statusBar().showMessage(
                    f"已将 {len(trashed)} 项移到{trash_name}，并同步清理 {len(updated_ws)} 个工作区"
                )
            else:
                self.statusBar().showMessage(f"已将 {len(trashed)} 项移到{trash_name}")
        if failed:
            err_lines = "\n".join(f"{name}: {err}" for name, err in failed[:5])
            QMessageBox.warning(self, f"部分条目移到{trash_name}失败", err_lines)

    def move_ws_rows(self, up: bool):
        if hasattr(self, "ws_filter_edit") and self.ws_filter_edit.text().strip():
            self.statusBar().showMessage("过滤状态下暂不支持调整顺序，请先清空过滤框")
            return
        if hasattr(self, "sort_preview_bar") and self.sort_preview_bar.isVisible():
            self.statusBar().showMessage("排序预览中，请先点击「保存此排序」或「恢复原顺序」后再调整顺序")
            return
        rows = sorted({idx.row() for idx in self.ws_table.selectionModel().selectedRows()})
        if not rows:
            return
        paths = [self.ws_table.item(r, 4).text() for r in range(self.ws_table.rowCount())]
        if up and rows[0] == 0:
            return
        if not up and rows[-1] == len(paths) - 1:
            return

        new_sel = []
        if up:
            for r in rows:
                paths[r - 1], paths[r] = paths[r], paths[r - 1]
                new_sel.append(r - 1)
        else:
            for r in reversed(rows):
                paths[r + 1], paths[r] = paths[r], paths[r + 1]
                new_sel.append(r + 1)

        self.current_ws_files = [self._make_entry(p) for p in paths]
        self._refresh_ws_view()
        self._select_table_rows(self.ws_table, new_sel)
        if new_sel:
            target_r = new_sel[0] if up else new_sel[-1]
            if 0 <= target_r < self.ws_table.rowCount():
                self.ws_table.scrollToItem(self.ws_table.item(target_r, 1), QAbstractItemView.EnsureVisible)
        self.save_current_ws()

    def reorder_ws_rows(self, src_rows: List[int], target_row: int):
        if hasattr(self, "ws_filter_edit") and self.ws_filter_edit.text().strip():
            self.statusBar().showMessage("过滤状态下暂不支持拖拽调整顺序，请先清空过滤框")
            return
        if hasattr(self, "sort_preview_bar") and self.sort_preview_bar.isVisible():
            self.statusBar().showMessage("排序预览中，请先点击「保存此排序」或「恢复原顺序」后再调整顺序")
            return
        if not src_rows:
            return
        paths = [self.ws_table.item(r, 4).text() for r in range(self.ws_table.rowCount())]
        src_set = set(src_rows)
        moving = [paths[r] for r in sorted(src_set) if 0 <= r < len(paths)]
        if not moving:
            return
        insert_at = max(0, min(target_row, len(paths)))
        removed_before = sum(1 for r in src_set if r < insert_at)
        remaining = [p for idx, p in enumerate(paths) if idx not in src_set]
        insert_at = max(0, min(insert_at - removed_before, len(remaining)))
        reordered = remaining[:insert_at] + moving + remaining[insert_at:]

        self.current_ws_files = [self._make_entry(p) for p in reordered]
        self._refresh_ws_view()
        self._select_table_rows(self.ws_table, list(range(insert_at, insert_at + len(moving))))
        self.save_current_ws()
        self.statusBar().showMessage(f"已调整 {len(moving)} 项顺序")

    def _get_selected_paths(self, table: QTableWidget) -> List[str]:
        rows = sorted({idx.row() for idx in table.selectionModel().selectedRows()})
        return [table.item(r, 4).text() for r in rows]

    def open_selected_ws_files(self):
        paths = self._get_selected_paths(self.ws_table)
        if paths:
            self._batch_open_with_smart_repair(paths)

    def launch_selected_workspaces(self):
        if self.ws_table.hasFocus() and self.ws_table.selectionModel().hasSelection():
            self.open_selected_ws_files()
            return
        paths = [f.path for f in self.current_ws_files]
        if not paths:
            self.statusBar().showMessage("工作区为空")
            return
        self._batch_open_with_smart_repair(paths)

    def launch_workspace_by_name(self, name: str):
        paths = self.repo.load_file_list(self.repo.ws_path(name))
        self._batch_open_with_smart_repair(paths)

    def _batch_open_with_smart_repair(self, paths: List[str]):
        if len(paths) > 8:
            if QMessageBox.question(
                self, "高风险操作确认",
                f"即将同时打开 {len(paths)} 个文件，可能导致系统短暂卡顿。\n确定继续吗？"
            ) != QMessageBox.Yes:
                return

        valid_queue: List[str] = []
        missing: List[str] = []
        for p in paths:
            if os.path.exists(_win_fs_path(p)):
                valid_queue.append(p)
            else:
                missing.append(p)

        if missing:
            ans = QMessageBox.question(
                self, "发现失效文件",
                f"发现 {len(missing)} 个文件不存在（可能被移动或重命名）。\n是否进行智能重定位修复？"
            )
            if ans == QMessageBox.Yes:
                repaired = self._repair_missing_paths(missing)
                for old_p in missing:
                    if old_p in repaired:
                        valid_queue.append(repaired[old_p])

        opened = 0
        failed: List[str] = []
        for p in valid_queue:
            ok, err = pb.open_file(p)
            if ok:
                opened += 1
            else:
                failed.append(f"{os.path.basename(p)} ({err})")
            QApplication.processEvents()
            time.sleep(0.15)

        if failed:
            self.statusBar().showMessage(f"已启动 {opened} 个文件，{len(failed)} 个失败：{failed[0]}")
        else:
            self.statusBar().showMessage(f"已批量启动 {opened} 个文件")
        if opened > 0 and self.repo.config.get("hideAfterLaunch", False):
            self._hide_to_background()

    def rename_disk_file(self):
        paths = self._get_selected_paths(self.ws_table)
        if len(paths) != 1:
            return
        old_p = paths[0]
        if not os.path.exists(old_p):
            QMessageBox.warning(self, "错误", "原文件不存在，无法重命名。")
            return
        old_name = os.path.basename(old_p)
        new_name, ok = QInputDialog.getText(self, "重命名磁盘文件", "输入新文件名:", text=old_name)
        if not ok or not new_name.strip() or new_name.strip() == old_name:
            return
        new_p = os.path.join(os.path.dirname(old_p), new_name.strip())
        if os.path.exists(new_p):
            QMessageBox.warning(self, "错误", "同目录下已存在同名文件。")
            return
        try:
            os.rename(old_p, new_p)
            self.repo.rename_note(old_p, new_p)
            self.current_ws_files = [
                self._make_entry(new_p if f.path == old_p else f.path)
                for f in self.current_ws_files
            ]
            self._refresh_ws_view()
            self.save_current_ws()
            self.statusBar().showMessage(f"已重命名为 {new_name.strip()}")
        except Exception as e:
            QMessageBox.warning(self, "重命名失败", str(e))

    def handle_drop_to_workspace(self, target_ws: str, paths: List[str], move: bool = False):
        if not target_ws or not paths:
            return
        if target_ws == self.current_ws_name:
            if not move:
                self.add_paths_to_current_ws(paths)
            return
        self._transfer_paths_to_ws(target_ws, paths, move=move)

    def transfer_files_to_ws(self, target_ws: str, move: bool):
        paths = self._get_selected_paths(self.ws_table)
        self._transfer_paths_to_ws(target_ws, paths, move=move)

    def _transfer_paths_to_ws(self, target_ws: str, paths: List[str], move: bool):
        if not paths or not target_ws:
            return
        target_file = self.repo.ws_path(target_ws)
        existing = self.repo.load_file_list(target_file)
        existing_set = set(existing)
        new_paths = []
        for p in paths:
            if p not in existing_set:
                new_paths.append(p)
                existing_set.add(p)
        added = len(new_paths)
        # Prepend newly transferred files & folders to the top of the target workspace
        self.repo.save_file_list(target_file, new_paths + existing)
        now = time.time()
        if move:
            # Ensure deterministic ordering on disk for next launch / F5: A (active) > B (target) > others
            os.utime(target_file, (now - 0.05, now - 0.05))
            move_set = set(paths)
            self.current_ws_files = [f for f in self.current_ws_files if f.path not in move_set]
            self.repo.save_file_list(self.repo.ws_path(self.current_ws_name), [f.path for f in self.current_ws_files])
            os.utime(self.repo.ws_path(self.current_ws_name), (now, now))
            self._refresh_ws_view()
            self.update_workspace_counts_in_place()
        else:
            # Copy only updates target B; keep A's relative order untouched
            os.utime(target_file, (now, now))
            self.update_workspace_counts_in_place()
        action_label = "移动" if move else "添加"
        self.statusBar().showMessage(f"已{action_label} {added} 个文件到 [{target_ws}]")

    def toggle_sidebar(self):
        vis = not self.left_card.isVisible()
        self.left_card.setVisible(vis)
        if self.pages.currentIndex() == 0:
            self._ws_sidebar_visible = vis
        else:
            self._hist_sidebar_visible = vis
            self._schedule_once(0, lambda: self._auto_fit_columns(self.hist_table))

    def _on_hist_drag_state(self, active: bool):
        if active:
            if self.pages.currentIndex() == 1 and not self.left_card.isVisible():
                self._auto_opened_hist_sidebar = True
                self.left_card.setVisible(True)
                QApplication.processEvents()
        else:
            if getattr(self, "_auto_opened_hist_sidebar", False):
                self._auto_opened_hist_sidebar = False
                self._schedule_once(180, self._collapse_auto_hist_sidebar)

    def _collapse_auto_hist_sidebar(self):
        if self.pages.currentIndex() == 1 and not self._hist_sidebar_visible:
            self.left_card.setVisible(False)

    # ---------------- Tab 2: Recent History ----------------
    def _on_auto_refresh_tick(self):
        if hasattr(self, "search_edit") and self.search_edit.hasFocus():
            self.auto_save_session()
            return
        self.refresh_history_tab(silent=True)

    def refresh_history_tab(self, silent: bool = False):
        max_scan = int(self.repo.config["maxScanFiles"])
        paths = pb.scan_recent_files(max_scan=max_scan)
        self.all_recent_files = [self._make_entry(p) for p in paths]
        self.filter_history()
        self.auto_save_session()
        if not silent:
            self.statusBar().showMessage(f"已刷新最近历史（扫描到 {len(self.all_recent_files)} 个文件）")

    def filter_history(self):
        kw = self.search_edit.text().strip()
        if not kw:
            self.filtered_recent_files = list(self.all_recent_files)
        else:
            scored = [(f.match_score(kw), f) for f in self.all_recent_files]
            self.filtered_recent_files = [
                f for sc, f in sorted((x for x in scored if x[0] > 0), key=lambda x: x[0], reverse=True)
            ]
        self.hist_count_badge.setText(f"{len(self.filtered_recent_files)} 项")
        self._populate_table(self.hist_table, self.filtered_recent_files)

    def auto_save_session(self):
        if self.all_recent_files:
            self.repo.save_file_list(self.repo.autosave_file, [f.path for f in self.all_recent_files])

    def manual_save_session(self):
        self.auto_save_session()
        self.statusBar().showMessage("已备份当前最近历史快照到 AutoSave.txt")

    def restore_autosaved_session(self):
        paths = [f.path for f in self.all_recent_files] if self.all_recent_files else []
        if not paths and os.path.exists(self.repo.autosave_file):
            paths = self.repo.load_file_list(self.repo.autosave_file)
        if not paths:
            QMessageBox.information(self, "提示", "暂无可恢复的近期文档记录。")
            return
        if QMessageBox.question(
            self, "恢复确认",
            "确定要按分类限流顺序恢复最近历史中的文档吗？\n(Word -> Excel -> PPT -> PDF -> 其他)"
        ) != QMessageBox.Yes:
            return
        ordered, counts = self.repo.build_ordered_restore_list(paths)
        opened = 0
        for p in ordered:
            ok, _ = pb.open_file(p)
            if ok:
                opened += 1
            time.sleep(0.15)
        self.statusBar().showMessage(
            f"已按序恢复 {opened}/{len(ordered)} 个文件 (DOC:{counts['DOC']} XLS:{counts['XLS']} PPT:{counts['PPT']})"
        )

    def restore_selected_history(self):
        paths = self._get_selected_paths(self.hist_table)
        if not paths:
            return
        opened = 0
        failed = []
        for p in paths:
            ok, err = pb.open_file(p)
            if ok:
                opened += 1
            else:
                failed.append(f"{os.path.basename(p)} ({err})")
        if failed:
            self.statusBar().showMessage(f"已打开 {opened} 个，失败：{failed[0]}")
        else:
            self.statusBar().showMessage(f"已打开 {opened} 个历史文件")

    def add_history_to_current_ws(self):
        paths = self._get_selected_paths(self.hist_table)
        if paths:
            self.add_paths_to_current_ws(paths)

    # ---------------- Shared Helpers & Context Menus ----------------
    def smart_enter(self):
        if self.ws_name_edit.hasFocus():
            return
        if self.pages.currentIndex() == 0:
            self.launch_selected_workspaces()
        else:
            self.restore_selected_history()

    def select_all_in_active_view(self):
        if self.pages.currentIndex() == 0:
            self.ws_table.selectAll()
        else:
            self.hist_table.selectAll()

    def open_selected_folders(self):
        table = self.ws_table if self.pages.currentIndex() == 0 else self.hist_table
        paths = self._get_selected_paths(table)
        if paths:
            pb.reveal_in_file_manager(paths)

    def copy_selected_paths(self):
        table = self.ws_table if self.pages.currentIndex() == 0 else self.hist_table
        paths = self._get_selected_paths(table)
        if paths:
            QApplication.clipboard().setText("\n".join(paths))
            self.statusBar().showMessage(f"已复制 {len(paths)} 条路径到剪贴板")

    def copy_selected_file_objects(self):
        if self.ws_name_edit.hasFocus() or self.search_edit.hasFocus():
            return
        table = self.ws_table if self.pages.currentIndex() == 0 else self.hist_table
        paths = self._get_selected_paths(table)
        if paths:
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
            QApplication.clipboard().setMimeData(mime)
            self.statusBar().showMessage(f"已复制 {len(paths)} 个文件对象到剪贴板")

    @staticmethod
    def _resolve_existing_start_dir(path: str) -> str:
        """Start at the missing file's directory, walking up parent directories until an existing folder is found."""
        cur = os.path.dirname(path) if path else ""
        while cur:
            if os.path.isdir(_win_fs_path(cur)):
                return cur
            parent = os.path.dirname(cur)
            if not parent or parent == cur:
                break
            cur = parent
        return os.path.expanduser("~")

    def _repair_missing_paths(self, missing: List[str]) -> Dict[str, str]:
        """Relocate missing workspace entries without opening them, returning {old_path: new_path}."""
        dir_map: Dict[str, str] = {}
        repaired: Dict[str, str] = {}
        all_paths = [f.path for f in self.current_ws_files]

        for old_p in missing:
            old_dir = os.path.dirname(old_p)
            fname = os.path.basename(old_p)
            new_p = ""

            if old_dir in dir_map:
                candidate = os.path.join(dir_map[old_dir], fname)
                if os.path.exists(_win_fs_path(candidate)):
                    new_p = candidate

            if not new_p:
                start_dir = self._resolve_existing_start_dir(old_p)
                chosen, _ = QFileDialog.getOpenFileName(
                    self, f"正在修复 [{fname}] - 请选择新位置", start_dir
                )
                if chosen:
                    new_p = chosen
                    new_dir = os.path.dirname(chosen)
                    if new_dir != old_dir:
                        dir_map[old_dir] = new_dir

            if new_p:
                repaired[old_p] = new_p
                all_paths = [new_p if x == old_p else x for x in all_paths]

        if repaired and self.current_ws_name:
            self.current_ws_files = [self._make_entry(p) for p in all_paths]
            self._refresh_ws_view()
            self.save_current_ws()
        return repaired

    def handle_missing_badge_click(self):
        missing = [f.path for f in self.current_ws_files if not f.exists]
        if not missing:
            return
        box = QMessageBox(self)
        box.setWindowTitle("处理缺失文件")
        box.setText(f"当前工作区有 {len(missing)} 个文件在磁盘上不存在。")
        btn_repair = box.addButton("智能重定位修复", QMessageBox.AcceptRole)
        btn_clean = box.addButton("一键清理失效记录", QMessageBox.DestructiveRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.exec_()
        clicked = box.clickedButton()
        if clicked == btn_repair:
            repaired = self._repair_missing_paths(missing)
            if repaired:
                self.statusBar().showMessage(f"已补全修复 {len(repaired)} 个缺失文件路径（未自动打开）")
            else:
                self.statusBar().showMessage("未修改缺失文件记录")
        elif clicked == btn_clean:
            self.current_ws_files = [f for f in self.current_ws_files if f.exists]
            self._refresh_ws_view()
            self.save_current_ws()
            self.statusBar().showMessage(f"已清理 {len(missing)} 条失效记录")

    def export_current_workspace(self):
        if not self.current_ws_name:
            return
        dest, _ = QFileDialog.getSaveFileName(
            self, "导出工作区", f"{self.current_ws_name}.txt", "工作区文件 (*.txt)"
        )
        if dest:
            self.repo.save_file_list(dest, [f.path for f in self.current_ws_files])
            self.statusBar().showMessage(f"已导出工作区到 {dest}")

    def import_workspace(self):
        src, _ = QFileDialog.getOpenFileName(self, "导入工作区", "", "工作区文件 (*.txt)")
        if not src:
            return
        default_name = os.path.splitext(os.path.basename(src))[0]
        name, ok = QInputDialog.getText(self, "导入工作区", "工作区名称:", text=default_name)
        if not ok or not name.strip():
            return
        name = name.strip()
        if os.path.exists(self.repo.ws_path(name)):
            QMessageBox.warning(self, "提示", f"工作区 [{name}] 已存在。")
            return
        paths = self.repo.load_file_list(src)
        self.repo.save_file_list(self.repo.ws_path(name), paths)
        self.repo.prepend_workspace_order(name)
        self.current_ws_name = name
        self.refresh_workspace_list()
        self.on_ws_selected()
        self.statusBar().showMessage(f"已导入工作区 [{name}]（{len(paths)} 项）")

    def toggle_pin_current_workspace(self):
        if not self.current_ws_name:
            return
        pinned = self.repo.toggle_pin(self.current_ws_name)
        self.refresh_workspace_list()
        self.statusBar().showMessage(
            f"已置顶工作区 [{self.current_ws_name}]" if pinned else f"已取消置顶 [{self.current_ws_name}]"
        )

    def show_ws_list_context_menu(self, pos):
        item = self.ws_list.itemAt(pos)
        menu = QMenu(self)
        t = get_theme_tokens(getattr(self, "_applied_theme", "light"))
        ic, dc = t["icon"], t["danger"]
        if item is None:
            menu.addAction(make_icon("plus", ic), "新建工作区", lambda: self.ws_name_edit.setFocus())
            menu.addAction(make_icon("import", ic), "导入工作区...", self.import_workspace)
            menu.addAction(make_icon("sort", ic), "按最近修改排序", self.sort_workspaces_by_recent)
            menu.addSeparator()
            menu.addAction(make_icon("folder", ic), "打开工作区数据目录", lambda: pb.open_file(self.repo.session_dir))
            menu.exec_(self.ws_list.viewport().mapToGlobal(pos))
            return

        if item.data(Qt.UserRole) != self.current_ws_name:
            self.ws_list.setCurrentItem(item)

        menu.addAction(make_icon("play", ic), f"启动工作区 ({pb.fmt_shortcut('Return')})", self.launch_selected_workspaces)
        is_pinned = self.repo.is_pinned(self.current_ws_name)
        menu.addAction(make_icon("pin", ic), "取消置顶" if is_pinned else "置顶工作区", self.toggle_pin_current_workspace)
        menu.addAction(make_icon("edit", ic), f"重命名 ({pb.fmt_shortcut('F2')})", self.rename_current_workspace)
        menu.addAction(make_icon("copy", ic), "复制工作区", self.duplicate_current_workspace)
        menu.addSeparator()
        menu.addAction(make_icon("export", ic), "导出工作区...", self.export_current_workspace)
        menu.addSeparator()
        menu.addAction(make_icon("clear", ic), "清空工作区", self.clear_current_workspace)
        menu.addAction(make_icon("trash", dc), "删除工作区", self.delete_selected_workspaces)
        menu.exec_(self.ws_list.viewport().mapToGlobal(pos))

    def _stop_quick_look(self):
        proc = getattr(self, "_ql_proc", None)
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        self._ql_proc = None
        self._ql_path = ""

    def preview_selected_file(self, table: QTableWidget = None):
        if table is None:
            table = self.ws_table if self.pages.currentIndex() == 0 else self.hist_table
        paths = self._get_selected_paths(table)
        if not paths:
            return
        path = paths[0]
        if pb.is_macos():
            running = self._ql_proc is not None and self._ql_proc.poll() is None
            prev_path = self._ql_path
            self._stop_quick_look()
            if running and prev_path == path:
                return
            try:
                self._ql_proc = subprocess.Popen(
                    ["qlmanage", "-p", path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self._ql_path = path
            except Exception as e:
                self.statusBar().showMessage(f"快速预览启动失败：{e}")
            return

        dlg = QuickPreviewDialog(
            path,
            getattr(self, "_applied_theme", "light"),
            on_open_default=lambda p=path: self._batch_open_with_smart_repair([p]),
            parent=self,
        )
        dlg.exec_()

    def edit_selected_file_notes(self, table: QTableWidget = None):
        if table is None:
            table = self.ws_table if self.pages.currentIndex() == 0 else self.hist_table
        paths = self._get_selected_paths(table)
        if not paths:
            return
        existing_notes = {self.repo.get_note(p) for p in paths}
        init_text = next(iter(existing_notes)) if len(existing_notes) == 1 else ""
        prompt = f"为选中的 {len(paths)} 项设置备注（留空确定可清除）:" if len(paths) > 1 else "输入文件备注（如 已读、已完成，留空可清除）:"
        note, ok = QInputDialog.getText(self, "编辑文件备注", prompt, text=init_text)
        if not ok:
            return
        clean = note.strip()
        self.repo.set_notes(paths, clean)
        self.current_ws_files = [self._make_entry(f.path) for f in self.current_ws_files]
        self.all_recent_files = [self._make_entry(f.path) for f in self.all_recent_files]
        if self.pages.currentIndex() == 0:
            self._refresh_ws_view()
        else:
            self.filter_history()
        msg = f"已更新 {len(paths)} 项备注" if clean else f"已清除 {len(paths)} 项备注"
        self.statusBar().showMessage(msg)

    def show_ws_table_context_menu(self, pos):
        menu = QMenu(self)
        t = get_theme_tokens(getattr(self, "_applied_theme", "light"))
        ic, dc = t["icon"], t["danger"]
        if self.ws_table.itemAt(pos) is None:
            menu.addAction(make_icon("plus", ic), f"添加文件... ({pb.fmt_shortcut('Ctrl+O')})", self.browse_and_add_files)
            if not pb.is_macos():
                menu.addAction(make_icon("folder", ic), "添加文件夹...", self.browse_and_add_folder)
            menu.addAction(make_icon("copy", ic), f"粘贴路径/文件 ({pb.fmt_shortcut('Ctrl+V')})", self.paste_files_to_workspace)
            menu.exec_(self.ws_table.viewport().mapToGlobal(pos))
            return

        menu.addAction(make_icon("open", ic), "打开选中文件", self.open_selected_ws_files)
        menu.addAction(make_icon("locate", ic), f"{pb.get_reveal_action_label()} ({pb.fmt_shortcut('Ctrl+Return')})", self.open_selected_folders)
        menu.addAction(make_icon("edit", ic), f"重命名磁盘原文件 ({pb.fmt_shortcut('F2')})", self.rename_disk_file)
        menu.addAction(make_icon("edit", ic), "编辑备注...", lambda: self.edit_selected_file_notes(self.ws_table))
        menu.addSeparator()

        other_ws = [n for n, _, _ in self.repo.list_workspaces() if n != self.current_ws_name]
        if other_ws:
            add_sub = menu.addMenu(make_icon("plus", ic), "添加到其他工作区")
            move_sub = menu.addMenu(make_icon("move", ic), "移动到其他工作区")
            for n in other_ws:
                add_sub.addAction(n, lambda checked=False, t=n: self.transfer_files_to_ws(t, move=False))
                move_sub.addAction(n, lambda checked=False, t=n: self.transfer_files_to_ws(t, move=True))
        menu.addAction(make_icon("copy", ic), f"复制文件对象 ({pb.fmt_shortcut('Ctrl+C')})", self.copy_selected_file_objects)
        menu.addAction(make_icon("copy", ic), f"复制文件路径 ({pb.fmt_shortcut('Ctrl+Shift+C')})", self.copy_selected_paths)
        menu.addSeparator()
        menu.addAction(make_icon("remove", ic), f"从列表移除 ({pb.fmt_shortcut('Delete')})", self.remove_selected_ws_files)
        menu.addAction(make_icon("trash", dc), f"{pb.get_trash_action_label()}（删除磁盘原文件/文件夹）...", self.trash_selected_ws_files)
        menu.exec_(self.ws_table.viewport().mapToGlobal(pos))

    def show_hist_context_menu(self, pos):
        menu = QMenu(self)
        t = get_theme_tokens(getattr(self, "_applied_theme", "light"))
        ic = t["icon"]
        menu.addAction(make_icon("open", ic), "打开选中文件", self.restore_selected_history)
        menu.addAction(make_icon("locate", ic), f"{pb.get_reveal_action_label()} ({pb.fmt_shortcut('Ctrl+Return')})", self.open_selected_folders)
        menu.addAction(make_icon("edit", ic), "编辑备注...", lambda: self.edit_selected_file_notes(self.hist_table))
        menu.addSeparator()
        menu.addAction(make_icon("plus", ic), "添加到当前工作区", self.add_history_to_current_ws)
        all_ws = [n for n, _, _ in self.repo.list_workspaces()]
        if all_ws:
            ws_sub = menu.addMenu(make_icon("folder", ic), "添加到指定工作区")
            for n in all_ws:
                ws_sub.addAction(n, lambda checked=False, t=n: self._add_history_to_target_ws(t))
        menu.addAction(make_icon("plus", ic), f"保存为新工作区... ({pb.fmt_shortcut('Ctrl+S')})", self.save_history_as_new_workspace)
        menu.addSeparator()
        menu.addAction(make_icon("copy", ic), f"复制文件对象 ({pb.fmt_shortcut('Ctrl+C')})", self.copy_selected_file_objects)
        menu.addAction(make_icon("copy", ic), f"复制文件路径 ({pb.fmt_shortcut('Ctrl+Shift+C')})", self.copy_selected_paths)
        menu.exec_(self.hist_table.viewport().mapToGlobal(pos))

    def _add_history_to_target_ws(self, target_ws: str):
        paths = self._get_selected_paths(self.hist_table)
        if not paths:
            return
        if target_ws == self.current_ws_name:
            self.add_paths_to_current_ws(paths)
        else:
            self._transfer_paths_to_ws(target_ws, paths, move=False)

    def handle_ctrl_s(self):
        if self.pages.currentIndex() == 1:
            self.save_history_as_new_workspace()
        elif self.current_ws_name:
            self.save_current_ws()
            self.statusBar().showMessage(f"已保存工作区 [{self.current_ws_name}]")
        else:
            self.manual_save_session()

    def save_history_as_new_workspace(self):
        sel_paths = self._get_selected_paths(self.hist_table)
        if sel_paths:
            paths = sel_paths
            scope_desc = f"选中的 {len(paths)} 个文件"
        elif self.filtered_recent_files:
            paths = [f.path for f in self.filtered_recent_files]
            scope_desc = f"当前展示的 {len(paths)} 个文件"
        else:
            QMessageBox.information(self, "提示", "当前没有可保存的历史文件。")
            return

        kw = self.search_edit.text().strip() if hasattr(self, "search_edit") else ""
        clean_kw = "".join(ch for ch in kw if ch not in '\\/:*?"<>|').strip()
        default_name = f"历史-{clean_kw[:24]}" if clean_kw else time.strftime("最近历史-%m%d")

        name, ok = QInputDialog.getText(
            self, "保存为新工作区", f"将{scope_desc}保存为工作区名称:", text=default_name
        )
        if not ok or not name.strip():
            return
        name = name.strip()
        if os.path.exists(self.repo.ws_path(name)):
            if QMessageBox.question(
                self,
                "工作区已存在",
                f"工作区 [{name}] 已存在。\n是否将这 {len(paths)} 个文件合并添加到该工作区顶部？",
            ) == QMessageBox.Yes:
                self._transfer_paths_to_ws(name, paths, move=False)
            return

        self.repo.save_file_list(self.repo.ws_path(name), paths)
        self.repo.prepend_workspace_order(name)
        self.current_ws_name = name
        self.refresh_workspace_list()
        self.on_ws_selected()
        self.statusBar().showMessage(f"已将 {len(paths)} 个文件保存为新工作区 [{name}]")

    def _update_selection_status(self, table: QTableWidget):
        count = len(table.selectionModel().selectedRows())
        if count > 0:
            self.statusBar().showMessage(f"已选中 {count} 项")

    def refresh_current_view(self):
        if self.pages.currentIndex() == 0:
            self.refresh_workspace_list()
            self.on_ws_selected()
        else:
            self.refresh_history_tab()

    def focus_search(self):
        if self.pages.currentIndex() == 0:
            self.ws_filter_edit.setFocus()
            self.ws_filter_edit.selectAll()
        else:
            self.search_edit.setFocus()
            self.search_edit.selectAll()

    def show_settings_dialog(self):
        dlg = SettingsDialog(self.repo, os.path.abspath(__file__), self)
        if dlg.exec_() == QDialog.Accepted:
            dlg.apply()
            self._apply_theme()
            self.autosave_timer.setInterval(int(self.repo.config["autoSaveInterval"]) * 60 * 1000)
            self.refresh_tray_menu()
            self._register_global_hotkey()
            self.logger = configure_logging(self.repo.base_dir, str(self.repo.config.get("logLevel", "silent")))
            self.logger.info("Settings saved (theme=%s, hotkey=%s, logLevel=%s)", self.repo.config.get("themeMode"), self.repo.config.get("globalHotkey"), self.repo.config.get("logLevel"))

    def show_help_dialog(self):
        _show_help_dialog(self, self.repo, getattr(self, "_applied_theme", "light"))

    def show_changelog_dialog(self, parent=None):
        _show_changelog_dialog(parent or self, getattr(self, "_applied_theme", "light"))

    def _save_window_size(self):
        if not os.path.isdir(os.path.dirname(self.repo.ini_file)):
            return
        if not self.isMinimized() and self.width() >= 400 and self.height() >= 300:
            self.repo.config["winW"] = self.width()
            self.repo.config["winH"] = self.height()
            if hasattr(self, "splitter") and hasattr(self, "left_card") and not self.left_card.isHidden():
                sizes = self.splitter.sizes()
                if len(sizes) == 2 and sizes[0] >= 140:
                    self.repo.config["sidebarWidth"] = sizes[0]
            self.repo.save_config()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_resize_save_timer"):
            self._resize_save_timer.start(400)

    def _bring_to_front(self):
        if self.isMinimized():
            self.showNormal()
        elif not self.isVisible():
            self.show()
        self.raise_()
        self.activateWindow()
        if pb.is_macos() and QApplication.platformName() != "offscreen":
            try:
                import AppKit
                ns_app = AppKit.NSApplication.sharedApplication()
                ns_app.unhide_(None)
                ns_app.activateIgnoringOtherApps_(True)
            except Exception:
                pass

    def _hide_to_background(self):
        self._suppress_reopen_until = time.monotonic() + 0.4
        self._save_window_size()
        self.hide()
        if pb.is_macos() and QApplication.platformName() != "offscreen":
            try:
                import AppKit
                AppKit.NSApplication.sharedApplication().hide_(None)
            except Exception:
                pass

    def toggle_main_window(self):
        if self.isVisible() and self.isActiveWindow():
            self._hide_to_background()
        else:
            self._bring_to_front()

    def closeEvent(self, event):
        self._save_window_size()
        if not self.repo.config.get("minimizeOnClose", True):
            self._force_quit = True
        if self._force_quit or not event.spontaneous() or QApplication.closingDown():
            for timer in self.findChildren(QTimer):
                timer.stop()
            app = QApplication.instance()
            if app is not None:
                app.removeEventFilter(self)
            self.hotkey_mgr.unregister()
            self._stop_quick_look()
            if getattr(self, "tray", None) is not None:
                self.tray.hide()
            event.accept()
            return
        event.ignore()
        self._hide_to_background()
        if not self._tray_notified and getattr(self, "tray", None) is not None and self.tray.isVisible():
            self._schedule_once(300, self._show_tray_background_notice)

    def _show_tray_background_notice(self):
        if self._force_quit or self._tray_notified or getattr(self, "tray", None) is None or not self.tray.isVisible() or QApplication.closingDown() or self.isVisible():
            return
        hk = str(self.repo.config.get("globalHotkey", default_global_hotkey()))
        hint = f"按 {hk} 或双击托盘图标可随时唤醒" if hk and hk != "禁用" else "双击托盘图标可随时唤醒"
        self.tray.showMessage("工作区管理器 Pro 已后台常驻", hint, QSystemTrayIcon.Information, 2500)
        self._tray_notified = True

    def quit_app(self):
        self._force_quit = True
        self._save_window_size()
        for timer in self.findChildren(QTimer):
            timer.stop()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self.hotkey_mgr.unregister()
        self._stop_quick_look()
        self.auto_save_session()
        self.repo.save_config()
        if getattr(self, "tray", None) is not None:
            self.tray.hide()
        self.close()
        QApplication.quit()


def _notify_running_instance(server_name: str, action: str) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(server_name)
    if sock.waitForConnected(300):
        sock.write(action.encode("utf-8"))
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


class _FastMenuProxyStyle(QProxyStyle):
    """Eliminate Qt5 Fusion's 500ms sticky submenu close delay on Windows/Linux."""

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.SH_Menu_SubMenuPopupDelay:
            return 80
        if hint == QStyle.SH_Menu_SubMenuSloppyCloseTimeout:
            return 60
        if hint == QStyle.SH_Menu_SloppySubMenus:
            return 0
        return super().styleHint(hint, option, widget, returnData)


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    if not pb.is_macos():
        app.setStyle(_FastMenuProxyStyle("Fusion"))
    app.setApplicationName("工作区管理器 Pro")
    app.setQuitOnLastWindowClosed(False)

    server_name = "WorkspaceManagerPro_SingleInstance"
    action = "TOGGLE" if "--toggle" in sys.argv else "SHOW"
    if _notify_running_instance(server_name, action):
        sys.exit(0)

    QLocalServer.removeServer(server_name)
    server = QLocalServer()
    server.listen(server_name)

    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(sys.executable)
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    win = WorkspaceManagerWindow(base_dir)
    app.aboutToQuit.connect(lambda: setattr(win, "_force_quit", True))

    def on_new_conn():
        conn = server.nextPendingConnection()
        if conn and conn.waitForReadyRead(300):
            cmd = bytes(conn.readAll()).decode("utf-8", errors="ignore").strip()
            if cmd == "TOGGLE":
                win.toggle_main_window()
            else:
                win._bring_to_front()
            conn.close()

    server.newConnection.connect(on_new_conn)
    win._bring_to_front()
    rc = app.exec_()
    server.close()
    del server
    win._force_quit = True
    win.close()
    app.processEvents()
    del win
    app.processEvents()
    sys.exit(rc)


if __name__ == "__main__":
    main()
