"""任务台里的单张卡片。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRegularExpression, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPixmap, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..tasks import (
    SIZE_MAX,
    SIZE_MIN,
    SIZE_STEP,
    STATUS_CANCELED,
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_LABEL,
    STATUS_PENDING,
    STATUS_QUEUED,
    STATUS_RUNNING,
    STATUS_TRANSLATING,
    Card,
)
from .widgets import ThumbLabel, repolish

NEG_MODES = [("default", "继承全局负面"), ("none", "不用负面"), ("custom", "自定义负面")]
NEG_PLACEHOLDER = {
    "default": "额外负面词（拼在全局负面后面，可留空）",
    "none": "不使用负面提示词",
    "custom": "自定义负面（只用于本卡）",
}
SEED_MODES = [("random", "随机"), ("fixed", "固定")]
SIZE_MODES = [("template", "跟随模板"), ("custom", "自定义")]
MAX_THUMBS = 8


class CardWidget(QFrame):
    changed = Signal()
    delete_requested = Signal(str)
    duplicate_requested = Signal(str)
    preview_requested = Signal(str)
    translate_requested = Signal(str)      # 点了「翻译成中文」：由主窗口去翻并弹结果框

    def __init__(self, card: Card, index: int, parent=None):
        super().__init__(parent)
        self.card = card
        self.index = index
        self._loading = False
        self._editable = True
        self._thumb_paths: tuple[str, ...] = ()
        self._template_size: tuple[int, int] | None = None
        self.setObjectName("card")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._build()
        self.refresh()

    # ------------------------------------------------------------------ build
    def _build(self) -> None:
        card = self.card
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 9, 12, 10)
        root.setSpacing(7)

        # --- 头部
        head = QHBoxLayout()
        head.setSpacing(6)
        self.badge = QLabel(f"{self.index:02d}")
        self.badge.setObjectName("chip")
        self.badge.setProperty("accent", "1")
        self.mode_chip = QLabel("文生图" if card.mode != "import" else "图片导入")
        self.mode_chip.setObjectName("chip")
        self.pill = QLabel("待提交")
        self.pill.setObjectName("statusPill")
        head.addWidget(self.badge)
        head.addWidget(self.mode_chip)
        head.addWidget(self.pill)
        head.addStretch(1)
        self.btn_dup = QPushButton("复制")
        self.btn_dup.setObjectName("iconBtn")
        self.btn_dup.setFixedSize(40, 24)
        self.btn_dup.setStyleSheet("font-size: 11px;")
        self.btn_dup.setToolTip("复制这张卡")
        self.btn_dup.setCursor(Qt.PointingHandCursor)
        self.btn_dup.clicked.connect(lambda: self.duplicate_requested.emit(self.card.id))
        self.btn_del = QPushButton("×")
        self.btn_del.setObjectName("iconBtn")
        self.btn_del.setFixedSize(26, 24)
        self.btn_del.setToolTip("删除这张卡")
        self.btn_del.setCursor(Qt.PointingHandCursor)
        self.btn_del.clicked.connect(lambda: self.delete_requested.emit(self.card.id))
        head.addWidget(self.btn_dup)
        head.addWidget(self.btn_del)
        root.addLayout(head)

        # --- 提示词（导入卡左边带缩略图）
        body = QHBoxLayout()
        body.setSpacing(8)
        self.thumb: QLabel | None = None
        if card.mode == "import":
            self.thumb = QLabel()
            self.thumb.setFixedSize(58, 58)
            self.thumb.setAlignment(Qt.AlignCenter)
            self.thumb.setStyleSheet("border:1px solid #2e3650; border-radius:7px; background:#0d1018; color:#5b6178;")
            self._set_thumb(card.input_image)
            self.thumb.setToolTip(card.input_image)
            body.addWidget(self.thumb, 0, Qt.AlignTop)
        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setPlaceholderText("正向提示词（这一张卡用）…")
        self.prompt_edit.setFixedHeight(54)
        self.prompt_edit.setTabChangesFocus(True)
        self.prompt_edit.setPlainText(card.prompt)
        self.prompt_edit.textChanged.connect(self._on_prompt)
        # 正向提示词全文复制（左边的「复制」是复制整张卡，这个只复制提示词文本）
        self.btn_copy_prompt = QPushButton("复制提示词")
        self.btn_copy_prompt.setObjectName("toolBtn")
        self.btn_copy_prompt.setFixedSize(76, 24)
        self.btn_copy_prompt.setToolTip("复制这张卡的正向提示词（只复制文本，不会改动卡片）")
        self.btn_copy_prompt.setCursor(Qt.PointingHandCursor)
        self.btn_copy_prompt.clicked.connect(self._copy_prompt)
        left_btns = QVBoxLayout()
        left_btns.setSpacing(4)
        left_btns.addWidget(self.btn_copy_prompt, 0, Qt.AlignTop)
        # 手动翻译：点一下才翻，结果在弹窗里看（不自动翻，也不占卡片位置）
        self.btn_translate = QPushButton("翻译成中文")
        self.btn_translate.setObjectName("toolBtn")
        self.btn_translate.setFixedSize(76, 24)
        self.btn_translate.setToolTip("把这张卡的正向提示词翻成中文，在弹窗里查看。\n只用于核对，不会改动英文原文，也不会把中文提交给 ComfyUI。")
        self.btn_translate.setCursor(Qt.PointingHandCursor)
        self.btn_translate.clicked.connect(lambda: self.translate_requested.emit(self.card.id))
        left_btns.addWidget(self.btn_translate, 0, Qt.AlignTop)
        left_btns.addStretch(1)
        body.addLayout(left_btns)
        body.addWidget(self.prompt_edit, 1)
        root.addLayout(body)

        # --- 负面
        neg_row = QHBoxLayout()
        neg_row.setSpacing(6)
        self.neg_combo = QComboBox()
        self.neg_combo.setFixedWidth(128)
        for _, label in NEG_MODES:
            self.neg_combo.addItem(label)
        self.neg_combo.setCurrentIndex(self._neg_index(card.neg_mode))
        self.neg_combo.setToolTip("这一张卡的负面提示词怎么来")
        self.neg_combo.currentIndexChanged.connect(self._on_neg_mode)
        self.neg_edit = QLineEdit(card.negative)
        self.neg_edit.setText(card.negative)
        self.neg_edit.textChanged.connect(self._on_negative)
        neg_row.addWidget(self.neg_combo)
        neg_row.addWidget(self.neg_edit, 1)
        root.addLayout(neg_row)

        # --- 张数 / 种子
        par = QHBoxLayout()
        par.setSpacing(6)
        lbl_count = QLabel("张数")
        lbl_count.setObjectName("muted")
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 99)
        self.count_spin.setValue(int(card.count))
        self.count_spin.setFixedWidth(58)
        self.count_spin.setToolTip("这张卡要出几张（每张一个新种子）")
        self.count_spin.valueChanged.connect(self._on_count)
        lbl_seed = QLabel("种子")
        lbl_seed.setObjectName("muted")
        self.seed_combo = QComboBox()
        self.seed_combo.setFixedWidth(66)
        for _, label in SEED_MODES:
            self.seed_combo.addItem(label)
        self.seed_combo.setCurrentIndex(0 if card.seed_mode != "fixed" else 1)
        self.seed_combo.setToolTip("随机：每张随机种子；固定：从你填的种子开始依次 +1")
        self.seed_combo.currentIndexChanged.connect(self._on_seed_mode)
        self.seed_edit = QLineEdit("" if not card.seed else str(int(card.seed)))
        self.seed_edit.setFixedWidth(132)
        self.seed_edit.setValidator(QRegularExpressionValidator(QRegularExpression(r"\d{0,18}"), self))
        self.seed_edit.setAlignment(Qt.AlignRight)
        self.seed_edit.textChanged.connect(self._on_seed_text)
        par.addWidget(lbl_count)
        par.addWidget(self.count_spin)
        par.addSpacing(6)
        par.addWidget(lbl_seed)
        par.addWidget(self.seed_combo)
        par.addWidget(self.seed_edit)
        par.addStretch(1)
        root.addLayout(par)

        # --- 尺寸（默认跟随当前模板；选「自定义」只改这一张卡，同一批里可混用不同分辨率）
        szr = QHBoxLayout()
        szr.setSpacing(6)
        lbl_size = QLabel("尺寸")
        lbl_size.setObjectName("muted")
        self.size_combo = QComboBox()
        self.size_combo.setFixedWidth(96)
        for _, label in SIZE_MODES:
            self.size_combo.addItem(label)
        self.size_combo.setCurrentIndex(1 if card.size_mode == "custom" else 0)
        self.size_combo.setToolTip("这张卡的输出宽高：默认跟随当前模板；选「自定义」只改这一张卡")
        self.size_combo.currentIndexChanged.connect(self._on_size_mode)
        self.size_w = QSpinBox()
        self.size_w.setRange(SIZE_MIN, SIZE_MAX)
        self.size_w.setSingleStep(SIZE_STEP)
        self.size_w.setKeyboardTracking(False)
        self.size_w.setFixedWidth(86)
        self.size_w.setAlignment(Qt.AlignRight)
        self.size_w.setToolTip("宽（像素）· 8 的倍数 · 64–8192")
        self.size_w.valueChanged.connect(self._on_size_value)
        lbl_times = QLabel("×")
        lbl_times.setObjectName("muted")
        self.size_h = QSpinBox()
        self.size_h.setRange(SIZE_MIN, SIZE_MAX)
        self.size_h.setSingleStep(SIZE_STEP)
        self.size_h.setKeyboardTracking(False)
        self.size_h.setFixedWidth(86)
        self.size_h.setAlignment(Qt.AlignRight)
        self.size_h.setToolTip("高（像素）· 8 的倍数 · 64–8192")
        self.size_h.valueChanged.connect(self._on_size_value)
        self.size_note = QLabel("")
        self.size_note.setObjectName("faint")
        szr.addWidget(lbl_size)
        szr.addWidget(self.size_combo)
        szr.addWidget(self.size_w)
        szr.addWidget(lbl_times)
        szr.addWidget(self.size_h)
        szr.addWidget(self.size_note)
        szr.addStretch(1)
        root.addLayout(szr)

        # --- 进度 + 信息
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.hide()
        root.addWidget(self.progress)

        self.msg = QLabel("")
        self.msg.setObjectName("faint")
        self.msg.setWordWrap(True)
        self.msg.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.msg.hide()
        root.addWidget(self.msg)

        # --- 输出缩略图行
        self.out_row = QWidget()
        self.out_layout = QHBoxLayout(self.out_row)
        self.out_layout.setContentsMargins(0, 0, 0, 0)
        self.out_layout.setSpacing(6)
        self.out_row.hide()
        root.addWidget(self.out_row)

        self._apply_neg_state()
        self._apply_size_state()

    # ------------------------------------------------------------------ helpers
    def _copy_prompt(self) -> None:
        """把这张卡的正向提示词原文复制到剪贴板，并在按钮上短暂提示。"""
        text = self.card.prompt or ""
        self._copy_timer = getattr(self, "_copy_timer", None)
        if text.strip():
            QGuiApplication.clipboard().setText(text)
            self.btn_copy_prompt.setText("已复制 ✓")
        else:
            self.btn_copy_prompt.setText("提示词为空")
        if self._copy_timer is None:
            self._copy_timer = QTimer(self)
            self._copy_timer.setSingleShot(True)
            self._copy_timer.timeout.connect(lambda: self.btn_copy_prompt.setText("复制提示词"))
        self._copy_timer.start(1200)

    @staticmethod
    def _neg_index(mode: str) -> int:
        for i, (m, _) in enumerate(NEG_MODES):
            if m == mode:
                return i
        return 0

    def _set_thumb(self, path: str) -> None:
        if self.thumb is None:
            return
        pix = QPixmap(path) if path else QPixmap()
        if pix.isNull():
            self.thumb.setText("无图")
            self.thumb.setPixmap(QPixmap())
        else:
            self.thumb.setPixmap(pix.scaled(58, 58, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))

    def _apply_neg_state(self) -> None:
        mode = self.card.neg_mode
        self.neg_edit.setPlaceholderText(NEG_PLACEHOLDER.get(mode, ""))
        self.neg_edit.setEnabled(self._editable and mode != "none")

    @staticmethod
    def _snap(v) -> int:
        try:
            n = int(v)
        except Exception:
            n = 1024
        n = max(SIZE_MIN, min(SIZE_MAX, n))
        return max(SIZE_MIN, (n // SIZE_STEP) * SIZE_STEP)

    def set_template_size(self, width, height) -> None:
        """主窗口在模板变化时调用：告诉卡片当前模板的尺寸（「跟随模板」时显示的就是它）。"""
        try:
            w, h = int(width or 0), int(height or 0)
        except Exception:
            w, h = 0, 0
        self._template_size = (w, h) if w > 0 and h > 0 else None
        self._apply_size_state()

    def _apply_size_state(self) -> None:
        custom = self.card.size_mode == "custom"
        tpl = self._template_size
        prev = self._loading
        self._loading = True
        try:
            self.size_combo.setCurrentIndex(1 if custom else 0)
            if custom:
                w = int(self.card.width or (tpl[0] if tpl else 1024))
                h = int(self.card.height or (tpl[1] if tpl else 1024))
                self.size_w.setValue(self._snap(w))
                self.size_h.setValue(self._snap(h))
            elif tpl:
                self.size_w.setValue(self._snap(tpl[0]))
                self.size_h.setValue(self._snap(tpl[1]))
        finally:
            self._loading = prev
        self.size_combo.setEnabled(self._editable)
        self.size_w.setEnabled(self._editable and custom)
        self.size_h.setEnabled(self._editable and custom)
        if custom:
            self.size_note.setText("只改这张卡")
            self.size_combo.setToolTip("自定义：提交时把模板里 latent 节点（带 width / height / batch_size）的宽高改成这里的值")
        else:
            self.size_note.setText("（用当前模板的尺寸）" if tpl else "（有模板后显示模板尺寸）")
            self.size_combo.setToolTip("跟随当前模板的宽高；选「自定义」可以只改这一张卡")

    # ------------------------------------------------------------------ handlers
    def _on_prompt(self) -> None:
        if self._loading:
            return
        self.card.prompt = self.prompt_edit.toPlainText()
        self.card.prompt_zh = ""          # 原文改了，之前翻好的对照作废（下次点「翻译成中文」重翻）
        if self.card.prompt.strip():
            self.card.extract_note = ""   # 已经手写了提示词，「没提取到」的标注就不用了
        self.changed.emit()

    def _on_neg_mode(self, index: int) -> None:
        if self._loading:
            return
        self.card.neg_mode = NEG_MODES[index][0]
        self._apply_neg_state()
        self.changed.emit()

    def _on_negative(self, text: str) -> None:
        if self._loading:
            return
        self.card.negative = text
        self.changed.emit()

    def _on_count(self, value: int) -> None:
        if self._loading:
            return
        self.card.count = int(value)
        self.changed.emit()

    def _on_seed_mode(self, index: int) -> None:
        if self._loading:
            return
        self.card.seed_mode = "fixed" if index == 1 else "random"
        self.seed_edit.setEnabled(self._editable and self.card.seed_mode == "fixed")
        self.changed.emit()

    def _on_seed_text(self, text: str) -> None:
        if self._loading:
            return
        try:
            self.card.seed = int(text) if text else 0
        except ValueError:
            self.card.seed = 0
        self.changed.emit()

    def _on_size_mode(self, index: int) -> None:
        if self._loading:
            return
        self.card.size_mode = "custom" if index == 1 else "template"
        if self.card.size_mode == "custom" and (not self.card.width or not self.card.height):
            w, h = self._template_size or (self.size_w.value(), self.size_h.value())
            self.card.width, self.card.height = int(w), int(h)
        self._apply_size_state()
        self.changed.emit()

    def _on_size_value(self, _value: int = 0) -> None:
        if self._loading or self.card.size_mode != "custom":
            return
        self.card.width = int(self.size_w.value())
        self.card.height = int(self.size_h.value())
        self.changed.emit()

    # ------------------------------------------------------------------ state
    def set_editable(self, editable: bool) -> None:
        self._editable = bool(editable)
        self.setEnabled(True)  # 整体保持可滚动/可选中文字，只禁用输入控件
        self.prompt_edit.setEnabled(editable)
        self.neg_combo.setEnabled(editable)
        self.count_spin.setEnabled(editable)
        self.seed_combo.setEnabled(editable)
        self.seed_edit.setEnabled(editable and self.card.seed_mode == "fixed")
        self.btn_dup.setEnabled(editable)
        self.btn_del.setEnabled(editable)
        self._apply_neg_state()
        self._apply_size_state()

    def set_index(self, index: int) -> None:
        self.index = index
        self.badge.setText(f"{index:02d}")

    def refresh(self) -> None:
        card = self.card
        self._loading = True
        try:
            # 输入同步（外部改过卡片时）
            if self.prompt_edit.toPlainText() != card.prompt and not self.prompt_edit.hasFocus():
                self.prompt_edit.setPlainText(card.prompt)
            if self.neg_edit.text() != card.negative and not self.neg_edit.hasFocus():
                self.neg_edit.setText(card.negative)
            if self.neg_combo.currentIndex() != self._neg_index(card.neg_mode):
                self.neg_combo.setCurrentIndex(self._neg_index(card.neg_mode))
            if self.count_spin.value() != int(card.count):
                self.count_spin.setValue(int(card.count))
            want_mode = 1 if card.seed_mode == "fixed" else 0
            if self.seed_combo.currentIndex() != want_mode:
                self.seed_combo.setCurrentIndex(want_mode)
            self._apply_size_state()
            want_seed = "" if card.seed_mode != "fixed" or not card.seed else str(int(card.seed))
            if self.seed_edit.text() != want_seed and not self.seed_edit.hasFocus():
                self.seed_edit.setText(want_seed)
            if card.mode != "import":
                ph = "正向提示词（这一张卡用）…"
            elif card.extract_note and not card.prompt.strip():
                ph = "没能从这张图里提取到提示词——在这里手写一条，就能用它来生成…"
            else:
                ph = "从图里读回的提示词（可改）…"
            self.prompt_edit.setPlaceholderText(ph)
            self.mode_chip.setText("文生图" if card.mode != "import" else "图片导入")
        finally:
            self._loading = False

        state = card.status
        label = STATUS_LABEL.get(state, state)
        if state == STATUS_RUNNING and card.total_jobs:
            label = f"生成中 {card.done_jobs}/{card.total_jobs}"
        self.pill.setText(label)
        self.pill.setProperty("state", state if state in (STATUS_TRANSLATING, STATUS_QUEUED, STATUS_RUNNING, STATUS_DONE, STATUS_FAILED, STATUS_CANCELED) else "pending")
        repolish(self.pill)
        self.setProperty("state", state if state in (STATUS_RUNNING, STATUS_DONE, STATUS_FAILED) else "")
        repolish(self)

        busy_state = state in (STATUS_TRANSLATING, STATUS_QUEUED, STATUS_RUNNING)
        if busy_state and card.total_jobs:
            self.progress.show()
            self.progress.setValue(max(0, min(100, int(card.progress))))
        elif state == STATUS_DONE:
            self.progress.show()
            self.progress.setValue(100)
        elif state == STATUS_TRANSLATING:
            self.progress.show()
            self.progress.setRange(0, 0)  # 忙碌动画
        else:
            self.progress.hide()
            self.progress.setRange(0, 100)
        if self.progress.maximum() != 0 or not busy_state:
            self.progress.setRange(0, 100)

        # 信息行
        text = ""
        if state == STATUS_FAILED:
            text = "✗ " + (card.error or card.message or "失败")
        elif state == STATUS_CANCELED:
            text = card.message or "已取消"
        elif state == STATUS_DONE and card.seeds_used:
            text = "✓ 种子 " + ", ".join(str(s) for s in card.seeds_used[:6]) + (" …" if len(card.seeds_used) > 6 else "")
        elif state in (STATUS_QUEUED, STATUS_RUNNING) and card.message:
            text = card.message
        elif state == STATUS_PENDING and card.error:
            text = card.error
        elif state == STATUS_PENDING and card.extract_note and not card.prompt.strip():
            text = "⚠ " + card.extract_note
        amber = bool(state == STATUS_PENDING and card.extract_note and not card.prompt.strip() and text)
        self.msg.setText(text)
        self.msg.setStyleSheet(
            "color:#fda4af; font-size:11px;" if state == STATUS_FAILED and text
            else ("color:#fbbf24; font-size:11px;" if amber and text else "")
        )
        self.msg.setVisible(bool(text))
        self.msg.setToolTip(text)

        # 输出缩略图
        paths = tuple(str(p) for p in card.outputs)
        if paths != self._thumb_paths:
            self._clear_out_row()
            for p in paths[:MAX_THUMBS]:
                t = ThumbLabel(p, 46)
                t.clicked.connect(self.preview_requested.emit)
                self.out_layout.addWidget(t)
            if len(paths) > MAX_THUMBS:
                more = QLabel(f"+{len(paths) - MAX_THUMBS}")
                more.setObjectName("faint")
                self.out_layout.addWidget(more)
            self.out_layout.addStretch(1)
            self._thumb_paths = paths
        self.out_row.setVisible(bool(paths))
        self.set_editable(self._editable)

    def _clear_out_row(self) -> None:
        while self.out_layout.count():
            item = self.out_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
