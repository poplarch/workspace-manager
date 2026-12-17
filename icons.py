from functools import lru_cache
from PyQt5.QtCore import Qt, QRectF, QPointF
from PyQt5.QtGui import QIcon, QPixmap, QPainter, QPen, QColor, QPainterPath


@lru_cache(maxsize=64)
def make_icon(name: str, color: str = "#4B5563", size: int = 16) -> QIcon:
    """Draw a crisp Antigravity-style 1.5px stroke monochrome vector icon."""
    scale = 2  # HiDPI 2x backing pixmap
    dim = size * scale
    pix = QPixmap(dim, dim)
    pix.fill(Qt.transparent)

    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(scale * (size / 16.0), scale * (size / 16.0))

    pen = QPen(QColor(color), 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    if name == "settings":
        import math
        path = QPainterPath()
        num_teeth = 6
        r_outer = 6.3
        r_inner = 4.6
        steps = num_teeth * 4
        pts = []
        for i in range(steps):
            ang = math.radians(i * (360.0 / steps) - 90.0)
            # 2 steps outer tooth, 2 steps inner valley -> smooth sculpted gear
            r = r_outer if (i % 4 in (0, 1)) else r_inner
            pts.append(QPointF(8.0 + r * math.cos(ang), 8.0 + r * math.sin(ang)))
        path.moveTo(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        path.closeSubpath()
        p.drawPath(path)
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(6.2, 6.2, 3.6, 3.6))

    elif name == "help":
        p.drawEllipse(QRectF(2.0, 2.0, 12.0, 12.0))
        path = QPainterPath()
        path.moveTo(6.3, 6.1)
        path.cubicTo(6.3, 4.7, 9.7, 4.7, 9.7, 6.3)
        path.cubicTo(9.7, 7.5, 8.0, 7.6, 8.0, 9.0)
        p.drawPath(path)
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(7.2, 10.6, 1.6, 1.6))

    elif name == "play":
        path = QPainterPath()
        path.moveTo(4.5, 3.0)
        path.lineTo(12.5, 8.0)
        path.lineTo(4.5, 13.0)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "pin":
        p.drawLine(QPointF(5.5, 3.0), QPointF(10.5, 3.0))
        p.drawLine(QPointF(6.5, 3.0), QPointF(6.0, 7.5))
        p.drawLine(QPointF(9.5, 3.0), QPointF(10.0, 7.5))
        p.drawLine(QPointF(4.2, 8.5), QPointF(11.8, 8.5))
        p.drawLine(QPointF(8.0, 8.5), QPointF(8.0, 13.5))

    elif name == "edit":
        path = QPainterPath()
        path.moveTo(10.8, 2.7)
        path.lineTo(13.3, 5.2)
        path.lineTo(5.8, 12.7)
        path.lineTo(2.8, 13.2)
        path.lineTo(3.3, 10.2)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "copy":
        p.drawRoundedRect(QRectF(5.5, 5.5, 8.0, 8.0), 1.5, 1.5)
        path = QPainterPath()
        path.moveTo(5.5, 10.5)
        path.lineTo(3.5, 10.5)
        path.lineTo(3.5, 3.5)
        path.lineTo(10.5, 3.5)
        path.lineTo(10.5, 5.5)
        p.drawPath(path)

    elif name == "folder":
        path = QPainterPath()
        path.moveTo(2.2, 4.5)
        path.lineTo(6.2, 4.5)
        path.lineTo(7.5, 6.0)
        path.lineTo(13.8, 6.0)
        path.lineTo(13.8, 12.5)
        path.lineTo(2.2, 12.5)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "locate":
        p.drawEllipse(QRectF(2.8, 2.8, 8.0, 8.0))
        p.drawLine(QPointF(9.6, 9.6), QPointF(13.2, 13.2))

    elif name == "export":
        p.drawRoundedRect(QRectF(2.5, 5.5, 11.0, 8.0), 1.5, 1.5)
        p.drawLine(QPointF(8.0, 9.5), QPointF(8.0, 2.5))
        p.drawLine(QPointF(5.5, 5.0), QPointF(8.0, 2.5))
        p.drawLine(QPointF(10.5, 5.0), QPointF(8.0, 2.5))

    elif name == "import":
        p.drawRoundedRect(QRectF(2.5, 5.5, 11.0, 8.0), 1.5, 1.5)
        p.drawLine(QPointF(8.0, 2.2), QPointF(8.0, 9.2))
        p.drawLine(QPointF(5.5, 6.8), QPointF(8.0, 9.2))
        p.drawLine(QPointF(10.5, 6.8), QPointF(8.0, 9.2))

    elif name == "plus":
        p.drawLine(QPointF(8.0, 3.2), QPointF(8.0, 12.8))
        p.drawLine(QPointF(3.2, 8.0), QPointF(12.8, 8.0))

    elif name == "move":
        p.drawLine(QPointF(2.5, 8.0), QPointF(13.0, 8.0))
        p.drawLine(QPointF(9.5, 4.5), QPointF(13.0, 8.0))
        p.drawLine(QPointF(9.5, 11.5), QPointF(13.0, 8.0))

    elif name == "open":
        p.drawLine(QPointF(6.5, 9.5), QPointF(13.0, 3.0))
        p.drawLine(QPointF(9.0, 3.0), QPointF(13.0, 3.0))
        p.drawLine(QPointF(13.0, 3.0), QPointF(13.0, 7.0))
        path = QPainterPath()
        path.moveTo(7.5, 3.5)
        path.lineTo(3.0, 3.5)
        path.lineTo(3.0, 13.0)
        path.lineTo(12.5, 13.0)
        path.lineTo(12.5, 8.5)
        p.drawPath(path)

    elif name == "clear":
        p.drawEllipse(QRectF(2.5, 2.5, 11.0, 11.0))
        p.drawLine(QPointF(5.5, 5.5), QPointF(10.5, 10.5))
        p.drawLine(QPointF(10.5, 5.5), QPointF(5.5, 10.5))

    elif name == "remove":
        p.drawEllipse(QRectF(2.5, 2.5, 11.0, 11.0))
        p.drawLine(QPointF(5.2, 8.0), QPointF(10.8, 8.0))

    elif name == "trash":
        p.drawLine(QPointF(2.8, 4.5), QPointF(13.2, 4.5))
        p.drawLine(QPointF(6.0, 4.5), QPointF(6.0, 2.8))
        p.drawLine(QPointF(6.0, 2.8), QPointF(10.0, 2.8))
        p.drawLine(QPointF(10.0, 2.8), QPointF(10.0, 4.5))
        p.drawRoundedRect(QRectF(4.0, 4.5, 8.0, 9.0), 1.3, 1.3)
        p.drawLine(QPointF(6.5, 7.0), QPointF(6.5, 11.0))
        p.drawLine(QPointF(9.5, 7.0), QPointF(9.5, 11.0))

    p.end()
    return QIcon(pix)


_EXT_COLOR_MAP = {
    ".pdf": "#DC2626",
    ".doc": "#2563EB", ".docx": "#2563EB", ".wps": "#2563EB", ".rtf": "#2563EB",
    ".xls": "#16A34A", ".xlsx": "#16A34A", ".et": "#16A34A", ".csv": "#16A34A",
    ".ppt": "#EA580C", ".pptx": "#EA580C", ".dps": "#EA580C",
    ".html": "#7C3AED", ".htm": "#7C3AED", ".py": "#7C3AED", ".js": "#7C3AED",
    ".ts": "#7C3AED", ".json": "#7C3AED", ".sh": "#7C3AED", ".md": "#7C3AED",
    ".zip": "#D97706", ".rar": "#D97706", ".7z": "#D97706", ".tar": "#D97706", ".gz": "#D97706",
    ".png": "#0891B2", ".jpg": "#0891B2", ".jpeg": "#0891B2", ".gif": "#0891B2", ".svg": "#0891B2",
    ".txt": "#0D9488", ".log": "#0D9488", ".ini": "#0D9488", ".conf": "#0D9488",
}


@lru_cache(maxsize=64)
def make_file_type_icon(ext: str = "", is_dir: bool = False, size: int = 18) -> QIcon:
    """Draw a crisp color-coded vector file/folder icon as cross-platform fallback (especially for Linux/UOS)."""
    scale = 2
    dim = size * scale
    pix = QPixmap(dim, dim)
    pix.fill(Qt.transparent)

    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(scale * (size / 16.0), scale * (size / 16.0))

    if is_dir:
        path = QPainterPath()
        path.moveTo(1.5, 4.0)
        path.lineTo(6.2, 4.0)
        path.lineTo(7.6, 5.5)
        path.lineTo(14.5, 5.5)
        path.lineTo(14.5, 13.0)
        path.lineTo(1.5, 13.0)
        path.closeSubpath()
        p.setPen(QPen(QColor("#2563EB"), 1.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(QColor("#60A5FA"))
        p.drawPath(path)
    else:
        accent = _EXT_COLOR_MAP.get(ext.lower(), "#64748B")
        doc = QPainterPath()
        doc.moveTo(3.0, 2.0)
        doc.lineTo(10.0, 2.0)
        doc.lineTo(13.0, 5.0)
        doc.lineTo(13.0, 14.0)
        doc.lineTo(3.0, 14.0)
        doc.closeSubpath()
        p.setPen(QPen(QColor(accent), 1.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(QColor("#FFFFFF"))
        p.drawPath(doc)

        # Folded corner
        p.drawLine(QPointF(10.0, 2.0), QPointF(10.0, 5.0))
        p.drawLine(QPointF(10.0, 5.0), QPointF(13.0, 5.0))

        # Colored content bars inside document
        p.setPen(QPen(QColor(accent), 1.3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(5.0, 7.6), QPointF(11.0, 7.6))
        p.drawLine(QPointF(5.0, 10.2), QPointF(9.5, 10.2))

    p.end()
    return QIcon(pix)
