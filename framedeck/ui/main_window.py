"""主窗口：左侧输入 + 任务台，右侧模板 / 预览 / A-B 对比 / 生成轨迹。"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QMenu,
    QSizePolicy,
)

from .. import __version__
from .. import ai as ai_core
from .. import catalog as catalog_core
from .. import comfy_client as cc
from .. import config
from .. import importers
from .. import meta
from .. import progress as progress_core
from .. import workflow as wf
from ..translate import get_translator
from ..tasks import (
    STATUS_CANCELED,
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_LABEL,
    STATUS_PENDING,
    STATUS_QUEUED,
    STATUS_RUNNING,
    STATUS_TRANSLATING,
    Card,
    BatchEngine,
)
from . import theme
from .ai_dialogs import AIPromptDialog, AIWorkflowDialog
from .card_widget import CardWidget
from .catalog_dialog import ModelCatalogDialog
from .dialogs import SettingsDialog, TextViewDialog, TranslateDialog
from .widgets import DropArea, ScaledImage, repolish

PREVIEW_PLACEHOLDER = "生成的图会出现在这里\n出图后可以 ◀ ▶ 翻看，或用右上角「A/B 对比」两两对照"


class _Bridge(QObject):
    sig = Signal(str, object)


def _summary_text(api: dict, info: wf.WorkflowInfo) -> str:
    """把 wf.summary() 的字典整理成给人看的多行文本（悬停提示 / 结构说明里用）。"""
    s = wf.summary(api, info)
    loras = "、".join(
        (f"{l['name']}@{l['strength']:g}" if isinstance(l.get("strength"), (int, float)) else str(l.get("name")))
        for l in (s.get("loras") or [])
    ) or "无"
    pos = str(s.get("positive") or "").strip()
    neg = str(s.get("negative") or "").strip()
    if len(pos) > 90:
        pos = pos[:90] + "…"
    if len(neg) > 90:
        neg = neg[:90] + "…"
    return "\n".join([
        f"模型：{s.get('model', '—')}",
        f"LoRA：{loras}",
        f"参数：{s.get('params', '—')}",
        f"输出节点：{s.get('outputs', '—')}",
        f"正向：{pos or '（空）'}",
        f"负面：{neg or '（空）'}",
    ])


class MainWindow(QMainWindow):
    # 点「翻译成中文」后在后台线程翻译，翻完通过这个信号把结果送回界面线程弹窗
    _tr_ready_sig = Signal(str, str, str, object)      # card_id, 原文, 译文, info

    def __init__(self):
        super().__init__()
        self._slot = config.get_slot()
        if self._slot > 1:
            self.setWindowTitle(f"{config.APP_TITLE} {config.APP_NAME} · 副窗口 {self._slot} · 出图任务台")
        else:
            self.setWindowTitle(f"{config.APP_TITLE} {config.APP_NAME} · 出图任务台")
        self.resize(1360, 860)
        self.setMinimumSize(1120, 700)

        self.settings: dict = config.load_settings()
        self.bridge = _Bridge()
        self.bridge.sig.connect(self._on_event)

        # ---- 数据状态
        self.cards: list[Card] = []
        self.card_widgets: dict[str, CardWidget] = {}
        self.outputs: list[dict] = []          # 本次会话所有成功出图（按生成顺序）
        self.cur_index: int = -1
        self.ab_a: int | None = None
        self.ab_b: int | None = None
        self._ab_loading = False

        # ---- 连接 / 模板
        self.client_url: str | None = None
        self.stats: dict | None = None
        self.object_info: dict | None = None
        self.choices: dict = {}
        self.template: dict | None = None
        self.template_info: wf.WorkflowInfo | None = None
        self.template_is_builtin: bool = True
        self.template_path: str = ""
        self.template_label: str = ""
        self.template_problems: list[str] = []
        self._conn_ok = False

        # ---- 运行
        self.engine: BatchEngine | None = None
        self._running = False
        self._batch_t0 = 0.0
        # ---- 进度页（显示进度）
        self._phase: str = "idle"                  # idle | submitting | running | done
        self._pid_map: dict[str, dict] = {}        # ComfyUI 任务号 pid → {"card_id","idx","no","seed"}
        self._ws_step: dict | None = None          # {"value","max","prompt_id"}：当前这张采样到第几步
        self._ws_id: str = ""                      # 本批的 client_id（/ws 只推给我们自己的任务）
        self._ws_state: str = ""                   # connected | disconnected | unavailable
        self._watcher: progress_core.ProgressWatcher | None = None
        self._pg_timer = QTimer(self)
        self._pg_timer.setInterval(500)
        self._pg_timer.timeout.connect(self._on_pg_tick)

        # ---- 线程
        self._stop_conn = threading.Event()
        self._wake = threading.Event()
        self._conn_thread: threading.Thread | None = None

        self._restoring = True
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._save_drafts)
        # ---- 手动翻译：只有用户点了卡片上的「翻译成中文」才翻，结果在弹窗里看（不自动翻、不改原文）
        self._tr_inflight: set[str] = set()      # 正在后台翻译的卡
        self._tr_ready_sig.connect(self._on_tr_ready)
        # ---- 投递文件夹：inbox 里的 .json / .jsonl 自动读成任务卡（只由主窗口轮询，避免副窗口重复导入）
        self._inbox_busy = False
        self._inbox_timer = QTimer(self)
        self._inbox_timer.setInterval(1600)
        self._inbox_timer.timeout.connect(self._poll_inbox)
        self._inbox_timer.start()

        self._build_ui()
        self._restore_drafts()
        self._apply_settings_to_ui()
        self._update_template_ui()
        self._after_cards_changed()
        self._set_running_ui(False)
        self._restoring = False

        self._conn_thread = threading.Thread(target=self._conn_loop, name="conn-loop", daemon=True)
        self._conn_thread.start()

    # ===================================================================== UI
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 12, 16, 8)
        root.setSpacing(10)

        # ---------------- 顶栏
        head = QHBoxLayout()
        head.setSpacing(8)
        logo = QLabel("◆")
        logo.setStyleSheet("color:#6d7cff; font-size:18px;")
        title = QLabel("画格 FrameDeck")
        title.setObjectName("title")
        sub = QLabel("出图任务台")
        sub.setObjectName("subtitle")
        head.addWidget(logo)
        head.addWidget(title)
        head.addWidget(sub)
        if self._slot > 1:
            self.slot_chip = QLabel(f"副窗口 {self._slot}")
            self.slot_chip.setObjectName("chip")
            self.slot_chip.setProperty("accent", "1")
            self.slot_chip.setToolTip(
                f"这是副窗口 {self._slot}：任务台、工作流模板、草稿和进度都是独立的（设置沿用主窗口的，草稿存在 "
                f"drafts_{self._slot}.json 里；打开时是空任务台）。\n"
                "两个窗口可以各选各的工作流、各点各的开始；ComfyUI 只有一个队列，会先跑完先点的那批，再跑下一批。"
            )
            head.addSpacing(6)
            head.addWidget(self.slot_chip)
        else:
            self.slot_chip = None
        head.addSpacing(14)
        self.dot = QLabel()
        self.dot.setObjectName("connDot")
        self.dot.setProperty("ok", "0")
        self.lbl_conn = QLabel("正在探测 ComfyUI…")
        self.lbl_conn.setObjectName("muted")
        head.addWidget(self.dot)
        head.addWidget(self.lbl_conn)
        head.addStretch(1)

        self.btn_new_window = QPushButton("＋ 新窗口")
        self.btn_new_window.setToolTip(
            "再开一个独立的副窗口：有它自己的任务台、工作流模板、草稿和进度，\n"
            "可以同时选另一条工作流，把另一批任务排进 ComfyUI 队列。"
        )
        self.btn_new_window.clicked.connect(self._on_new_window)
        head.addWidget(self.btn_new_window)
        self.btn_launch = QToolButton()
        self.btn_launch.setText("启动 ComfyUI")
        self._launch_menu = QMenu(self.btn_launch)
        self.act_std = self._launch_menu.addAction("启动标准版")
        self.act_low = self._launch_menu.addAction("启动低显存版")
        self.act_std.triggered.connect(lambda: self._launch_comfy("std"))
        self.act_low.triggered.connect(lambda: self._launch_comfy("low"))
        self.btn_launch.setMenu(self._launch_menu)
        self.btn_launch.setPopupMode(QToolButton.InstantPopup)
        head.addWidget(self.btn_launch)
        self.btn_catalog = QPushButton("模型清单")
        self.btn_catalog.setToolTip(
            "列出这台 ComfyUI 上可用的模型与 LoRA（LoRA 按模型分类，例如 ANIMA、Krea 2、Animagine XL）。\n"
            "只读节点列表，不下载、不加载任何模型。"
        )
        self.btn_catalog.clicked.connect(self._on_catalog)
        head.addWidget(self.btn_catalog)
        self.btn_settings = QPushButton("设置")
        self.btn_settings.clicked.connect(lambda: self._open_settings(0))
        head.addWidget(self.btn_settings)
        root.addLayout(head)

        # ---------------- 主体
        body = QHBoxLayout()
        body.setSpacing(12)
        root.addLayout(body, 1)

        # ======================= 左列
        left_w = QWidget()
        left_w.setFixedWidth(470)
        left = QVBoxLayout(left_w)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(10)
        body.addWidget(left_w)

        # ---- ① 输入
        p_input = QFrame()
        p_input.setObjectName("panel")
        li = QVBoxLayout(p_input)
        li.setContentsMargins(12, 10, 12, 12)
        li.setSpacing(8)
        r1 = QHBoxLayout()
        h_in = QLabel("① 批量输入")
        h_in.setObjectName("h2")
        r1.addWidget(h_in)
        r1.addStretch(1)
        self.btn_mode_txt = QPushButton("文生图")
        self.btn_mode_txt.setObjectName("seg")
        self.btn_mode_txt.setCheckable(True)
        self.btn_mode_txt.setChecked(True)
        self.btn_mode_img = QPushButton("图片导入")
        self.btn_mode_img.setObjectName("seg")
        self.btn_mode_img.setCheckable(True)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_group.addButton(self.btn_mode_txt, 0)
        self._mode_group.addButton(self.btn_mode_img, 1)
        self.btn_mode_txt.clicked.connect(lambda: self._switch_input_mode(0))
        self.btn_mode_img.clicked.connect(lambda: self._switch_input_mode(1))
        r1.addWidget(self.btn_mode_txt)
        r1.addWidget(self.btn_mode_img)
        li.addLayout(r1)

        self.input_stack = QStackedWidget()
        # page 0 文生图
        pg_txt = QWidget()
        lt = QVBoxLayout(pg_txt)
        lt.setContentsMargins(0, 0, 0, 0)
        lt.setSpacing(6)
        self.input_edit = QPlainTextEdit()
        self.input_edit.setPlaceholderText(
            "每行一个提示词，一行 = 一张卡，例如：\n"
            "a cute cat sitting on a windowsill, sunlit\n"
            "a girl with umbrella on a rainy neon street\n"
            "英文提示词可以点卡片上的「翻译成中文」查看译文（只显示，不改动原文）"
        )
        self.input_edit.setFixedHeight(96)
        lt.addWidget(self.input_edit)
        r_in = QHBoxLayout()
        r_in.setSpacing(6)
        lbl_per = QLabel("每行张数")
        lbl_per.setObjectName("muted")
        self.spin_perline = QSpinBox()
        self.spin_perline.setRange(1, 20)
        self.spin_perline.setValue(1)
        self.spin_perline.setFixedWidth(52)
        self.spin_perline.setToolTip("每行提示词默认出几张（加进任务台后还能在卡片上单独改）")
        self.btn_add = QPushButton("＋ 添加到任务台")
        self.btn_add.setStyleSheet("font-weight:600;")
        self.btn_add.clicked.connect(self._add_from_input)
        self.btn_clear_input = QPushButton("清空输入")
        self.btn_clear_input.setObjectName("ghost")
        self.btn_clear_input.clicked.connect(lambda: self.input_edit.clear())
        self.btn_ai_prompt = QPushButton("✨ AI 写词")
        self.btn_ai_prompt.setObjectName("ghost")
        self.btn_ai_prompt.setToolTip("说一句话，让 AI 写成英文提示词并填进上面的输入框（用设置里的统一 AI 接口）")
        self.btn_ai_prompt.clicked.connect(self._on_ai_prompt)
        r_in.addWidget(lbl_per)
        r_in.addWidget(self.spin_perline)
        r_in.addWidget(self.btn_ai_prompt)
        r_in.addStretch(1)
        r_in.addWidget(self.btn_clear_input)
        r_in.addWidget(self.btn_add)
        lt.addLayout(r_in)
        self.input_stack.addWidget(pg_txt)

        # page 1 图片导入
        pg_img = QWidget()
        lg = QVBoxLayout(pg_img)
        lg.setContentsMargins(0, 0, 0, 0)
        lg.setSpacing(6)
        self.drop = DropArea()
        self.drop.setMinimumHeight(96)
        self.drop.files_dropped.connect(self._import_images)
        self.drop.clicked.connect(self._choose_images)
        ld = QVBoxLayout(self.drop)
        ld.setContentsMargins(10, 10, 10, 10)
        ld.setAlignment(Qt.AlignCenter)
        t1 = QLabel("把生成图拖到这里，或点一下选择图片（可多选）")
        t1.setAlignment(Qt.AlignCenter)
        t1.setStyleSheet("color:#aab3d0; font-size:13px; border:none;")
        t2 = QLabel("从 ComfyUI / A1111 / NovelAI 的 PNG 里读回提示词、负面、LoRA、参数 → 生成卡片，批量复现或改造")
        t2.setObjectName("faint")
        t2.setAlignment(Qt.AlignCenter)
        t2.setWordWrap(True)
        t2.setStyleSheet("border:none;")
        ld.addWidget(t1)
        ld.addWidget(t2)
        lg.addWidget(self.drop)
        self.input_stack.addWidget(pg_img)
        li.addWidget(self.input_stack)
        left.addWidget(p_input)

        # ---- ② 全局负面
        p_neg = QFrame()
        p_neg.setObjectName("panel")
        ln = QVBoxLayout(p_neg)
        ln.setContentsMargins(12, 10, 12, 10)
        ln.setSpacing(6)
        rn = QHBoxLayout()
        h_neg = QLabel("② 全局负面")
        h_neg.setObjectName("h2")
        h_neg_tip = QLabel("每张卡默认继承；卡里可选「不用负面」或改成自定义")
        h_neg_tip.setObjectName("faint")
        rn.addWidget(h_neg)
        rn.addSpacing(6)
        rn.addWidget(h_neg_tip, 1)
        ln.addLayout(rn)
        self.neg_global = QPlainTextEdit()
        self.neg_global.setPlaceholderText("全局负面提示词（英文），例如：lowres, bad anatomy, bad hands, watermark, text")
        self.neg_global.setFixedHeight(52)
        self.neg_global.setTabChangesFocus(True)
        self.neg_global.textChanged.connect(self._schedule_save)
        ln.addWidget(self.neg_global)
        left.addWidget(p_neg)

        # ---- ③ 任务台
        r_cards = QHBoxLayout()
        r_cards.setContentsMargins(2, 0, 2, 0)
        h_cards = QLabel("③ 任务台")
        h_cards.setObjectName("h2")
        self.lbl_cards_count = QLabel("0 张卡")
        self.lbl_cards_count.setObjectName("chip")
        self.btn_clear_cards = QPushButton("清空任务台")
        self.btn_clear_cards.setObjectName("dangerGhost")
        self.btn_clear_cards.clicked.connect(self._clear_cards)
        self.btn_import_table = QPushButton("导入表格 / JSON…")
        self.btn_import_table.setObjectName("ghost")
        self.btn_import_table.setToolTip(
            "批量导入任务卡：\n"
            "· CSV / TSV：一行一张卡，列为 提示词, 负面, 张数, seed, 宽, 高（中英文表头都认，顺序随意；没表头按此顺序）\n"
            "· JSON / JSONL：对象数组或每行一个对象，键同上（prompt / negative / count / seed / width / height）\n"
            "另外：把 .json / .jsonl 丢进 FrameDeck_Data\\inbox\\，程序也会自动读成卡片。"
        )
        self.btn_import_table.clicked.connect(self._choose_table_file)
        r_cards.addWidget(h_cards)
        r_cards.addWidget(self.lbl_cards_count)
        r_cards.addStretch(1)
        r_cards.addWidget(self.btn_import_table)
        r_cards.addWidget(self.btn_clear_cards)
        left.addLayout(r_cards)

        self.cards_scroll = QScrollArea()
        self.cards_scroll.setWidgetResizable(True)
        self.cards_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cards_container = QWidget()
        self.cards_container.setObjectName("cardsContainer")
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 4, 0)
        self.cards_layout.setSpacing(8)
        self.cards_layout.setAlignment(Qt.AlignTop)
        self.lbl_empty = QLabel("任务台还是空的。\n在上面写几行提示词，或切到「图片导入」拖几张生成图进来。")
        self.lbl_empty.setObjectName("faint")
        self.lbl_empty.setAlignment(Qt.AlignCenter)
        self.lbl_empty.setWordWrap(True)
        self.lbl_empty.setMinimumHeight(90)
        self.cards_layout.addWidget(self.lbl_empty)
        self.cards_scroll.setWidget(self.cards_container)
        left.addWidget(self.cards_scroll, 1)

        # ======================= 右列
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(10)
        body.addLayout(right, 1)

        # ---- 模板栏
        p_tpl = QFrame()
        p_tpl.setObjectName("panel")
        ltpl = QHBoxLayout(p_tpl)
        ltpl.setContentsMargins(12, 8, 12, 8)
        ltpl.setSpacing(6)
        h_tpl = QLabel("工作流模板")
        h_tpl.setObjectName("h2")
        self.lbl_template = QLabel("模板 · 内置零 LoRA 文生图")
        self.lbl_template.setObjectName("muted")
        self.btn_load_wf = QPushButton("载入工作流…")
        self.btn_load_wf.clicked.connect(self._choose_workflow)
        self.btn_builtin_wf = QPushButton("内置模板…")
        self.btn_builtin_wf.setObjectName("ghost")
        self.btn_builtin_wf.clicked.connect(lambda: self._open_settings(2))
        self.btn_reset_wf = QPushButton("恢复内置")
        self.btn_reset_wf.setObjectName("ghost")
        self.btn_reset_wf.clicked.connect(self._reset_builtin)
        self.btn_view_wf = QPushButton("查看结构")
        self.btn_view_wf.setObjectName("ghost")
        self.btn_view_wf.clicked.connect(self._view_template)
        self.btn_ai_wf = QPushButton("✨ AI 搭工作流…")
        self.btn_ai_wf.setToolTip("描述需求，AI 按这台机器上可用的模型 / LoRA / 采样器拼出一套工作流（用设置里的统一 AI 接口）")
        self.btn_ai_wf.clicked.connect(self._on_ai_workflow)
        ltpl.addWidget(h_tpl)
        ltpl.addWidget(self.lbl_template, 1)
        ltpl.addWidget(self.btn_builtin_wf)
        ltpl.addWidget(self.btn_reset_wf)
        ltpl.addWidget(self.btn_view_wf)
        ltpl.addWidget(self.btn_ai_wf)
        ltpl.addWidget(self.btn_load_wf)
        right.addWidget(p_tpl)

        # ---- 预览面板
        p_view = QFrame()
        p_view.setObjectName("panel")
        lv = QVBoxLayout(p_view)
        lv.setContentsMargins(12, 10, 12, 10)
        lv.setSpacing(8)
        rv = QHBoxLayout()
        rv.setSpacing(8)
        self.h_view = QLabel("④ 生成结果 · 可视化")
        self.h_view.setObjectName("h2")
        rv.addWidget(self.h_view)
        rv.addStretch(1)

        # 单图导航
        self.nav_wrap = QWidget()
        lnv = QHBoxLayout(self.nav_wrap)
        lnv.setContentsMargins(0, 0, 0, 0)
        lnv.setSpacing(4)
        self.btn_prev = QPushButton("◀")
        self.btn_prev.setObjectName("navBtn")
        self.btn_prev.clicked.connect(lambda: self._step_output(-1))
        self.lbl_img_info = QLabel("还没有图")
        self.lbl_img_info.setObjectName("muted")
        self.lbl_img_info.setAlignment(Qt.AlignCenter)
        self.lbl_img_info.setMinimumWidth(190)
        self.btn_next = QPushButton("▶")
        self.btn_next.setObjectName("navBtn")
        self.btn_next.clicked.connect(lambda: self._step_output(+1))
        lnv.addWidget(self.btn_prev)
        lnv.addWidget(self.lbl_img_info)
        lnv.addWidget(self.btn_next)
        rv.addWidget(self.nav_wrap)

        self.ab_check = QCheckBox("A/B 对比")
        self.ab_check.setToolTip("并排比较两张图：左边 A、右边 B，可用下拉框换成任意一张")
        self.ab_check.toggled.connect(self._on_ab_toggled)
        rv.addWidget(self.ab_check)
        self.btn_progress = QPushButton("显示进度")
        self.btn_progress.setObjectName("ghost")
        self.btn_progress.setCheckable(True)
        self.btn_progress.setCursor(Qt.PointingHandCursor)
        self.btn_progress.setToolTip("把右边的结果区切换成进度页：整批进度条、当前这张采样到第几步、每张卡的状态。再点一次回到结果")
        self.btn_progress.toggled.connect(self._on_progress_toggled)
        rv.addWidget(self.btn_progress)
        lv.addLayout(rv)

        # 预览区（单图 / 对比）
        self.preview_stack = QStackedWidget()
        self.preview_stack.setMinimumHeight(260)
        self.preview_stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.preview_single = ScaledImage(PREVIEW_PLACEHOLDER)
        self.preview_stack.addWidget(self.preview_single)

        self.compare_wrap = QWidget()
        lc = QHBoxLayout(self.compare_wrap)
        lc.setContentsMargins(0, 0, 0, 0)
        lc.setSpacing(10)
        col_a = QVBoxLayout()
        col_a.setSpacing(4)
        self.cmp_a = ScaledImage("A 位：还没有图")
        self.cmb_a = QComboBox()
        self.cmb_a.currentIndexChanged.connect(self._on_ab_combo_a)
        col_a.addWidget(self.cmp_a, 1)
        col_a.addWidget(self.cmb_a)
        col_b = QVBoxLayout()
        col_b.setSpacing(4)
        self.cmp_b = ScaledImage("B 位：还没有图")
        self.cmb_b = QComboBox()
        self.cmb_b.currentIndexChanged.connect(self._on_ab_combo_b)
        col_b.addWidget(self.cmp_b, 1)
        col_b.addWidget(self.cmb_b)
        lc.addLayout(col_a, 1)
        lc.addLayout(col_b, 1)
        self.preview_stack.addWidget(self.compare_wrap)

        # 轨迹
        r_tr = QHBoxLayout()
        r_tr.setSpacing(6)
        h_tr = QLabel("生成轨迹")
        h_tr.setObjectName("muted")
        r_tr.addWidget(h_tr)
        r_tr.addStretch(1)
        self.lbl_out_count = QLabel("0 张")
        self.lbl_out_count.setObjectName("faint")
        r_tr.addWidget(self.lbl_out_count)
        self.btn_open_file = QPushButton("打开图片")
        self.btn_open_file.setObjectName("ghost")
        self.btn_open_file.clicked.connect(self._open_current_file)
        self.btn_open_folder = QPushButton("打开所在文件夹")
        self.btn_open_folder.setObjectName("ghost")
        self.btn_open_folder.clicked.connect(self._open_current_folder)
        r_tr.addWidget(self.btn_open_file)
        r_tr.addWidget(self.btn_open_folder)

        self.traj_list = QListWidget()
        self.traj_list.setFixedHeight(112)
        self.traj_list.setSelectionMode(QListWidget.SingleSelection)
        self.traj_list.currentItemChanged.connect(self._on_traj_changed)

        # 结果页 = 预览 + 生成轨迹；与「进度页」叠在同一个 QStackedWidget 里，由「显示进度」切换
        self.result_body = QWidget()
        self.result_body.setObjectName("resultBody")
        lb = QVBoxLayout(self.result_body)
        lb.setContentsMargins(0, 0, 0, 0)
        lb.setSpacing(8)
        lb.addWidget(self.preview_stack, 1)
        lb.addLayout(r_tr)
        lb.addWidget(self.traj_list)

        self.progress_page = self._build_progress_page()
        self.view_stack = QStackedWidget()
        self.view_stack.setObjectName("viewStack")
        self.view_stack.addWidget(self.result_body)     # 0 = 结果
        self.view_stack.addWidget(self.progress_page)   # 1 = 进度
        lv.addWidget(self.view_stack, 1)
        right.addWidget(p_view, 1)

        # ---- 底部操作条
        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.btn_start = QPushButton("开始生成")
        self.btn_start.setObjectName("primary")
        self.btn_start.setMinimumWidth(190)
        self.btn_start.setCursor(Qt.PointingHandCursor)
        self.btn_start.clicked.connect(self._on_start)
        self.btn_stop = QPushButton("■ 停止")
        self.btn_stop.setObjectName("stop")
        self.btn_stop.setCursor(Qt.PointingHandCursor)
        self.btn_stop.clicked.connect(self._on_stop)
        self.btn_stop.hide()
        self.lbl_summary = QLabel("还没有开始")
        self.lbl_summary.setObjectName("muted")
        self.lbl_summary.setWordWrap(True)
        self.btn_open_out = QPushButton("打开输出目录")
        self.btn_open_out.setObjectName("ghost")
        self.btn_open_out.clicked.connect(self._open_output_dir)
        foot.addWidget(self.btn_start)
        foot.addWidget(self.btn_stop)
        foot.addWidget(self.lbl_summary, 1)
        foot.addWidget(self.btn_open_out)
        right.addLayout(foot)

        # ---- 状态栏
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        perm = QLabel(f"画格 FrameDeck {__version__} · 无遥测 · 翻译联网可选")
        perm.setObjectName("faint")
        sb.addPermanentWidget(perm)

        # 预览状态初始
        self._render_preview()

    # ============================================================ 进度页（显示进度）
    def _build_progress_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("progressPage")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.lbl_pg_head = QLabel("生成进度")
        self.lbl_pg_head.setObjectName("pgHead")
        top.addWidget(self.lbl_pg_head)
        top.addStretch(1)
        self.lbl_pg_pct = QLabel("—")
        self.lbl_pg_pct.setObjectName("pgPct")
        top.addWidget(self.lbl_pg_pct)
        lay.addLayout(top)

        self.pg_bar = QProgressBar()
        self.pg_bar.setObjectName("bigBar")
        self.pg_bar.setRange(0, 1000)
        self.pg_bar.setValue(0)
        self.pg_bar.setTextVisible(False)
        self.pg_bar.setFixedHeight(20)
        lay.addWidget(self.pg_bar)

        self.lbl_pg_counts = QLabel("还没有开始")
        self.lbl_pg_counts.setObjectName("muted")
        self.lbl_pg_counts.setWordWrap(True)
        lay.addWidget(self.lbl_pg_counts)

        now_box = QFrame()
        now_box.setObjectName("pgNowBox")
        ln = QVBoxLayout(now_box)
        ln.setContentsMargins(12, 10, 12, 10)
        ln.setSpacing(6)
        self.lbl_pg_now = QLabel("还没有在生成的图")
        self.lbl_pg_now.setObjectName("pgNow")
        self.lbl_pg_now.setWordWrap(True)
        ln.addWidget(self.lbl_pg_now)
        self.pg_step = QProgressBar()
        self.pg_step.setObjectName("stepBar")
        self.pg_step.setRange(0, 1000)
        self.pg_step.setValue(0)
        self.pg_step.setTextVisible(False)
        self.pg_step.setFixedHeight(10)
        ln.addWidget(self.pg_step)
        self.lbl_pg_step = QLabel("")
        self.lbl_pg_step.setObjectName("muted")
        self.lbl_pg_step.setWordWrap(True)
        ln.addWidget(self.lbl_pg_step)
        lay.addWidget(now_box)

        self.pg_list = QListWidget()
        self.pg_list.setObjectName("pgList")
        self.pg_list.setSelectionMode(QListWidget.NoSelection)
        self.pg_list.setFocusPolicy(Qt.NoFocus)
        lay.addWidget(self.pg_list, 1)
        return page

    @staticmethod
    def _fmt_dur(sec: float) -> str:
        try:
            s = max(0, int(round(float(sec))))
        except (TypeError, ValueError):
            s = 0
        h, rem = divmod(s, 3600)
        m, ss = divmod(rem, 60)
        return f"{h}:{m:02d}:{ss:02d}" if h else f"{m:02d}:{ss:02d}"

    def _progress_stats(self) -> dict:
        """按卡片当前状态统计整批的张数。"""
        out = {"planned": 0, "done": 0, "failed": 0, "canceled": 0, "queued": 0, "running": 0, "waiting": 0}
        for c in self.cards:
            n = max(1, int(c.count or 1))
            d = len(c.outputs or [])
            out["planned"] += n
            out["done"] += d
            left = max(0, n - d)
            st = c.status
            if st == STATUS_FAILED:
                out["failed"] += left
            elif st == STATUS_CANCELED:
                out["canceled"] += left
            elif st == STATUS_QUEUED:
                out["queued"] += left
            elif st == STATUS_RUNNING:
                out["running"] += left
            elif st in (STATUS_PENDING, STATUS_TRANSLATING):
                out["waiting"] += left
        return out

    def _on_progress_toggled(self, checked: bool) -> None:
        """「显示进度」↔「显示结果」：把右边的结果区换成进度页 / 换回来。"""
        self.view_stack.setCurrentIndex(1 if checked else 0)
        self.nav_wrap.setVisible(not checked)
        self.ab_check.setVisible(not checked)
        self.btn_progress.setText("显示结果" if checked else "显示进度")
        self.h_view.setText("④ 生成进度" if checked else "④ 生成结果 · 可视化")
        if checked:
            self._update_progress_page()

    def _on_pg_tick(self) -> None:
        if self._running:
            self._update_progress_page(refresh_list=False)

    def _ws_ready_tip(self) -> str:
        if self._ws_state == "unavailable":
            return "（没装 websocket-client，采样步数看不了）"
        if self._ws_state in ("connecting", "disconnected"):
            return ""
        return ""

    def _update_progress_page(self, refresh_list: bool = True) -> None:
        if not hasattr(self, "pg_bar"):
            return
        st = self._progress_stats()
        planned, done, failed, canceled = st["planned"], st["done"], st["failed"], st["canceled"]
        running, queued, waiting = st["running"], st["queued"], st["waiting"]
        finished = done + failed + canceled
        elapsed = (time.time() - self._batch_t0) if self._batch_t0 else 0.0
        if self._running:
            phase = self._phase
        else:
            # 上一批已经结束、但用户又添了新卡（全是「待提交」）时：进度页回到「还没开始」，不显示上一批的旧成绩
            any_final = any(c.status in (STATUS_DONE, STATUS_FAILED, STATUS_CANCELED) for c in self.cards)
            phase = "done" if (self._batch_t0 and any_final) else "idle"
            if phase == "idle":
                elapsed = 0.0

        # ---- 标题 / 大进度条 / 百分比
        if phase == "submitting":
            self.pg_bar.setRange(0, 0)                     # 忙碌动画：还在翻译 / 提交
            self.lbl_pg_head.setText("正在准备并提交任务…")
            self.lbl_pg_pct.setText("准备中")
        elif phase == "running":
            pct = max(0, min(1000, int(round(1000 * finished / max(1, planned)))))
            self.pg_bar.setRange(0, 1000)
            self.pg_bar.setValue(pct)
            self.lbl_pg_head.setText(f"正在生成 · 已完成 {finished} / {planned} 张")
            self.lbl_pg_pct.setText(f"{pct / 10:.1f}%")
        elif phase == "done":
            pct = max(0, min(1000, int(round(1000 * finished / max(1, planned))))) if planned else 0
            self.pg_bar.setRange(0, 1000)
            self.pg_bar.setValue(pct)
            self.lbl_pg_head.setText("本批已结束")
            self.lbl_pg_pct.setText(f"{pct / 10:.1f}%" if planned else "—")
        else:
            self.pg_bar.setRange(0, 1000)
            self.pg_bar.setValue(0)
            self.lbl_pg_head.setText("生成进度")
            self.lbl_pg_pct.setText("—")

        # ---- 计数行
        if planned == 0:
            self.lbl_pg_counts.setText("任务台里还没有卡片：先在左边写上提示词并「添加到任务台」，再点「开始生成」。")
        elif phase == "submitting":
            self.lbl_pg_counts.setText(f"已提交 {len(self._pid_map)} / {planned} 张给 ComfyUI · 已用 {self._fmt_dur(elapsed)}")
        else:
            parts = [f"已完成 {done} 张", f"生成中 {running} 张", f"排队 {queued} 张", f"失败 {failed} 张"]
            if canceled:
                parts.append(f"已取消 {canceled} 张")
            if waiting and self._running:
                parts.append(f"待提交 {waiting} 张")
            parts.append(f"已用 {self._fmt_dur(elapsed)}")
            if phase == "running" and done >= 1:
                rem = max(0, planned - finished)
                if rem > 0:
                    eta = elapsed / done * rem
                    parts.append(f"预计还需约 {self._fmt_dur(eta)}（按已完成张数的平均速度粗估）")
            self.lbl_pg_counts.setText(" · ".join(parts))

        # ---- 当前这张
        rcards = [c for c in self.cards if c.status == STATUS_RUNNING]
        if self._running and phase == "submitting":
            self.lbl_pg_now.setText("正在翻译提示词并提交任务，还没有开始出图…")
            self.pg_step.setRange(0, 1000)
            self.pg_step.setValue(0)
            self.lbl_pg_step.setText("全部提交完之后就进入生成；排队中的任务 ComfyUI 会逐个处理。")
        elif self._running and rcards:
            c = rcards[0]
            i = self.cards.index(c) + 1
            total = max(1, int(c.total_jobs or c.count or 1))
            k = min(total, int(c.done_jobs) + 1)
            snip = " ".join((c.prompt or "").split())
            if len(snip) > 44:
                snip = snip[:44] + "…"
            if not snip:
                snip = "（没有提示词）"
            self.lbl_pg_now.setText(f"正在生成：卡 {i:02d} · 第 {k} / {total} 张 · {snip}")
            step = self._ws_step
            if step and step.get("max"):
                v, m = int(step["value"]), int(step["max"])
                self.pg_step.setRange(0, m)
                self.pg_step.setValue(max(0, min(v, m)))
                self.lbl_pg_step.setText(f"当前这张：采样 {v} / {m} 步（{int(round(100 * v / max(1, m)))}%）")
            else:
                # 还没收到 /ws 的采样步数：退而显示「这是这张卡的第几张」
                self.pg_step.setRange(0, total)
                self.pg_step.setValue(int(c.done_jobs))
                self.lbl_pg_step.setText(f"当前这张：这是这张卡的第 {k} / {total} 张 · 采样步数在等 ComfyUI 通过 /ws 回报…{self._ws_ready_tip()}")
        elif self._running:
            self.lbl_pg_now.setText("两张之间：等待下一张开始…")
            self.pg_step.setRange(0, 1000)
            self.pg_step.setValue(0)
            self.lbl_pg_step.setText("")
        elif phase == "done":
            self.lbl_pg_now.setText("本批已结束，没有正在生成的图")
            self.pg_step.setRange(0, 1000)
            self.pg_step.setValue(0)
            self.lbl_pg_step.setText("点右上角「显示结果」回到出图页面看这次的图；或者改改提示词再点「开始生成」。")
        else:
            self.lbl_pg_now.setText("还没有在生成的图")
            self.pg_step.setRange(0, 1000)
            self.pg_step.setValue(0)
            self.lbl_pg_step.setText("点左下角「开始生成」后，这里会实时显示整批进度和每一张的采样步数。")

        # ---- 每张卡的进度列表
        if refresh_list:
            self.pg_list.setUpdatesEnabled(False)
            self.pg_list.clear()
            for i, c in enumerate(self.cards, start=1):
                n = max(1, int(c.count or 1))
                snip = " ".join((c.prompt or "").split())
                if len(snip) > 34:
                    snip = snip[:34] + "…"
                if not snip:
                    snip = "（没有提示词）"
                if c.status == STATUS_RUNNING and c.total_jobs:
                    state = f"生成中 {c.done_jobs}/{c.total_jobs}"
                else:
                    state = STATUS_LABEL.get(c.status, c.status)
                item = QListWidgetItem(f"{i:02d} · {state} · {snip}")
                if c.status == STATUS_RUNNING:
                    item.setForeground(QColor("#8ec5ff"))
                elif c.status == STATUS_DONE:
                    item.setForeground(QColor("#7ee2b8"))
                elif c.status == STATUS_FAILED:
                    item.setForeground(QColor("#fda4af"))
                self.pg_list.addItem(item)
                if c.status == STATUS_RUNNING:
                    self.pg_list.scrollToItem(item)
            self.pg_list.setUpdatesEnabled(True)

    # ============================================================ /ws 采样进度
    def _start_progress_watcher(self) -> None:
        self._stop_progress_watcher()
        if not self.client_url or not self._ws_id:
            return
        try:
            url = progress_core.ws_url(self.client_url, self._ws_id)
        except Exception:
            return
        self._ws_state = "connecting"
        self._watcher = progress_core.ProgressWatcher(
            url,
            on_message=lambda m: self.bridge.sig.emit("ws_progress", m),
            on_state=lambda s: self.bridge.sig.emit("ws_state", s),
        )
        self._watcher.start()

    def _stop_progress_watcher(self) -> None:
        w = self._watcher
        self._watcher = None
        if w is not None:
            try:
                w.stop()
            except Exception:
                pass

    def _on_ws_progress(self, m: dict) -> None:
        kind = m.get("kind")
        pid = str(m.get("prompt_id") or "")
        if kind == "progress":
            # 只认这一批自己提交的任务（ComfyUI 上可能同时有别的任务在跑）
            if self._pid_map and pid and pid not in self._pid_map:
                return
            self._ws_step = {"value": int(m.get("value") or 0), "max": int(m.get("max") or 0), "prompt_id": pid}
            self._update_progress_page(refresh_list=False)
        elif kind in ("idle", "success", "error"):
            if not pid or not self._pid_map or pid in self._pid_map:
                self._ws_step = None
                self._update_progress_page(refresh_list=False)
        elif kind == "start":
            if not pid or not self._pid_map or pid in self._pid_map:
                self._ws_step = None

    # ============================================================ 小工具 / 状态
    def _say(self, text: str, ms: int = 6000) -> None:
        self.statusBar().showMessage(text, ms)

    def _schedule_save(self) -> None:
        if self._restoring:
            return
        self._save_timer.start(1200)

    def _switch_input_mode(self, index: int) -> None:
        self.input_stack.setCurrentIndex(index)
        self.btn_mode_txt.setChecked(index == 0)
        self.btn_mode_img.setChecked(index == 1)

    # ============================================================ 手动翻译（翻译成中文 → 弹窗看译文）
    def _on_translate_requested(self, card_id: str) -> None:
        """用户点了某张卡上的「翻译成中文」：后台线程翻译，结果用弹窗显示。"""
        card = next((c for c in self.cards if c.id == card_id), None)
        if card is None:
            return
        src = (card.prompt or "").strip()
        if not src:
            QMessageBox.information(self, "没有可翻译的内容", "这张卡的正向提示词是空的。先写一条英文提示词，再点「翻译成中文」。")
            return
        if not any("a" <= ch.lower() <= "z" for ch in src):
            QMessageBox.information(self, "不需要翻译", "这张卡的提示词里没有英文，看起来已经是中文了。")
            return
        if card_id in self._tr_inflight:
            self._say("这张卡正在翻译，稍等一下…", 4000)
            return
        try:
            tcfg = dict(ai_core.translator_cfg(self.settings))
        except Exception:  # noqa: BLE001
            tcfg = {}
        self._tr_inflight.add(card_id)
        self._say("正在翻译这张卡的提示词…（译文只供查看，不会改动原文）", 8000)
        threading.Thread(target=self._tr_worker, args=(card_id, src, tcfg), name="zh-manual", daemon=True).start()

    def _tr_worker(self, card_id: str, src: str, tcfg: dict) -> None:
        try:
            zh, info = get_translator().translate_prompt(src, tcfg)
        except Exception:  # noqa: BLE001
            zh, info = "", {"engine": "", "ok": False, "translated": 0, "failed": 1}
        try:
            self._tr_ready_sig.emit(card_id, src, zh or "", dict(info or {}))
        except RuntimeError:  # 窗口已经销毁
            pass

    def _on_tr_ready(self, card_id: str, src: str, zh: str, info: dict) -> None:
        self._tr_inflight.discard(card_id)
        card = next((c for c in self.cards if c.id == card_id), None)
        if card is None:
            return
        if (card.prompt or "").strip() != src:
            QMessageBox.information(self, "提示词已改动", "翻译回来时这张卡的提示词已经改过了，这次译文作废。请再点一次「翻译成中文」。")
            return
        zh = (zh or "").strip()
        usable = zh if (zh and zh != src) else ""
        task_failed = int(info.get("failed") or 0)
        # 只接受确实含中文的译文；纯英文/混合但完全没中文的不显示
        if usable and not any("\u4e00" <= ch <= "\u9fff" for ch in usable):
            usable = ""
        card.prompt_zh = usable
        self._say("翻译完成。" if usable else "没有可显示的中文译文。", 5000)
        dlg = TranslateDialog(src, usable, info, self)
        dlg.exec()

    # ============================================================ 卡片管理
    def _add_card(self, card: Card) -> None:
        self.cards.append(card)
        w = CardWidget(card, len(self.cards))
        ts = self._card_template_size()
        if ts:
            w.set_template_size(*ts)
        w.changed.connect(self._on_card_changed)
        w.delete_requested.connect(self._delete_card)
        w.duplicate_requested.connect(self._duplicate_card)
        w.preview_requested.connect(self._preview_path)
        w.translate_requested.connect(self._on_translate_requested)
        self.cards_layout.addWidget(w)
        self.card_widgets[card.id] = w
        if self._running:
            w.set_editable(False)
        self._after_cards_changed()

    def _on_card_changed(self) -> None:
        self._after_cards_changed()
        self._schedule_save()

    def _after_cards_changed(self) -> None:
        n = len(self.cards)
        total = sum(int(c.count) for c in self.cards)
        self.lbl_cards_count.setText(f"{n} 张卡" + (f" · 共 {total} 张" if n else ""))
        self.lbl_empty.setVisible(n == 0)
        self.btn_clear_cards.setEnabled(n > 0 and not self._running)
        self._update_start_btn()

    def _reindex_cards(self) -> None:
        for i, c in enumerate(self.cards, 1):
            w = self.card_widgets.get(c.id)
            if w is not None:
                w.set_index(i)

    def _delete_card(self, card_id: str) -> None:
        if self._running:
            return
        w = self.card_widgets.pop(card_id, None)
        if w is not None:
            self.cards_layout.removeWidget(w)
            w.setParent(None)
            w.deleteLater()
        self.cards = [c for c in self.cards if c.id != card_id]
        self._tr_inflight.discard(card_id)
        self._reindex_cards()
        self._after_cards_changed()
        self._schedule_save()

    def _duplicate_card(self, card_id: str) -> None:
        if self._running:
            return
        src = next((c for c in self.cards if c.id == card_id), None)
        if src is None:
            return
        d = src.to_dict()
        d.pop("id", None)
        new = Card.from_dict(d)
        self._add_card(new)
        self._schedule_save()

    def _clear_cards(self) -> None:
        if self._running:
            return
        if not self.cards:
            return
        ans = QMessageBox.question(self, "清空任务台", f"要清空任务台上的 {len(self.cards)} 张卡吗？", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ans != QMessageBox.Yes:
            return
        for card_id in list(self.card_widgets):
            w = self.card_widgets.pop(card_id)
            self.cards_layout.removeWidget(w)
            w.setParent(None)
            w.deleteLater()
        self.cards = []
        self._after_cards_changed()
        self._schedule_save()

    def _add_from_input(self) -> None:
        text = self.input_edit.toPlainText()
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            self._say("先在输入框里写点提示词，每行一条")
            self.input_edit.setFocus()
            return
        if len(lines) > 300:
            QMessageBox.information(self, "一次有点多", "一次最多添加 300 行提示词，先分几批来吧。")
            lines = lines[:300]
        per = int(self.spin_perline.value())
        for ln in lines:
            self._add_card(Card(prompt=ln, count=per))
        self.input_edit.clear()
        self._say(f"已添加 {len(lines)} 张卡，共 {len(lines) * per} 张图；点右下角「开始生成」")
        self._schedule_save()

    # ============================================================ 表格 / JSON / JSONL 批量导入
    def _import_cards_from_text(self, text: str, name: str = "") -> tuple[int, list[str]]:
        """解析文本并添加到任务台。返回 (添加了几张, 错误列表)；按文件名后缀选解析器。"""
        lower = (name or "").lower()
        if lower.endswith(".json") or lower.endswith(".jsonl"):
            rows, errs = importers.parse_json_tasks(text, jsonl=lower.endswith(".jsonl"))
        else:
            rows, errs = importers.parse_csv_text(text)
        added = 0
        for d in rows:
            try:
                self._add_card(Card.from_dict(d))
                added += 1
            except Exception as e:  # noqa: BLE001
                errs.append(f"内部错误：{e}")
        return added, errs

    def _choose_table_file(self) -> None:
        if self._running:
            return
        start = str(Path.home())
        paths, _ = QFileDialog.getOpenFileNames(
            self, "导入 CSV / TSV / JSON / JSONL 任务", start,
            "任务表格 (*.csv *.tsv *.txt *.json *.jsonl);;所有文件 (*)",
        )
        if not paths:
            return
        added_total, errors = 0, []
        for p in paths:
            try:
                text = Path(p).read_text(encoding="utf-8-sig", errors="replace")
            except Exception as e:  # noqa: BLE001
                errors.append(f"{Path(p).name}：读取失败（{e}）")
                continue
            n, errs = self._import_cards_from_text(text, Path(p).name)
            added_total += n
            errors.extend(f"{Path(p).name} {e}" for e in errs)
        self._schedule_save()
        if added_total:
            self._say(f"已从文件导入 {added_total} 张卡。", 10000)
        if errors:
            shown = "\n".join(errors[:20])
            more = f"\n……还有 {len(errors) - 20} 条，未列出。" if len(errors) > 20 else ""
            QMessageBox.warning(self, "部分内容没有导入" if added_total else "没有导入任何卡片",
                                f"已添加 {added_total} 张卡；下面这些行 / 项被跳过了：\n\n{shown}{more}")
        elif not added_total:
            QMessageBox.information(self, "没有可导入的内容", "文件里没有找到任务。\nCSV / TSV 一行一张卡，第一列是提示词；JSON 见按钮悬停说明。")
        else:
            QMessageBox.information(self, "导入完成", f"已添加 {added_total} 张卡到任务台。\n可以检查 / 修改后再点「开始生成」。")

    def _poll_inbox(self) -> None:
        """轮询投递文件夹 FrameDeck_Data/inbox/：新出现的 .json / .jsonl 自动读成卡片，然后归档。"""
        if self._running or self._restoring or self._inbox_busy:
            return
        try:
            if config.get_slot() != 1:      # 只让主窗口负责投递文件夹
                return
        except Exception:  # noqa: BLE001
            return
        self._inbox_busy = True
        try:
            items = importers.scan_inbox(min_age=1.2)
            if not items:
                return
            added_total, notes = 0, []
            for path, rows, errs in items:
                n = 0
                for d in rows:
                    try:
                        self._add_card(Card.from_dict(d))
                        n += 1
                    except Exception as e:  # noqa: BLE001
                        errs.append(str(e))
                added_total += n
                ok = bool(n > 0) and not errs
                try:
                    importers.archive_inbox(path, ok=ok)
                except Exception:  # noqa: BLE001
                    pass
                if errs:
                    notes.append(f"{path.name}：{errs[0]}")
            if added_total:
                self._schedule_save()
                msg = f"投递文件夹：已自动导入 {added_total} 张卡"
                if notes:
                    msg += f"（{len(notes)} 个文件有跳过项，已归到 inbox\\failed）"
                self._say(msg, 12000)
        except Exception:  # noqa: BLE001
            pass
        finally:
            self._inbox_busy = False

    def _restore_drafts(self) -> None:
        try:
            d = config.load_drafts()
        except Exception:  # noqa: BLE001
            d = {}
        if not isinstance(d, dict):
            d = {}
        self.neg_global.setPlainText(str(d.get("global_negative") or ""))
        for cd in d.get("cards") or []:
            if not isinstance(cd, dict):
                continue
            try:
                self._add_card(Card.from_dict(cd))
            except Exception:  # noqa: BLE001
                continue
        try:
            self.spin_perline.setValue(max(1, min(20, int(d.get("per_line") or 1))))
        except Exception:  # noqa: BLE001
            pass
        tpl = d.get("template")
        if isinstance(tpl, dict) and isinstance(tpl.get("api"), dict):
            try:
                info = wf.analyze(tpl["api"])
                self.template = tpl["api"]
                self.template_info = info
                self.template_is_builtin = False
                self.template_path = str(tpl.get("path") or "")
                self.template_label = str(tpl.get("label") or Path(self.template_path).name or "自定义工作流")
            except Exception:  # noqa: BLE001
                self.template = None
                self.template_info = None

    def _save_drafts(self) -> None:
        if self._restoring:
            return
        d = {
            "cards": [c.to_dict() for c in self.cards],
            "global_negative": self.neg_global.toPlainText(),
            "per_line": int(self.spin_perline.value()),
            "template": None,
        }
        if not self.template_is_builtin and self.template:
            d["template"] = {"label": self.template_label, "path": self.template_path, "api": self.template}
        try:
            config.save_drafts(d)
        except Exception:  # noqa: BLE001
            pass

    # ============================================================ 图片导入
    def _choose_images(self) -> None:
        start = str(config.results_root()) if config.results_root().exists() else str(Path.home() / "Pictures")
        paths, _ = QFileDialog.getOpenFileNames(self, "选择生成图（可多选）", start, "图片 (*.png *.jpg *.jpeg *.webp *.bmp);;所有文件 (*)")
        if paths:
            self._import_images(paths)

    def _import_images(self, paths: list[str]) -> None:
        if self._running:
            return
        read_ok, no_meta = 0, 0
        for p in paths[:200]:
            try:
                m = meta.read_image_meta(p)
            except Exception:  # noqa: BLE001
                m = {"ok": False}
            if not m.get("ok"):
                # 读不到元数据也放进任务台：建一张写着「没提取到内容」的卡，用户手写提示词后照样能生成
                card = Card(
                    mode="import",
                    prompt="",
                    negative="",
                    neg_mode="default",
                    input_image=str(p),
                    count=1,
                    extract_note="没能从这张图里提取到提示词：它没有可读的元数据（可能被平台抹掉了，或者是截图 / 普通图片）。图已经放进任务台，在下面手写一条提示词就能用它来生成。",
                )
                self._add_card(card)
                no_meta += 1
                continue
            neg = str(m.get("negative") or "").strip()
            card = Card(
                mode="import",
                prompt=str(m.get("prompt") or ""),
                negative=neg,
                neg_mode="custom" if neg else "none",
                input_image=str(p),
                count=1,
            )
            self._add_card(card)
            read_ok += 1
        total = read_ok + no_meta
        if total == 0:
            self._say("没有选择图片", 6000)
            return
        if no_meta and read_ok:
            msg = f"已添加 {total} 张卡：{read_ok} 张读回了提示词，{no_meta} 张没提取到内容（已放进任务台并标注，可以手写提示词）"
        elif no_meta:
            msg = f"已添加 {no_meta} 张卡，但都没提取到提示词（图里没有可读的元数据）。卡片已放进任务台并标注，手写提示词后照样能生成"
        else:
            msg = f"已从 {read_ok} 张图读回提示词并添加卡片"
        self._say(msg, 12000)
        self._schedule_save()

    # ============================================================ 模板
    def _consider_template(self) -> None:
        """按当前状态（内置/自定义）重算模板与问题列表。"""
        if self.template_is_builtin:
            self._rebuild_builtin_template()
        else:
            self.template_problems = []
            if self.object_info:
                try:
                    self.template_problems = wf.validate_api(self.template or {}, self.object_info)
                except Exception as e:  # noqa: BLE001
                    self.template_problems = [f"校验出错：{e}"]
            self._update_template_ui()

    def _rebuild_builtin_template(self) -> None:
        self.template = None
        self.template_info = None
        self.template_problems = ["还没连上 ComfyUI（或本机没有可用 Checkpoint）"]
        self.template_label = "内置零 LoRA 文生图"
        if self.object_info and self.choices:
            b = dict(config.DEFAULT_BUILTIN)
            b.update(self.settings.get("builtin") or {})
            ckpts = list(self.choices.get("checkpoints") or [])
            if ckpts:
                ckpt = str(b.get("ckpt") or "")
                if ckpt not in ckpts:
                    ckpt = ckpts[0]
                try:
                    api = wf.build_basic_txt2img(
                        ckpt, "", "",
                        width=int(b.get("width", 1024)), height=int(b.get("height", 1024)),
                        steps=int(b.get("steps", 28)), cfg=float(b.get("cfg", 7.0)),
                        sampler_name=str(b.get("sampler_name") or "dpmpp_2m"),
                        scheduler=str(b.get("scheduler") or "karras"),
                        seed=0, filename_prefix="FrameDeck",
                    )
                    info = wf.analyze(api)
                    probs = wf.validate_api(api, self.object_info)
                    if not info.positive:
                        probs.append("没找到正向提示词节点（CLIPTextEncode 等）")
                    self.template = api
                    self.template_info = info
                    self.template_problems = probs
                except Exception as e:  # noqa: BLE001
                    self.template = None
                    self.template_info = None
                    self.template_problems = [f"生成内置模板失败：{e}"]
            else:
                self.template_problems = ["这台 ComfyUI 的 checkpoints 列表是空的（models/checkpoints 里没有模型）"]
        self._update_template_ui()

    def _update_template_ui(self) -> None:
        if self.template_is_builtin:
            text = "模板 · 内置零 LoRA 文生图"
            at = self.settings.get("auto_tier") or {}
            if at.get("tier"):
                text += f" · {config.TIERS.get(at['tier'], config.TIERS['light'])['label']}"
            if self.template is None:
                text += "（连上 ComfyUI 后自动拼好）"
            elif self.template_problems:
                text += f" · ⚠ {len(self.template_problems)} 处问题"
        else:
            name = self.template_label or Path(self.template_path).name or "自定义工作流"
            text = f"模板 · {name}"
            if self.template_problems:
                text += f" · ⚠ {len(self.template_problems)} 处不匹配"
        self.lbl_template.setText(text)
        tips = []
        if self.template_is_builtin:
            at = self.settings.get("auto_tier") or {}
            if at.get("tier"):
                tips.append(config.auto_tier_hint(at))
            else:
                tips.append("内置模板默认用最轻的「轻量档」（768×768 · 20 步 · CFG 6）；第一次连上 ComfyUI 后会按这台机器的显存 / 内存自动选一档（在 设置 → 内置模板 里能看到）。")
        if self.template_info is not None:
            try:
                tips.append(_summary_text(self.template, self.template_info))
            except Exception:  # noqa: BLE001
                pass
        if self.template_problems:
            tips.append("问题：\n" + "\n".join(self.template_problems[:8]))
        self.lbl_template.setToolTip("\n".join(tips))
        self.btn_view_wf.setEnabled(bool(self.template))
        self.btn_reset_wf.setEnabled(not self.template_is_builtin)
        # 模板（尺寸）变了 → 每张卡「跟随模板」时显示的数字跟着变
        ts = self._card_template_size()
        for w in self.card_widgets.values():
            w.set_template_size(*(ts or (0, 0)))
        self._update_start_btn()

    def _card_template_size(self) -> tuple[int, int] | None:
        info = self.template_info
        w = getattr(info, "width", None) if info is not None else None
        h = getattr(info, "height", None) if info is not None else None
        if w and h:
            return int(w), int(h)
        return None

    def _choose_workflow(self) -> None:
        start = self.template_path and os.path.dirname(self.template_path) or str(config.app_data_dir())
        path, _ = QFileDialog.getOpenFileName(self, "选择 ComfyUI 工作流 JSON（API 版或界面版都行）", start, "JSON 文件 (*.json);;所有文件 (*)")
        if path:
            self._load_workflow_file(path)

    def _load_workflow_file(self, path: str) -> bool:
        try:
            # 注意：要把（连上 ComfyUI 后拿到的）object_info 一起传进去，
            # 界面版（UI）工作流要靠它才能自动转成 API 格式。
            api, note = wf.load_workflow_json_file(path, self.object_info or {})
            info = wf.analyze(api)
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if not self.object_info and "界面版" in msg:
                msg = ("这是界面版（UI）工作流，要先连上 ComfyUI 拿到节点定义才能自动转换。\n"
                       "现在还没连上（标题栏圆点不是绿的）——等连上后再载入一次。\n"
                       "或者：在 ComfyUI 里用 Export (API) 导出的 JSON 可以直接载入。")
            QMessageBox.warning(self, "载入失败", f"这个工作流读不了：\n{msg}")
            return False
        self.template = api
        self.template_info = info
        self.template_is_builtin = False
        self.template_path = str(path)
        self.template_label = Path(path).name
        self.template_problems = wf.validate_api(api, self.object_info) if self.object_info else []
        self._update_template_ui()
        msg = f"已载入工作流：{Path(path).name}"
        if note:
            msg += f"（{note}）"
        if self.template_problems:
            msg += f"；⚠ {len(self.template_problems)} 处和当前 ComfyUI 对不上，详见模板栏悬停提示"
        self._say(msg, 10000)
        self._schedule_save()
        return True

    def _reset_builtin(self) -> None:
        if self._running:
            return
        self.template_is_builtin = True
        self.template_path = ""
        self.template_label = ""
        self._rebuild_builtin_template()
        self._say("已恢复内置零 LoRA 模板")
        self._schedule_save()

    def _view_template(self) -> None:
        if not self.template:
            QMessageBox.information(self, "还没有模板", "先连上 ComfyUI（自动拼好内置模板）或载入一个工作流。")
            return
        parts = [json.dumps(self.template, ensure_ascii=False, indent=2), "", "——— 结构说明 ———"]
        try:
            parts.append(_summary_text(self.template, self.template_info))
        except Exception as e:  # noqa: BLE001
            parts.append(f"（摘要失败：{e}）")
        if self.template_problems:
            parts += ["", "——— 和当前 ComfyUI 对不上的地方 ———", "\n".join(self.template_problems)]
        TextViewDialog("工作流结构 · " + (self.template_label or "模板"), "\n".join(parts), self).exec()

    # ============================================================ AI 助手（写词 / 搭工作流）
    def _ai_ready(self, action: str) -> bool:
        """确认统一 AI 接口可用；没配好就引导去「设置 → AI 接口」。"""
        ai_cfg = ai_core.ai_config(self.settings)
        if ai_core.is_configured(ai_cfg):
            return True
        ans = QMessageBox.question(
            self, "还没有配置 AI 接口",
            f"{action}需要 AI 接口。\n\n现在去「设置 → AI 接口」填 API 地址、Key 和模型吗？\n"
            "（填一次就行：翻译、写提示词、搭工作流共用这一套）",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if ans == QMessageBox.Yes:
            self._open_settings(1)
        return False

    def _builtin_base(self) -> dict:
        """内置模板那套默认参数（给 AI 方案兜底用）。"""
        b = dict(config.DEFAULT_BUILTIN)
        b.update(self.settings.get("builtin") or {})
        ckpts = list(self.choices.get("checkpoints") or [])
        if ckpts and str(b.get("ckpt") or "") not in ckpts:
            b["ckpt"] = ckpts[0]
        return b

    def _on_ai_prompt(self) -> None:
        if self._running:
            return
        if not self._ai_ready("AI 写提示词"):
            return
        ai_cfg = ai_core.ai_config(self.settings)
        dlg = AIPromptDialog(ai_cfg, self, count=max(2, int(self.spin_perline.value()) * 2))
        if dlg.exec() == QDialog.Accepted and dlg.prompts:
            self._switch_input_mode(0)
            self.input_edit.setPlainText("\n".join(dlg.prompts))
            self._say(f"AI 写好了 {len(dlg.prompts)} 条提示词并填进输入框；看一眼，没问题就点「＋ 添加到任务台」。", 10000)

    def _on_ai_workflow(self) -> None:
        if self._running:
            return
        if not self._ai_ready("AI 搭工作流"):
            return
        if not self.object_info:
            QMessageBox.warning(self, "先连上 ComfyUI", "AI 搭工作流要知道这台机器上有哪些模型、LoRA 和采样器。\n请先启动 ComfyUI，等左上角显示「已连接」后再试。")
            return
        ch = self.choices or {}
        if not (ch.get("checkpoints") or ch.get("unets")):
            QMessageBox.information(
                self, "没有可用的主模型",
                "连上 ComfyUI 了，但这台机器上既没有 Checkpoint 也没有 UNET / GGUF 模型可用。\n"
                "（CheckpointLoaderSimple 的 ckpt_name、UnetLoader / UnetLoaderGGUF 的 unet_name 下拉都是空的）\n"
                "装好模型、重启 ComfyUI 后再试；当前可用什么也可以在「模型清单」里看。",
            )
            return
        ai_cfg = ai_core.ai_config(self.settings)
        dlg = AIWorkflowDialog(ai_cfg, self.choices, self._builtin_base(), self)
        if dlg.exec() != QDialog.Accepted or not dlg.api:
            return
        try:
            info = wf.analyze(dlg.api)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "应用失败", f"这套工作流分析不了：\n{e}")
            return
        probs = wf.validate_api(dlg.api, self.object_info or {})
        self.template = dlg.api
        self.template_info = info
        self.template_is_builtin = False
        self.template_path = ""
        self.template_label = "AI 搭建 · " + (dlg.title or "自定义方案")
        self.template_problems = probs
        self._update_template_ui()
        self._schedule_save()
        msg = f"已把 AI 方案「{dlg.title}」应用为当前工作流模板"
        if probs:
            msg += f"；⚠ {len(probs)} 处和当前 ComfyUI 对不上，详见模板栏提示"
        self._say(msg, 10000)

    # ============================================================ 设置 / 启动
    def _on_catalog(self) -> None:
        """「模型清单」：检索这台 ComfyUI 上可用的模型 / LoRA 并列出（LoRA 按模型分类）。"""
        oi = self.object_info if self._conn_ok else None
        if not oi:
            # 可能只是后台还没探到：现场再试一次
            url = self.client_url or str(self.settings.get("comfy_url") or "")
            used = None
            try:
                for cand in ([cc.normalize_url(url)] if url else []) + [cc.DEFAULT_URL] + ["http://127.0.0.1:%d" % p for p in cc.DEFAULT_PORTS if p != 8188]:
                    if cand and cc.ComfyClient(cand).probe(timeout=0.8):
                        used = cand
                        break
            except Exception:  # noqa: BLE001
                used = None
            if used:
                try:
                    oi = cc.ComfyClient(used, timeout=20).object_info()
                    self.client_url = used
                    self.object_info = oi
                    self.choices = wf.extract_choices(oi)
                except Exception as e:  # noqa: BLE001
                    QMessageBox.warning(self, "模型清单", f"连上了 ComfyUI，但读取节点列表失败：\n{e}")
                    return
        if not oi:
            QMessageBox.information(
                self, "还没连上 ComfyUI",
                "模型清单是从 ComfyUI 的节点定义里读出来的，所以要先连上它。\n\n"
                "· 右上角「启动 ComfyUI」或「设置 → 连接与启动」里填好地址；\n"
                "· 连上之后标题栏圆点变绿，再点一次「模型清单」。",
            )
            return
        try:
            cat = catalog_core.build_catalog(oi)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "模型清单", f"整理清单时出错：\n{e}")
            return
        ModelCatalogDialog(cat, self).exec()

    def _open_settings(self, start_tab: int = 0) -> None:
        dlg = SettingsDialog(self.settings, self.choices, self, start_tab=start_tab)
        if dlg.exec() == QDialog.Accepted:
            self.settings = dlg.result_settings()
            try:
                config.save_settings(self.settings)
            except Exception as e:  # noqa: BLE001
                self._say(f"保存设置失败：{e}", 8000)
            self._apply_settings_to_ui()
            if self.template_is_builtin:
                self._rebuild_builtin_template()
            self._wake.set()
            self._say("设置已保存", 4000)

    def _apply_settings_to_ui(self) -> None:
        std = str(self.settings.get("launcher_standard") or "")
        low = str(self.settings.get("launcher_lowvram") or "")
        self.act_std.setEnabled(bool(std))
        self.act_low.setEnabled(bool(low))
        self.btn_launch.setEnabled(bool(std or low))
        tips = []
        tips.append("标准版：" + (std or "（未设置）"))
        tips.append("低显存版：" + (low or "（未设置）"))
        tips.append("在 设置 → 连接与启动 里填启动脚本路径")
        self.btn_launch.setToolTip("\n".join(tips))
        # 统一 AI 接口：三个功能共用，这里只刷新提示文字
        ai_hint = ai_core.config_hint(ai_core.ai_config(self.settings))
        self.btn_ai_prompt.setToolTip(f"说一句话，让 AI 写成英文提示词并填进上面的输入框\n当前：{ai_hint}（在 设置 → AI 接口 里改）")
        self.btn_ai_wf.setToolTip(f"描述需求，AI 按本机可用的模型 / LoRA / 采样器拼出一套工作流\n当前：{ai_hint}（在 设置 → AI 接口 里改）")

    def _launch_comfy(self, which: str) -> None:
        key = "launcher_standard" if which == "std" else "launcher_lowvram"
        path = str(self.settings.get(key) or "")
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "没设置启动脚本", "请先在 设置 → 连接与启动 里填好 ComfyUI 的启动脚本路径（.bat / .exe）。")
            return
        try:
            subprocess.Popen(["cmd", "/c", "start", "", path], cwd=os.path.dirname(path) or None,
                             creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "启动失败", f"没能启动：{e}")
            return
        self._say(f"已启动 ComfyUI（{'标准版' if which == 'std' else '低显存版'}），等它就绪后这里会自动连上…", 9000)
        self._wake.set()

    # ============================================================ 连接线程
    def _conn_loop(self) -> None:
        last_state = None
        last_oi_url = None
        cycles = 0
        while not self._stop_conn.is_set():
            self._wake.wait(timeout=2.5)
            self._wake.clear()
            if self._stop_conn.is_set():
                break
            try:
                used = None
                stats = None
                cfg_url = cc.normalize_url(str(self.settings.get("comfy_url") or ""))
                if cfg_url:
                    stats = cc.ComfyClient(cfg_url).probe(timeout=0.8)
                    if stats:
                        used = cfg_url
                if not used:
                    for p in cc.DEFAULT_PORTS:
                        cand = f"http://127.0.0.1:{p}"
                        st = cc.ComfyClient(cand).probe(timeout=0.3)
                        if st:
                            used, stats = cand, st
                            break
                if not used and cycles % 4 == 0:
                    try:
                        extra = cc.guess_ports_from_processes() or []
                    except Exception:  # noqa: BLE001
                        extra = []
                    for p in extra:
                        cand = f"http://127.0.0.1:{p}"
                        if p in cc.DEFAULT_PORTS:
                            continue
                        st = cc.ComfyClient(cand).probe(timeout=0.5)
                        if st:
                            used, stats = cand, st
                            break
                cycles += 1
                if used and stats:
                    info = cc.describe_stats(stats)
                    key = (used, info.get("version"), info.get("vram"), info.get("mode"))
                    if key != last_state:
                        last_state = key
                        self.bridge.sig.emit("conn", {"ok": True, "url": used, "info": info})
                    if last_oi_url != used:
                        try:
                            oi = cc.ComfyClient(used).object_info()
                            last_oi_url = used
                            self.bridge.sig.emit("object_info", {"url": used, "object_info": oi})
                        except Exception as e:  # noqa: BLE001
                            self.bridge.sig.emit("log", f"读取节点列表失败：{e}")
                else:
                    last_oi_url = None
                    if last_state is not None:
                        last_state = None
                        self.bridge.sig.emit("conn", {"ok": False})
            except Exception as e:  # noqa: BLE001
                self.bridge.sig.emit("log", f"连接探测出错：{e}")
                self._stop_conn.wait(1.5)

    # ============================================================ 事件分发（主线程）
    def _on_event(self, kind: str, payload) -> None:
        try:
            if kind == "conn":
                if payload.get("ok"):
                    self._conn_ok = True
                    self.client_url = payload.get("url")
                    info = payload.get("info") or {}
                    self.lbl_conn.setText("已连接 · " + cc.describe_line(info))
                    self.lbl_conn.setToolTip(payload.get("url") or "")
                    self.dot.setProperty("ok", "1")
                    # 新机器 / 新显卡：按它的显存、内存把内置模板自动调到合适的一档
                    self._maybe_auto_tier(info)
                else:
                    self._conn_ok = False
                    self.client_url = None
                    self.lbl_conn.setText("没探测到 ComfyUI —— 启动它，或在「设置」里填地址")
                    self.dot.setProperty("ok", "0")
                    if self.template_is_builtin:
                        self._rebuild_builtin_template()
                repolish(self.dot)
                self._update_start_btn()
            elif kind == "object_info":
                if self._conn_ok and payload.get("url") == self.client_url:
                    self.object_info = payload.get("object_info") or {}
                    try:
                        self.choices = wf.extract_choices(self.object_info)
                    except Exception:  # noqa: BLE001
                        self.choices = {"checkpoints": [], "unets": [], "unet_loaders": {}, "loras": [], "samplers": [],
                                        "schedulers": [], "clip_models": [], "clip_types": [], "vaes": []}
                    self._consider_template()
            elif kind == "card":
                w = self.card_widgets.get(str(payload))
                if w is not None:
                    w.refresh()
                c = self._card_by_id(str(payload))
                if c is not None and c.status == STATUS_RUNNING and self._ws_step:
                    # 换到下一张卡了：上一张的采样步数不再适用
                    owner = (self._pid_map.get(str(self._ws_step.get("prompt_id") or "")) or {}).get("card_id")
                    if owner and owner != c.id:
                        self._ws_step = None
                self._update_summary()
                self._update_start_btn()
                self._update_progress_page()
            elif kind == "image":
                if isinstance(payload, dict) and payload.get("path"):
                    self._add_output(payload)
                self._update_progress_page()
            elif kind == "job":
                if isinstance(payload, dict) and payload.get("pid"):
                    self._pid_map[str(payload["pid"])] = payload
                self._update_progress_page(refresh_list=False)
            elif kind == "phase":
                self._phase = str(payload or "")
                self._update_progress_page()
            elif kind == "ws_progress":
                if isinstance(payload, dict):
                    self._on_ws_progress(payload)
            elif kind == "ws_state":
                self._ws_state = str(payload or "")
            elif kind == "batch":
                self._on_batch_done(payload or {})
            elif kind == "log":
                self._say(str(payload), 8000)
        except Exception as e:  # noqa: BLE001
            self._say(f"界面处理事件出错：{e}", 8000)

    # ============================================================ 生成流程
    def _card_by_id(self, cid: str):
        for c in self.cards:
            if c.id == cid:
                return c
        return None

    def _maybe_auto_tier(self, info: dict) -> None:
        """第一次在这台机器上连上 ComfyUI：按显存 / 内存把内置模板自动调到合适的一档，并记住。

        同一台机器（指纹 = 显卡名|显存|内存）只自动调一次；之后用户在「设置 → 内置模板」里改过的值永远优先。
        """
        fp = str(info.get("fingerprint") or "")
        if not fp:
            return
        at = self.settings.get("auto_tier") or {}
        if str(at.get("key") or "") == fp:
            return
        tier = config.suggest_tier(info.get("vram_total"), info.get("ram_total"))
        vals = config.tier_values(tier)
        b = dict(self.settings.get("builtin") or {})
        b.update(vals)
        self.settings["builtin"] = b
        self.settings["auto_tier"] = {
            "key": fp,
            "tier": tier,
            "device": str(info.get("device") or ""),
            "vram_total": int(info.get("vram_total") or 0),
            "ram_total": int(info.get("ram_total") or 0),
        }
        try:
            config.save_settings(self.settings)
        except Exception:  # noqa: BLE001
            pass
        if self.template_is_builtin:
            self._rebuild_builtin_template()
        self._update_template_ui()
        self._say(f"{config.auto_tier_hint(self.settings['auto_tier'])}（可在 设置 → 内置模板 里改）", 12000)

    def _update_start_btn(self) -> None:
        n = sum(int(c.count) for c in self.cards)
        self.btn_start.setText(f"开始生成（{n} 张）" if self.cards else "开始生成")
        why = ""
        if not self._conn_ok or not self.client_url:
            why = "还没连上 ComfyUI"
        elif self.template is None or self.template_info is None:
            why = "还没有可用模板（连上 ComfyUI 会自动拼内置模板，或载入自己的工作流）"
        elif self.template_problems:
            why = "模板和当前 ComfyUI 对不上，详见模板栏提示"
        elif not self.cards:
            why = "任务台是空的，先添加卡片"
        elif n <= 0:
            why = "张数不对"
        can = (not self._running) and not why
        self.btn_start.setEnabled(can)
        self.btn_start.setToolTip(why if why else "把任务台里的卡全部提交给 ComfyUI")

    def _set_running_ui(self, running: bool) -> None:
        self._running = running
        for w in self.card_widgets.values():
            w.set_editable(not running)
        self.btn_start.setVisible(not running)
        self.btn_stop.setVisible(running)
        self.btn_stop.setEnabled(True)
        self.btn_stop.setText("■ 停止")
        for w in (self.neg_global, self.spin_perline, self.btn_add, self.btn_clear_input, self.btn_mode_txt, self.btn_mode_img,
                  self.btn_clear_cards, self.btn_load_wf, self.btn_reset_wf, self.btn_builtin_wf, self.btn_settings, self.btn_launch,
                  self.input_edit, self.btn_ai_prompt, self.btn_ai_wf, self.btn_import_table):
            w.setEnabled(not running)
        self.drop.setEnabled(not running)
        self._update_start_btn()
        self._update_summary()

    def _ensure_output_dir_choice(self) -> bool:
        """点「开始生成」时的输出目录提醒。

        没在「设置 → 输出」里填过自己的目录时弹窗说明：默认会存到程序目录下的
        FrameDeck_Data\\results（绿色版，不写 C 盘），和 ComfyUI 自己的 output 目录不是同一个地方。
        返回 True = 这次直接生成；False = 先不生成，等用户去填。
        """
        if str(self.settings.get("output_dir") or "").strip():
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle("还没设置自己的输出目录")
        box.setText("你还没有选择自己的输出目录。")
        box.setInformativeText(
            "不设置的话，图片会默认保存在程序目录下的这个位置：\n"
            + str(config.results_root())
            + "\n\n它和 ComfyUI 自己的 output 目录不是同一个地方。"
            "生成后可以点右下角「打开输出目录」找到图片。\n\n"
            "要先返回「设置 → 输出」填一个目录，还是这次就直接生成？"
        )
        b_fill = box.addButton("返回填写", QMessageBox.AcceptRole)
        b_go = box.addButton("继续生成", QMessageBox.RejectRole)
        box.setDefaultButton(b_fill)
        box.exec()
        if box.clickedButton() is b_go:
            return True
        # 选了「返回填写」（或直接关掉弹窗）：去设置里填；填好并保存了就接着生成，没填就停下
        self._open_settings(3)
        return bool(str(self.settings.get("output_dir") or "").strip())

    def _on_start(self) -> None:
        if self._running:
            return
        if not self._conn_ok or not self.client_url:
            QMessageBox.warning(self, "还没连上 ComfyUI", "先启动 ComfyUI；连上之后这里会自动变亮，再点开始。\n（也可以在「设置」里手动填地址）")
            return
        if not self.cards:
            return
        if self.template_is_builtin:
            self._rebuild_builtin_template()
        if not self.template or not self.template_info:
            QMessageBox.warning(self, "还不能生成", "还没有可用的工作流模板。\n" + "\n".join(self.template_problems[:4]))
            return
        probs = wf.validate_api(self.template, self.object_info or {})
        if probs:
            QMessageBox.warning(self, "工作流和当前 ComfyUI 对不上", "先处理这些问题：\n" + "\n".join(probs[:8]))
            return
        if not self.template_info.positive:
            QMessageBox.warning(self, "模板缺正向提示词节点", "这个工作流里没找到能吃正向提示词的节点，换一个工作流试试。")
            return
        # 空提示词的卡跳过并标失败
        for c in self.cards:
            if not (c.prompt or "").strip():
                c.reset_runtime()
                c.status = STATUS_FAILED
                c.error = "提示词为空，已跳过"
                c.message = c.error
        to_run = [c for c in self.cards if (c.prompt or "").strip()]
        for c in to_run:
            c.reset_runtime()
        for c in self.cards:
            w = self.card_widgets.get(c.id)
            if w is not None:
                w.refresh()
        if not to_run:
            QMessageBox.warning(self, "没有可生成的", "任务台里的卡片提示词都是空的，先写点东西。")
            return

        # 没设过自己的输出目录时先提醒一次：默认会存到程序目录下的 FrameDeck_Data\results，和 ComfyUI 的 output 不是同一个地方
        if not self._ensure_output_dir_choice():
            return

        # 新一轮：清空本轮的轨迹与预览
        self.outputs = []
        self.cur_index = -1
        self.ab_a = None
        self.ab_b = None
        self.traj_list.blockSignals(True)
        self.traj_list.clear()
        self.traj_list.blockSignals(False)
        self._refresh_ab_combos()
        self._render_preview()
        self.lbl_img_info.setText("生成中…")
        self.lbl_out_count.setText("0 张")

        # 进度页的初始状态
        self._phase = "submitting"
        self._pid_map = {}
        self._ws_step = None
        self._ws_state = ""
        self._ws_id = uuid.uuid4().hex
        self._stop_progress_watcher()
        self._batch_t0 = time.time()
        self._set_running_ui(True)
        client = cc.ComfyClient(self.client_url)
        client.client_id = self._ws_id          # 让 ComfyUI 把「这一批」的 /ws 进度推给我们
        self.engine = BatchEngine(client)
        out_dir = str(self.settings.get("output_dir") or "")
        self.engine.start(
            to_run, self.template, self.template_info, self.settings,
            self.neg_global.toPlainText(), out_dir,
            lambda kind, payload: self.bridge.sig.emit(kind, payload),
        )
        self._start_progress_watcher()
        self._pg_timer.start()
        self._update_progress_page()
        self._say("已开始：逐张提交给 ComfyUI，结果会实时出现在右侧")
        self._update_summary()

    def _on_stop(self) -> None:
        if self.engine is not None and self._running:
            self.btn_stop.setEnabled(False)
            self.btn_stop.setText("正在停止…")
            self._say("正在停止：取消排队的任务并中断当前这张…")
            self.engine.stop()

    def _update_summary(self) -> None:
        total = sum(int(c.count) for c in self.cards)
        queued = sum(int(c.count) for c in self.cards if c.status in ("pending", "translating"))
        running = sum(max(0, c.total_jobs - c.done_jobs) for c in self.cards if c.status in ("queued", "running"))
        done = sum(len(c.outputs) for c in self.cards)
        failed = sum(1 for c in self.cards if c.status == STATUS_FAILED)
        canceled = sum(1 for c in self.cards if c.status == "canceled")
        if self._running:
            if self._batch_t0:
                el = int(max(0, time.time() - self._batch_t0))
            else:
                el = 0
            parts = [f"共 {total} 张", f"排队 {queued}", f"生成中 {running}", f"完成 {done}", f"失败卡 {failed}"]
            if canceled:
                parts.append(f"取消 {canceled}")
            parts.append(f"· 已用 {el}s")
            self.lbl_summary.setText("  ".join(parts))
        elif done or failed or canceled:
            self.lbl_summary.setText(f"上一批：共 {total} 张 · 完成 {done} · 失败卡 {failed}" + (f" · 取消 {canceled}" if canceled else ""))
        else:
            self.lbl_summary.setText("还没有开始" if not self.cards else f"准备就绪：共 {total} 张，点「开始生成」")

    def _on_batch_done(self, payload: dict) -> None:
        self._running = False
        self._phase = "done"
        self._pg_timer.stop()
        self._stop_progress_watcher()
        self._ws_step = None
        self._set_running_ui(False)
        dt = time.time() - self._batch_t0 if self._batch_t0 else 0.0
        total = payload.get("total", 0)
        done = payload.get("done", 0)
        failed = payload.get("failed", 0)
        canceled = payload.get("canceled", 0)
        self._say(f"本批结束：共 {total} 张，完成 {done}，失败 {failed}，取消 {canceled} · 用时 {dt:.0f}s", 15000)
        self._update_summary()
        self._update_progress_page()
        self._schedule_save()

    # ============================================================ 输出 / 预览
    def _add_output(self, entry: dict) -> None:
        self.outputs.append(entry)
        idx = len(self.outputs) - 1
        label = self._output_label(idx)
        self.traj_list.blockSignals(True)
        item = QListWidgetItem(label)
        item.setData(Qt.UserRole, idx)
        self.traj_list.addItem(item)
        self.traj_list.blockSignals(False)
        self.lbl_out_count.setText(f"{len(self.outputs)} 张")
        self.cur_index = idx
        if self.ab_a is None:
            self.ab_a = 0
        if self.ab_b is None or idx > 0:
            self.ab_b = idx if idx > 0 else (1 if len(self.outputs) > 1 else 0)
        self._refresh_ab_combos()
        self._sync_traj_selection()
        self._render_preview()

    def _output_label(self, i: int) -> str:
        e = self.outputs[i]
        return (f"卡{e.get('no', 0):02d} · 张{int(e.get('idx', 0)) + 1:02d} · seed {e.get('seed', '')}"
                f" · {Path(str(e.get('path', ''))).name}")

    def _refresh_ab_combos(self) -> None:
        self._ab_loading = True
        try:
            for combo, cur in ((self.cmb_a, self.ab_a), (self.cmb_b, self.ab_b)):
                combo.clear()
                for i in range(len(self.outputs)):
                    combo.addItem(f"{i + 1:02d} · {self._output_label(i)}")
                if cur is not None and 0 <= cur < len(self.outputs):
                    combo.setCurrentIndex(cur)
                elif len(self.outputs):
                    combo.setCurrentIndex(0)
        finally:
            self._ab_loading = False

    def _sync_traj_selection(self) -> None:
        if 0 <= self.cur_index < self.traj_list.count():
            self.traj_list.blockSignals(True)
            self.traj_list.setCurrentRow(self.cur_index)
            self.traj_list.blockSignals(False)

    def _on_traj_changed(self, current: QListWidgetItem | None, _prev) -> None:
        if current is None:
            return
        idx = current.data(Qt.UserRole)
        if not isinstance(idx, int) or not (0 <= idx < len(self.outputs)):
            return
        if self.ab_check.isChecked():
            self.ab_a = idx
            self._refresh_ab_combos()
            self._render_compare()
        else:
            self.cur_index = idx
            self._render_preview()

    def _step_output(self, delta: int) -> None:
        n = len(self.outputs)
        if n == 0:
            return
        self.cur_index = (self.cur_index + delta) % n
        self._sync_traj_selection()
        self._render_preview()

    def _on_ab_toggled(self, checked: bool) -> None:
        self.preview_stack.setCurrentIndex(1 if checked else 0)
        self.nav_wrap.setVisible(not checked)
        if checked:
            if len(self.outputs):
                if self.ab_a is None:
                    self.ab_a = max(0, self.cur_index)
                if self.ab_b is None:
                    self.ab_b = (self.ab_a + 1) % len(self.outputs) if len(self.outputs) > 1 else self.ab_a
            self._refresh_ab_combos()
            self._render_compare()
        else:
            self._render_preview()

    def _on_ab_combo_a(self, i: int) -> None:
        if self._ab_loading:
            return
        self.ab_a = i if i >= 0 else None
        self._render_compare()

    def _on_ab_combo_b(self, i: int) -> None:
        if self._ab_loading:
            return
        self.ab_b = i if i >= 0 else None
        self._render_compare()

    def _render_compare(self) -> None:
        for img, idx, ph in ((self.cmp_a, self.ab_a, "A 位：还没有图"), (self.cmp_b, self.ab_b, "B 位：还没有图")):
            if idx is not None and 0 <= idx < len(self.outputs):
                img.set_image(self.outputs[idx]["path"])
            else:
                img.clear_image(ph)

    def _render_preview(self) -> None:
        n = len(self.outputs)
        if self.ab_check.isChecked():
            self._render_compare()
            return
        if n == 0 or self.cur_index < 0 or self.cur_index >= n:
            self.preview_single.clear_image(PREVIEW_PLACEHOLDER)
            self.lbl_img_info.setText("还没有图")
            self.btn_prev.setEnabled(False)
            self.btn_next.setEnabled(False)
            self.btn_open_file.setEnabled(False)
            self.btn_open_folder.setEnabled(False)
            return
        e = self.outputs[self.cur_index]
        self.preview_single.set_image(e["path"])
        self.lbl_img_info.setText(f"{self.cur_index + 1} / {n} · 卡{e.get('no', 0):02d} 张{int(e.get('idx', 0)) + 1:02d} · seed {e.get('seed', '')}")
        self.lbl_img_info.setToolTip(str(e.get("path", "")))
        self.btn_prev.setEnabled(n > 1)
        self.btn_next.setEnabled(n > 1)
        self.btn_open_file.setEnabled(True)
        self.btn_open_folder.setEnabled(True)

    def _preview_path(self, path: str) -> None:
        for i, e in enumerate(self.outputs):
            if str(e.get("path")) == str(path):
                self.cur_index = i
                if self.ab_check.isChecked():
                    self.ab_check.setChecked(False)
                self._sync_traj_selection()
                self._render_preview()
                return
        # 不在本轮轨迹里：直接单独显示
        self.preview_single.set_image(path)
        self.lbl_img_info.setText(Path(path).name)

    def _current_path(self) -> str:
        if 0 <= self.cur_index < len(self.outputs):
            return str(self.outputs[self.cur_index]["path"])
        return ""

    def _open_current_file(self) -> None:
        p = self._current_path()
        if p and os.path.exists(p):
            QDesktopServices.openUrl(QUrl.fromLocalFile(p))
        else:
            self._say("还没有可以打开的图")

    def _open_current_folder(self) -> None:
        p = self._current_path()
        if p and os.path.exists(p):
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(p)))
        else:
            self._say("还没有可以打开的图")

    def _open_output_dir(self) -> None:
        d = str(self.settings.get("output_dir") or "") or str(config.results_root())
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:  # noqa: BLE001
            pass
        if os.path.isdir(d):
            QDesktopServices.openUrl(QUrl.fromLocalFile(d))
        else:
            self._say(f"输出目录打不开：{d}")

    # ============================================================ 关闭
    def _spawn_window(self, slot: int) -> bool:
        """起一个新的 FrameDeck 进程当副窗口（打包后是 FrameDeck.exe --slot N；源码运行是 python main.py --slot N）。"""
        import sys

        from PySide6.QtCore import QProcess

        if getattr(sys, "frozen", False):
            program, args = sys.executable, ["--slot", str(int(slot))]
        else:
            program = sys.executable
            args = [str(Path(__file__).resolve().parents[2] / "main.py"), "--slot", str(int(slot))]
        try:
            res = QProcess.startDetached(program, args)
            ok = res[0] if isinstance(res, (tuple, list)) else bool(res)
            return bool(ok)
        except Exception:  # noqa: BLE001
            return False

    def _on_new_window(self) -> None:
        from .. import slots

        n = slots.find_free_slot(2)
        if n is None:
            QMessageBox.information(
                self, "窗口已经开满了",
                f"最多同时开 {slots.MAX_SLOT} 个窗口（1 个主窗口 + {slots.MAX_SLOT - 1} 个副窗口）。\n先关掉一个再开。",
            )
            return
        if self._spawn_window(n):
            self._say(
                f"已打开副窗口 {n}：设置沿用主窗口的，任务台和模板是空的——在里面载入另一条工作流再点开始。\n"
                "两个窗口都往同一个 ComfyUI 提交：先点的整批先跑，另一批排队等着。",
                14000,
            )
        else:
            QMessageBox.warning(
                self, "新窗口没开起来",
                "系统没能启动第二个 FrameDeck 进程。\n可以手动再双击一次 FrameDeck.exe：主窗口还开着的话，它会自动变成副窗口。",
            )

    def closeEvent(self, event):  # noqa: N802
        try:
            self._pg_timer.stop()
            self._stop_progress_watcher()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._save_timer.stop()
            self._save_drafts()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self.engine is not None and self._running:
                self.engine.stop()
        except Exception:  # noqa: BLE001
            pass
        self._stop_conn.set()
        self._wake.set()
        super().closeEvent(event)
