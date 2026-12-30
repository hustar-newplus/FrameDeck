"""AI 助手对话框：AI 写提示词 / AI 搭工作流。

两个对话框都用设置里那套统一的 AI 接口（settings["ai"]），不单独存 Key。
网络请求放在 QThread 里，界面不卡。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from .. import ai as ai_core
from .. import workflow as wf


class _AIWorker(QThread):
    """在后台线程里跑一个耗时函数，结果/错误用信号发回主线程。"""

    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:  # noqa: D401
        try:
            res = self._fn()
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e) or type(e).__name__)
            return
        self.succeeded.emit(res)


def _status_style(ok) -> str:
    if ok is True:
        return "color:#4ade9f;"
    if ok is False:
        return "color:#fda4af;"
    return ""


class AIPromptDialog(QDialog):
    """一句话需求 → 若干条英文正向提示词（每行一条）。"""

    def __init__(self, ai: dict, parent=None, count: int = 4):
        super().__init__(parent)
        self.setWindowTitle("✨ AI 写提示词")
        self.resize(720, 580)
        self._ai = dict(ai)
        self._worker: _AIWorker | None = None
        self._busy = False
        self.prompts: list[str] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 14)
        lay.setSpacing(8)

        head = QLabel("说一句你想画什么，AI 写成英文提示词")
        head.setObjectName("h2")
        lay.addWidget(head)
        tip = QLabel(
            f"用的是设置 → AI 接口 里那套配置（{self._ai.get('model') or '未填模型'}）。"
            "生成结果是逗号分隔的英文 tag / 短语；每行算一条，加到任务台后一行就是一张卡。"
        )
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        lay.addWidget(tip)

        self.ed_idea = QPlainTextEdit()
        self.ed_idea.setPlaceholderText("比如：雨夜霓虹街角的一只橘猫，倒影，电影感")
        self.ed_idea.setFixedHeight(88)
        lay.addWidget(self.ed_idea)

        row = QHBoxLayout()
        lp = QLabel("生成条数")
        lp.setObjectName("muted")
        self.spin_n = QSpinBox()
        self.spin_n.setRange(1, 12)
        self.spin_n.setValue(max(1, min(12, int(count or 4))))
        self.spin_n.setFixedWidth(56)
        self.ed_extra = QLineEdit()
        self.ed_extra.setPlaceholderText("可选：补充要求，比如 胶片感 / 水彩 / 赛博朋克")
        row.addWidget(lp)
        row.addWidget(self.spin_n)
        row.addWidget(self.ed_extra, 1)
        lay.addLayout(row)

        row2 = QHBoxLayout()
        self.btn_gen = QPushButton("✨ 生成提示词")
        self.btn_gen.setObjectName("primary")
        self.btn_gen.setMinimumHeight(34)
        self.btn_gen.clicked.connect(self._generate)
        self.lab_status = QLabel("")
        self.lab_status.setObjectName("muted")
        self.lab_status.setWordWrap(True)
        row2.addWidget(self.btn_gen)
        row2.addWidget(self.lab_status, 1)
        lay.addLayout(row2)

        self.ed_result = QPlainTextEdit()
        self.ed_result.setPlaceholderText("生成结果会出现在这里，每行一条英文提示词；可以直接手动改")
        self.ed_result.textChanged.connect(self._refresh_use)
        lay.addWidget(self.ed_result, 1)

        row3 = QHBoxLayout()
        hint = QLabel("不满意就再生成一次；也可以换个说法 / 调高温度。")
        hint.setObjectName("faint")
        row3.addWidget(hint, 1)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setObjectName("ghost")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_use = QPushButton("填入输入框")
        self.btn_use.setObjectName("primary")
        self.btn_use.setEnabled(False)
        self.btn_use.clicked.connect(self._use)
        row3.addWidget(self.btn_cancel)
        row3.addWidget(self.btn_use)
        lay.addLayout(row3)

    # ------------------------------------------------------------------ utils
    def _set_status(self, text: str, ok=None) -> None:
        self.lab_status.setText(text)
        self.lab_status.setStyleSheet(_status_style(ok))

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.btn_gen.setEnabled(not busy)
        self.ed_idea.setEnabled(not busy)
        self.ed_extra.setEnabled(not busy)
        self.spin_n.setEnabled(not busy)
        self.btn_gen.setText("AI 正在写…" if busy else "✨ 生成提示词")
        self._refresh_use()

    def _refresh_use(self) -> None:
        self.btn_use.setEnabled((not self._busy) and bool(self.ed_result.toPlainText().strip()))

    # ------------------------------------------------------------------ 动作
    def _generate(self) -> None:
        if self._busy:
            return
        idea = self.ed_idea.toPlainText().strip()
        if not idea:
            self._set_status("先写一句你想画什么，比如：雨夜霓虹街角的一只橘猫", False)
            self.ed_idea.setFocus()
            return
        if not ai_core.is_configured(self._ai):
            self._set_status("AI 接口还没配好：请到 设置 → AI 接口 填好地址、Key 和模型。", False)
            return
        n = int(self.spin_n.value())
        extra = self.ed_extra.text().strip()
        self._set_busy(True)
        self._set_status("AI 正在写提示词…（思考型模型可能要等十几秒）")
        w = _AIWorker(lambda: ai_core.make_prompts(self._ai, idea, n, extra), self)
        w.succeeded.connect(self._on_ok)
        w.failed.connect(self._on_fail)
        self._worker = w
        w.start()

    def _on_ok(self, res) -> None:
        self._set_busy(False)
        lines = [str(x) for x in (res or [])]
        self.ed_result.setPlainText("\n".join(lines))
        self._set_status(f"✓ 写好了 {len(lines)} 条。可以随手改一改，满意就点右下角「填入输入框」。", True)

    def _on_fail(self, msg: str) -> None:
        self._set_busy(False)
        self._set_status("✗ " + msg, False)

    def _use(self) -> None:
        lines = [" ".join(x.split()) for x in self.ed_result.toPlainText().splitlines() if x.strip()]
        if not lines:
            return
        self.prompts = lines[:300]
        self.accept()

    def reject(self) -> None:  # noqa: D401
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(3000)
        super().reject()


class AIWorkflowDialog(QDialog):
    """描述需求 → AI 从本机可用选项里出方案 → 拼成可提交的 API 工作流。"""

    def __init__(self, ai: dict, choices: dict, base: dict | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("✨ AI 搭工作流")
        self.resize(760, 640)
        self._ai = dict(ai)
        self._choices = dict(choices or {})
        self._base = dict(base or {})
        self._worker: _AIWorker | None = None
        self._busy = False
        self.api: dict | None = None
        self.plan: dict | None = None
        self.title: str = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 14)
        lay.setSpacing(8)

        head = QLabel("描述你要的工作流，AI 从这台机器实际可用的模型里挑，拼成能直接出图的模板")
        head.setObjectName("h2")
        lay.addWidget(head)
        tip = QLabel(
            "拼出来的是 API 工作流：主模型可以是 Checkpoint，也可以是 UNET / GGUF（自动配好 CLIPLoader 文本编码器与 VAELoader）→（可选）LoRA 链 →（可选）潜空间放大 + 二次采样高清修复。"
            "AI 只会从下面这些本机已有的选项里挑，编造不存在的模型 / LoRA 会被忽略。"
        )
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        lay.addWidget(tip)

        ch = self._choices
        avail = QLabel(
            f"本机可用：Checkpoint {len(ch.get('checkpoints') or [])} 个 · UNET/GGUF {len(ch.get('unets') or [])} 个 · "
            f"LoRA {len(ch.get('loras') or [])} 个 · 文本编码器 {len(ch.get('clip_models') or [])} 个 · VAE {len(ch.get('vaes') or [])} 个 · "
            f"采样器 {len(ch.get('samplers') or [])} 个 · 调度器 {len(ch.get('schedulers') or [])} 个"
        )
        avail.setObjectName("faint")
        avail.setWordWrap(True)
        lay.addWidget(avail)

        self.ed_idea = QPlainTextEdit()
        self.ed_idea.setPlaceholderText(
            "例：写实人像，竖构图，加细节 LoRA（强度 0.6），再做 1.5 倍高清修复，步数 30\n"
            "例：赛博朋克城市夜景，宽银幕，不用 LoRA，高对比，霓虹灯光"
        )
        self.ed_idea.setFixedHeight(96)
        lay.addWidget(self.ed_idea)

        row2 = QHBoxLayout()
        self.btn_gen = QPushButton("✨ 生成方案")
        self.btn_gen.setObjectName("primary")
        self.btn_gen.setMinimumHeight(34)
        self.btn_gen.clicked.connect(self._generate)
        self.lab_status = QLabel("")
        self.lab_status.setObjectName("muted")
        self.lab_status.setWordWrap(True)
        row2.addWidget(self.btn_gen)
        row2.addWidget(self.lab_status, 1)
        lay.addLayout(row2)

        self.ed_result = QPlainTextEdit()
        self.ed_result.setReadOnly(True)
        self.ed_result.setPlaceholderText("AI 给的方案和拼出来的工作流结构会显示在这里……")
        lay.addWidget(self.ed_result, 1)

        row3 = QHBoxLayout()
        hint = QLabel("应用后会替换当前模板；想换回来自动拼的简单模板，点模板栏的「恢复内置」。")
        hint.setObjectName("faint")
        hint.setWordWrap(True)
        row3.addWidget(hint, 1)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setObjectName("ghost")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_apply = QPushButton("应用为工作流模板")
        self.btn_apply.setObjectName("primary")
        self.btn_apply.setEnabled(False)
        self.btn_apply.clicked.connect(self._apply)
        row3.addWidget(self.btn_cancel)
        row3.addWidget(self.btn_apply)
        lay.addLayout(row3)

    # ------------------------------------------------------------------ utils
    def _set_status(self, text: str, ok=None) -> None:
        self.lab_status.setText(text)
        self.lab_status.setStyleSheet(_status_style(ok))

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.btn_gen.setEnabled(not busy)
        self.ed_idea.setEnabled(not busy)
        self.btn_gen.setText("AI 正在设计方案…" if busy else "✨ 生成方案")
        if busy:
            self.btn_apply.setEnabled(False)
        else:
            self.btn_apply.setEnabled(self.api is not None)

    # ------------------------------------------------------------------ 动作
    def _generate(self) -> None:
        if self._busy:
            return
        idea = self.ed_idea.toPlainText().strip()
        if not idea:
            self._set_status("先写一句你想要什么样的工作流。", False)
            self.ed_idea.setFocus()
            return
        if not ai_core.is_configured(self._ai):
            self._set_status("AI 接口还没配好：请到 设置 → AI 接口 填好地址、Key 和模型。", False)
            return
        ch = self._choices or {}
        if not (ch.get("checkpoints") or ch.get("unets")):
            self._set_status("本机既没有 Checkpoint 也没有 UNET / GGUF 模型，搭不了工作流。", False)
            return
        if not ch.get("checkpoints") and not (ch.get("clip_models") and ch.get("clip_types") and ch.get("vaes")):
            self._set_status("本机只有 UNET / GGUF 模型，但缺少配套的文本编码器（CLIPLoader）/ type / VAE，搭不了 UNET 工作流。", False)
            return
        self.api = None
        self.plan = None
        self._set_busy(True)
        self._set_status("AI 正在设计方案…（思考型模型可能要等半分钟）")
        w = _AIWorker(lambda: ai_core.plan_workflow(self._ai, idea, self._choices, self._base), self)
        w.succeeded.connect(self._on_ok)
        w.failed.connect(self._on_fail)
        self._worker = w
        w.start()

    def _on_ok(self, res) -> None:
        try:
            api, plan, title = res
        except Exception:  # noqa: BLE001
            self._set_busy(False)
            self._set_status("✗ AI 返回的结果格式不对，再试一次。", False)
            return
        self.api, self.plan, self.title = api, plan, title
        parts = [wf.plan_text(plan), "", "—— 生成的工作流 ——"]
        for nid, node in api.items():
            title_n = str((node.get("_meta") or {}).get("title") or "")
            parts.append(f"#{nid}  {node.get('class_type')}" + (f"  ·  {title_n}" if title_n else ""))
        self.ed_result.setPlainText("\n".join(parts))
        self._set_busy(False)
        self._set_status("✓ 方案已生成并拼成工作流。看一眼，没问题就点右下角「应用为工作流模板」。", True)

    def _on_fail(self, msg: str) -> None:
        self._set_busy(False)
        self._set_status("✗ " + msg, False)

    def _apply(self) -> None:
        if self.api:
            self.accept()

    def reject(self) -> None:  # noqa: D401
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(3000)
        super().reject()
