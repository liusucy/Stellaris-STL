"""Visual language: palette, fonts and the global Qt stylesheet."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

COLORS = {
    "bg": "#060910",
    "bg_alt": "#080e17",
    "panel": "#0a121d",
    "panel_2": "#0d1725",
    "panel_3": "#111f30",
    "border": "#17273a",
    "border_hi": "#28465e",
    "text": "#e8f1f8",
    "text_soft": "#c5d6e4",
    "muted": "#8299ad",
    "muted_2": "#5c7287",
    "accent": "#58d7f2",
    "accent_soft": "#1b4c5c",
    "indigo": "#7c8cff",
    "gold": "#e8c26a",
    "green": "#56d6a0",
    "red": "#ff6b81",
    "orange": "#f0a35e",
}


def choose_font() -> QFont:
    available = set(QFontDatabase.families())
    for family in (
        "Microsoft YaHei UI",
        "Microsoft YaHei",
        "HarmonyOS Sans SC",
        "Noto Sans CJK SC",
        "Source Han Sans SC",
        "PingFang SC",
        "Segoe UI",
    ):
        if family in available:
            font = QFont(family, 10)
            font.setStyleHint(QFont.StyleHint.SansSerif)
            return font
    return QFont("Segoe UI", 10)


def apply_theme(app: QApplication) -> None:
    app.setFont(choose_font())
    app.setStyleSheet(STYLESHEET)


def tone_color(tone: str) -> str:
    return {
        "accent": COLORS["accent"],
        "green": COLORS["green"],
        "gold": COLORS["gold"],
        "red": COLORS["red"],
        "indigo": COLORS["indigo"],
        "muted": COLORS["muted"],
    }.get(tone, COLORS["muted"])


def tone_bg(tone: str) -> str:
    return {
        "accent": "rgba(88,215,242,0.10)",
        "green": "rgba(86,214,160,0.10)",
        "gold": "rgba(232,194,106,0.10)",
        "red": "rgba(255,107,129,0.11)",
        "indigo": "rgba(124,140,255,0.12)",
        "muted": "rgba(130,153,173,0.09)",
    }.get(tone, "rgba(130,153,173,0.09)")


STYLESHEET = f"""
* {{
    outline: none;
}}
QWidget {{
    color: {COLORS["text"]};
    font-size: 12px;
}}
QWidget#Root {{
    background: {COLORS["bg"]};
}}
QMainWindow {{
    background: {COLORS["bg"]};
}}
QWidget#SettingsHeader {{
    background: rgba(6,11,19,0.81);
}}
QFrame#TitleBar {{
    background: rgba(7,13,22,0.86);
    border-bottom: 1px solid #101b2a;
}}
QFrame#Sidebar {{
    background: rgba(7,13,22,0.87);
    border-right: 1px solid #101b2a;
}}
QWidget#Content {{
    background: transparent;
}}
QLabel#AppName {{
    font-size: 13px;
    font-weight: 600;
    color: {COLORS["text"]};
    letter-spacing: 1px;
}}
QLabel#AppTag {{
    font-size: 9px;
    color: {COLORS["muted_2"]};
    letter-spacing: 2px;
}}
QLabel#PageTitle {{
    font-size: 25px;
    font-weight: 600;
    color: #f2f8fd;
}}
QLabel#PageSubtitle {{
    font-size: 12px;
    color: {COLORS["muted"]};
}}
QLabel#SectionTitle {{
    font-size: 14px;
    font-weight: 600;
    color: {COLORS["text"]};
}}
QLabel#CardTitle {{
    font-size: 14px;
    font-weight: 600;
    color: {COLORS["text"]};
}}
QLabel#Muted {{
    color: {COLORS["muted"]};
    font-size: 11px;
}}
QLabel#Tiny {{
    color: {COLORS["muted_2"]};
    font-size: 10px;
}}
QLabel#Mono {{
    font-family: "Cascadia Mono", "Consolas", monospace;
    color: {COLORS["muted"]};
    font-size: 10px;
}}
QLabel#HeroKicker {{
    color: {COLORS["accent"]};
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 3px;
}}
QLabel#HeroTitle {{
    color: #f4fbff;
    font-size: 34px;
    font-weight: 600;
}}
QLabel#HeroVersion {{
    color: #d9edf7;
    font-size: 13px;
}}
QLabel#StatValue {{
    font-size: 22px;
    font-weight: 600;
    color: #f1f8fd;
}}
QLabel#Badge {{
    border-radius: 7px;
    padding: 2px 7px;
    font-size: 9px;
    font-weight: 600;
    background: rgba(130,153,173,0.09);
    color: {COLORS["muted"]};
}}
QLabel#Badge[tone="green"] {{
    background: rgba(86,214,160,0.10);
    color: {COLORS["green"]};
}}
QLabel#Badge[tone="gold"] {{
    background: rgba(232,194,106,0.10);
    color: {COLORS["gold"]};
}}
QLabel#Badge[tone="red"] {{
    background: rgba(255,107,129,0.11);
    color: {COLORS["red"]};
}}
QLabel#Badge[tone="accent"] {{
    background: rgba(88,215,242,0.10);
    color: {COLORS["accent"]};
}}
QLabel#Badge[tone="indigo"] {{
    background: rgba(124,140,255,0.12);
    color: {COLORS["indigo"]};
}}
QFrame#Card {{
    background: rgba(9,18,30,0.83);
    border: 1px solid {COLORS["border"]};
    border-radius: 14px;
}}
QFrame#Card:hover {{
    border: 1px solid {COLORS["border_hi"]};
}}
QFrame#SoftCard {{
    background: #0a1521;
    border: 1px solid #142235;
    border-radius: 12px;
}}
QFrame#HeroCard {{
    border: 1px solid #1c3448;
    border-radius: 16px;
    background: transparent;
}}
QFrame#NoticeCard {{
    background: #0d1b25;
    border: 1px solid #214355;
    border-radius: 12px;
}}
QFrame#Divider {{
    background: #122032;
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QPushButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 8px 14px;
    color: {COLORS["text_soft"]};
    font-size: 12px;
}}
QPushButton:hover {{
    background: {COLORS["panel_2"]};
    color: #ffffff;
}}
QPushButton:pressed {{
    background: #09131f;
}}
QPushButton:disabled {{
    color: {COLORS["muted_2"]};
    background: transparent;
}}
QPushButton#Primary {{
    background: {COLORS["accent"]};
    border: 1px solid {COLORS["accent"]};
    color: #041018;
    font-weight: 700;
    padding: 9px 18px;
}}
QPushButton#Primary:hover {{
    background: #7fe4f8;
    border-color: #7fe4f8;
}}
QPushButton#Primary:disabled {{
    background: #1a3c48;
    border-color: #1a3c48;
    color: #5b7d89;
}}
QPushButton#Ghost {{
    background: #0c1623;
    border: 1px solid #22364c;
    color: #d6e4ef;
}}
QPushButton#Ghost:hover {{
    background: #112236;
    border-color: #33556f;
}}
QPushButton#Danger {{
    background: rgba(255,107,129,0.08);
    border: 1px solid rgba(255,107,129,0.25);
    color: {COLORS["red"]};
}}
QPushButton#Danger:hover {{
    background: rgba(255,107,129,0.16);
    border-color: rgba(255,107,129,0.45);
}}
QPushButton#IconButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 5px;
}}
QPushButton#IconButton:hover {{
    background: #122033;
    border-color: #1b3045;
}}
QPushButton#NavButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 10px 13px;
    color: {COLORS["muted"]};
    text-align: left;
    font-size: 12px;
}}
QPushButton#NavButton:hover {{
    background: #0c1725;
    color: #dcebf6;
}}
QPushButton#NavButton:checked {{
    background: #0c2030;
    border: 1px solid #18394b;
    color: #f0fbff;
    font-weight: 600;
}}
QPushButton#TabButton, QPushButton#Chip {{
    background: #0a1420;
    border: 1px solid #17283b;
    border-radius: 8px;
    padding: 6px 12px;
    color: {COLORS["muted"]};
    font-size: 11px;
}}
QPushButton#TabButton:hover, QPushButton#Chip:hover {{
    color: #dcebf6;
    border-color: #28445c;
}}
QPushButton#TabButton:checked, QPushButton#Chip:checked {{
    background: rgba(88,215,242,0.10);
    border-color: #2b677a;
    color: {COLORS["accent"]};
    font-weight: 600;
}}
QPushButton#Ghost:disabled, QPushButton#Danger:disabled {{
    color: {COLORS["muted_2"]};
    background: transparent;
    border-color: #152331;
}}
QPushButton#Glass {{
    background: rgba(8,17,28,0.45);
    border: 1px solid rgba(120,190,220,0.25);
    color: #e5f5fd;
    padding: 8px 14px;
}}
QPushButton#Glass:hover {{
    background: rgba(30,80,105,0.30);
    border-color: rgba(120,210,240,0.45);
}}
QLineEdit, QComboBox {{
    background: #09131f;
    border: 1px solid #1b2c40;
    border-radius: 9px;
    padding: 8px 11px;
    color: #e2eef7;
    selection-background-color: #17465a;
    selection-color: #ffffff;
    min-height: 16px;
}}
QLineEdit:focus, QComboBox:focus {{
    border: 1px solid #3c7f94;
    background: #0a1724;
}}
QLineEdit:disabled {{
    color: {COLORS["muted_2"]};
}}
QLineEdit::placeholder {{
    color: #506678;
}}
QSlider::groove:horizontal {{
    height: 4px;
    border-radius: 2px;
    background: #24384c;
}}
QSlider::sub-page:horizontal {{
    background: #58d7f2;
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: #bcf3ff;
    width: 12px;
    margin: -4px 0;
    border-radius: 6px;
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background: #0b1521;
    border: 1px solid #22364a;
    border-radius: 8px;
    selection-background-color: #143246;
    color: #e2eef7;
    outline: none;
    padding: 4px;
}}
QCheckBox {{
    spacing: 8px;
    color: {COLORS["text_soft"]};
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid #2b4055;
    border-radius: 5px;
    background: #0a1420;
}}
QCheckBox::indicator:hover {{
    border-color: #4b7890;
}}
QCheckBox::indicator:checked {{
    background: {COLORS["accent"]};
    border-color: {COLORS["accent"]};
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 9px;
    margin: 2px 0;
}}
QScrollBar::handle:vertical {{
    background: #22374c;
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: #31516c;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    height: 8px;
    background: transparent;
}}
QScrollBar::handle:horizontal {{
    background: #22374c;
    border-radius: 4px;
}}
QTextBrowser, QTextEdit, QPlainTextEdit {{
    background: #08111b;
    border: 1px solid #142334;
    border-radius: 10px;
    color: #c9dae7;
    selection-background-color: #17465a;
    padding: 10px;
}}
QTextBrowser#ChatView {{
    border: 1px solid #122031;
    padding: 12px;
}}
QPlainTextEdit#ChatInput {{
    background: #09131f;
    border: 1px solid #1c3146;
    font-size: 12px;
}}
QPlainTextEdit#ChatInput:focus {{
    border-color: #3f98b0;
}}
QFrame#ContextBar {{
    background: #0d1a25;
    border: 1px solid #1a3447;
    border-radius: 9px;
}}
QProgressBar {{
    background: #0a1420;
    border: 1px solid #17283b;
    border-radius: 5px;
    text-align: center;
    color: {COLORS["muted"]};
    font-size: 9px;
    max-height: 9px;
}}
QProgressBar::chunk {{
    background: {COLORS["accent"]};
    border-radius: 4px;
}}
QToolTip {{
    background: #0e1a28;
    color: #e8f1f8;
    border: 1px solid #29465e;
    padding: 6px 9px;
    border-radius: 6px;
}}
QMenu {{
    background: #0b1521;
    border: 1px solid #22364a;
    padding: 5px;
    border-radius: 8px;
}}
QMenu::item {{
    padding: 7px 22px 7px 12px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background: #143246;
}}
QDialog {{
    background: {COLORS["panel"]};
    color: {COLORS["text"]};
}}
QMessageBox {{
    background: {COLORS["panel"]};
}}
QMessageBox QLabel {{
    color: {COLORS["text"]};
    min-width: 300px;
}}
QSplitter::handle {{
    background: #142235;
}}

QLabel#HeroPath {{
    color: #7f9db0;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
}}
QLabel#NewsDate {{
    color: {COLORS["muted_2"]};
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    padding-top: 2px;
}}
QLabel#NewsTitle {{
    color: #dfeef8;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#QuickAction {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 8px 9px;
    text-align: left;
    color: #c1d4e3;
    font-size: 12px;
}}
QPushButton#QuickAction:hover {{
    background: #0f1d2b;
    border-color: #1b3045;
    color: #eef9ff;
}}
QPushButton#Link {{
    background: transparent;
    border: none;
    color: {COLORS["accent"]};
    padding: 2px 0;
    text-align: left;
}}
QPushButton#Link:hover {{
    color: #9beefa;
    background: transparent;
}}
QFrame#DialogHeader {{
    background: #0c1724;
    border-bottom: 1px solid #17293b;
    border-top-left-radius: 12px;
    border-top-right-radius: 12px;
}}
QLabel#DialogTitle {{
    font-size: 13px;
    font-weight: 600;
    color: #eaf6fd;
}}
QLabel#DialogHeading {{
    font-size: 20px;
    font-weight: 600;
    color: #f4fbff;
}}
QLabel#BodyText {{
    color: #c9dbe8;
    font-size: 12px;
    line-height: 150%;
}}
QLabel#FieldCaption {{
    color: #a1b5ca;
    font-size: 11px;
    letter-spacing: 1px;
}}
QLabel#FieldValue {{
    color: #d4e5f0;
    font-size: 11px;
}}
QLabel#Hint {{
    color: #a1b5ca;
    font-size: 11px;
}}
QLabel#HintWarn {{
    color: {COLORS["orange"]};
    font-size: 11px;
}}
QTextBrowser#Readme {{
    background: #08111b;
    border: 1px solid #142334;
    border-radius: 9px;
    color: #b9cddd;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    padding: 12px;
}}
QDialog#DialogRoot {{
    background: {COLORS["panel"]};
}}
"""
