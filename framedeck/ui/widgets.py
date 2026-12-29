"""通用小部件：等比缩放图片、缩略图、分隔线。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy


def repolish(widget) -> None:
    """动态属性变化后重新套用样式表。"""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


class ScaledImage(QLabel):
    """占满空间、保持比例显示一张图；没有图时显示占位文字。"""

    def __init__(self, placeholder: str = "", parent=None):
        super().__init__(parent)
        self._pix: QPixmap | None = None
        self._placeholder = placeholder
        self.path = ""
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setMinimumSize(140, 120)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("color:#5b6178; font-size:13px;")
        self.clear_image(placeholder)

    def set_image(self, path: str) -> bool:
        pix = QPixmap(str(path))
        if pix.isNull():
            self.clear_image("读不出这张图：\n" + Path(str(path)).name)
            return False
        self._pix = pix
        self.path = str(path)
        self.setText("")
        self._rescale()
        return True

    def clear_image(self, placeholder: str | None = None) -> None:
        self._pix = None
        self.path = ""
        if placeholder is not None:
            self._placeholder = placeholder
        self.setPixmap(QPixmap())
        self.setText(self._placeholder)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._rescale()

    def _rescale(self) -> None:
        if self._pix is None:
            return
        w = max(20, self.width() - 6)
        h = max(20, self.height() - 6)
        self.setPixmap(self._pix.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation))


class ThumbLabel(QLabel):
    """小方形缩略图，点击发出 clicked(path)。"""

    clicked = Signal(str)

    def __init__(self, path: str, size: int = 46, parent=None):
        super().__init__(parent)
        self.path = str(path)
        self._size = size
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("border:1px solid #2e3650; border-radius:6px; background:#0d1018;")
        self.setToolTip(Path(path).name)
        self.set_image(path)

    def set_image(self, path: str) -> None:
        self.path = str(path)
        pix = QPixmap(self.path)
        if pix.isNull():
            self.setText("?")
        else:
            self.setPixmap(pix.scaled(self._size, self._size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.path)
        super().mousePressEvent(event)


class DropArea(QFrame):
    """可拖入文件的区域（按钮放在里面）。"""

    files_dropped = Signal(list)
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setObjectName("dropArea")
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            "QFrame#dropArea { background:#10131c; border:1px dashed #3a4260; border-radius:10px; }"
            "QFrame#dropArea:hover { border-color:#6d7cff; }"
        )

    def dragEnterEvent(self, event):  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):  # noqa: N802
        paths = []
        for u in event.mimeData().urls():
            p = u.toLocalFile()
            if p:
                paths.append(p)
        if paths:
            self.files_dropped.emit(paths)
        event.acceptProposedAction()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


def hline() -> QFrame:
    f = QFrame()
    f.setObjectName("sep")
    f.setFrameShape(QFrame.HLine)
    return f
