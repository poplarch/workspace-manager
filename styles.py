import sys
from typing import Dict


def _os_font_family() -> str:
    if sys.platform == "darwin":
        return '"PingFang SC", "SF Pro Text", "Helvetica Neue", sans-serif'
    if sys.platform == "win32":
        return '"Microsoft YaHei UI", "Segoe UI", sans-serif'
    return '"Noto Sans CJK SC", "WenQuanYi Micro Hei", "DejaVu Sans", sans-serif'


GITHUB_LIGHT: Dict[str, str] = {
    "bg_win": "#F6F8FA",
    "bg_card": "#FFFFFF",
    "bg_elevated": "#F6F8FA",
    "bg_hover": "#F3F4F6",
    "bg_pressed": "#EAECEF",
    "bg_seg": "#EAECEF",
    "border": "#D0D7DE",
    "border_light": "#E1E4E8",
    "divider": "#EAECEF",
    "text": "#1F2328",
    "text_strong": "#1F2328",
    "text_sec": "#656D76",
    "text_muted": "#8C959F",
    "accent": "#0969DA",
    "accent_hover": "#0550AE",
    "accent_pressed": "#033D8B",
    "accent_tint": "#DDF4FF",
    "accent_tint_inactive": "#EBF5FF",
    "accent_text": "#0550AE",
    "focus_border": "#54AEFF",
    "sel_bg": "#EAECEF",
    "sel_bg_inactive": "#F3F4F6",
    "badge_bg": "#F3F4F6",
    "badge_text": "#57606A",
    "danger": "#CF222E",
    "danger_bg": "#FFEBE9",
    "danger_hover": "#FFD8D5",
    "danger_border": "#FF8182",
    "icon": "#57606A",
    "sort_bar_bg": "#DDF4FF",
    "sort_bar_border": "#80CCFF",
    "sort_bar_text": "#0550AE",
    "code_bg": "#F6F8FA",
}

IDEA_DARK: Dict[str, str] = {
    "bg_win": "#1E1F22",
    "bg_card": "#2B2D30",
    "bg_elevated": "#26282E",
    "bg_hover": "#35373B",
    "bg_pressed": "#404247",
    "bg_seg": "#1E1F22",
    "border": "#43454A",
    "border_light": "#393B40",
    "divider": "#393B40",
    "text": "#DFE1E5",
    "text_strong": "#FFFFFF",
    "text_sec": "#9DA0A8",
    "text_muted": "#6F737A",
    "accent": "#3574F0",
    "accent_hover": "#2E65D8",
    "accent_pressed": "#2554B8",
    "accent_tint": "#2E436E",
    "accent_tint_inactive": "#263554",
    "accent_text": "#8AB4F8",
    "focus_border": "#568AF2",
    "sel_bg": "#35373B",
    "sel_bg_inactive": "#2E3034",
    "badge_bg": "#35373B",
    "badge_text": "#9DA0A8",
    "danger": "#F75464",
    "danger_bg": "#402529",
    "danger_hover": "#522B31",
    "danger_border": "#7F3139",
    "icon": "#9DA0A8",
    "sort_bar_bg": "#25324D",
    "sort_bar_border": "#3574F0",
    "sort_bar_text": "#8AB4F8",
    "code_bg": "#1E1F22",
}


def get_theme_tokens(theme: str = "light") -> Dict[str, str]:
    return IDEA_DARK if str(theme).lower() == "dark" else GITHUB_LIGHT


def build_stylesheet(font_size: int = 14, theme: str = "light") -> str:
    font_family = _os_font_family()
    t = get_theme_tokens(theme)
    return f"""
QMainWindow, QDialog {{
    background-color: {t['bg_win']};
    color: {t['text']};
    font-family: {font_family};
    font-size: {font_size}px;
}}

QWidget {{
    font-family: {font_family};
    font-size: {font_size}px;
    color: {t['text']};
}}

/* Top Bar & Segmented Navigation */
QFrame#TopNavBar {{
    background-color: {t['bg_card']};
    border-bottom: 1px solid {t['border_light']};
}}

QLabel#AppTitle {{
    font-size: {font_size + 2}px;
    font-weight: 600;
    color: {t['text_strong']};
}}

QFrame#TopNavDivider {{
    background-color: {t['divider']};
    min-width: 1px;
    max-width: 1px;
    min-height: 16px;
    max-height: 16px;
}}

QPushButton#SegBtn {{
    background-color: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0px;
    min-height: 42px;
    max-height: 42px;
    padding: 0px 10px;
    margin: 0px 2px;
    font-weight: 500;
    color: {t['text_sec']};
}}

QPushButton#SegBtn:hover {{
    color: {t['text_strong']};
}}

QPushButton#SegBtn:checked {{
    color: {t['text_strong']};
    font-weight: 600;
    border-bottom: 2px solid {t['accent']};
}}

/* Cards & Panels */
QFrame#CardPanel {{
    background-color: {t['bg_card']};
    border: 1px solid {t['border_light']};
    border-radius: 12px;
}}

QLabel#SectionLabel {{
    font-size: {max(12, font_size - 1)}px;
    font-weight: 600;
    color: {t['text_sec']};
}}

QLabel#BadgeLabel {{
    background-color: {t['badge_bg']};
    color: {t['badge_text']};
    border-radius: 10px;
    padding: 2px 10px;
    font-size: {max(11, font_size - 2)}px;
    font-weight: 600;
}}

QLabel#WarnBadge, QPushButton#WarnBadgeBtn {{
    background-color: {t['danger_bg']};
    color: {t['danger']};
    border: 1px solid {t['danger_border']};
    border-radius: 10px;
    padding: 2px 10px;
    min-height: 0px;
    max-height: 24px;
    font-size: {max(11, font_size - 2)}px;
    font-weight: 600;
}}

QPushButton#WarnBadgeBtn:hover {{
    background-color: {t['danger_hover']};
    border-color: {t['danger']};
}}

QLineEdit#InlineFilter {{
    background-color: {t['bg_elevated']};
    border: 1px solid {t['border']};
    border-radius: 6px;
    padding: 4px 10px;
    min-height: 28px;
    max-height: 28px;
    font-size: {max(12, font_size - 1)}px;
}}

QLineEdit#InlineFilter:focus {{
    background-color: {t['bg_card']};
    border: 1px solid {t['focus_border']};
}}

/* Sidebar List */
QListWidget {{
    background-color: {t['bg_card']};
    border: none;
    outline: none;
    padding: 2px;
}}

QListWidget::item {{
    padding: 9px 12px;
    border-radius: 6px;
    margin: 2px 0px;
    color: {t['text']};
}}

QListWidget::item:hover {{
    background-color: {t['bg_hover']};
}}

QListWidget::item:selected {{
    background-color: {t['sel_bg']};
    color: {t['text_strong']};
    font-weight: 600;
}}

QListWidget::item:selected:!active {{
    background-color: {t['sel_bg_inactive']};
    color: {t['text_strong']};
    font-weight: 600;
}}

/* Tables */
QTableWidget {{
    background-color: {t['bg_card']};
    border: none;
    gridline-color: transparent;
    outline: none;
    selection-background-color: {t['sel_bg']};
    selection-color: {t['text_strong']};
}}

QTableWidget::item {{
    padding: 6px 8px;
    border-bottom: 1px solid {t['divider']};
}}

QTableWidget::item:selected {{
    background-color: {t['sel_bg']};
    color: {t['text_strong']};
}}

QTableWidget::item:selected:!active {{
    background-color: {t['sel_bg_inactive']};
    color: {t['text_strong']};
}}

QHeaderView::section {{
    background-color: {t['bg_elevated']};
    color: {t['text_sec']};
    font-weight: 600;
    font-size: {max(12, font_size - 1)}px;
    padding: 7px 10px;
    border: none;
    border-bottom: 1px solid {t['border_light']};
}}

QHeaderView::section:hover {{
    background-color: {t['bg_hover']};
    color: {t['text']};
}}

/* Inputs */
QLineEdit {{
    background-color: {t['bg_card']};
    border: 1px solid {t['border']};
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 22px;
    color: {t['text']};
    selection-background-color: {t['accent_tint']};
}}

QLineEdit:focus {{
    border: 1px solid {t['focus_border']};
}}

/* Buttons */
QPushButton {{
    background-color: {t['bg_card']};
    border: 1px solid {t['border']};
    border-radius: 6px;
    padding: 6px 14px;
    min-height: 20px;
    color: {t['text']};
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {t['bg_hover']};
    border-color: {t['text_muted']};
}}

QPushButton:pressed {{
    background-color: {t['bg_pressed']};
}}

QPushButton#PrimaryBtn {{
    background-color: {t['accent']};
    border: 1px solid {t['accent']};
    color: #FFFFFF;
    font-weight: 600;
}}

QPushButton#PrimaryBtn:hover {{
    background-color: {t['accent_hover']};
    border-color: {t['accent_hover']};
}}

QPushButton#PrimaryBtn:pressed {{
    background-color: {t['accent_pressed']};
}}

QPushButton#DangerBtn:hover {{
    background-color: {t['danger_bg']};
    border-color: {t['danger_border']};
    color: {t['danger']};
}}

QPushButton#GhostBtn {{
    background-color: transparent;
    border: none;
    border-radius: 6px;
    padding: 6px 10px;
    color: {t['text_sec']};
}}

QPushButton#GhostBtn:hover {{
    background-color: {t['bg_hover']};
    color: {t['text_strong']};
}}

QPushButton#IconBtn {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    min-width: 30px;
    max-width: 30px;
    min-height: 30px;
    max-height: 30px;
    padding: 0px;
}}

QPushButton#IconBtn:hover {{
    background-color: {t['bg_hover']};
    border-color: {t['border_light']};
}}

/* Stepper & Settings Dialog */
QFrame#StepperBox {{
    background-color: {t['bg_card']};
    border: 1px solid {t['border']};
    border-radius: 6px;
}}

QPushButton#StepperBtn {{
    background-color: transparent;
    border: none;
    border-radius: 4px;
    padding: 0px;
    min-height: 0px;
    min-width: 0px;
    font-size: {font_size + 1}px;
    font-weight: 600;
    color: {t['text_sec']};
}}

QPushButton#StepperBtn:hover {{
    background-color: {t['bg_hover']};
    color: {t['text_strong']};
}}

QSpinBox#CleanSpin {{
    background: transparent;
    border: none;
    padding: 0px 2px;
    min-height: 0px;
    font-weight: 600;
    color: {t['text_strong']};
}}

QComboBox {{
    background-color: {t['bg_card']};
    border: 1px solid {t['border']};
    border-radius: 6px;
    padding: 4px 28px 4px 10px;
    min-height: 24px;
    color: {t['text']};
}}

QComboBox::drop-down {{
    border: none;
    width: 26px;
}}

QComboBox::down-arrow {{
    image: none;
}}

QComboBox:focus {{
    border: 1px solid {t['focus_border']};
}}

QComboBox QAbstractItemView {{
    background-color: {t['bg_card']};
    border: 1px solid {t['border_light']};
    border-radius: 8px;
    padding: 4px;
    outline: none;
    color: {t['text']};
    selection-background-color: {t['accent_tint']};
    selection-color: {t['accent_text']};
}}

QComboBox QAbstractItemView::item {{
    padding: 6px 12px;
    border-radius: 5px;
    min-height: 24px;
}}

QLabel#GroupTitle {{
    font-size: {max(12, font_size - 1)}px;
    font-weight: 600;
    color: {t['text_strong']};
    padding-left: 2px;
}}

QFrame#SettingsCard {{
    background-color: {t['bg_card']};
    border: 1px solid {t['border_light']};
    border-radius: 10px;
}}

QFrame#RowDivider {{
    background-color: {t['divider']};
    min-height: 1px;
    max-height: 1px;
    border: none;
}}

QCheckBox {{
    spacing: 8px;
    color: {t['text']};
}}

QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border: 1px solid {t['border']};
    border-radius: 5px;
    background-color: {t['bg_card']};
}}

QCheckBox::indicator:hover {{
    border-color: {t['accent']};
}}

QCheckBox::indicator:checked {{
    background-color: {t['accent']};
    border-color: {t['accent']};
}}

/* Empty State Dropzone */
QFrame#EmptyDropZone {{
    background-color: {t['bg_elevated']};
    border: 2px dashed {t['border']};
    border-radius: 10px;
}}

QLabel#EmptyTitle {{
    font-size: {font_size + 2}px;
    font-weight: 600;
    color: {t['text_sec']};
}}

QLabel#EmptySub {{
    color: {t['text_muted']};
}}

/* Splitter Handle */
QSplitter::handle {{
    background-color: transparent;
    width: 8px;
}}

/* Status Bar */
QStatusBar {{
    background-color: {t['bg_card']};
    border-top: 1px solid {t['border_light']};
    color: {t['text_sec']};
    font-size: {max(11, font_size - 1)}px;
}}

/* Context Menus (compact native-like proportions; no outer border-radius avoids macOS double-frame) */
QMenu {{
    background-color: {t['bg_card']};
    border: 1px solid {t['border_light']};
    padding: 4px;
    font-size: {max(12, font_size - 1)}px;
    color: {t['text']};
}}

QMenu::item {{
    padding: 5px 20px 5px 10px;
    border-radius: 5px;
    color: {t['text']};
}}

QMenu::icon {{
    padding-left: 6px;
}}

QMenu::item:selected {{
    background-color: {t['bg_hover']};
    color: {t['text_strong']};
}}

QMenu::separator {{
    height: 1px;
    background: {t['divider']};
    margin: 4px 6px;
}}
""" + ("" if sys.platform == "darwin" else (
        f"""
/* Sleek rounded scrollbars on Windows/Linux (keep native overlay scroller on macOS) */
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px 1px;
    border: none;
}}

QScrollBar::handle:vertical {{
    background: {"rgba(157, 160, 168, 0.30)" if str(theme).lower() == "dark" else "rgba(140, 149, 159, 0.35)"};
    border-radius: 3px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background: {"rgba(157, 160, 168, 0.55)" if str(theme).lower() == "dark" else "rgba(101, 109, 118, 0.55)"};
}}

QScrollBar::handle:vertical:pressed {{
    background: {"rgba(157, 160, 168, 0.78)" if str(theme).lower() == "dark" else "rgba(101, 109, 118, 0.78)"};
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 1px 2px;
    border: none;
}}

QScrollBar::handle:horizontal {{
    background: {"rgba(157, 160, 168, 0.30)" if str(theme).lower() == "dark" else "rgba(140, 149, 159, 0.35)"};
    border-radius: 3px;
    min-width: 28px;
}}

QScrollBar::handle:horizontal:hover {{
    background: {"rgba(157, 160, 168, 0.55)" if str(theme).lower() == "dark" else "rgba(101, 109, 118, 0.55)"};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
    height: 0px;
    width: 0px;
    border: none;
}}
"""
    ))
