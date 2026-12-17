import os

from PyQt5.QtCore import Qt, QSize
from PyQt5.QtGui import QCursor, QPixmap, QFont
from PyQt5.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QLabel,
    QDialog,
    QTextBrowser,
    QPlainTextEdit,
    QFrame,
    QStackedWidget,
)

from core import (
    WorkspaceRepo,
    APP_VERSION,
    CHANGELOG_ENTRIES,
    default_global_hotkey,
    extract_quick_preview,
)
from styles import get_theme_tokens
from hotkey_manager import check_hotkey_conflict
from icons import make_icon
from ui.widgets import CleanComboBox, CleanCheckBox, NumericStepper, HotkeyRecorderEdit
import platform_bridge as pb


def _center_dialog_on_parent(dlg: QDialog, parent: QWidget = None):
    """Center a dialog on its visible parent window (or active screen), clamped to screen bounds."""
    if parent is not None and parent.isVisible():
        target = parent.frameGeometry()
        screen = QApplication.screenAt(target.center()) or QApplication.primaryScreen()
    else:
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        target = screen.availableGeometry()
    avail = screen.availableGeometry()
    w = max(dlg.width(), dlg.sizeHint().width())
    h = max(dlg.height(), dlg.sizeHint().height())
    x = target.center().x() - w // 2
    y = target.center().y() - h // 2
    x = max(avail.left(), min(x, avail.right() - w))
    y = max(avail.top(), min(y, avail.bottom() - h))
    dlg.move(x, y)


class SettingsDialog(QDialog):
    def __init__(self, repo: WorkspaceRepo, main_script_path: str, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.main_script_path = main_script_path
        self._centered_once = False
        self.setWindowTitle("设置选项")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setFixedSize(700, 500)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 16)
        root.setSpacing(14)

        body = QHBoxLayout()
        body.setSpacing(16)

        # Left category navigation card
        nav_card = QFrame()
        nav_card.setObjectName("SettingsCard")
        nav_card.setFixedWidth(168)
        nav_layout = QVBoxLayout(nav_card)
        nav_layout.setContentsMargins(8, 10, 8, 10)
        nav_layout.setSpacing(4)

        self.nav_list = QListWidget()
        self.nav_list.setIconSize(QSize(16, 16))
        theme_name = getattr(parent, "_applied_theme", "light") if parent else "light"
        ic_color = get_theme_tokens(theme_name)["icon"]
        for icon_name, label in (
            ("open", "外观与主题"),
            ("folder", "会话与恢复"),
            ("settings", "系统与热键"),
        ):
            it = QListWidgetItem(make_icon(icon_name, ic_color, 16), f" {label}")
            self.nav_list.addItem(it)
        nav_layout.addWidget(self.nav_list)
        body.addWidget(nav_card)

        # Right stacked pages
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)

        def make_page(title: str, subtitle: str):
            page = QWidget()
            pv = QVBoxLayout(page)
            pv.setContentsMargins(0, 2, 0, 0)
            pv.setSpacing(12)

            hdr = QLabel(title)
            hdr.setObjectName("GroupTitle")
            sub = QLabel(subtitle)
            sub.setWordWrap(True)
            sub.setStyleSheet(f"color: {get_theme_tokens(theme_name)['text_sec']}; font-size: 12px;")
            pv.addWidget(hdr)
            pv.addWidget(sub)

            card = QFrame()
            card.setObjectName("SettingsCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(18, 14, 18, 14)
            cl.setSpacing(12)
            pv.addWidget(card)
            pv.addStretch()
            return page, cl

        def add_row(card_layout: QVBoxLayout, label_text: str, widget_or_layout, hint_text: str = "", divider: bool = True):
            row = QHBoxLayout()
            row.setSpacing(14)
            left_col = QVBoxLayout()
            left_col.setSpacing(2)
            lbl = QLabel(label_text)
            left_col.addWidget(lbl)
            if hint_text:
                hl = QLabel(hint_text)
                hl.setWordWrap(True)
                hl.setStyleSheet(f"color: {get_theme_tokens(theme_name)['text_sec']}; font-size: 12px;")
                left_col.addWidget(hl)
            row.addLayout(left_col, 1)
            if isinstance(widget_or_layout, QWidget):
                row.addWidget(widget_or_layout, alignment=Qt.AlignVCenter)
            else:
                row.addLayout(widget_or_layout)
            card_layout.addLayout(row)
            if divider:
                line = QFrame()
                line.setObjectName("RowDivider")
                card_layout.addWidget(line)

        # Page 0: 外观与主题
        p_appearance, c_app = make_page("外观与主题", "自定义界面字号、GitHub 浅色与 JetBrains IDEA 深色主题及窗口行为")
        self.spin_font = NumericStepper(12, 20, int(repo.config.get("fontSize", 14)))
        add_row(c_app, "界面字号 (px)", self.spin_font, "调整主界面文字与表格行高（12 ~ 20）", divider=True)

        self.combo_theme = CleanComboBox(theme=theme_name)
        self.combo_theme.setFixedWidth(220)
        self.combo_theme.addItem("跟随系统（自动）", "system")
        self.combo_theme.addItem("按时间段切换深色", "schedule")
        self.combo_theme.addItem("浅色（GitHub 风格）", "light")
        self.combo_theme.addItem("深色（JetBrains IDEA 风格）", "dark")
        cur_mode = str(repo.config.get("themeMode", "system"))
        idx_mode = self.combo_theme.findData(cur_mode)
        self.combo_theme.setCurrentIndex(idx_mode if idx_mode >= 0 else 0)
        add_row(c_app, "界面主题", self.combo_theme, "支持读取系统配置自动切换或按时间段切换", divider=True)

        self.schedule_row_widget = QWidget()
        sched_outer = QHBoxLayout(self.schedule_row_widget)
        sched_outer.setContentsMargins(0, 0, 0, 0)
        sched_outer.setSpacing(12)
        sched_left = QVBoxLayout()
        sched_left.setSpacing(2)
        lbl_sched = QLabel("深色时间段 (24 小时制)")
        self.lbl_sched_hint = QLabel("")
        self.lbl_sched_hint.setWordWrap(True)
        self.lbl_sched_hint.setStyleSheet(f"color: {get_theme_tokens(theme_name)['text_sec']}; font-size: 12px;")
        sched_left.addWidget(lbl_sched)
        sched_left.addWidget(self.lbl_sched_hint)

        sched_right = QHBoxLayout()
        sched_right.setSpacing(6)
        self.spin_dark_start = NumericStepper(0, 23, int(repo.config.get("darkStartHour", 19)))
        lbl_to = QLabel("至")
        self.spin_dark_end = NumericStepper(0, 23, int(repo.config.get("darkEndHour", 7)))
        sched_right.addWidget(self.spin_dark_start)
        sched_right.addWidget(lbl_to)
        sched_right.addWidget(self.spin_dark_end)
        sched_outer.addLayout(sched_left, 1)
        sched_outer.addLayout(sched_right)
        c_app.addWidget(self.schedule_row_widget)

        self.schedule_div = QFrame()
        self.schedule_div.setObjectName("RowDivider")
        c_app.addWidget(self.schedule_div)

        def _update_sched_hint():
            s = self.spin_dark_start.value()
            e = self.spin_dark_end.value()
            if s > e:
                self.lbl_sched_hint.setText(f"每日 {s:02d}:00 至次日 {e:02d}:00 自动切换为深色主题")
            elif s < e:
                self.lbl_sched_hint.setText(f"每日 {s:02d}:00 至当日 {e:02d}:00 自动切换为深色主题")
            else:
                self.lbl_sched_hint.setText("开始与结束时间相同，将保持浅色主题")

        def _toggle_schedule_visibility():
            is_sched = self.combo_theme.currentData() == "schedule"
            self.schedule_row_widget.setVisible(is_sched)
            self.schedule_div.setVisible(is_sched)
            _update_sched_hint()

        self.spin_dark_start.spin.valueChanged.connect(lambda _: _update_sched_hint())
        self.spin_dark_end.spin.valueChanged.connect(lambda _: _update_sched_hint())
        self.combo_theme.currentIndexChanged.connect(_toggle_schedule_visibility)
        _toggle_schedule_visibility()

        self.chk_hide_after_launch = CleanCheckBox("启动工作区后自动隐藏主窗口")
        self.chk_hide_after_launch.setChecked(bool(repo.config.get("hideAfterLaunch", False)))
        c_app.addWidget(self.chk_hide_after_launch)

        # Page 1: 会话与恢复
        p_session, c_sess = make_page("会话与恢复", "控制最近历史文件扫描数量、自动快照频率与分类恢复上限")
        limits_grid = QGridLayout()
        limits_grid.setHorizontalSpacing(10)
        limits_grid.setVerticalSpacing(8)
        self.spin_word = NumericStepper(0, 50, int(repo.config["restoreWpsCount"]))
        self.spin_excel = NumericStepper(0, 50, int(repo.config["restoreEtCount"]))
        self.spin_ppt = NumericStepper(0, 50, int(repo.config["restoreWppCount"]))
        self.spin_pdf = NumericStepper(0, 50, int(repo.config.get("restorePdfCount", 3)))
        items = (
            ("Word", self.spin_word, 0, 0),
            ("Excel", self.spin_excel, 0, 2),
            ("PPT", self.spin_ppt, 1, 0),
            ("PDF", self.spin_pdf, 1, 2),
        )
        for tag, stepper, r, c in items:
            t_lbl = QLabel(tag)
            t_lbl.setStyleSheet(f"color: {get_theme_tokens(theme_name)['text_sec']}; font-size: 12px;")
            limits_grid.addWidget(t_lbl, r, c, alignment=Qt.AlignRight | Qt.AlignVCenter)
            limits_grid.addWidget(stepper, r, c + 1, alignment=Qt.AlignVCenter)
        add_row(c_sess, "恢复数量上限", limits_grid, "按类型限流打开，避免恢复过多文档卡顿", divider=True)

        self.spin_scan = NumericStepper(10, 200, int(repo.config["maxScanFiles"]))
        add_row(c_sess, "最近文件最大扫描数", self.spin_scan, "「最近历史」标签页最多扫描的近期文档条数", divider=True)

        self.spin_interval = NumericStepper(1, 60, int(repo.config["autoSaveInterval"]))
        add_row(c_sess, "最近历史自动刷新间隔 (分钟)", self.spin_interval, "定时后台刷新近期文档并静默备份快照", divider=False)

        # Page 2: 系统与热键
        p_sys, c_sys = make_page("系统与热键", "配置全局唤醒快捷键、系统托盘驻留及开机自动启动")
        hk_outer = QHBoxLayout()
        hk_outer.setSpacing(12)
        hk_left = QVBoxLayout()
        hk_left.setSpacing(2)
        hk_lbl = QLabel("全局唤醒快捷键")
        self.hk_status_label = QLabel("")
        self.hk_status_label.setAlignment(Qt.AlignLeft)
        self.hk_status_label.setWordWrap(True)
        self._hotkey_level = "ok"
        hk_left.addWidget(hk_lbl)
        hk_left.addWidget(self.hk_status_label)

        hk_row = QHBoxLayout()
        hk_row.setSpacing(6)
        self.hotkey_edit = HotkeyRecorderEdit(
            str(repo.config.get("globalHotkey", default_global_hotkey())),
            on_changed=self._on_hotkey_changed,
        )
        self.hotkey_edit.setFixedWidth(180)
        btn_clear_hk = QPushButton("禁用")
        btn_clear_hk.setFixedHeight(32)
        btn_clear_hk.clicked.connect(self.hotkey_edit.clear_hotkey)
        hk_row.addWidget(self.hotkey_edit, alignment=Qt.AlignVCenter)
        hk_row.addWidget(btn_clear_hk, alignment=Qt.AlignVCenter)

        hk_outer.addLayout(hk_left, 1)
        hk_outer.addLayout(hk_row)
        c_sys.addLayout(hk_outer)

        div1 = QFrame()
        div1.setObjectName("RowDivider")
        c_sys.addWidget(div1)

        self.chk_min_on_close = CleanCheckBox("点击窗口关闭按钮时隐藏到系统托盘（推荐）")
        self.chk_min_on_close.setChecked(bool(repo.config.get("minimizeOnClose", True)))
        c_sys.addWidget(self.chk_min_on_close)

        div2 = QFrame()
        div2.setObjectName("RowDivider")
        c_sys.addWidget(div2)

        self.chk_autostart = CleanCheckBox("开机自动启动")
        self.chk_autostart.setChecked(pb.is_in_autostart())
        c_sys.addWidget(self.chk_autostart)

        div3 = QFrame()
        div3.setObjectName("RowDivider")
        c_sys.addWidget(div3)

        log_row = QHBoxLayout()
        log_row.setSpacing(12)
        log_left = QVBoxLayout()
        log_left.setSpacing(2)
        log_lbl = QLabel("运行日志级别")
        log_lbl.setStyleSheet("font-weight: 600;")
        log_sub = QLabel("默认静默不落盘；开启后记录到数据目录 workspace_manager.log")
        log_sub.setObjectName("SubHint")
        log_sub.setWordWrap(True)
        log_sub.setToolTip(os.path.join(repo.base_dir, "workspace_manager.log"))
        log_left.addWidget(log_lbl)
        log_left.addWidget(log_sub)
        self.combo_log = CleanComboBox(theme=theme_name)
        self.combo_log.setFixedWidth(185)
        self.combo_log.addItem("静默 (Silent)", "silent")
        self.combo_log.addItem("仅错误 (ERROR)", "error")
        self.combo_log.addItem("常规运行 (INFO)", "info")
        self.combo_log.addItem("详细调试 (DEBUG)", "debug")
        cur_log = str(repo.config.get("logLevel", "silent")).lower()
        lidx = self.combo_log.findData(cur_log)
        self.combo_log.setCurrentIndex(lidx if lidx >= 0 else 0)
        log_row.addLayout(log_left, 1)
        log_row.addWidget(self.combo_log, alignment=Qt.AlignVCenter)
        c_sys.addLayout(log_row)

        self._on_hotkey_changed(self.hotkey_edit.hotkey_value)

        if pb.is_macos():
            hint_text = "提示：点击快捷键输入框后直接按下组合键；基于系统原生热键接口，无需辅助功能权限即可后台唤醒。"
        elif pb.is_windows():
            hint_text = "提示：点击快捷键输入框后直接按下组合键，系统会自动检测与其他软件的热键冲突。"
        else:
            hint_text = "提示：点击快捷键输入框后直接按下组合键；若处于 Wayland 环境，可将系统快捷键绑定到 --toggle。"
        hk_hint = QLabel(hint_text)
        hk_hint.setWordWrap(True)
        hk_hint.setStyleSheet(f"color: {get_theme_tokens(theme_name)['text_sec']}; font-size: 12px; padding: 2px 2px 0 2px;")
        p_sys.layout().insertWidget(p_sys.layout().count() - 1, hk_hint)

        self.stack.addWidget(p_appearance)
        self.stack.addWidget(p_session)
        self.stack.addWidget(p_sys)
        self.nav_list.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav_list.setCurrentRow(0)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.setFixedHeight(32)
        btn_cancel.setMinimumWidth(88)
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("保存设置")
        btn_ok.setObjectName("PrimaryBtn")
        btn_ok.setFixedHeight(32)
        btn_ok.setMinimumWidth(96)
        btn_ok.clicked.connect(self._on_save_clicked)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_ok)
        root.addLayout(btn_row)

    def _on_hotkey_changed(self, hk: str):
        level, msg = check_hotkey_conflict(hk)
        self._hotkey_level = level
        color = {"ok": "#059669", "warn": "#D97706", "error": "#DC2626"}.get(level, "#6B7280")
        self.hk_status_label.setStyleSheet(f"color: {color}; font-size: 12px;")
        self.hk_status_label.setText(msg)

    def _on_save_clicked(self):
        if self._hotkey_level == "error":
            QMessageBox.warning(self, "快捷键冲突", self.hk_status_label.text() + "\n请重新按下其他快捷键组合或点击“禁用”。")
            return
        self.accept()

    def apply(self):
        self.repo.config["restoreWpsCount"] = self.spin_word.value()
        self.repo.config["restoreEtCount"] = self.spin_excel.value()
        self.repo.config["restoreWppCount"] = self.spin_ppt.value()
        self.repo.config["restorePdfCount"] = self.spin_pdf.value()
        self.repo.config["maxScanFiles"] = self.spin_scan.value()
        self.repo.config["autoSaveInterval"] = self.spin_interval.value()
        self.repo.config["fontSize"] = self.spin_font.value()
        self.repo.config["themeMode"] = self.combo_theme.currentData() or "system"
        self.repo.config["darkStartHour"] = self.spin_dark_start.value()
        self.repo.config["darkEndHour"] = self.spin_dark_end.value()
        self.repo.config["globalHotkey"] = self.hotkey_edit.hotkey_value
        self.repo.config["hideAfterLaunch"] = self.chk_hide_after_launch.isChecked()
        self.repo.config["minimizeOnClose"] = self.chk_min_on_close.isChecked()
        self.repo.config["logLevel"] = self.combo_log.currentData() or "silent"
        self.repo.save_config()

        want_auto = self.chk_autostart.isChecked()
        if want_auto != pb.is_in_autostart():
            pb.toggle_autostart(self.main_script_path)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._centered_once:
            self._centered_once = True
            _center_dialog_on_parent(self, self.parentWidget())




def show_changelog_dialog(parent: QWidget, theme_name: str = "light"):
    dlg = QDialog(parent)
    dlg.setWindowTitle("更新日志 (Changelog)")
    dlg.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
    dlg.resize(560, 440)
    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(16, 16, 16, 16)
    layout.setSpacing(10)
    t = get_theme_tokens(theme_name)
    txt = QTextBrowser()
    txt.setOpenExternalLinks(False)
    txt.setStyleSheet(
        f"QTextBrowser {{ background: {t['bg_card']}; border: 1px solid {t['border_light']}; border-radius: 8px; padding: 14px; color: {t['text']}; }}"
    )
    sections = []
    for ver, date_str, items in CHANGELOG_ENTRIES:
        li_html = "".join(f"<li style='margin: 4px 0; color:{t['text']};'>{item}</li>" for item in items)
        sections.append(
            f"<div style='margin-bottom: 14px;'>"
            f"<div style='margin-bottom: 6px;'>"
            f"<span style='background:{t['badge_bg']}; color:{t['badge_text']}; font-weight:600; padding:2px 8px; border-radius:6px;'>v{ver}</span>"
            f"<span style='color:{t['text_sec']}; font-size:12px; margin-left:8px;'>{date_str}</span>"
            f"</div>"
            f"<ul style='margin: 4px 0 0 18px; padding: 0;'>{li_html}</ul>"
            f"</div>"
        )
    txt.setHtml(f"<div style='font-size:13.5px; line-height:1.55;'>{''.join(sections)}</div>")
    layout.addWidget(txt)

    btn_row = QHBoxLayout()
    btn_row.addStretch()
    btn_ok = QPushButton("关闭")
    btn_ok.setFixedHeight(30)
    btn_ok.clicked.connect(dlg.accept)
    btn_row.addWidget(btn_ok)
    layout.addLayout(btn_row)
    _center_dialog_on_parent(dlg, parent)
    dlg.exec_()


class QuickPreviewDialog(QDialog):
    """Lightweight Spacebar Quick Look dialog for Windows/Linux."""

    def __init__(self, path: str, theme_name: str = "light", on_open_default=None, parent=None):
        super().__init__(parent)
        self.file_path = path
        self.on_open_default = on_open_default
        t = get_theme_tokens(theme_name)
        name = os.path.basename(path) or path
        self.setWindowTitle(f"快速预览 - {name}")
        self.resize(700, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title_lbl = QLabel(name)
        title_lbl.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {t['text_strong']};")
        kind, content = extract_quick_preview(path)
        kind_map = {
            "dir": "文件夹",
            "image": "图片预览",
            "text": "文本 / 代码",
            "docx": "Word 摘要",
            "xlsx": "Excel 摘要",
            "pdf": "PDF 文本摘要",
            "missing": "文件缺失",
            "binary": "文件信息",
        }
        badge = QLabel(kind_map.get(kind, "预览"))
        badge.setObjectName("BadgeLabel")
        header.addWidget(title_lbl, 1)
        header.addWidget(badge)
        layout.addLayout(header)

        path_lbl = QLabel(path)
        path_lbl.setStyleSheet(f"color: {t['text_sec']}; font-size: 12px;")
        path_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(path_lbl)

        if kind == "image":
            img_lbl = QLabel()
            img_lbl.setAlignment(Qt.AlignCenter)
            img_lbl.setStyleSheet(
                f"background-color: {t['bg_card']}; border: 1px solid {t['border_light']}; border-radius: 8px; padding: 8px;"
            )
            pix = QPixmap(content)
            if not pix.isNull():
                img_lbl.setPixmap(pix.scaled(640, 380, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                img_lbl.setText("无法加载图片预览")
            layout.addWidget(img_lbl, 1)
        else:
            viewer = QPlainTextEdit()
            viewer.setReadOnly(True)
            viewer.setPlainText(content)
            mono = QFont("Menlo" if pb.is_macos() else ("Consolas" if pb.is_windows() else "Monospace"))
            mono.setPointSize(11 if pb.is_windows() else 12)
            viewer.setFont(mono)
            viewer.setStyleSheet(
                f"QPlainTextEdit {{ background-color: {t['bg_card']}; color: {t['text']}; "
                f"border: 1px solid {t['border_light']}; border-radius: 8px; padding: 10px; }}"
            )
            layout.addWidget(viewer, 1)

        footer = QHBoxLayout()
        hint_lbl = QLabel("Space / Esc 关闭   ·   Enter 用默认程序打开")
        hint_lbl.setStyleSheet(f"color: {t['text_muted']}; font-size: 12px;")
        btn_open = QPushButton("打开文件")
        btn_open.setObjectName("PrimaryBtn")
        btn_open.clicked.connect(self._open_and_close)
        btn_close = QPushButton("关闭")
        btn_close.clicked.connect(self.accept)
        footer.addWidget(hint_lbl)
        footer.addStretch()
        footer.addWidget(btn_open)
        footer.addWidget(btn_close)
        layout.addLayout(footer)
        _center_dialog_on_parent(self, parent)

    def _open_and_close(self):
        self.accept()
        if self.on_open_default:
            self.on_open_default()

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key_Space, Qt.Key_Escape):
            self.accept()
            event.accept()
            return
        if key in (Qt.Key_Return, Qt.Key_Enter):
            self._open_and_close()
            event.accept()
            return
        super().keyPressEvent(event)


def show_help_dialog(parent: QWidget, repo: WorkspaceRepo, theme_name: str = "light"):
    dlg = QDialog(parent)
    dlg.setWindowTitle("使用帮助")
    dlg.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
    dlg.resize(620, 600)
    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(16, 16, 16, 16)
    t = get_theme_tokens(theme_name)
    txt = QTextBrowser()
    txt.setOpenExternalLinks(False)
    txt.setStyleSheet(
        f"QTextBrowser {{ background: {t['bg_card']}; border: 1px solid {t['border_light']}; border-radius: 8px; padding: 12px; color: {t['text']}; }}"
    )
    f = pb.fmt_shortcut
    hk = str(repo.config.get("globalHotkey", default_global_hotkey()))
    reveal_desc = pb.get_reveal_action_label()
    if pb.is_macos():
        hist_short = "自动扫描 Spotlight 近期文档"
        add_key = f("Ctrl+O")
        tray_desc = "隐藏到菜单栏"
        tab_key = f"{f('Ctrl+1')} / {f('Ctrl+2')}"
    elif pb.is_windows():
        hist_short = "自动读取 WPS 与系统近期文档"
        add_key = f"{f('Ctrl+O')} / Insert"
        tray_desc = "隐藏到系统托盘"
        tab_key = f"{f('Ctrl+Tab')} / {f('Ctrl+1')} / {f('Ctrl+2')}"
    else:
        hist_short = "自动解析 WPS 与系统近期文档"
        add_key = f"{f('Ctrl+O')} / Insert"
        tray_desc = "隐藏到系统托盘"
        tab_key = f"{f('Ctrl+Tab')} / {f('Ctrl+1')} / {f('Ctrl+2')}"

    def row(key_str: str, desc: str) -> str:
        return (
            f"<tr>"
            f"<td style='padding: 4px 12px 4px 0; white-space: nowrap;'>"
            f"<code style='background:{t['code_bg']}; border:1px solid {t['border']}; padding:2px 6px; border-radius:4px; color:{t['text_strong']};'>{key_str}</code>"
            f"</td>"
            f"<td style='padding: 4px 0; color:{t['text']};'>{desc}</td>"
            f"</tr>"
        )

    f2_desc = "重命名当前工作区或选中文件/文件夹（Mac 笔记本可按 Fn+F2）" if pb.is_macos() else "重命名当前工作区或选中文件/文件夹"
    copy_mod = "Option" if pb.is_macos() else "Ctrl"
    html = f"""
    <div style='font-size:13.5px; line-height:1.55; color:{t['text']};'>
      <h3 style='margin:0 0 8px 0; color:{t['text_strong']};'>工作区管理器 Pro <span style='font-size:12px; background-color:{t['badge_bg']}; color:{t['badge_text']}; padding:1px 7px; border-radius:8px; font-weight:600;'>v{APP_VERSION}</span> — {pb.get_os_display_name()} 版</h3>
      <div style='margin:0 0 10px 0; color:{t['text_sec']};'>
        <p style='margin:2px 0;'>• <b>工作区：</b>左侧支持拖动调序与置顶；文件拖放或 {f('Ctrl+V')} 添加，拖到左侧默认移动（按住 {copy_mod} 复制），右键可编辑备注</p>
        <p style='margin:2px 0;'>• <b>最近历史：</b>{hist_short}；拖起自动弹出工作区栏，{f('Ctrl+S')} 存为新工作区</p>
        <p style='margin:2px 0;'>• <b>极速过滤：</b>列表内直接打字，支持全拼/首字母、备注检索（空格 与、| 或、! 排除、ext: 扩展名）</p>
        <p style='margin:2px 0;'>• <b>主题热键：</b>GitHub 浅色 / IDEA 深色；全局热键 <b>{hk}</b> 可在「设置」按压录制</p>
      </div>

      <h4 style='margin:12px 0 4px 0; color:{t['text_strong']};'>1. 全局与窗口控制</h4>
      <table cellspacing='0' cellpadding='0'>
        {row(hk, "全局唤醒 / 隐藏主窗口")}
        {row("Esc", f"优先清空当前过滤框；为空时{tray_desc}")}
        {row(f("Ctrl+Q"), "完全退出软件")}
        {row(f("Ctrl+,"), "打开设置选项")}
        {row("F1", "打开使用帮助")}
      </table>

      <h4 style='margin:12px 0 4px 0; color:{t['text_strong']};'>2. 导航与全键盘检索</h4>
      <table cellspacing='0' cellpadding='0'>
        {row(tab_key, "切换「工作区管理 / 最近历史」")}
        {row(f("Ctrl+F"), "聚焦当前页过滤/搜索框")}
        {row("直接打字", "在文件列表中直接输入并即时过滤")}
        {row("↓ / " + f("Return"), "从过滤框选首项 / 直接打开文件")}
        {row(f("Ctrl+B"), "折叠 / 展开左侧工作区栏")}
        {row(f("Ctrl+L"), "快速聚焦工作区文件列表")}
        {row("F5", "刷新当前列表")}
      </table>

      <h4 style='margin:12px 0 4px 0; color:{t['text_strong']};'>3. 工作区与文件操作</h4>
      <table cellspacing='0' cellpadding='0'>
        {row("F2", f2_desc)}
        {row(add_key, "添加文件或文件夹到当前工作区")}
        {row(f("Alt+Up") + " / " + f("Alt+Down"), "上移 / 下移选中文件顺序")}
        {row(f("Return"), "启动选中工作区或文件")}
        {row("Space", "快速预览选中文件（不启动外部程序）")}
        {row(f("Ctrl+Return"), reveal_desc)}
        {row(f("Delete"), "从工作区移除记录（不删原文件）")}
        {row(f("Ctrl+Z"), "撤销最近一次从工作区移除的文件")}
      </table>

      <h4 style='margin:12px 0 4px 0; color:{t['text_strong']};'>4. 会话恢复与剪贴板</h4>
      <table cellspacing='0' cellpadding='0'>
        {row(f("Ctrl+S"), "最近历史中将选中/过滤文件存为新工作区；工作区页保存列表")}
        {row(f("Ctrl+R"), "按分类限流恢复会话")}
        {row(f("Ctrl+A"), "全选当前列表")}
        {row(f("Ctrl+C"), "复制选中文件对象")}
        {row(f("Ctrl+Shift+C"), "复制选中文件路径")}
        {row(f("Ctrl+V"), "粘贴路径/文件到当前工作区")}
      </table>

      <h4 style='margin:12px 0 4px 0; color:{t['text_strong']};'>5. 过滤与搜索语法示例（默认只匹配文件名）</h4>
      <table cellspacing='0' cellpadding='0'>
        {row("tjbg / tijian", "拼音首字母或全拼匹配（如《体检报告.pdf》）")}
        {row("tj pdf", "空格表示「与」：文件名同时包含体检与 pdf")}
        {row("doc|xlsx", "竖线表示「或」：匹配 Word 或 Excel 文件")}
        {row("pdf !2024", "感叹号表示「排除」：含 pdf 但不含 2024")}
        {row("ext:pdf / ext:doc,wps", "按扩展名精准过滤（支持逗号多选与 !ext: 排除）")}
        {row("desktop/ 报告", "含 / 或 path: 时按完整路径匹配（如 path:项目）")}
      </table>
    </div>
    """
    txt.setHtml(html)
    layout.addWidget(txt)

    footer = QHBoxLayout()
    ver_lbl = QLabel(f"当前版本：v{APP_VERSION}")
    ver_lbl.setStyleSheet(f"color: {t['text_sec']}; font-size: 12px;")
    btn_changelog = QPushButton("查看更新日志")
    btn_changelog.setFixedHeight(30)
    btn_changelog.clicked.connect(lambda: show_changelog_dialog(dlg, theme_name))
    btn_close = QPushButton("关闭")
    btn_close.setFixedHeight(30)
    btn_close.clicked.connect(dlg.accept)
    footer.addWidget(ver_lbl)
    footer.addStretch()
    footer.addWidget(btn_changelog)
    footer.addWidget(btn_close)
    layout.addLayout(footer)
    _center_dialog_on_parent(dlg, parent)
    dlg.exec_()


class QuickPreviewDialog(QDialog):
    """Lightweight Spacebar Quick Look dialog for Windows/Linux."""

    def __init__(self, path: str, theme_name: str = "light", on_open_default=None, parent=None):
        super().__init__(parent)
        self.file_path = path
        self.on_open_default = on_open_default
        t = get_theme_tokens(theme_name)
        name = os.path.basename(path) or path
        self.setWindowTitle(f"快速预览 - {name}")
        self.resize(700, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title_lbl = QLabel(name)
        title_lbl.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {t['text_strong']};")
        kind, content = extract_quick_preview(path)
        kind_map = {
            "dir": "文件夹",
            "image": "图片预览",
            "text": "文本 / 代码",
            "docx": "Word 摘要",
            "xlsx": "Excel 摘要",
            "pdf": "PDF 文本摘要",
            "missing": "文件缺失",
            "binary": "文件信息",
        }
        badge = QLabel(kind_map.get(kind, "预览"))
        badge.setObjectName("BadgeLabel")
        header.addWidget(title_lbl, 1)
        header.addWidget(badge)
        layout.addLayout(header)

        path_lbl = QLabel(path)
        path_lbl.setStyleSheet(f"color: {t['text_sec']}; font-size: 12px;")
        path_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(path_lbl)

        if kind == "image":
            img_lbl = QLabel()
            img_lbl.setAlignment(Qt.AlignCenter)
            img_lbl.setStyleSheet(
                f"background-color: {t['bg_card']}; border: 1px solid {t['border_light']}; border-radius: 8px; padding: 8px;"
            )
            pix = QPixmap(content)
            if not pix.isNull():
                img_lbl.setPixmap(pix.scaled(640, 380, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                img_lbl.setText("无法加载图片预览")
            layout.addWidget(img_lbl, 1)
        else:
            viewer = QPlainTextEdit()
            viewer.setReadOnly(True)
            viewer.setPlainText(content)
            mono = QFont("Menlo" if pb.is_macos() else ("Consolas" if pb.is_windows() else "Monospace"))
            mono.setPointSize(11 if pb.is_windows() else 12)
            viewer.setFont(mono)
            viewer.setStyleSheet(
                f"QPlainTextEdit {{ background-color: {t['bg_card']}; color: {t['text']}; "
                f"border: 1px solid {t['border_light']}; border-radius: 8px; padding: 10px; }}"
            )
            layout.addWidget(viewer, 1)

        footer = QHBoxLayout()
        hint_lbl = QLabel("Space / Esc 关闭   ·   Enter 用默认程序打开")
        hint_lbl.setStyleSheet(f"color: {t['text_muted']}; font-size: 12px;")
        btn_open = QPushButton("打开文件")
        btn_open.setObjectName("PrimaryBtn")
        btn_open.clicked.connect(self._open_and_close)
        btn_close = QPushButton("关闭")
        btn_close.clicked.connect(self.accept)
        footer.addWidget(hint_lbl)
        footer.addStretch()
        footer.addWidget(btn_open)
        footer.addWidget(btn_close)
        layout.addLayout(footer)
        _center_dialog_on_parent(self, parent)

    def _open_and_close(self):
        self.accept()
        if self.on_open_default:
            self.on_open_default()

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key_Space, Qt.Key_Escape):
            self.accept()
            event.accept()
            return
        if key in (Qt.Key_Return, Qt.Key_Enter):
            self._open_and_close()
            event.accept()
            return
        super().keyPressEvent(event)

