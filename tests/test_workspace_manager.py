import os
import sys
import time
import tempfile
import unittest
from unittest.mock import patch

from PyQt5.QtCore import Qt, QEvent, QPoint
from PyQt5.QtGui import QKeyEvent, QMouseEvent
from PyQt5.QtWidgets import QApplication, QTableWidgetItem, QMessageBox

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core import (
    APP_VERSION,
    CHANGELOG_ENTRIES,
    FileEntry,
    WorkspaceRepo,
    format_size,
    get_file_type_group,
    resolve_data_dir,
    resolve_effective_theme,
    default_global_hotkey,
    configure_logging,
    _clean_imported_path,
    _win_fs_path,
)
from hotkey_manager import (
    GlobalHotkeyManager,
    check_hotkey_conflict,
    to_pynput_hotkey,
    _parse_carbon_combo,
)
import platform_bridge as pb
from main import (
    DropFileTable,
    NumericStepper,
    SettingsDialog,
    WorkspaceManagerWindow,
    _is_copy_drag,
)


_APP = None


def get_qapp():
    global _APP
    if _APP is None:
        _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def _cleanup_window(win):
    if win is None:
        return
    win._force_quit = True
    win.close()
    win.deleteLater()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


class TestCore(unittest.TestCase):
    def test_format_size(self):
        self.assertEqual(format_size(512), "512 B")
        self.assertEqual(format_size(2048), "2.0 KB")
        self.assertEqual(format_size(5 * 1024 * 1024), "5.00 MB")

    def test_file_type_group(self):
        self.assertEqual(get_file_type_group("docx"), "DOC")
        self.assertEqual(get_file_type_group(".xlsx"), "XLS")
        self.assertEqual(get_file_type_group("dps"), "PPT")
        self.assertEqual(get_file_type_group("py"), "CODE")
        self.assertEqual(get_file_type_group("unknownext"), "OTHER")

    def test_folder_shallow_mtime(self):
        with tempfile.TemporaryDirectory() as td:
            os.utime(td, (1000000, 1000000))
            child = os.path.join(td, "child.txt")
            with open(child, "w", encoding="utf-8") as f:
                f.write("data")
            now = time.time()
            os.utime(child, (now, now))
            entry = FileEntry.from_path(td)
            self.assertTrue(entry.exists)
            self.assertEqual(entry.size_str, "<文件夹>")
            self.assertGreaterEqual(entry.mtime, now - 1)

    def test_pinyin_and_keyword_matching(self):
        with tempfile.TemporaryDirectory() as td:
            sub = os.path.join(td, "secret_archive")
            os.makedirs(sub, exist_ok=True)
            p = os.path.join(sub, "交易码识别规则.xlsx")
            p2 = os.path.join(sub, "识别交易码.xlsx")
            for fp in (p, p2):
                with open(fp, "w", encoding="utf-8") as f:
                    f.write("x")
            entry = FileEntry.from_path(p)
            entry2 = FileEntry.from_path(p2)
            self.assertTrue(entry.matches("交易码"))
            self.assertTrue(entry.matches("jiaoyima"))
            self.assertTrue(entry.matches("jym"))
            self.assertTrue(entry.matches("jym xlsx"))
            self.assertTrue(entry.matches("doc|xlsx"))
            self.assertFalse(entry.matches("jym !xlsx"))
            # Everything-style: parent dir name is ignored unless '/' or 'path:' is used
            self.assertFalse(entry.matches("secret_archive"))
            self.assertTrue(entry.matches("secret_archive/"))
            self.assertTrue(entry.matches("path:secret_archive"))
            # Relevance ranking: prefix match beats mid-string match
            self.assertGreater(entry.match_score("交易码"), entry2.match_score("交易码"))
            self.assertFalse(entry.matches("不存在关键词"))

            # ext: extension filtering (single, comma-list, negated, and non-matching folders)
            self.assertTrue(entry.matches("ext:xlsx"))
            self.assertTrue(entry.matches("ext:.xlsx"))
            self.assertTrue(entry.matches("ext:doc,xlsx,et"))
            self.assertTrue(entry.matches("ext:xlsx 交易码"))
            self.assertFalse(entry.matches("ext:pdf"))
            self.assertFalse(entry.matches("!ext:xlsx"))
            self.assertTrue(entry.matches("!ext:pdf"))
            dir_like_pdf = os.path.join(sub, "folder.pdf")
            os.makedirs(dir_like_pdf, exist_ok=True)
            self.assertFalse(FileEntry.from_path(dir_like_pdf).matches("ext:pdf"))

    def test_workspace_repo_pin_sort_and_restore_limits(self):
        with tempfile.TemporaryDirectory() as td:
            # Mark portable so WorkspaceRepo writes directly inside td
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            repo = WorkspaceRepo(td)
            self.assertEqual(resolve_data_dir(td), td)

            f1 = os.path.join(td, "a.docx")
            f2 = os.path.join(td, "b.docx")
            f3 = os.path.join(td, "c.xlsx")
            f4 = os.path.join(td, "d.pptx")
            f5 = os.path.join(td, "e.pdf")
            f6 = os.path.join(td, "f.pdf")
            for p in (f1, f2, f3, f4, f5, f6):
                with open(p, "w") as fh:
                    fh.write("1")

            repo.save_file_list(repo.ws_path("WS_Normal"), [f1])
            repo.save_file_list(repo.ws_path("WS_Pinned"), [f2])
            now = time.time()
            os.utime(repo.ws_path("WS_Pinned"), (now - 10, now - 10))
            os.utime(repo.ws_path("WS_Normal"), (now, now))

            repo.toggle_pin("WS_Pinned")
            ws_list = repo.list_workspaces()
            self.assertEqual(ws_list[0][0], "WS_Pinned")
            self.assertTrue(ws_list[0][2])
            self.assertEqual(ws_list[1][0], "WS_Normal")
            self.assertFalse(ws_list[1][2])

            repo.config["restoreWpsCount"] = 1
            repo.config["restoreEtCount"] = 1
            repo.config["restoreWppCount"] = 1
            repo.config["restorePdfCount"] = 1
            ordered, counts = repo.build_ordered_restore_list([f6, f5, f4, f3, f1, f2])
            self.assertEqual(counts["DOC"], 1)
            self.assertEqual(counts["XLS"], 1)
            self.assertEqual(counts["PPT"], 1)
            self.assertEqual(counts["PDF"], 1)
            self.assertEqual(ordered, [f1, f3, f4, f6])


class TestHotkeyAndPlatform(unittest.TestCase):
    def test_to_pynput_hotkey(self):
        self.assertEqual(to_pynput_hotkey("Alt+W"), "<alt>+w")
        self.assertEqual(to_pynput_hotkey("Ctrl+Shift+Space"), "<ctrl>+<shift>+<space>")
        self.assertEqual(to_pynput_hotkey("禁用"), "")

    def test_conflict_detection(self):
        self.assertEqual(check_hotkey_conflict("Alt+W")[0], "ok")
        self.assertEqual(check_hotkey_conflict("禁用")[0], "ok")
        self.assertEqual(check_hotkey_conflict("Cmd+F")[0], "warn")
        if pb.is_macos():
            self.assertEqual(check_hotkey_conflict("Cmd+Space")[0], "error")
            flags, kc = _parse_carbon_combo("Ctrl+Cmd+W")
            self.assertNotEqual(flags, 0)
            self.assertEqual(kc, 13)

    def test_open_nonexistent_file(self):
        ok, err = pb.open_file("/nonexistent/path/to/file.txt")
        self.assertFalse(ok)
        self.assertIn("不存在", err)

    def test_shortcut_formatting(self):
        if pb.is_macos():
            self.assertEqual(pb.fmt_shortcut("Ctrl+O"), "⌘O")
            self.assertEqual(pb.get_reveal_action_label(), "在访达中定位")
        else:
            self.assertEqual(pb.fmt_shortcut("Ctrl+O"), "Ctrl+O")


class TestUIAndInteractions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_qapp()

    def test_stepper_and_settings_dialog(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            win = WorkspaceManagerWindow(td)
            stepper = NumericStepper(0, 50, 3)
            stepper.btn_plus.click()
            self.assertEqual(stepper.value(), 4)
            stepper.btn_minus.click()
            self.assertEqual(stepper.value(), 3)

            dlg = SettingsDialog(win.repo, os.path.join(td, "main.py"), win)
            dlg.chk_hide_after_launch.setChecked(True)
            dlg.chk_min_on_close.setChecked(False)
            dlg.apply()
            self.assertTrue(win.repo.config["hideAfterLaunch"])
            self.assertFalse(win.repo.config["minimizeOnClose"])
            _cleanup_window(win)

    def test_drop_table_delete_and_enter(self):
        deleted, opened, previewed = [], [], []
        tbl = DropFileTable(
            on_delete_key=lambda: deleted.append(1),
            on_enter_key=lambda: opened.append(1),
            on_preview_key=lambda: previewed.append(1),
        )
        tbl.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Backspace, Qt.NoModifier))
        tbl.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Delete, Qt.NoModifier))
        self.assertEqual(len(deleted), 2)
        self.assertEqual(len(opened), 0)
        tbl.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
        self.assertEqual(len(opened), 1)
        # Numpad Enter on Windows/Linux carries Qt.KeypadModifier
        tbl.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Enter, Qt.KeypadModifier))
        self.assertEqual(len(opened), 2)
        tbl.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.NoModifier))
        self.assertEqual(len(previewed), 1)

        from ui.widgets import WorkspaceListWidget
        ws_opened = []
        wl = WorkspaceListWidget(on_enter_key=lambda: ws_opened.append(1))
        wl.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Enter, Qt.KeypadModifier))
        self.assertEqual(len(ws_opened), 1)

    def test_prepend_new_files_and_highlight_duplicates(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            f_old = os.path.join(td, "old.txt")
            f_new = os.path.join(td, "new.txt")
            for p in (f_old, f_new):
                with open(p, "w") as fh:
                    fh.write("x")

            win = WorkspaceManagerWindow(td)
            win.add_paths_to_current_ws([f_old])
            win.add_paths_to_current_ws([f_new])
            # New file must be prepended at index 0
            self.assertEqual(win.current_ws_files[0].path, f_new)
            self.assertEqual(win.current_ws_files[1].path, f_old)

            # Adding duplicate should highlight existing row and update status bar
            win.add_paths_to_current_ws([f_old])
            selected_rows = [idx.row() for idx in win.ws_table.selectionModel().selectedRows()]
            self.assertEqual(selected_rows, [1])
            self.assertIn("已存在于工作区中", win.statusBar().currentMessage())
            _cleanup_window(win)

    def test_move_rows_blocked_when_filtered(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            f1 = os.path.join(td, "alpha.txt")
            f2 = os.path.join(td, "beta.txt")
            for p in (f1, f2):
                with open(p, "w") as fh:
                    fh.write("x")
            win = WorkspaceManagerWindow(td)
            win.add_paths_to_current_ws([f1, f2])
            before_count = len(win.current_ws_files)
            win.ws_filter_edit.setText("alpha")
            win.ws_table.selectRow(0)
            win.move_ws_rows(up=False)
            self.assertEqual(len(win.current_ws_files), before_count)
            self.assertIn("过滤状态下暂不支持调整顺序", win.statusBar().currentMessage())
            _cleanup_window(win)

    def test_drag_reorder_and_drop_to_workspace(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            f1 = os.path.join(td, "one.txt")
            f2 = os.path.join(td, "two.txt")
            f3 = os.path.join(td, "three.txt")
            f_existing = os.path.join(td, "existing.txt")
            d1 = os.path.join(td, "sub_dir")
            os.makedirs(d1, exist_ok=True)
            for p in (f1, f2, f3, f_existing):
                with open(p, "w") as fh:
                    fh.write("x")

            win = WorkspaceManagerWindow(td)
            win.repo.save_file_list(win.repo.ws_path("WS_Target"), [f_existing])
            win.refresh_workspace_list()
            initial_sidebar_order = [win.ws_list.item(i).data(Qt.UserRole) for i in range(win.ws_list.count())]

            # Clear seeded files and add f1, f2, d1, f3
            win.current_ws_files = [FileEntry.from_path(p) for p in (f1, f2, f3)]
            win._refresh_ws_view()
            win.save_current_ws()

            # Drag row 2 (f3) to row 0 -> [f3, f1, f2]
            win.reorder_ws_rows([2], 0)
            self.assertEqual([e.path for e in win.current_ws_files], [f3, f1, f2])

            # Drag row 0 (f3) to end (row 3) -> [f1, f2, f3]
            win.reorder_ws_rows([0], 3)
            self.assertEqual([e.path for e in win.current_ws_files], [f1, f2, f3])

            # Drop f2 and folder d1 onto WS_Target with move=True -> prepended to top of WS_Target
            win.current_ws_files.append(FileEntry.from_path(d1))
            win.handle_drop_to_workspace("WS_Target", [f2, d1], move=True)
            self.assertEqual([e.path for e in win.current_ws_files], [f1, f3])
            self.assertEqual(win.repo.load_file_list(win.repo.ws_path("WS_Target")), [f2, d1, f_existing])
            # Sidebar visual order must stay stable during drag-and-drop (counts updated in-place)
            current_sidebar_order = [win.ws_list.item(i).data(Qt.UserRole) for i in range(win.ws_list.count())]
            self.assertEqual(current_sidebar_order, initial_sidebar_order)
            # On disk, A > B recency order is preserved for next launch / F5
            ws_names = [n for n, _, _ in win.repo.list_workspaces()]
            self.assertLess(ws_names.index(win.current_ws_name), ws_names.index("WS_Target"))
            _cleanup_window(win)

    def test_preserve_multiselection_on_modifier_press_and_copy_modifier(self):
        get_qapp()
        # Verify platform copy modifier detection
        self.assertFalse(_is_copy_drag(Qt.NoModifier))
        if pb.is_macos():
            self.assertTrue(_is_copy_drag(Qt.AltModifier))
            self.assertFalse(_is_copy_drag(Qt.ShiftModifier))
        else:
            self.assertTrue(_is_copy_drag(Qt.ControlModifier))

        tbl = DropFileTable()
        tbl.setColumnCount(5)
        tbl.setRowCount(3)
        for r in range(3):
            tbl.setItem(r, 1, QTableWidgetItem(f"f{r}.txt"))
            tbl.setItem(r, 4, QTableWidgetItem(f"/tmp/f{r}.txt"))
        tbl.setSelectionMode(tbl.ExtendedSelection)
        tbl.setSelectionBehavior(tbl.SelectRows)
        tbl.selectAll()
        # Simulate Shift+LeftClick on already-selected row 1 -> all 3 rows stay selected
        pos = tbl.visualRect(tbl.model().index(1, 1)).center()
        press = QMouseEvent(QEvent.MouseButtonPress, pos, Qt.LeftButton, Qt.LeftButton, Qt.ShiftModifier)
        tbl.mousePressEvent(press)
        selected = sorted({idx.row() for idx in tbl.selectionModel().selectedRows()})
        self.assertEqual(selected, [0, 1, 2])

    def test_trash_paths_across_workspaces_files_and_folders(self):
        get_qapp()
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            shared_file = os.path.join(td, "shared.txt")
            shared_dir = os.path.join(td, "shared_dir")
            keep_file = os.path.join(td, "keep.txt")
            os.makedirs(shared_dir, exist_ok=True)
            for p in (shared_file, keep_file, os.path.join(shared_dir, "inner.txt")):
                with open(p, "w") as fh:
                    fh.write("data")

            win = WorkspaceManagerWindow(td)
            win.repo.save_file_list(win.repo.ws_path("WS_Other"), [shared_file, shared_dir, keep_file])
            win.refresh_workspace_list()

            win.current_ws_files = [
                FileEntry.from_path(shared_file),
                FileEntry.from_path(shared_dir),
                FileEntry.from_path(keep_file),
            ]
            win._refresh_ws_view()
            win.save_current_ws()

            # Detect other workspace referencing shared_file & shared_dir
            affected = win.find_other_workspaces_containing([shared_file, shared_dir])
            self.assertEqual(affected, ["WS_Other"])

            # Simulate moving shared_file & shared_dir to Trash (without touching real user Trash)
            trashed_calls = []

            def fake_trash(path):
                trashed_calls.append(path)
                return True, ""

            trashed, updated_ws, failed = win.trash_paths_across_workspaces(
                [shared_file, shared_dir], trash_fn=fake_trash
            )
            self.assertEqual(trashed, [shared_file, shared_dir])
            self.assertEqual(trashed_calls, [shared_file, shared_dir])
            self.assertEqual(failed, [])
            self.assertIn(win.current_ws_name, updated_ws)
            self.assertIn("WS_Other", updated_ws)
            self.assertEqual([e.path for e in win.current_ws_files], [keep_file])
            self.assertEqual(win.repo.load_file_list(win.repo.ws_path("WS_Other")), [keep_file])
            _cleanup_window(win)

    def test_sort_preview_and_keyboard_filter_flow(self):
        get_qapp()
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            fa = os.path.join(td, "alpha.txt")
            fb = os.path.join(td, "beta.txt")
            for p in (fa, fb):
                with open(p, "w") as fh:
                    fh.write("x")

            win = WorkspaceManagerWindow(td)
            win.current_ws_files = [FileEntry.from_path(fb), FileEntry.from_path(fa)]
            win._refresh_ws_view()
            win.save_current_ws()

            # Simulate header sort preview (ascending by filename col=1) -> bar visible, disk order unchanged
            win.ws_table.sortItems(1, Qt.AscendingOrder)
            win._on_ws_header_sorted(1)
            self.assertFalse(win.sort_preview_bar.isHidden())
            self.assertEqual(win.repo.load_file_list(win.repo.ws_path(win.current_ws_name)), [fb, fa])

            # Restore manual order -> bar hidden, [fb, fa] intact
            win.restore_manual_sort_order()
            self.assertTrue(win.sort_preview_bar.isHidden())
            self.assertEqual([win.ws_table.item(r, 4).text() for r in range(2)], [fb, fa])

            # Sort again and save -> persisted to disk
            win.ws_table.sortItems(1, Qt.AscendingOrder)
            win._on_ws_header_sorted(1)
            win.save_preview_sort_order()
            self.assertTrue(win.sort_preview_bar.isHidden())
            self.assertEqual(win.repo.load_file_list(win.repo.ws_path(win.current_ws_name)), [fa, fb])

            # Type-to-filter from ws_table -> populates ws_filter_edit, and Esc clears it
            key_evt = QKeyEvent(QEvent.KeyPress, Qt.Key_A, Qt.NoModifier, "a")
            win.ws_table.keyPressEvent(key_evt)
            self.assertEqual(win.ws_filter_edit.text(), "a")
            win.handle_escape_key()
            self.assertEqual(win.ws_filter_edit.text(), "")

            # Switching to another workspace automatically clears the filter and resets highlight to row 0
            win.ws_table.selectRow(1)
            win.repo.save_file_list(win.repo.ws_path("WS_Other2"), [fa, fb])
            win.refresh_workspace_list()
            win.ws_filter_edit.setText("beta")
            for i in range(win.ws_list.count()):
                if win.ws_list.item(i).data(Qt.UserRole) == "WS_Other2":
                    win.ws_list.setCurrentRow(i)
                    break
            self.assertEqual(win.ws_filter_edit.text(), "")
            self.assertEqual([idx.row() for idx in win.ws_table.selectionModel().selectedRows()], [0])
            _cleanup_window(win)

    def test_window_size_preserved_across_hide_and_bring_to_front(self):
        get_qapp()
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            win = WorkspaceManagerWindow(td)
            win.show()
            QApplication.processEvents()
            win.resize(1360, 860)
            win.splitter.setSizes([320, 1040])
            QApplication.processEvents()
            win._save_window_size()
            win.hide()
            win._bring_to_front()
            self.assertEqual(win.width(), 1360)
            self.assertEqual(win.height(), 860)
            self.assertEqual(win.repo.config["winW"], 1360)
            self.assertEqual(win.repo.config["winH"], 860)
            self.assertGreaterEqual(win.repo.config["sidebarWidth"], 300)
            _cleanup_window(win)

            # New window instance restores saved sidebarWidth
            win2 = WorkspaceManagerWindow(td)
            win2.show()
            QApplication.processEvents()
            self.assertGreaterEqual(win2.repo.config["sidebarWidth"], 300)
            self.assertAlmostEqual(win2.splitter.sizes()[0], win2.repo.config["sidebarWidth"], delta=12)
            _cleanup_window(win2)
            QApplication.processEvents()

    def test_version_and_changelog_entries(self):
        self.assertEqual(APP_VERSION, "1.0.0")
        versions = [v for v, _, _ in CHANGELOG_ENTRIES]
        self.assertIn(APP_VERSION, versions)
        self.assertTrue(len(CHANGELOG_ENTRIES[0][2]) >= 1)

    def test_consecutive_multi_row_move_up_down(self):
        get_qapp()
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            files = []
            for name in ("a.txt", "b.txt", "c.txt", "d.txt"):
                p = os.path.join(td, name)
                with open(p, "w") as fh:
                    fh.write("x")
                files.append(p)
            win = WorkspaceManagerWindow(td)
            win.current_ws_files = [FileEntry.from_path(p) for p in files]
            win._refresh_ws_view()
            win.save_current_ws()

            # Select rows [2, 3] (c, d) and move up twice consecutively
            win._select_table_rows(win.ws_table, [2, 3])
            win.move_ws_rows(up=True)
            self.assertEqual(sorted(idx.row() for idx in win.ws_table.selectionModel().selectedRows()), [1, 2])
            win.move_ws_rows(up=True)
            self.assertEqual(sorted(idx.row() for idx in win.ws_table.selectionModel().selectedRows()), [0, 1])
            self.assertEqual([e.path for e in win.current_ws_files], [files[2], files[3], files[0], files[1]])

            # Move down once -> selection stays [1, 2]
            win.move_ws_rows(up=False)
            self.assertEqual(sorted(idx.row() for idx in win.ws_table.selectionModel().selectedRows()), [1, 2])
            self.assertEqual([e.path for e in win.current_ws_files], [files[0], files[2], files[3], files[1]])
            _cleanup_window(win)

    def test_table_and_list_shortcuts(self):
        get_qapp()
        called = []
        tbl = DropFileTable(
            on_copy_files=lambda: called.append("copy_files"),
            on_copy_paths=lambda: called.append("copy_paths"),
            on_paste_files=lambda: called.append("paste_files"),
            on_reveal_files=lambda: called.append("reveal"),
        )
        tbl.setColumnCount(5)
        tbl.setRowCount(2)
        for r in range(2):
            tbl.setItem(r, 1, QTableWidgetItem(f"f{r}.txt"))
            tbl.setItem(r, 4, QTableWidgetItem(f"/tmp/f{r}.txt"))

        tbl.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_A, Qt.ControlModifier))
        self.assertEqual(len(tbl.selectionModel().selectedRows()), 2)

        tbl.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_C, Qt.ControlModifier))
        tbl.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_C, Qt.ControlModifier | Qt.ShiftModifier))
        tbl.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_V, Qt.ControlModifier))
        tbl.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.ControlModifier))
        self.assertEqual(called, ["copy_files", "copy_paths", "paste_files", "reveal"])

        from main import WorkspaceListWidget
        wlist = WorkspaceListWidget(on_enter_key=lambda: called.append("ws_enter"))
        wlist.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
        self.assertIn("ws_enter", called)

    def test_fn_f2_dynamic_title_and_quit_guard(self):
        get_qapp()
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            f1 = os.path.join(td, "doc.txt")
            with open(f1, "w") as fh:
                fh.write("x")
            win = WorkspaceManagerWindow(td)
            win.show()
            QApplication.processEvents()

            # Dynamic macOS window title tracks active workspace / tab
            if pb.is_macos():
                self.assertEqual(win.windowTitle(), win.current_ws_name)
                win.switch_page(1)
                self.assertEqual(win.windowTitle(), "最近历史")
                win.switch_page(0)
                self.assertEqual(win.windowTitle(), win.current_ws_name)

            # Fn+F2 (Key_F2 + KeypadModifier) routes to file rename when ws_table has selection, else workspace rename
            calls = []
            win.rename_disk_file = lambda: calls.append("disk")
            win.rename_current_workspace = lambda: calls.append("ws")
            win.current_ws_files = [FileEntry.from_path(f1)]
            win._refresh_ws_view()
            win.ws_table.setFocus()
            win.ws_table.selectRow(0)
            QApplication.processEvents()
            win.eventFilter(win.ws_table, QKeyEvent(QEvent.KeyPress, Qt.Key_F2, Qt.KeypadModifier))
            win.ws_list.setFocus()
            QApplication.processEvents()
            win.eventFilter(win.ws_list, QKeyEvent(QEvent.KeyPress, Qt.Key_F2, Qt.KeypadModifier))
            self.assertEqual(calls, ["disk", "ws"])

            # _force_quit suppresses background tray notice
            win._force_quit = True
            win._tray_notified = False
            win._show_tray_background_notice()
            self.assertFalse(win._tray_notified)
            _cleanup_window(win)

    def test_theme_modes_schedule_and_idea_dark_github_light(self):
        self.assertEqual(resolve_effective_theme("light", 19, 7), "light")
        self.assertEqual(resolve_effective_theme("dark", 19, 7), "dark")
        # Overnight schedule 19:00 ~ 07:00
        self.assertEqual(resolve_effective_theme("schedule", 19, 7, now_hour=21), "dark")
        self.assertEqual(resolve_effective_theme("schedule", 19, 7, now_hour=3), "dark")
        self.assertEqual(resolve_effective_theme("schedule", 19, 7, now_hour=12), "light")
        # System mode delegates to OS dark detector
        self.assertEqual(resolve_effective_theme("system", system_is_dark_fn=lambda: True), "dark")
        self.assertEqual(resolve_effective_theme("system", system_is_dark_fn=lambda: False), "light")

        from styles import build_stylesheet
        self.assertIn("#F6F8FA", build_stylesheet(14, "light"))
        self.assertIn("#1E1F22", build_stylesheet(14, "dark"))
        self.assertIn("#2B2D30", build_stylesheet(14, "dark"))
        with patch.object(sys, "platform", "win32"):
            self.assertIn("QScrollBar::handle:vertical", build_stylesheet(14, "light"))
        with patch.object(sys, "platform", "darwin"):
            self.assertNotIn("QScrollBar::handle:vertical", build_stylesheet(14, "light"))

        get_qapp()
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            win = WorkspaceManagerWindow(td)
            dlg = SettingsDialog(win.repo, os.path.abspath(__file__), win)
            idx_sched = dlg.combo_theme.findData("schedule")
            dlg.combo_theme.setCurrentIndex(idx_sched)
            self.assertFalse(dlg.schedule_row_widget.isHidden())
            dlg.spin_dark_start.setValue(20)
            dlg.spin_dark_end.setValue(6)
            dlg.apply()
            win._apply_theme()

            repo2 = WorkspaceRepo(td)
            self.assertEqual(repo2.config["themeMode"], "schedule")
            self.assertEqual(repo2.config["darkStartHour"], 20)
            self.assertEqual(repo2.config["darkEndHour"], 6)
            _cleanup_window(win)


class TestCrossPlatformParity(unittest.TestCase):
    def test_windows_parity(self):
        with patch.object(sys, "platform", "win32"):
            self.assertEqual(pb.get_os_display_name(), "Windows")
            self.assertEqual(pb.get_trash_name(), "回收站")
            self.assertEqual(pb.get_trash_action_label(), "移到回收站")
            self.assertEqual(pb.get_reveal_action_label(), "在文件资源管理器中定位")
            self.assertEqual(pb.fmt_shortcut("Ctrl+Return"), "Ctrl+Enter")
            self.assertTrue(_is_copy_drag(Qt.ControlModifier))
            self.assertFalse(_is_copy_drag(Qt.AltModifier))
            lvl, _ = check_hotkey_conflict("Win+L")
            self.assertEqual(lvl, "error")

    def test_uos_linux_parity(self):
        with patch.object(sys, "platform", "linux"):
            self.assertEqual(pb.get_os_display_name(), "统信 UOS / Linux")
            self.assertEqual(pb.get_trash_name(), "回收站")
            self.assertEqual(pb.get_trash_action_label(), "移到回收站")
            self.assertEqual(pb.get_reveal_action_label(), "在文件管理器中定位")
            self.assertEqual(pb.fmt_shortcut("Ctrl+Return"), "Ctrl+Enter")
            self.assertTrue(_is_copy_drag(Qt.ControlModifier))
            self.assertFalse(_is_copy_drag(Qt.AltModifier))
            lvl, _ = check_hotkey_conflict("Ctrl+Alt+T")
            self.assertEqual(lvl, "error")

    def test_resolve_data_dir_cross_platform(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.object(sys, "platform", "darwin"):
                self.assertIn("Library/Application Support/WorkspaceManagerPro", resolve_data_dir(td))
            with patch.object(sys, "platform", "win32"), patch.dict(os.environ, {"APPDATA": r"C:\Users\Test\AppData\Roaming"}):
                self.assertTrue(resolve_data_dir(td).endswith("WorkspaceManagerPro"))
            with patch.object(sys, "platform", "linux"), patch.dict(os.environ, {"XDG_DATA_HOME": "/tmp/xdg_data"}):
                self.assertEqual(resolve_data_dir(td), os.path.join("/tmp/xdg_data", "WorkspaceManagerPro"))

    def test_windows_import_encodings_quotes_and_long_paths(self):
        with tempfile.TemporaryDirectory() as td:
            repo = WorkspaceRepo(td)
            real_file = os.path.join(td, "项目报告.docx")
            with open(real_file, "w") as f:
                f.write("ok")

            # 1. UTF-8 with BOM + surrounding quotes
            bom_txt = os.path.join(td, "bom.txt")
            with open(bom_txt, "wb") as f:
                f.write(("\ufeff\"" + real_file + "\"\r\n").encode("utf-8"))
            loaded_bom = repo.load_file_list(bom_txt)
            self.assertEqual(loaded_bom, [os.path.normpath(real_file) if sys.platform == "win32" else real_file])
            self.assertTrue(FileEntry.from_path(loaded_bom[0]).exists)

            # 2. UTF-16 LE BOM (PowerShell 5.1 default)
            u16_txt = os.path.join(td, "u16.txt")
            with open(u16_txt, "wb") as f:
                f.write(real_file.encode("utf-16"))
            self.assertEqual(len(repo.load_file_list(u16_txt)), 1)

            # 3. GB18030 / GBK (Chinese Windows ANSI)
            gbk_txt = os.path.join(td, "gbk.txt")
            with open(gbk_txt, "wb") as f:
                f.write(real_file.encode("gb18030"))
            self.assertEqual(repo.load_file_list(gbk_txt)[0].endswith("项目报告.docx"), True)

            # 4. Windows MAX_PATH (>248 chars) & UNC prefix
            with patch.object(sys, "platform", "win32"):
                long_p = "C:\\" + ("a\\" * 130) + "doc.docx"
                self.assertTrue(_win_fs_path(long_p).startswith("\\\\?\\C:\\"))
                unc_p = "\\\\server\\share\\" + ("b\\" * 130) + "doc.docx"
                self.assertTrue(_win_fs_path(unc_p).startswith("\\\\?\\UNC\\server\\share\\"))
                self.assertEqual(_clean_imported_path('  "C:/Users/Test/报告.docx"  '), "C:\\Users\\Test\\报告.docx")


class TestAdditionalFlows(unittest.TestCase):
    def test_clean_combo_and_filter_line_edit(self):
        get_qapp()
        from main import CleanComboBox, FilterLineEdit
        cb = CleanComboBox(theme="dark")
        cb.addItem("A", "a")
        cb.addItem("B", "b")
        seen = []
        cb.currentIndexChanged.connect(seen.append)
        self.assertEqual(cb.findData("b"), 1)
        cb.setCurrentIndex(1)
        self.assertEqual(cb.currentData(), "b")
        self.assertEqual(seen, [1])

        events = []
        fe = FilterLineEdit(
            on_down=lambda: events.append("down"),
            on_enter=lambda: events.append("enter"),
            on_escape=lambda cleared: events.append(("esc", cleared)),
        )
        fe.setText("abc")
        fe.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Down, Qt.NoModifier))
        fe.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
        fe.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        self.assertEqual(fe.text(), "")
        fe.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        self.assertEqual(events, ["down", "enter", ("esc", True), ("esc", False)])

    def test_history_filter_ranking_and_add_to_target_ws(self):
        get_qapp()
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            f_sub = os.path.join(td, "my_report_final.pdf")
            f_pre = os.path.join(td, "report_2026.pdf")
            for p in (f_sub, f_pre):
                with open(p, "w") as fh:
                    fh.write("x")
            win = WorkspaceManagerWindow(td)
            win.repo.save_file_list(win.repo.ws_path("WS_HistTarget"), [])
            win.refresh_workspace_list()

            win.all_recent_files = [FileEntry.from_path(f_sub), FileEntry.from_path(f_pre)]
            win.search_edit.setText("report")
            win.filter_history()
            # Prefix match (report_2026.pdf) ranks before substring match (my_report_final.pdf)
            self.assertEqual([e.path for e in win.filtered_recent_files], [f_pre, f_sub])

            # Adding from history to a specific workspace copies cleanly
            win.hist_table.selectRow(0)
            win._add_history_to_target_ws("WS_HistTarget")
            self.assertEqual(win.repo.load_file_list(win.repo.ws_path("WS_HistTarget")), [f_pre])

            # Ctrl+S / Cmd+S in Recent History saves selected (or filtered) files as a new workspace
            win.switch_page(1)
            win.hist_table.clearSelection()
            with patch("main.QInputDialog.getText", return_value=("过滤归档区", True)) as mock_inp:
                win.handle_ctrl_s()
                self.assertEqual(mock_inp.call_args[1]["text"], "历史-report")
            self.assertEqual(win.repo.load_file_list(win.repo.ws_path("过滤归档区")), [f_pre, f_sub])
            win.switch_page(0)

            # Temporary workspace sidebar in Recent History tab (via top-left toggle / Ctrl+B)
            win.show()
            QApplication.processEvents()
            win.switch_page(1)
            self.assertFalse(win.left_card.isVisible())

            # Dragging from hist_table auto-expands sidebar and auto-collapses after drop
            win._on_hist_drag_state(True)
            self.assertTrue(win.left_card.isVisible())
            win._on_hist_drag_state(False)
            win._collapse_auto_hist_sidebar()
            self.assertFalse(win.left_card.isVisible())

            win.toggle_sidebar()
            self.assertTrue(win.left_card.isVisible())
            win.handle_drop_to_workspace("WS_HistTarget", [f_sub], move=False)
            self.assertEqual(win.repo.load_file_list(win.repo.ws_path("WS_HistTarget")), [f_sub, f_pre])
            win.switch_page(0)
            self.assertTrue(win.left_card.isVisible())

            # Clearing workspace empties its files without deleting the workspace itself
            for i in range(win.ws_list.count()):
                if win.ws_list.item(i).data(Qt.UserRole) == "WS_HistTarget":
                    win.ws_list.setCurrentRow(i)
                    break
            with patch("main.QMessageBox.question", return_value=QMessageBox.Yes):
                win.clear_current_workspace()
            self.assertTrue(os.path.exists(win.repo.ws_path("WS_HistTarget")))
            self.assertEqual(win.repo.load_file_list(win.repo.ws_path("WS_HistTarget")), [])
            found_after_clear = [
                win.ws_list.item(i).data(Qt.UserRole + 2)
                for i in range(win.ws_list.count())
                if win.ws_list.item(i).data(Qt.UserRole) == "WS_HistTarget"
            ]
            self.assertEqual(found_after_clear, [0])
            _cleanup_window(win)

    def test_workspace_pin_rename_and_icons(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            repo = WorkspaceRepo(td)
            repo.save_file_list(repo.ws_path("Alpha"), [])
            repo.toggle_pin("Alpha")
            self.assertTrue(repo.is_pinned("Alpha"))
            repo.rename_pinned("Alpha", "Beta")
            self.assertFalse(repo.is_pinned("Alpha"))
            self.assertTrue(repo.is_pinned("Beta"))

        get_qapp()
        from icons import make_icon, make_file_type_icon
        for name in ("settings", "help", "play", "pin", "edit", "copy", "folder", "locate", "export", "import", "plus", "move", "open", "clear", "remove", "trash"):
            self.assertFalse(make_icon(name, "#DFE1E5", 16).isNull())
        self.assertFalse(make_file_type_icon("", is_dir=True).isNull())
        for ext in (".html", ".pdf", ".docx", ".xlsx", ".unknown"):
            self.assertFalse(make_file_type_icon(ext, is_dir=False).isNull())

        from PyQt5.QtWidgets import QStyle
        from main import _FastMenuProxyStyle
        proxy = _FastMenuProxyStyle("Fusion")
        self.assertEqual(proxy.styleHint(QStyle.SH_Menu_SubMenuPopupDelay), 80)
        self.assertEqual(proxy.styleHint(QStyle.SH_Menu_SubMenuSloppyCloseTimeout), 60)
        self.assertEqual(proxy.styleHint(QStyle.SH_Menu_SloppySubMenus), 0)

    def test_workspace_custom_order_persistence_and_drag_reorder(self):
        get_qapp()
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            repo = WorkspaceRepo(td)
            for ws in ("WS1", "WS2", "WS3"):
                repo.save_file_list(repo.ws_path(ws), [])
            repo.set_workspace_order(["WS2", "WS3", "WS1"])

            # Modifying WS1's file list later must NOT disturb custom workspaceOrder
            repo.save_file_list(repo.ws_path("WS1"), [os.path.join(td, "a.txt")])
            os.utime(repo.ws_path("WS1"), (9999999999, 9999999999))
            reloaded = WorkspaceRepo(td)
            self.assertEqual([n for n, _, _ in reloaded.list_workspaces()], ["WS2", "WS3", "WS1"])

            # Prepending a new workspace places it first
            reloaded.save_file_list(reloaded.ws_path("WS4"), [])
            reloaded.prepend_workspace_order("WS4")
            self.assertEqual([n for n, _, _ in reloaded.list_workspaces()], ["WS4", "WS2", "WS3", "WS1"])

            # Sidebar drag-reorder updates persisted order and never shows horizontal scrollbar
            win = WorkspaceManagerWindow(td)
            self.assertEqual(win.ws_list.horizontalScrollBarPolicy(), Qt.ScrollBarAlwaysOff)
            win.on_reorder_workspaces(["WS1", "WS4", "WS3", "WS2"])
            self.assertEqual([win.ws_list.item(i).data(Qt.UserRole) for i in range(win.ws_list.count())], ["WS1", "WS4", "WS3", "WS2"])
            self.assertEqual(win.repo.config["workspaceOrder"], ["WS1", "WS4", "WS3", "WS2"])

            # Deleting one workspace auto-selects the next remaining workspace
            win.ws_list.setCurrentRow(0)
            with patch("main.QMessageBox.question", return_value=QMessageBox.Yes):
                win.delete_selected_workspaces()
            self.assertEqual(win.current_ws_name, "WS4")
            self.assertFalse(win.empty_zone.btn_add.isHidden())

            # Deleting all remaining workspaces shows "暂无工作区" and hides "选择文件添加"
            win.ws_list.selectAll()
            with patch("main.QMessageBox.question", return_value=QMessageBox.Yes):
                win.delete_selected_workspaces()
            self.assertEqual(win.current_ws_name, "")
            self.assertEqual(win.empty_zone.title_lbl.text(), "暂无工作区")
            self.assertTrue(win.empty_zone.btn_add.isHidden())
            _cleanup_window(win)

    def test_missing_repair_start_dir_fallback_and_no_auto_open(self):
        get_qapp()
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            sub = os.path.join(td, "existing_parent")
            os.makedirs(sub, exist_ok=True)
            missing_deep = os.path.join(sub, "removed_a", "removed_b", "doc.docx")
            self.assertEqual(WorkspaceManagerWindow._resolve_existing_start_dir(missing_deep), sub)

            real_doc = os.path.join(sub, "doc_new.docx")
            with open(real_doc, "w") as f:
                f.write("ok")

            win = WorkspaceManagerWindow(td)
            win.repo.save_file_list(win.repo.ws_path("WS_Repair"), [missing_deep])
            win.refresh_workspace_list()
            for i in range(win.ws_list.count()):
                if win.ws_list.item(i).data(Qt.UserRole) == "WS_Repair":
                    win.ws_list.setCurrentRow(i)
                    break

            with patch("main.QFileDialog.getOpenFileName", return_value=(real_doc, "")) as mock_dlg, \
                 patch("main.pb.open_file") as mock_open:
                repaired = win._repair_missing_paths([missing_deep])
                self.assertEqual(repaired, {missing_deep: real_doc})
                # Starts file dialog from nearest existing parent directory
                self.assertEqual(mock_dlg.call_args[0][2], sub)
                # Must NOT launch/open the file when repairing list
                mock_open.assert_not_called()
            self.assertEqual([f.path for f in win.current_ws_files], [real_doc])
            _cleanup_window(win)

    def test_undo_remove_and_default_hotkey_and_hist_col_width(self):
        with patch.object(sys, "platform", "win32"):
            self.assertEqual(default_global_hotkey(), "Ctrl+Alt+W")
        with patch.object(sys, "platform", "linux"):
            self.assertEqual(default_global_hotkey(), "Ctrl+Alt+W")
        with patch.object(sys, "platform", "darwin"):
            self.assertEqual(default_global_hotkey(), "Ctrl+Cmd+W")

        get_qapp()
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            f1 = os.path.join(td, "alpha.docx")
            f2 = os.path.join(td, "2026年第四季度超长项目汇报与工作总结终稿文档.docx")
            f3 = os.path.join(td, "gamma.pdf")
            for p in (f1, f2, f3):
                with open(p, "w") as fh:
                    fh.write("ok")

            win = WorkspaceManagerWindow(td)
            win.show()
            QApplication.processEvents()
            win.repo.save_file_list(win.repo.ws_path("WS_Undo"), [f1, f2, f3])
            win.refresh_workspace_list()
            for i in range(win.ws_list.count()):
                if win.ws_list.item(i).data(Qt.UserRole) == "WS_Undo":
                    win.ws_list.setCurrentRow(i)
                    break

            # Remove middle file f2, then undo via Ctrl+Z handler
            win.ws_table.selectRow(1)
            win.remove_selected_ws_files()
            self.assertEqual([f.path for f in win.current_ws_files], [f1, f3])
            win.undo_last_ws_action()
            self.assertEqual([f.path for f in win.current_ws_files], [f1, f2, f3])

            # History table auto-fits long filename when switched to page 1 and disables wordWrap
            self.assertFalse(win.ws_table.wordWrap())
            self.assertFalse(win.hist_table.wordWrap())
            win.all_recent_files = [FileEntry.from_path(f2)]
            win.filtered_recent_files = list(win.all_recent_files)
            win._populate_table(win.hist_table, win.filtered_recent_files)
            win.switch_page(1)
            QApplication.processEvents()
            win._auto_fit_columns(win.hist_table)
            self.assertGreater(win.hist_table.columnWidth(1), 220)
            win.hide()

            # Centering dialog when parent is hidden (e.g., opened from tray menu) must not crash
            from main import SettingsDialog, _center_dialog_on_parent
            sd = SettingsDialog(win.repo, os.path.join(td, "main.py"), win)
            _center_dialog_on_parent(sd, win)
            sd.close()

            # _hide_to_background sets reopen suppression and hides window cleanly
            win._bring_to_front()
            win._hide_to_background()
            self.assertFalse(win.isVisible())
            self.assertGreater(getattr(win, "_suppress_reopen_until", 0.0), 0.0)
            _cleanup_window(win)

    def test_logging_levels_and_modular_ui_imports(self):
        from ui.widgets import (
            DropFileTable,
            WorkspaceListWidget,
            FilterLineEdit,
            NumericStepper,
            CleanComboBox,
            CleanCheckBox,
            HotkeyRecorderEdit,
        )
        from ui.dialogs import SettingsDialog, show_help_dialog, show_changelog_dialog
        self.assertTrue(all([
            DropFileTable, WorkspaceListWidget, FilterLineEdit,
            NumericStepper, CleanComboBox, CleanCheckBox, HotkeyRecorderEdit,
            SettingsDialog, show_help_dialog, show_changelog_dialog,
        ]))

        with tempfile.TemporaryDirectory() as td:
            log_path = os.path.join(td, "workspace_manager.log")
            # Default silent creates no log file
            lg = configure_logging(td, "silent")
            lg.error("should_not_appear")
            self.assertFalse(os.path.exists(log_path))

            # Error level logs only errors
            lg = configure_logging(td, "error")
            lg.info("info_msg")
            lg.error("err_msg")
            for h in lg.handlers:
                h.flush()
            with open(log_path, "r", encoding="utf-8") as f:
                txt = f.read()
            self.assertNotIn("info_msg", txt)
            self.assertIn("err_msg", txt)

            # Debug level logs debug, info, and error
            lg = configure_logging(td, "debug")
            lg.debug("dbg_msg")
            for h in lg.handlers:
                h.flush()
            with open(log_path, "r", encoding="utf-8") as f:
                txt2 = f.read()
            self.assertIn("dbg_msg", txt2)

            # Reset to silent before TempDir cleanup so Windows file locks release
            configure_logging(td, "silent")

            # SettingsDialog persists logLevel
            get_qapp()
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            repo = WorkspaceRepo(td)
            self.assertEqual(repo.config["logLevel"], "silent")
            dlg = SettingsDialog(repo, os.path.join(td, "main.py"))
            self.assertEqual(dlg.combo_log.currentData(), "silent")
            idx = dlg.combo_log.findData("debug")
            self.assertGreaterEqual(idx, 0)
            dlg.combo_log.setCurrentIndex(idx)
            dlg.apply()
            dlg.close()
            repo2 = WorkspaceRepo(td)
            self.assertEqual(repo2.config["logLevel"], "debug")

    def test_spacebar_quick_look_preview(self):
        import zipfile
        from unittest.mock import MagicMock
        from core import extract_quick_preview
        from ui.dialogs import QuickPreviewDialog

        get_qapp()
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")

            # 1. Text file preview
            txt_p = os.path.join(td, "note.md")
            with open(txt_p, "w", encoding="utf-8") as f:
                f.write("# 方案要点\n第一行正文")
            kind, content = extract_quick_preview(txt_p)
            self.assertEqual(kind, "text")
            self.assertIn("方案要点", content)

            # 2. Minimal .docx zip/XML preview
            docx_p = os.path.join(td, "plan.docx")
            with zipfile.ZipFile(docx_p, "w") as zf:
                zf.writestr(
                    "word/document.xml",
                    "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
                    "<w:body><w:p><w:r><w:t>项目方案V2正文</w:t></w:r></w:p></w:body></w:document>",
                )
            kind, content = extract_quick_preview(docx_p)
            self.assertEqual(kind, "docx")
            self.assertIn("项目方案V2正文", content)

            # 3. Minimal .xlsx zip/XML preview
            xlsx_p = os.path.join(td, "budget.xlsx")
            with zipfile.ZipFile(xlsx_p, "w") as zf:
                zf.writestr(
                    "xl/sharedStrings.xml",
                    "<sst xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'><si><t>预算总额</t></si></sst>",
                )
                zf.writestr(
                    "xl/worksheets/sheet1.xml",
                    "<worksheet xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'>"
                    "<sheetData><row><c t='s'><v>0</v></c><c><v>100</v></c></row></sheetData></worksheet>",
                )
            kind, content = extract_quick_preview(xlsx_p)
            self.assertEqual(kind, "xlsx")
            self.assertIn("预算总额", content)
            self.assertIn("100", content)

            # 4. Directory & missing file preview
            sub = os.path.join(td, "docs")
            os.makedirs(sub, exist_ok=True)
            k_dir, _ = extract_quick_preview(sub)
            self.assertEqual(k_dir, "dir")
            k_miss, _ = extract_quick_preview(os.path.join(td, "nope.txt"))
            self.assertEqual(k_miss, "missing")

            # 5. QuickPreviewDialog closes on Space / Esc
            dlg = QuickPreviewDialog(txt_p, "light")
            dlg.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Space, Qt.NoModifier))
            self.assertEqual(dlg.result(), dlg.Accepted)

            # 6. Main window dispatches qlmanage -p on macOS and QuickPreviewDialog on Windows/Linux
            win = WorkspaceManagerWindow(td)
            win.add_paths_to_current_ws([txt_p])
            win.ws_table.selectRow(0)

            fake_proc = MagicMock()
            fake_proc.poll.return_value = None
            with patch("main.pb.is_macos", return_value=True), \
                 patch("main.subprocess.Popen", return_value=fake_proc) as mock_popen:
                win.preview_selected_file(win.ws_table)
                mock_popen.assert_called_once()
                self.assertEqual(mock_popen.call_args[0][0], ["qlmanage", "-p", txt_p])
                # Pressing Space again on same file toggles preview off
                win.preview_selected_file(win.ws_table)
                fake_proc.terminate.assert_called_once()

            with patch("main.pb.is_macos", return_value=False), \
                 patch("main.QuickPreviewDialog") as mock_qdlg:
                win.preview_selected_file(win.ws_table)
                mock_qdlg.assert_called_once()
                mock_qdlg.return_value.exec_.assert_called_once()
            _cleanup_window(win)

    def test_file_notes_persistence_pinyin_search_and_batch_edit(self):
        get_qapp()
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "portable.flag"), "w") as f:
                f.write("1")
            f1 = os.path.join(td, "20261216_final_v3.xlsx")
            f2 = os.path.join(td, "contract_scan.pdf")
            for p in (f1, f2):
                with open(p, "w") as fh:
                    fh.write("x")

            win = WorkspaceManagerWindow(td)
            win.add_paths_to_current_ws([f1, f2])
            win._select_table_rows(win.ws_table, [0, 1])

            # Batch set note "已读"
            with patch("main.QInputDialog.getText", return_value=("已读", True)):
                win.edit_selected_file_notes(win.ws_table)
            self.assertEqual(win.repo.get_note(f1), "已读")
            self.assertEqual(win.repo.get_note(f2), "已读")
            self.assertEqual(win.ws_table.item(0, 1).data(Qt.UserRole + 10), "已读")
            self.assertIn("备注：已读", win.ws_table.item(0, 1).toolTip())

            # Search by note text & pinyin initials
            self.assertTrue(win.current_ws_files[0].matches("已读"))
            self.assertTrue(win.current_ws_files[0].matches("yidu"))
            self.assertTrue(win.current_ws_files[0].matches("yd"))
            self.assertFalse(win.current_ws_files[0].matches("!已读"))

            # Persists across repo reload & survives disk rename
            repo2 = WorkspaceRepo(td)
            self.assertEqual(repo2.get_note(f1), "已读")
            f1_new = os.path.join(td, "20261216_final_v4.xlsx")
            repo2.rename_note(f1, f1_new)
            self.assertEqual(repo2.get_note(f1), "")
            self.assertEqual(repo2.get_note(f1_new), "已读")

            # Clear note on single selection
            win.ws_table.selectRow(0)
            with patch("main.QInputDialog.getText", return_value=("", True)):
                win.edit_selected_file_notes(win.ws_table)
            self.assertEqual(win.repo.get_note(f2), "")
            _cleanup_window(win)


if __name__ == "__main__":
    unittest.main()
