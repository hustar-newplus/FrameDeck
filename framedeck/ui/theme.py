"""深色主题：调色板 + 全局样式表。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTranslator
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

# 文本框（QLineEdit / QPlainTextEdit / QTextEdit）标准右键菜单的原文 → 中文。
# 自己翻，不依赖 qtbase_zh_CN.qm，打包成 exe 也不用额外带翻译文件。
_EDIT_CTX = {
    "undo": "撤销(&U)",
    "redo": "重做(&R)",
    "cut": "剪切(&T)",
    "copy": "复制(&C)",
    "paste": "粘贴(&P)",
    "delete": "删除(&D)",
    "select all": "全选(&A)",
    "copy link location": "复制链接地址(&L)",
}
_EDIT_CONTEXTS = {"QLineEdit", "QWidgetTextControl", "QTextEdit", "QPlainTextEdit"}

# QMessageBox / QDialogButtonBox 标准按钮的原文 → 中文（不加载 qtbase_zh_CN.qm 也能有字）。
_STD_BTN = {
    "ok": "确定", "yes": "是", "no": "否", "cancel": "取消", "close": "关闭",
    "apply": "应用", "reset": "重置", "save": "保存", "discard": "放弃",
    "help": "帮助", "ignore": "忽略", "abort": "中止", "retry": "重试",
    "restore defaults": "恢复默认", "save all": "保存全部", "yes to all": "全部是", "no to all": "全部否",
}
_STD_BTN_CONTEXTS = {"QPlatformTheme", "QDialogButtonBox", "QMessageBox"}


class _ZhEditMenuTranslator(QTranslator):
    """只翻文本框标准右键菜单和消息框标准按钮；其它一律交回 Qt 原文。

    注意：没有译文时必须返回 None（空字符串会被 Qt 当成「译成了空字符串」——
    之前 QMessageBox 的「确定」按钮没有字就是这个原因）。
    """

    def translate(self, context, sourceText, disambiguation=None, n=-1):  # noqa: N802
        key = sourceText.split("\t")[0].replace("&", "").strip().lower()
        if context in _EDIT_CONTEXTS:
            return _EDIT_CTX.get(key)
        if context in _STD_BTN_CONTEXTS:
            return _STD_BTN.get(key)
        return None

    def isEmpty(self):  # noqa: N802
        return False


_zh_translator: _ZhEditMenuTranslator | None = None


def _install_edit_menu_zh(app: QApplication) -> None:
    global _zh_translator
    if _zh_translator is not None:
        return
    _zh_translator = _ZhEditMenuTranslator(app)
    app.installTranslator(_zh_translator)


C = {
    "bg": "#0e1016",
    "panel": "#151823",
    "panel2": "#1c2030",
    "panel3": "#232a3d",
    "border": "#262c3d",
    "border_hi": "#3a4260",
    "text": "#e8eaf2",
    "muted": "#8a90a6",
    "faint": "#5b6178",
    "accent": "#6d7cff",
    "accent2": "#39c5ff",
    "ok": "#34d399",
    "warn": "#fbbf24",
    "err": "#f87171",
    "purple": "#a78bfa",
}

QSS = """
* { outline: none; }
QWidget { color: %(text)s; font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif; font-size: 13px; }
QMainWindow, QDialog { background: %(bg)s; }
QToolTip { background: %(panel3)s; color: %(text)s; border: 1px solid %(border_hi)s; padding: 4px 6px; border-radius: 4px; }

QFrame#panel { background: %(panel)s; border: 1px solid %(border)s; border-radius: 14px; }
QFrame#card { background: %(panel2)s; border: 1px solid %(border)s; border-radius: 12px; }
QFrame#card[state="running"] { border: 1px solid %(accent)s; }
QFrame#card[state="done"] { border: 1px solid #2d5c4a; }
QFrame#card[state="failed"] { border: 1px solid #5c2f37; }
QFrame#sep { background: %(border)s; max-height: 1px; min-height: 1px; border: none; }

QLabel#title { font-size: 17px; font-weight: 700; letter-spacing: 0.5px; }
QLabel#subtitle { color: %(muted)s; font-size: 11px; }
QLabel#h2 { font-size: 13px; font-weight: 700; color: %(text)s; }
QLabel#muted { color: %(muted)s; font-size: 12px; }
QLabel#faint { color: %(faint)s; font-size: 11px; }
QLabel#chip { background: #2a2f45; color: #b9c0dc; border-radius: 6px; padding: 1px 7px; font-size: 11px; }
QLabel#chip[accent="1"] { background: #26335c; color: #9fc3ff; }

QLabel#statusPill { border-radius: 9px; padding: 2px 9px; font-size: 11px; font-weight: 600; background: #262b3c; color: %(muted)s; }
QLabel#statusPill[state="translating"] { background: #2e2a52; color: #c4b5fd; }
QLabel#statusPill[state="queued"] { background: #1f2c44; color: #93c5fd; }
QLabel#statusPill[state="running"] { background: #23335c; color: #8ec5ff; }
QLabel#statusPill[state="done"] { background: #123b2e; color: #4ade9f; }
QLabel#statusPill[state="failed"] { background: #46222a; color: #fda4af; }
QLabel#statusPill[state="canceled"] { background: #2c2f3c; color: #9aa1b8; }

QLabel#connDot { border-radius: 5px; background: #4b5266; min-width: 10px; max-width: 10px; min-height: 10px; max-height: 10px; }
QLabel#connDot[ok="1"] { background: %(ok)s; }

QPushButton, QToolButton {
    background: %(panel2)s; color: %(text)s; border: 1px solid %(border)s; border-radius: 8px;
    padding: 6px 12px; font-size: 12px;
}
QPushButton:hover, QToolButton:hover { border-color: %(border_hi)s; background: #252b40; }
QPushButton:pressed, QToolButton:pressed { background: #1a1f30; }
QPushButton:disabled, QToolButton:disabled { color: #4f556b; background: #161a26; border-color: #1f2433; }
QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6d7cff, stop:1 #39c5ff);
    color: #0b1020; border: none; font-size: 14px; font-weight: 700; padding: 10px 22px; border-radius: 10px;
}
QPushButton#primary:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8491ff, stop:1 #5ad2ff); }
QPushButton#primary:pressed { background: #5566e6; }
QPushButton#primary:disabled { background: #232a3d; color: #58607a; }
QPushButton#stop { background: #3a1f26; border: 1px solid #6b2f3a; color: #fda4af; font-weight: 700; font-size: 14px; padding: 10px 22px; border-radius: 10px; }
QPushButton#stop:hover { background: #4a2530; }
QPushButton#ghost { background: transparent; border: none; color: %(muted)s; padding: 4px 8px; }
QPushButton#ghost:hover { color: %(text)s; background: #22283a; }
QPushButton#dangerGhost { background: transparent; border: none; color: %(muted)s; padding: 4px 8px; font-size: 12px; }
QPushButton#dangerGhost:hover { color: #fda4af; background: #3a1f26; }
QPushButton#iconBtn { background: transparent; border: none; color: %(faint)s; font-size: 16px; padding: 0px; border-radius: 6px; }
QPushButton#iconBtn:hover { color: #fda4af; background: #3a1f26; }
QPushButton#toolBtn { background: #1a2032; border: 1px solid %(border_hi)s; color: #c4c9dc; font-size: 11px; padding: 0px 4px; border-radius: 6px; }
QPushButton#toolBtn:hover { border-color: %(accent)s; color: %(text)s; background: #232c4a; }
QPushButton#toolBtn:disabled { color: #4a5068; border-color: #1f2433; background: transparent; }
QPushButton#navBtn { background: transparent; border: 1px solid %(border)s; color: %(text)s; min-width: 28px; min-height: 28px; padding: 0px; font-size: 15px; }
QPushButton#navBtn:hover { border-color: %(accent)s; }
QPushButton#navBtn:disabled { color: #3b4157; border-color: #1f2433; }
QPushButton#seg { background: %(panel2)s; border: 1px solid %(border)s; border-radius: 9px; padding: 6px 14px; color: %(muted)s; }
QPushButton#seg:checked { background: #26335c; border-color: #4b5bd6; color: #dbe4ff; font-weight: 600; }
QPushButton#link { background: transparent; border: none; color: #8fb4ff; padding: 2px 4px; font-size: 12px; }
QPushButton#link:hover { color: #b9d0ff; }

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox, QDoubleSpinBox {
    background: #10131c; color: %(text)s; border: 1px solid %(border)s; border-radius: 8px;
    padding: 6px 8px; selection-background-color: %(accent)s; selection-color: white; font-size: 13px;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: %(accent)s; }
QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: #5c637a; background: #131722; }
QLineEdit[readOnly="true"] { color: %(muted)s; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView { background: %(panel2)s; color: %(text)s; border: 1px solid %(border_hi)s; selection-background-color: #2c3a66; outline: none; }
QSpinBox::up-button, QSpinBox::down-button { width: 14px; border: none; background: transparent; }

QCheckBox { spacing: 6px; color: %(text)s; font-size: 13px; }
QCheckBox::indicator { width: 15px; height: 15px; border-radius: 4px; border: 1px solid %(border_hi)s; background: #10131c; }
QCheckBox::indicator:checked { background: %(accent)s; border-color: %(accent)s; }

QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }
QScrollBar::handle:vertical { background: #2d3450; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #3d4670; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar:horizontal { height: 0px; }

QProgressBar { background: #1a1f2e; border: none; border-radius: 2px; max-height: 4px; min-height: 4px; text-align: center; color: transparent; }
QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6d7cff, stop:1 #39c5ff); border-radius: 2px; }

QListWidget { background: transparent; border: none; font-size: 12px; }
QListWidget::item { background: #161b29; border-radius: 6px; padding: 5px 8px; margin: 2px 0px; color: #c4c9dc; }
QListWidget::item:hover { background: #1f2638; }
QListWidget::item:selected { background: #26335c; color: white; }

QMenu { background: %(panel2)s; border: 1px solid %(border_hi)s; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 4px; }
QMenu::item:selected { background: #2c3a66; }
QMenu::item:disabled { color: #555c75; }

QTabWidget::pane { border: 1px solid %(border)s; border-radius: 10px; top: -1px; }
QTabBar::tab { background: transparent; color: %(muted)s; padding: 7px 16px; border: 1px solid transparent; border-top-left-radius: 8px; border-top-right-radius: 8px; }
QTabBar::tab:selected { color: %(text)s; background: %(panel2)s; border-color: %(border)s; border-bottom-color: %(panel2)s; }
QTabBar::tab:hover:!selected { color: %(text)s; }

QMessageBox { background: %(panel)s; }
QStatusBar { background: transparent; color: %(muted)s; }
QStatusBar::item { border: none; }
"""


def apply_theme(app: QApplication) -> None:
    _install_edit_menu_zh(app)
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(C["bg"]))
    pal.setColor(QPalette.WindowText, QColor(C["text"]))
    pal.setColor(QPalette.Base, QColor("#10131c"))
    pal.setColor(QPalette.AlternateBase, QColor(C["panel2"]))
    pal.setColor(QPalette.Text, QColor(C["text"]))
    pal.setColor(QPalette.Button, QColor(C["panel2"]))
    pal.setColor(QPalette.ButtonText, QColor(C["text"]))
    pal.setColor(QPalette.Highlight, QColor(C["accent"]))
    pal.setColor(QPalette.HighlightedText, QColor("white"))
    pal.setColor(QPalette.ToolTipBase, QColor(C["panel3"]))
    pal.setColor(QPalette.ToolTipText, QColor(C["text"]))
    pal.setColor(QPalette.PlaceholderText, QColor(C["faint"]))
    app.setPalette(pal)
    f = QFont("Microsoft YaHei UI", 10)
    app.setFont(f)
    app.setStyleSheet(QSS % C)
