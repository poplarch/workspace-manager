import os
import json
from typing import List, Dict

from PyQt5.QtCore import Qt, QUrl, QTimer, QMimeData, QRectF, QPointF, QPoint, QModelIndex, QSize, pyqtSignal
from PyQt5.QtGui import QKeySequence, QColor, QPainter, QPen, QBrush, QDrag, QFont, QPalette
from PyQt5.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QListWidget,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QAbstractItemView,
    QPushButton,
    QLineEdit,
    QLabel,
    QMenu,
    QFrame,
    QStyle,
    QStyleOptionButton,
    QCheckBox,
    QSpinBox,
    QAbstractSpinBox,
)

from core import default_global_hotkey
from styles import get_theme_tokens
from icons import make_icon
import platform_bridge as pb


class NumericTableItem(QTableWidgetItem):
    """Custom QTableWidgetItem allowing numeric/custom sort keys."""

    def __init__(self, text: str, sort_val=None):
        super().__init__(text)
        self.sort_val = sort_val if sort_val is not None else text

    def __lt__(self, other):
        if isinstance(other, NumericTableItem):
            try:
                return self.sort_val < other.sort_val
            except TypeError:
                return str(self.sort_val) < str(other.sort_val)
        return super().__lt__(other)


class FileNameNoteDelegate(QStyledItemDelegate):
    """Paints filename with an inline monochrome neutral pill for optional file notes."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.theme = "light"

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        sz = super().sizeHint(option, index)
        note = index.data(Qt.UserRole + 10) or ""
        if note:
            pill_font = QFont(option.font)
            base_px = pill_font.pixelSize() if pill_font.pixelSize() > 0 else 13
            pill_font.setPixelSize(max(10, base_px - 2))
            pfm = QApplication.fontMetrics() if hasattr(QApplication, "fontMetrics") else option.fontMetrics
            extra_w = min(84, pfm.horizontalAdvance(str(note)) + 14) + 8
            sz.setWidth(sz.width() + extra_w)
        return sz

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex):
        note = index.data(Qt.UserRole + 10) or ""
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        fg_brush = index.data(Qt.ForegroundRole)
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()

        opt.text = ""
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, widget)

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        t = get_theme_tokens(self.theme)
        is_selected = bool(option.state & QStyle.State_Selected)

        # Match QHeaderView::section { padding: 7px 10px } for exact column header alignment
        rect = option.rect.adjusted(10, 0, -10, 0)
        text_color = fg_brush.color() if isinstance(fg_brush, QBrush) else opt.palette.color(QPalette.Text)

        if not note:
            painter.setFont(opt.font)
            nfm = painter.fontMetrics()
            elided_name = nfm.elidedText(text, Qt.ElideMiddle, max(20, rect.width()))
            painter.setPen(text_color)
            painter.drawText(
                QRectF(rect.left(), rect.top(), rect.width(), rect.height()),
                Qt.AlignVCenter | Qt.AlignLeft,
                elided_name,
            )
            painter.restore()
            return

        pill_font = QFont(opt.font)
        base_px = pill_font.pixelSize() if pill_font.pixelSize() > 0 else 13
        pill_font.setPixelSize(max(10, base_px - 2))
        painter.setFont(pill_font)
        pfm = painter.fontMetrics()
        max_pill_w = min(96, max(44, int(rect.width() * 0.30)))
        pill_text = pfm.elidedText(str(note), Qt.ElideRight, max_pill_w - 12)
        pill_w = pfm.horizontalAdvance(pill_text) + 12
        pill_h = min(20, max(16, rect.height() - 10))
        gap = 10

        name_avail = max(36, rect.width() - pill_w - gap)
        painter.setFont(opt.font)
        nfm = painter.fontMetrics()
        elided_name = nfm.elidedText(text, Qt.ElideMiddle, name_avail)

        painter.setPen(text_color)
        painter.drawText(
            QRectF(rect.left(), rect.top(), name_avail, rect.height()),
            Qt.AlignVCenter | Qt.AlignLeft,
            elided_name,
        )

        # Right-align note pill inside column 1 (mirrors sidebar count alignment, never collides with filename)
        pill_x = rect.right() - pill_w
        pill_y = rect.center().y() - pill_h / 2.0
        if is_selected:
            pill_bg = "#43454A" if self.theme == "dark" else "#FFFFFF"
            pill_fg = t["text"] if self.theme == "dark" else t["badge_text"]
            painter.setPen(QPen(QColor(t["border_light"]), 1) if self.theme == "light" else Qt.NoPen)
        else:
            pill_bg = t["badge_bg"]
            pill_fg = t["badge_text"]
            painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(pill_bg))
        painter.drawRoundedRect(QRectF(pill_x, pill_y, pill_w, pill_h), 4, 4)

        painter.setFont(pill_font)
        painter.setPen(QColor(pill_fg))
        painter.drawText(
            QRectF(pill_x, pill_y, pill_w, pill_h),
            Qt.AlignCenter,
            pill_text,
        )
        painter.restore()


class AlignedCellDelegate(QStyledItemDelegate):
    """Paints plain table cells with exact 10px horizontal inset matching QHeaderView::section."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        fg_brush = index.data(Qt.ForegroundRole)
        align = index.data(Qt.TextAlignmentRole)
        if align is None:
            align = Qt.AlignLeft | Qt.AlignVCenter
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()

        opt.text = ""
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, widget)

        painter.save()
        rect = option.rect.adjusted(10, 0, -10, 0)
        painter.setFont(opt.font)
        fm = painter.fontMetrics()
        elided = fm.elidedText(text, Qt.ElideMiddle, max(16, rect.width()))
        text_color = fg_brush.color() if isinstance(fg_brush, QBrush) else opt.palette.color(QPalette.Text)
        painter.setPen(text_color)
        painter.drawText(QRectF(rect), int(align), elided)
        painter.restore()


_MIME_WS_ROWS = "application/x-ws-internal-rows"
_MIME_WS_ITEM = "application/x-ws-sidebar-item"


def _is_copy_drag(modifiers) -> bool:
    """Return True if the user is holding the platform copy modifier (Option on macOS, Ctrl elsewhere)."""
    if pb.is_macos():
        return bool(modifiers & Qt.AltModifier)
    return bool(modifiers & Qt.ControlModifier)


class FilterLineEdit(QLineEdit):
    """Search/filter input supporting Down-arrow to table, Enter to open, and Esc to clear."""

    def __init__(self, on_down=None, on_enter=None, on_escape=None, parent=None):
        super().__init__(parent)
        self.on_down = on_down
        self.on_enter = on_enter
        self.on_escape = on_escape

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Down and self.on_down:
            self.on_down()
            event.accept()
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.on_enter:
            self.on_enter()
            event.accept()
            return
        if event.key() == Qt.Key_Escape:
            if self.text():
                self.clear()
                if self.on_escape:
                    self.on_escape(cleared=True)
            elif self.on_escape:
                self.on_escape(cleared=False)
            event.accept()
            return
        super().keyPressEvent(event)


class DropFileTable(QTableWidget):
    """QTableWidget supporting external file drag-and-drop, internal row reorder, Delete/Enter, and type-to-filter."""

    def __init__(
        self,
        on_drop_paths=None,
        on_reorder_rows=None,
        on_delete_key=None,
        on_enter_key=None,
        on_type_to_filter=None,
        on_select_all=None,
        on_copy_files=None,
        on_copy_paths=None,
        on_paste_files=None,
        on_reveal_files=None,
        on_preview_key=None,
        copy_only_drag=False,
        accept_drops=True,
        on_drag_state=None,
        parent=None,
    ):
        super().__init__(parent)
        self.on_drop_paths = on_drop_paths
        self.on_reorder_rows = on_reorder_rows
        self.on_delete_key = on_delete_key
        self.on_enter_key = on_enter_key
        self.on_type_to_filter = on_type_to_filter
        self.on_select_all = on_select_all
        self.on_copy_files = on_copy_files
        self.on_copy_paths = on_copy_paths
        self.on_paste_files = on_paste_files
        self.on_reveal_files = on_reveal_files
        self.on_preview_key = on_preview_key
        self.on_drag_state = on_drag_state
        self.copy_only_drag = copy_only_drag
        self._drop_indicator_row = -1
        self._drag_start_pos = None
        self._pending_toggle_row = -1
        self.setAcceptDrops(accept_drops)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDrop if accept_drops else QAbstractItemView.DragOnly)
        self.setDefaultDropAction(Qt.CopyAction if copy_only_drag else Qt.MoveAction)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            idx = self.indexAt(event.pos())
            if (
                idx.isValid()
                and self.selectionModel().isRowSelected(idx.row(), QModelIndex())
                and (event.modifiers() & (Qt.ShiftModifier | Qt.AltModifier | Qt.ControlModifier))
            ):
                # Preserve existing multi-selection when holding a modifier to start a drag
                self._drag_start_pos = event.pos()
                is_toggle_only = bool(event.modifiers() & Qt.ControlModifier) and not bool(
                    event.modifiers() & (Qt.ShiftModifier | Qt.AltModifier)
                )
                self._pending_toggle_row = idx.row() if is_toggle_only else -1
                event.accept()
                return
        self._drag_start_pos = None
        self._pending_toggle_row = -1
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_start_pos is not None and (event.buttons() & Qt.LeftButton):
            if (event.pos() - self._drag_start_pos).manhattanLength() >= QApplication.startDragDistance():
                self._drag_start_pos = None
                self._pending_toggle_row = -1
                self.startDrag(Qt.CopyAction | Qt.MoveAction)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag_start_pos is not None:
            row = self._pending_toggle_row
            self._drag_start_pos = None
            self._pending_toggle_row = -1
            if row >= 0 and row < self.rowCount():
                self.selectionModel().select(
                    self.model().index(row, 0), QItemSelectionModel.Toggle | QItemSelectionModel.Rows
                )
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers() & ~Qt.KeypadModifier
        if mods == Qt.ControlModifier and key == Qt.Key_A:
            self.selectAll()
            if self.on_select_all:
                self.on_select_all()
            event.accept()
            return
        if mods == Qt.ControlModifier and key == Qt.Key_C:
            if self.on_copy_files:
                self.on_copy_files()
                event.accept()
                return
        if mods == (Qt.ControlModifier | Qt.ShiftModifier) and key == Qt.Key_C:
            if self.on_copy_paths:
                self.on_copy_paths()
                event.accept()
                return
        if mods == Qt.ControlModifier and key == Qt.Key_V:
            if self.on_paste_files:
                self.on_paste_files()
                event.accept()
                return
        if mods == Qt.ControlModifier and key in (Qt.Key_Return, Qt.Key_Enter):
            if self.on_reveal_files:
                self.on_reveal_files()
                event.accept()
                return
        if key in (Qt.Key_Delete, Qt.Key_Backspace) and mods == Qt.NoModifier:
            if self.on_delete_key:
                self.on_delete_key()
                event.accept()
                return
        if key in (Qt.Key_Return, Qt.Key_Enter) and mods == Qt.NoModifier:
            if self.on_enter_key:
                self.on_enter_key()
                event.accept()
                return
        if key == Qt.Key_Space and mods == Qt.NoModifier:
            if self.on_preview_key:
                self.on_preview_key()
                event.accept()
                return
        if self.on_type_to_filter and mods in (Qt.NoModifier, Qt.ShiftModifier):
            txt = event.text()
            if txt and len(txt) == 1 and txt.isprintable() and not txt.isspace():
                self.on_type_to_filter(txt)
                event.accept()
                return
        super().keyPressEvent(event)

    def startDrag(self, supportedActions):
        rows = sorted({idx.row() for idx in self.selectionModel().selectedRows()})
        if not rows:
            return
        paths = [self.item(r, 4).text() for r in rows if self.item(r, 4)]
        mime = QMimeData()
        payload = json.dumps({"rows": rows, "paths": paths, "copy_only": self.copy_only_drag}).encode("utf-8")
        mime.setData(_MIME_WS_ROWS, payload)
        drag = QDrag(self)
        drag.setMimeData(mime)
        if self.on_drag_state:
            self.on_drag_state(True)
        try:
            if self.copy_only_drag:
                drag.exec_(Qt.CopyAction, Qt.CopyAction)
            else:
                drag.exec_(Qt.CopyAction | Qt.MoveAction, Qt.MoveAction)
        finally:
            if self.on_drag_state:
                self.on_drag_state(False)

    def _calc_drop_row(self, y: int) -> int:
        row = self.rowAt(y)
        if row < 0:
            return self.rowCount()
        rect = self.visualRect(self.model().index(row, 0))
        if y > rect.center().y():
            return row + 1
        return row

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(_MIME_WS_ROWS) or event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat(_MIME_WS_ROWS):
            self._drop_indicator_row = self._calc_drop_row(event.pos().y())
            self.viewport().update()
            event.acceptProposedAction()
        elif event.mimeData().hasUrls():
            self._drop_indicator_row = 0
            self.viewport().update()
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dragLeaveEvent(self, event):
        self._drop_indicator_row = -1
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        drop_row = self._drop_indicator_row
        self._drop_indicator_row = -1
        self.viewport().update()
        mime = event.mimeData()
        if mime.hasFormat(_MIME_WS_ROWS) and self.on_reorder_rows:
            try:
                data = json.loads(bytes(mime.data(_MIME_WS_ROWS)).decode("utf-8"))
                src_rows = data.get("rows", [])
                target_row = drop_row if drop_row >= 0 else self._calc_drop_row(event.pos().y())
                self.on_reorder_rows(src_rows, target_row)
                event.acceptProposedAction()
                return
            except Exception:
                pass
        if mime.hasUrls() and self.on_drop_paths:
            paths = [u.toLocalFile() for u in mime.urls() if u.toLocalFile()]
            if paths:
                self.on_drop_paths(paths)
            event.acceptProposedAction()
        else:
            event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._drop_indicator_row >= 0 and self.rowCount() > 0:
            painter = QPainter(self.viewport())
            painter.setRenderHint(QPainter.Antialiasing)
            if self._drop_indicator_row >= self.rowCount():
                rect = self.visualRect(self.model().index(self.rowCount() - 1, 0))
                y = rect.bottom()
            else:
                rect = self.visualRect(self.model().index(self._drop_indicator_row, 0))
                y = rect.top()
            y = max(1, min(y, self.viewport().height() - 2))
            painter.setPen(QPen(QColor("#2563EB"), 2))
            painter.drawLine(6, y, self.viewport().width() - 6, y)
            painter.setBrush(QColor("#2563EB"))
            painter.drawEllipse(QRectF(2, y - 3.5, 7, 7))
            painter.end()


class WorkspaceItemDelegate(QStyledItemDelegate):
    """Paints aligned workspace rows with right-aligned counts, linear pin icons, and group dividers."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.theme = "light"

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        is_last_pinned = bool(index.data(Qt.UserRole + 3))
        return QSize(0, 40 if is_last_pinned else 32)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        t = get_theme_tokens(self.theme)

        name = index.data(Qt.UserRole) or index.data(Qt.DisplayRole) or ""
        is_pinned = bool(index.data(Qt.UserRole + 1))
        count = index.data(Qt.UserRole + 2)
        if count is None:
            count = 0
        is_last_pinned = bool(index.data(Qt.UserRole + 3))

        row_rect = option.rect.adjusted(0, 1, 0, -9 if is_last_pinned else -1)
        is_selected = bool(option.state & QStyle.State_Selected)
        is_hover = bool(option.state & QStyle.State_MouseOver)

        if is_selected:
            painter.setPen(QPen(QColor(t["border"]), 1))
            painter.setBrush(QColor(t["bg_pressed"] if self.theme == "light" else t["bg_hover"]))
            painter.drawRoundedRect(QRectF(row_rect).adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
        elif is_hover:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(t["bg_hover"]))
            painter.drawRoundedRect(QRectF(row_rect), 7, 7)

        # Right-aligned muted count text (clean, no noisy capsule border)
        count_str = str(count)
        cnt_font = QFont(option.font)
        cnt_font.setPixelSize(max(11, option.font.pixelSize() - 1 if option.font.pixelSize() > 0 else 12))
        painter.setFont(cnt_font)
        cfm = painter.fontMetrics()
        cnt_w = cfm.horizontalAdvance(count_str)
        cnt_col_w = max(cfm.horizontalAdvance("999"), cnt_w)
        cnt_x = row_rect.right() - cnt_col_w - 8
        painter.setPen(QColor(t["text_sec"]))
        painter.drawText(
            QRectF(cnt_x, row_rect.top(), cnt_col_w + 2, row_rect.height()),
            Qt.AlignVCenter | Qt.AlignRight,
            count_str,
        )

        right_edge = cnt_x - 6
        if is_pinned:
            pin_size = 13
            pin_x = int(right_edge - pin_size)
            pin_y = int(row_rect.center().y() - pin_size / 2.0)
            make_icon("pin", t["text_sec"], pin_size).paint(painter, pin_x, pin_y, pin_size, pin_size)
            right_edge = pin_x - 5

        # Left-aligned workspace name (uniform X across pinned and normal items)
        text_font = QFont(option.font)
        text_font.setWeight(QFont.Medium if is_selected else QFont.Normal)
        painter.setFont(text_font)
        tfm = painter.fontMetrics()
        text_left = row_rect.left() + 8
        avail_w = max(20, int(right_edge - text_left))
        elided = tfm.elidedText(str(name), Qt.ElideRight, avail_w)
        painter.setPen(QColor(t["text_strong"] if is_selected else t["text"]))
        painter.drawText(
            QRectF(text_left, row_rect.top(), avail_w, row_rect.height()),
            Qt.AlignVCenter | Qt.AlignLeft,
            elided,
        )

        # Single clean group divider only between pinned and normal workspaces
        if is_last_pinned:
            div_y = option.rect.bottom() - 4
            painter.setPen(QPen(QColor(t["border_light"]), 1))
            painter.drawLine(option.rect.left() + 4, div_y, option.rect.right() - 4, div_y)

        # Drag-reorder insertion indicator line
        parent_list = self.parent()
        drop_idx = getattr(parent_list, "_drop_insert_idx", -1) if parent_list is not None else -1
        if drop_idx == index.row():
            line_y = option.rect.top() + 1
            painter.setPen(QPen(QColor(t["accent"]), 2))
            painter.drawLine(option.rect.left() + 6, line_y, option.rect.right() - 6, line_y)
        elif parent_list is not None and drop_idx == parent_list.count() and index.row() == parent_list.count() - 1:
            line_y = option.rect.bottom() - 1
            painter.setPen(QPen(QColor(t["accent"]), 2))
            painter.drawLine(option.rect.left() + 6, line_y, option.rect.right() - 6, line_y)

        painter.restore()


class WorkspaceListWidget(QListWidget):
    """Left sidebar workspace list accepting internal drag-reorder and files dragged from ws_table/Finder/Explorer."""

    def __init__(self, on_drop_to_ws=None, on_enter_key=None, on_paste_files=None, on_reorder_ws=None, parent=None):
        super().__init__(parent)
        self.on_drop_to_ws = on_drop_to_ws
        self.on_enter_key = on_enter_key
        self.on_paste_files = on_paste_files
        self.on_reorder_ws = on_reorder_ws
        self._hover_row = -1
        self._hover_mode = ""
        self._hover_count = 0
        self._drop_insert_idx = -1
        self._delegate = WorkspaceItemDelegate(self)
        self.setItemDelegate(self._delegate)
        self.setStyleSheet(
            "QListWidget { border: none; outline: none; padding: 0px; }"
            "QListWidget::item { padding: 0px; margin: 0px; border: none; background: transparent; }"
            "QListWidget::item:hover, QListWidget::item:selected, QListWidget::item:selected:!active { background: transparent; }"
        )
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.ElideRight)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDropIndicatorShown(False)

    def set_theme(self, theme: str):
        self._delegate.theme = theme
        self.viewport().update()

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers() & ~Qt.KeypadModifier
        if key in (Qt.Key_Return, Qt.Key_Enter) and mods == Qt.NoModifier:
            if self.on_enter_key:
                self.on_enter_key()
                event.accept()
                return
        if key == Qt.Key_Space and mods == Qt.NoModifier:
            if self.on_preview_key:
                self.on_preview_key()
                event.accept()
                return
        if mods == Qt.ControlModifier and key == Qt.Key_V:
            if self.on_paste_files:
                self.on_paste_files()
                event.accept()
                return
        super().keyPressEvent(event)

    def _calc_ws_insert_idx(self, pos, src_pinned: bool) -> int:
        total = self.count()
        pinned_count = sum(1 for i in range(total) if bool(self.item(i).data(Qt.UserRole + 1)))
        g_start, g_end = (0, pinned_count) if src_pinned else (pinned_count, total)
        item = self.itemAt(pos)
        if item is None:
            raw = g_end
        else:
            r = self.row(item)
            rect = self.visualItemRect(item)
            raw = r if pos.y() < rect.center().y() else r + 1
        return max(g_start, min(g_end, raw))

    def startDrag(self, supportedActions):
        item = self.currentItem()
        if item is None:
            sel = self.selectedItems()
            item = sel[0] if sel else None
        if item is None:
            return
        mime = QMimeData()
        payload = json.dumps({
            "name": item.data(Qt.UserRole),
            "row": self.row(item),
            "pinned": bool(item.data(Qt.UserRole + 1)),
        }).encode("utf-8")
        mime.setData(_MIME_WS_ITEM, payload)
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec_(Qt.MoveAction)

    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if mime.hasFormat(_MIME_WS_ITEM) or mime.hasFormat(_MIME_WS_ROWS) or mime.hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        mime = event.mimeData()
        if mime.hasFormat(_MIME_WS_ITEM):
            try:
                data = json.loads(bytes(mime.data(_MIME_WS_ITEM)).decode("utf-8"))
                src_pinned = bool(data.get("pinned", False))
            except Exception:
                src_pinned = False
            self._hover_row = -1
            self._hover_mode = ""
            self._hover_count = 0
            self._drop_insert_idx = self._calc_ws_insert_idx(event.pos(), src_pinned)
            self.viewport().update()
            event.setDropAction(Qt.MoveAction)
            event.accept()
            return
        self._drop_insert_idx = -1
        item = self.itemAt(event.pos())
        if item and mime.hasFormat(_MIME_WS_ROWS):
            self._hover_row = self.row(item)
            copy_only = False
            try:
                data = json.loads(bytes(mime.data(_MIME_WS_ROWS)).decode("utf-8"))
                self._hover_count = len(data.get("paths", []))
                copy_only = bool(data.get("copy_only", False))
            except Exception:
                self._hover_count = 0
            is_copy = copy_only or _is_copy_drag(event.keyboardModifiers() | QApplication.keyboardModifiers())
            self._hover_mode = "copy" if is_copy else "move"
            self.viewport().update()
            event.setDropAction(Qt.CopyAction if is_copy else Qt.MoveAction)
            event.accept()
        elif item and mime.hasUrls():
            self._hover_row = self.row(item)
            self._hover_mode = "copy"
            self._hover_count = sum(1 for u in mime.urls() if u.toLocalFile())
            self.viewport().update()
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            self._hover_row = -1
            self._hover_mode = ""
            self._hover_count = 0
            self.viewport().update()
            event.ignore()

    def dragLeaveEvent(self, event):
        self._hover_row = -1
        self._hover_mode = ""
        self._hover_count = 0
        self._drop_insert_idx = -1
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        mime = event.mimeData()
        if mime.hasFormat(_MIME_WS_ITEM):
            self._hover_row = -1
            self._hover_mode = ""
            self._hover_count = 0
            self._drop_insert_idx = -1
            self.viewport().update()
            try:
                data = json.loads(bytes(mime.data(_MIME_WS_ITEM)).decode("utf-8"))
                src_name = data.get("name", "")
                src_row = int(data.get("row", -1))
                src_pinned = bool(data.get("pinned", False))
            except Exception:
                event.ignore()
                return
            total = self.count()
            if not src_name or not (0 <= src_row < total):
                event.ignore()
                return
            insert_idx = self._calc_ws_insert_idx(event.pos(), src_pinned)
            names = [self.item(i).data(Qt.UserRole) for i in range(total)]
            names.pop(src_row)
            dst = insert_idx - 1 if insert_idx > src_row else insert_idx
            dst = max(0, min(len(names), dst))
            names.insert(dst, src_name)
            if self.on_reorder_ws:
                self.on_reorder_ws(names)
            event.setDropAction(Qt.MoveAction)
            event.accept()
            return

        item = self.itemAt(event.pos())
        self._hover_row = -1
        self._hover_mode = ""
        self._hover_count = 0
        self._drop_insert_idx = -1
        self.viewport().update()
        if not item or not self.on_drop_to_ws:
            event.ignore()
            return
        target_ws = item.data(Qt.UserRole)
        mime = event.mimeData()
        if mime.hasFormat(_MIME_WS_ROWS):
            try:
                data = json.loads(bytes(mime.data(_MIME_WS_ROWS)).decode("utf-8"))
                paths = data.get("paths", [])
                copy_only = bool(data.get("copy_only", False))
                is_copy = copy_only or _is_copy_drag(event.keyboardModifiers() | QApplication.keyboardModifiers())
                move = not is_copy
                if paths:
                    self.on_drop_to_ws(target_ws, paths, move)
                event.setDropAction(Qt.CopyAction if is_copy else Qt.MoveAction)
                event.accept()
                return
            except Exception:
                pass
        if mime.hasUrls():
            paths = [u.toLocalFile() for u in mime.urls() if u.toLocalFile()]
            if paths:
                self.on_drop_to_ws(target_ws, paths, False)
            event.setDropAction(Qt.CopyAction)
            event.accept()
            return
        event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        if 0 <= self._hover_row < self.count():
            item = self.item(self._hover_row)
            rect = self.visualItemRect(item).adjusted(2, 1, -2, -1)
            is_copy = self._hover_mode == "copy"
            accent = QColor("#059669") if is_copy else QColor("#2563EB")
            fill = QColor(5, 150, 105, 22) if is_copy else QColor(37, 99, 235, 22)
            painter = QPainter(self.viewport())
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(accent, 2))
            painter.setBrush(fill)
            painter.drawRoundedRect(QRectF(rect), 6, 6)
            if self._hover_mode:
                count_str = f" {self._hover_count} 项" if self._hover_count > 0 else ""
                badge_text = f"+ 复制{count_str}" if is_copy else f"→ 移动{count_str}"
                font = QFont(self.font())
                font.setPixelSize(11)
                font.setBold(True)
                painter.setFont(font)
                fm = painter.fontMetrics()
                tw = fm.horizontalAdvance(badge_text)
                pill_w = tw + 12
                pill_h = min(rect.height() - 6, 20)
                pill_x = rect.right() - pill_w - 6
                pill_y = rect.center().y() - pill_h / 2.0
                pill_rect = QRectF(pill_x, pill_y, pill_w, pill_h)
                painter.setPen(Qt.NoPen)
                painter.setBrush(accent)
                painter.drawRoundedRect(pill_rect, pill_h / 2.0, pill_h / 2.0)
                painter.setPen(QColor("#FFFFFF"))
                painter.drawText(pill_rect, Qt.AlignCenter, badge_text)
            painter.end()


class EmptyDropZone(QFrame):
    """Friendly empty-state card that also accepts drag-and-drop."""

    def __init__(self, on_drop_paths=None, on_browse=None, parent=None):
        super().__init__(parent)
        self.setObjectName("EmptyDropZone")
        self.on_drop_paths = on_drop_paths
        self.setAcceptDrops(True)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(10)

        self.title_lbl = QLabel("工作区暂无文件")
        self.title_lbl.setObjectName("EmptyTitle")
        self.title_lbl.setAlignment(Qt.AlignCenter)

        self._default_sub = (
            f"将文件或文件夹直接拖放到此处，或按 {pb.fmt_shortcut('Ctrl+O')} 添加 / "
            f"{pb.fmt_shortcut('Ctrl+V')} 粘贴路径"
        )
        self.sub_lbl = QLabel(self._default_sub)
        self.sub_lbl.setObjectName("EmptySub")
        self.sub_lbl.setAlignment(Qt.AlignCenter)

        self.btn_add = QPushButton("选择文件添加")
        self.btn_add.setObjectName("PrimaryBtn")
        self.btn_add.setFixedWidth(140)
        if on_browse:
            self.btn_add.clicked.connect(on_browse)

        layout.addWidget(self.title_lbl)
        layout.addWidget(self.sub_lbl)
        layout.addSpacing(4)
        layout.addWidget(self.btn_add, alignment=Qt.AlignCenter)

    def set_no_workspace_mode(self, no_ws: bool):
        if no_ws:
            self.title_lbl.setText("暂无工作区")
            self.sub_lbl.setText("请先在左下角输入名称并点击「新建」，或右键导入工作区")
            self.btn_add.setVisible(False)
            self.setAcceptDrops(False)
        else:
            self.title_lbl.setText("工作区暂无文件")
            self.sub_lbl.setText(self._default_sub)
            self.btn_add.setVisible(True)
            self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if event.mimeData().hasUrls() and self.on_drop_paths:
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.toLocalFile()]
            if paths:
                self.on_drop_paths(paths)
            event.acceptProposedAction()


class HotkeyRecorderEdit(QLineEdit):
    """Press-to-record hotkey input with live modifier preview and conflict callback."""

    def __init__(self, initial_value: str = "", on_changed=None, parent=None):
        super().__init__(parent)
        self.hotkey_value = initial_value or default_global_hotkey()
        self.on_changed = on_changed
        self.setReadOnly(True)
        self.setText(self.hotkey_value)
        self.setPlaceholderText("点击此处并直接按下快捷键组合...")
        self.setToolTip("点击后直接按下快捷键组合，按 Backspace 禁用，按 Esc 取消")

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.setText("请按下快捷键组合...")

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.setText(self.hotkey_value)

    def clear_hotkey(self):
        self.hotkey_value = "禁用"
        self.setText(self.hotkey_value)
        if self.on_changed:
            self.on_changed(self.hotkey_value)

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers() & ~Qt.KeypadModifier

        # Escape cancels recording without closing parent dialog
        if key == Qt.Key_Escape and mods == Qt.NoModifier:
            self.setText(self.hotkey_value)
            self.clearFocus()
            event.accept()
            return

        # Backspace / Delete clears hotkey
        if key in (Qt.Key_Backspace, Qt.Key_Delete) and mods == Qt.NoModifier:
            self.clear_hotkey()
            self.clearFocus()
            event.accept()
            return

        mod_parts = []
        if pb.is_macos():
            if mods & Qt.MetaModifier:
                mod_parts.append("Ctrl")
            if mods & Qt.ControlModifier:
                mod_parts.append("Cmd")
        else:
            if mods & Qt.ControlModifier:
                mod_parts.append("Ctrl")
            if mods & Qt.MetaModifier:
                mod_parts.append("Win")
        if mods & Qt.AltModifier:
            mod_parts.append("Alt")
        if mods & Qt.ShiftModifier:
            mod_parts.append("Shift")

        # Pure modifier press -> show live preview
        if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_Super_L, Qt.Key_Super_R):
            if mod_parts:
                self.setText("+".join(mod_parts) + "+...")
            event.accept()
            return

        key_name = self._key_to_name(key)
        if not key_name:
            event.accept()
            return

        is_fn_key = key_name.startswith("F") and key_name[1:].isdigit()
        if not mod_parts and not is_fn_key:
            self.setText("请搭配 Ctrl / Alt / Shift 或使用 F1-F12")
            event.accept()
            return

        combo = "+".join(mod_parts + [key_name])
        self.hotkey_value = combo
        self.setText(combo)
        self.clearFocus()
        if self.on_changed:
            self.on_changed(combo)
        event.accept()

    @staticmethod
    def _key_to_name(key: int) -> str:
        if Qt.Key_A <= key <= Qt.Key_Z:
            return chr(key)
        if Qt.Key_0 <= key <= Qt.Key_9:
            return chr(key)
        if Qt.Key_F1 <= key <= Qt.Key_F12:
            return f"F{key - Qt.Key_F1 + 1}"
        special = {
            Qt.Key_Space: "Space",
            Qt.Key_Tab: "Tab",
            Qt.Key_Return: "Enter",
            Qt.Key_Enter: "Enter",
            Qt.Key_Up: "Up",
            Qt.Key_Down: "Down",
            Qt.Key_Left: "Left",
            Qt.Key_Right: "Right",
        }
        return special.get(key, "")


class CleanComboBox(QPushButton):
    """Theme-aware selector button backed by a clean QMenu (avoids macOS QComboBox popup quirks)."""

    currentIndexChanged = pyqtSignal(int)

    def __init__(self, theme: str = "light", parent=None):
        super().__init__(parent)
        self._items = []
        self._current_idx = -1
        self._theme = theme
        self.setFixedHeight(32)
        self.setStyleSheet("QPushButton { text-align: left; padding: 4px 28px 4px 12px; }")
        self.clicked.connect(self._open_menu)

    def addItem(self, text: str, userData=None):
        self._items.append((text, userData))
        if self._current_idx == -1:
            self._current_idx = 0
            self.setText(text)

    def count(self) -> int:
        return len(self._items)

    def findData(self, val) -> int:
        for i, (_, data) in enumerate(self._items):
            if data == val:
                return i
        return -1

    def currentIndex(self) -> int:
        return self._current_idx

    def currentData(self):
        if 0 <= self._current_idx < len(self._items):
            return self._items[self._current_idx][1]
        return None

    def setCurrentIndex(self, idx: int):
        if 0 <= idx < len(self._items) and idx != self._current_idx:
            self._current_idx = idx
            self.setText(self._items[idx][0])
            self.currentIndexChanged.emit(idx)

    def _open_menu(self):
        menu = QMenu(self)
        menu.setMinimumWidth(self.width())
        t = get_theme_tokens(self._theme)
        use_native_check = pb.is_macos()
        for i, (text, _) in enumerate(self._items):
            is_cur = (i == self._current_idx)
            label = text if use_native_check else (("✓  " if is_cur else "    ") + text)
            act = menu.addAction(label)
            if use_native_check:
                act.setCheckable(True)
                act.setChecked(is_cur)
            act.triggered.connect(lambda checked=False, idx=i: self.setCurrentIndex(idx))
        item_pad = "6px 14px 6px 6px" if use_native_check else "6px 12px"
        menu.setStyleSheet(
            f"QMenu {{ background-color: {t['bg_card']}; border: 1px solid {t['border']}; padding: 5px; color: {t['text']}; }}"
            f"QMenu::item {{ padding: {item_pad}; border-radius: 6px; color: {t['text']}; }}"
            f"QMenu::item:selected {{ background-color: {t['bg_hover']}; color: {t['text_strong']}; }}"
        )
        menu.exec_(self.mapToGlobal(QPoint(0, self.height() + 4)))

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = self.palette().text().color()
        color.setAlpha(185)
        p.setPen(QPen(color, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        cx = self.width() - 15.0
        cy = self.height() / 2.0 - 1.0
        p.drawLine(QPointF(cx - 4.0, cy - 1.5), QPointF(cx, cy + 2.5))
        p.drawLine(QPointF(cx, cy + 2.5), QPointF(cx + 4.0, cy - 1.5))
        p.end()


class CleanCheckBox(QCheckBox):
    """QCheckBox that draws a crisp white checkmark inside the checked indicator."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            opt = QStyleOptionButton()
            self.initStyleOption(opt)
            ind = self.style().subElementRect(QStyle.SE_CheckBoxIndicator, opt, self)
            if ind.isValid():
                p = QPainter(self)
                p.setRenderHint(QPainter.Antialiasing)
                p.setPen(QPen(QColor("#FFFFFF"), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                cx, cy = ind.center().x(), ind.center().y()
                p.drawLine(QPointF(cx - 4.0, cy + 0.3), QPointF(cx - 1.2, cy + 3.2))
                p.drawLine(QPointF(cx - 1.2, cy + 3.2), QPointF(cx + 4.3, cy - 3.0))
                p.end()


class NumericStepper(QFrame):
    """Cross-platform modern numeric stepper (- [value] +) avoiding broken QSS spin arrows."""

    def __init__(self, minimum: int, maximum: int, value: int, parent=None):
        super().__init__(parent)
        self.setObjectName("StepperBox")
        self.setFixedHeight(30)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 1, 2, 1)
        layout.setSpacing(0)

        self.btn_minus = QPushButton("−")
        self.btn_minus.setObjectName("StepperBtn")
        self.spin = QSpinBox()
        self.spin.setObjectName("CleanSpin")
        self.spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.spin.setAlignment(Qt.AlignCenter)
        self.spin.setRange(minimum, maximum)
        self.spin.setValue(value)

        self.btn_plus = QPushButton("+")
        self.btn_plus.setObjectName("StepperBtn")

        self.btn_minus.clicked.connect(self.spin.stepDown)
        self.btn_plus.clicked.connect(self.spin.stepUp)

        layout.addWidget(self.btn_minus)
        layout.addWidget(self.spin)
        layout.addWidget(self.btn_plus)

    def value(self) -> int:
        return self.spin.value()

    def setValue(self, val: int) -> None:
        self.spin.setValue(int(val))


