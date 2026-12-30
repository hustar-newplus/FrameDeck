"""设置对话框 + 只读文本查看框。"""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import comfy_client as cc
from .. import ai as ai_core
from .. import config
from ..translate import Translator

CUSTOM_MODES = [
    ("none", "不使用"),
    ("openai", "OpenAI 兼容接口（DeepSeek 等）"),
    ("deepl", "DeepL"),
    ("libre", "LibreTranslate（自建/公共实例）"),
]


class TextViewDialog(QDialog):
    """只读查看一段文本（模板 JSON / 结构说明）。"""

    def __init__(self, title: str, text: str, parent=None, size=(780, 560)):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(*size)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        edit = QPlainTextEdit()
        edit.setReadOnly(True)
        edit.setPlainText(text)
        f = QFont("Consolas", 10)
        edit.setFont(f)
        lay.addWidget(edit, 1)
        box = QDialogButtonBox(QDialogButtonBox.Close)
        box.button(QDialogButtonBox.Close).setText("关闭")
        box.rejected.connect(self.reject)
        lay.addWidget(box)


class TranslateDialog(QDialog):
    """「翻译成中文」的结果弹窗：只读的中文译文框 + 英文原文 + 说明。

    只在用户点卡片的「翻译成中文」按钮后出现；译文只用于核对，不会改动卡片、不会提交给 ComfyUI。
    zh 为空时表示没有可用译文（例如只开了离线词典而这段提示词大多不在词典里），
    这时会如实说明原因和怎么开启更强的翻译引擎，而不是把英文原文冒充成中文。
    """

    def __init__(self, prompt: str, zh: str, info: dict | None = None, parent=None):
        super().__init__(parent)
        info = info or {}
        self._zh = (zh or "").strip()
        self.setWindowTitle("中文翻译（仅供查看，不会提交给 ComfyUI）")
        self.resize(640, 520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(8)

        l1 = QLabel("英文原文（提交给 ComfyUI 的就是它，不会被改动）")
        l1.setObjectName("muted")
        lay.addWidget(l1)
        orig = QPlainTextEdit(prompt or "")
        orig.setReadOnly(True)
        orig.setFixedHeight(92)
        lay.addWidget(orig)

        l2 = QLabel("中文翻译")
        l2.setObjectName("muted")
        lay.addWidget(l2)
        self.edit_zh = QPlainTextEdit()
        self.edit_zh.setReadOnly(True)
        self.edit_zh.setObjectName("translationBox")
        if self._zh:
            self.edit_zh.setPlainText(self._zh)
        else:
            self.edit_zh.setPlaceholderText("这段提示词没有能显示的中文译文。")
        lay.addWidget(self.edit_zh, 1)

        engine = str(info.get("engine") or "")
        translated = int(info.get("translated") or 0)
        failed = int(info.get("failed") or 0)
        if self._zh:
            parts = [f"引擎：{engine or '—'}", f"已译成中文：{translated} 段"]
            if failed:
                parts.append(f"未能翻译：{failed} 段（仍保留英文）")
                if info.get("timeout"):
                    parts.append("整体超过 45 秒已停止，可再点一次继续翻剩余部分")
                elif "MyMemory" in engine or "有道" in engine or "Google" in engine:
                    parts.append("常见原因：免费在线引擎限流/当日额度用尽，或某段译文内容不合格；"
                                 "可在「设置 → AI 接口 → 翻译」改勾更稳的 AI 接口再来")
            note = " · ".join(parts) + "。译文只用于核对，不会改动原文、不会提交给 ComfyUI。"
        elif engine == "关闭":
            note = "「翻译」功能当前是关闭的。请到「设置 → AI 接口 → 翻译」勾选翻译开关后再试。"
        else:
            note = ("没有可显示的中文译文：默认只用离线词典（约 230 个常用 tag），这段提示词里的片段大多不在词典中；"
                    "当前也没有启用其它翻译引擎。\n"
                    "想看中文译文：到「设置 → AI 接口 → 翻译」勾选「保险开关：允许用上面的 AI 接口来翻译」（用你配置的 AI 接口），"
                    "或勾选下面的免费在线引擎（会联网）；保存后再点「翻译成中文」。")
        self.note = QLabel(note)
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.note)

        row = QHBoxLayout()
        self.btn_copy = QPushButton("复制译文")
        self.btn_copy.setObjectName("ghost")
        self.btn_copy.setEnabled(bool(self._zh))
        self.btn_copy.clicked.connect(self._copy)
        row.addWidget(self.btn_copy)
        row.addStretch(1)
        btn_close = QPushButton("关闭")
        btn_close.clicked.connect(self.accept)
        row.addWidget(btn_close)
        lay.addLayout(row)

    def _copy(self) -> None:
        if not self._zh:
            return
        QApplication.clipboard().setText(self._zh)
        self.btn_copy.setText("已复制 ✓")


class SettingsDialog(QDialog):
    def __init__(self, settings: dict, choices: dict | None = None, parent=None, start_tab: int = 0):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.resize(680, 600)
        self._settings = copy.deepcopy(settings)
        self._choices = choices or {}
        self._builtin = dict(config.DEFAULT_BUILTIN)
        self._builtin.update(self._settings.get("builtin") or {})
        self._tr = dict(config.DEFAULT_TRANSLATE)
        self._tr.update(self._settings.get("translate") or {})

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(12)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._tab_conn(), "连接与启动")
        self.tabs.addTab(self._tab_ai(), "AI 接口")
        self.tabs.addTab(self._tab_builtin(), "内置模板")
        self.tabs.addTab(self._tab_output(), "输出")
        self.tabs.setCurrentIndex(max(0, min(int(start_tab), self.tabs.count() - 1)))
        root.addWidget(self.tabs, 1)

        box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Save).setText("保存")
        box.button(QDialogButtonBox.Cancel).setText("取消")
        box.accepted.connect(self._on_accept)
        box.rejected.connect(self.reject)
        root.addWidget(box)

    # ------------------------------------------------------------ 连接与启动
    def _tab_conn(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(8)

        def h2(t):
            lab = QLabel(t)
            lab.setObjectName("h2")
            return lab

        def muted(t):
            lab = QLabel(t)
            lab.setObjectName("muted")
            lab.setWordWrap(True)
            return lab

        lay.addWidget(h2("ComfyUI 地址"))
        row = QHBoxLayout()
        self.ed_url = QLineEdit(str(self._settings.get("comfy_url") or ""))
        self.ed_url.setPlaceholderText("留空 = 自动探测（本机 127.0.0.1:8188 等）")
        btn_probe = QPushButton("探测一下")
        btn_probe.clicked.connect(self._probe)
        row.addWidget(self.ed_url, 1)
        row.addWidget(btn_probe)
        lay.addLayout(row)
        self.lab_probe = muted("画格 FrameDeck 只通过 HTTP 和 ComfyUI 通信，不关心它是怎么启动的。")
        lay.addWidget(self.lab_probe)
        lay.addWidget(muted(
            "低显存版、标准版、便携版……都是同一套 ComfyUI 服务，探测方式完全一样：先试这里的地址，"
            "留空就试几个常见端口（8188、8000、8189…），再不行就读本机进程命令行里的 --port。"
        ))
        lay.addSpacing(10)

        lay.addWidget(h2("一键启动（可选）"))
        lay.addWidget(muted("填你平时用来启动 ComfyUI 的 .bat / .exe。主界面「启动 ComfyUI」会按这里的路径开新窗口启动，然后自动等它连上。"))
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        self.ed_std = QLineEdit(str(self._settings.get("launcher_standard") or ""))
        self.ed_std.setPlaceholderText("标准版启动脚本，例如 D:\\ComfyUI\\启动.bat")
        self.ed_low = QLineEdit(str(self._settings.get("launcher_lowvram") or ""))
        self.ed_low.setPlaceholderText("低显存版启动脚本，例如 D:\\ComfyUI\\低显存启动.bat")
        b1 = QPushButton("浏览…")
        b1.clicked.connect(lambda: self._browse_launcher(self.ed_std))
        b2 = QPushButton("浏览…")
        b2.clicked.connect(lambda: self._browse_launcher(self.ed_low))
        r1 = QHBoxLayout()
        r1.addWidget(self.ed_std, 1)
        r1.addWidget(b1)
        r2 = QHBoxLayout()
        r2.addWidget(self.ed_low, 1)
        r2.addWidget(b2)
        form.addRow("标准版", r1)
        form.addRow("低显存版", r2)
        lay.addLayout(form)
        lay.addStretch(1)
        return w

    def _browse_launcher(self, edit: QLineEdit) -> None:
        start = os.path.dirname(edit.text().strip()) if edit.text().strip() else ""
        path, _ = QFileDialog.getOpenFileName(self, "选择启动脚本", start, "启动脚本 (*.bat *.cmd *.exe *.lnk);;所有文件 (*)")
        if path:
            edit.setText(path)

    def _probe(self) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            url = cc.normalize_url(self.ed_url.text())
            if url:
                stats = cc.ComfyClient(url).probe(timeout=1.2)
                used = url if stats else None
            else:
                used, stats = cc.autodetect("", probe_timeout=0.6)
        except Exception as e:  # noqa: BLE001
            used, stats = None, None
            self.lab_probe.setText(f"探测出错：{e}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        if used and stats:
            self.lab_probe.setText(f"✓ 已连接：{used} · {cc.describe_line(cc.describe_stats(stats))}")
            self.lab_probe.setStyleSheet("color:#4ade9f;")
        else:
            self.lab_probe.setText("✗ 没找到正在运行的 ComfyUI（可以先启动它，再来点一次）。")
            self.lab_probe.setStyleSheet("color:#fda4af;")

    # ------------------------------------------------------------ 翻译
    def _tab_ai(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(8)
        tr = self._tr
        ai_cfg = dict(config.DEFAULT_AI)
        ai_cfg.update(self._settings.get("ai") or {})

        head = QLabel("一套 AI 接口，三个功能共用")
        head.setObjectName("h2")
        lay.addWidget(head)
        lay.addWidget(self._muted(
            "填一次就行：出图前翻译提示词、主界面的「AI 写提示词」、模板栏的「AI 搭工作流」都用这一套配置。"
            "接口是 OpenAI 兼容的 /chat/completions——DeepSeek、OpenAI 等填官方地址和 Key；本地 Ollama / LM Studio 填本机地址即可，不用 Key。"))

        rowp = QHBoxLayout()
        lp = QLabel("服务商")
        lp.setObjectName("muted")
        self.cmb_preset = QComboBox()
        for key, label, _b, _m in config.AI_PRESETS:
            self.cmb_preset.addItem(label, key)
        idx = next((i for i, row in enumerate(config.AI_PRESETS) if row[0] == str(ai_cfg.get("preset") or "")), len(config.AI_PRESETS) - 1)
        self.cmb_preset.setCurrentIndex(idx)
        rowp.addWidget(lp)
        rowp.addWidget(self.cmb_preset, 1)
        lay.addLayout(rowp)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(6)
        self.ed_base = QLineEdit(str(ai_cfg.get("base") or ""))
        self.ed_base.setPlaceholderText("https://api.deepseek.com/v1")
        self.ed_key = QLineEdit(str(ai_cfg.get("key") or ""))
        self.ed_key.setEchoMode(QLineEdit.Password)
        self.ed_key.setPlaceholderText("sk-…（用 Windows DPAPI 加密后保存在本机 settings.json，只有当前 Windows 用户能解开；本地模型可留空）")
        self.ed_key.setToolTip("Key 只用于向上面填的「接口地址」发请求；磁盘上是加密的（绑定当前 Windows 用户）。远程地址强制 https，不跟随重定向。")
        self.ed_model = QLineEdit(str(ai_cfg.get("model") or ""))
        self.ed_model.setPlaceholderText("deepseek-chat")
        self.sp_temp = QDoubleSpinBox()
        self.sp_temp.setRange(0.0, 2.0)
        self.sp_temp.setSingleStep(0.1)
        self.sp_temp.setDecimals(1)
        try:
            self.sp_temp.setValue(max(0.0, min(2.0, float(ai_cfg.get("temperature", 0.7) or 0.7))))
        except Exception:
            self.sp_temp.setValue(0.7)
        form.addRow("接口地址", self.ed_base)
        key_row = QHBoxLayout()
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.addWidget(self.ed_key, 1)
        self.btn_clear_key = QPushButton("清除 Key")
        self.btn_clear_key.setToolTip("清空输入框里的 Key；点「保存」后磁盘上的密文也会一起清掉。分享 FrameDeck_Data 之前建议先点它。")
        self.btn_clear_key.clicked.connect(self._on_clear_key)
        key_row.addWidget(self.btn_clear_key)
        form.addRow("API Key", key_row)
        form.addRow("模型", self.ed_model)
        form.addRow("温度", self.sp_temp)
        lay.addLayout(form)
        lay.addWidget(self._muted("🔒 API Key 用 Windows DPAPI 加密后保存在本机（密文绑定当前 Windows 用户：拷到别的电脑 / 别的账户解不开）；只随请求的 Authorization 头发给你上面填的接口（远程强制 https、不跟随重定向），不写日志、不写草稿、不进翻译缓存。仍建议在分享 FrameDeck_Data 之前点「清除 Key」再保存。"))
        lay.addWidget(self._muted("温度越高，写词 / 搭方案越发散（默认 0.7）；翻译固定用低温度，不受影响。"))

        rowt = QHBoxLayout()
        self.btn_test_ai = QPushButton("测试连接")
        self.btn_test_ai.clicked.connect(self._test_ai)
        self.lab_test = QLabel("")
        self.lab_test.setObjectName("muted")
        self.lab_test.setWordWrap(True)
        rowt.addWidget(self.btn_test_ai)
        rowt.addWidget(self.lab_test, 1)
        lay.addLayout(rowt)

        lab2 = QLabel("提示词中文对照（英文 → 中文，只给你看）")
        lab2.setObjectName("h2")
        lay.addWidget(lab2)
        self.chk_translate = QCheckBox("允许把英文提示词翻成中文给我核对（默认只用离线词典，不联网；点卡片上的「翻译成中文」才会翻）")
        self.chk_translate.setChecked(bool(tr.get("use_translation", True)))
        self.chk_translate.setToolTip("不会自动翻译、也不会改动或提交你的英文原文。\n在卡片上点「翻译成中文」按钮后，译文会在弹窗里显示，仅供出图前核对；\n默认只用离线词典（约 230 个常用 tag），覆盖不到的片段需由你开启在线引擎或 AI 接口翻译。")
        lay.addWidget(self.chk_translate)
        self.chk_api_translate = QCheckBox("保险开关：允许用上面的 AI 接口来翻译（会消耗 API 额度；不勾选就只用离线词典 + 你勾选的在线引擎）")
        self.chk_api_translate.setChecked(bool(tr.get("api_translate", False)))
        lay.addWidget(self.chk_api_translate)
        lab3 = QLabel("免费在线引擎（默认全部关闭；勾选即同意把未命中词典的英文片段发给对应第三方，仅用于翻译显示）")
        lab3.setObjectName("muted")
        lab3.setWordWrap(True)
        lay.addWidget(lab3)
        row = QHBoxLayout()
        self.chk_my = QCheckBox("MyMemory")
        self.chk_my.setToolTip("勾选后：未命中离线词典的英文片段会发送到 MyMemory 的公共翻译接口（api.mymemory.translated.net）")
        self.chk_my.setChecked(bool(tr.get("free_mymemory", False)))
        self.chk_gg = QCheckBox("Google 翻译")
        self.chk_gg.setToolTip("勾选后：未命中离线词典的英文片段会发送到 Google 翻译的公共接口（translate.googleapis.com）")
        self.chk_gg.setChecked(bool(tr.get("free_google", False)))
        self.chk_yd = QCheckBox("有道")
        self.chk_yd.setToolTip("勾选后：未命中离线词典的英文片段会发送到有道翻译的公共接口（aidemo.youdao.com）")
        self.chk_yd.setChecked(bool(tr.get("free_youdao", False)))
        row.addWidget(self.chk_my)
        row.addWidget(self.chk_gg)
        row.addWidget(self.chk_yd)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(self._muted("译文只用于界面显示，发给 ComfyUI 的始终是你写的英文原文。想核对时点卡片上的「翻译成中文」，译好在弹窗里看；它不会自动翻译，也不会改动你的提示词。默认只用离线词典（约 230 个常用 tag），词典覆盖不到的片段：只有你亲手勾选了上面的免费在线引擎、或勾了保险开关，才会联网调用；全部失败就不显示译文，不影响出图。点「开始生成」时若某张卡还没有译文，提交前仍会自动补翻一次。"))
        lay.addStretch(1)
        self.cmb_preset.currentIndexChanged.connect(self._on_preset_changed)
        return w

    def _on_clear_key(self) -> None:
        self.ed_key.clear()
        try:
            self.lab_test.setText("已清空输入框里的 Key；点「保存」后磁盘上的密文也会一起清掉。")
        except Exception:  # noqa: BLE001
            pass

    def _on_preset_changed(self) -> None:
        key = str(self.cmb_preset.currentData() or "")
        for k, _label, base, model in config.AI_PRESETS:
            if k == key and k != "custom":
                self.ed_base.setText(base)
                self.ed_model.setText(model)
                break

    @staticmethod
    def _muted(t: str) -> QLabel:
        lab = QLabel(t)
        lab.setObjectName("muted")
        lab.setWordWrap(True)
        return lab

    def _collect_ai(self) -> dict:
        return {
            "preset": str(self.cmb_preset.currentData() or "custom"),
            "base": self.ed_base.text().strip(),
            "key": self.ed_key.text().strip(),
            "model": self.ed_model.text().strip(),
            "temperature": round(float(self.sp_temp.value()), 2),
        }

    def _collect_translate(self) -> dict:
        tr = dict(self._tr)
        tr.update({
            "use_translation": self.chk_translate.isChecked(),
            "api_translate": self.chk_api_translate.isChecked(),
            "free_mymemory": self.chk_my.isChecked(),
            "free_google": self.chk_gg.isChecked(),
            "free_youdao": self.chk_yd.isChecked(),
            "engines_ack": True,
        })
        return tr

    def _test_ai(self) -> None:
        a = self._collect_ai()
        if not ai_core.is_configured(a):
            self.lab_test.setText("✗ 还没配好：需要接口地址 + 模型，远程地址还要 API Key。")
            self.lab_test.setStyleSheet("color:#fda4af;")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.lab_test.setText("测试中…")
        self.lab_test.setStyleSheet("")
        QApplication.processEvents()
        try:
            reply = ai_core.chat(a, [{"role": "user", "content": "只回复两个字：收到"}], temperature=0.0, timeout=25.0)
            self.lab_test.setText(f"✓ 连接成功（{a.get('model')}）：{reply[:40]}")
            self.lab_test.setStyleSheet("color:#4ade9f;")
        except Exception as e:  # noqa: BLE001
            self.lab_test.setText(f"✗ {e}")
            self.lab_test.setStyleSheet("color:#fda4af;")
        finally:
            QApplication.restoreOverrideCursor()

    # ------------------------------------------------------------ 内置模板
    def _tab_builtin(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(8)
        b = self._builtin
        lab = QLabel("零 LoRA 的兜底模板：只用 Checkpoint + 正/负面 + 宽高 + 步数/CFG/采样器/调度器/种子。没有你自己提供的工作流时，就用这张表拼出一套文生图流程。")
        lab.setObjectName("muted")
        lab.setWordWrap(True)
        lay.addWidget(lab)

        # ---- 档位提示：本机自动分档结果 + 「太重了」的黄字提醒 + 一键回到轻量档 / 按本机推荐档
        self.lbl_tier = QLabel()
        self.lbl_tier.setObjectName("tierHint")
        self.lbl_tier.setWordWrap(True)
        self.lbl_tier.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.lbl_tier)
        row_tier = QHBoxLayout()
        row_tier.setSpacing(8)
        self.btn_tier_light = QPushButton("一键回到轻量档")
        self.btn_tier_light.setObjectName("ghost")
        self.btn_tier_light.setCursor(Qt.PointingHandCursor)
        self.btn_tier_light.setToolTip("把下面的尺寸 / 步数 / CFG / 采样器 / 调度器恢复成最省的轻量档：768×768 · 20 步 · CFG 6 · dpmpp_2m / karras")
        self.btn_tier_light.clicked.connect(lambda: self._apply_tier("light"))
        row_tier.addWidget(self.btn_tier_light)
        self.btn_tier_rec = QPushButton("按本机推荐档")
        self.btn_tier_rec.setObjectName("ghost")
        self.btn_tier_rec.setCursor(Qt.PointingHandCursor)
        self.btn_tier_rec.clicked.connect(lambda: self._apply_tier(self._recommended_tier()))
        row_tier.addWidget(self.btn_tier_rec)
        row_tier.addStretch(1)
        lay.addLayout(row_tier)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)

        self.cmb_ckpt = QComboBox()
        self.cmb_ckpt.setEditable(True)
        ckpts = list(self._choices.get("checkpoints") or [])
        cur = str(b.get("ckpt") or "")
        if cur and cur not in ckpts:
            ckpts.insert(0, cur)
        if not ckpts:
            ckpts = [cur] if cur else []
        for c in ckpts:
            self.cmb_ckpt.addItem(c)
        if cur:
            self.cmb_ckpt.setCurrentText(cur)
        self.cmb_ckpt.setToolTip("ComfyUI 里 models/checkpoints 下的模型；连上后这里会列出可选模型")
        form.addRow("Checkpoint", self.cmb_ckpt)

        self.sp_w = QSpinBox()
        self.sp_w.setRange(256, 4096)
        self.sp_w.setSingleStep(64)
        self.sp_w.setValue(int(b.get("width", 1024)))
        self.sp_h = QSpinBox()
        self.sp_h.setRange(256, 4096)
        self.sp_h.setSingleStep(64)
        self.sp_h.setValue(int(b.get("height", 1024)))
        rw = QHBoxLayout()
        rw.addWidget(self.sp_w)
        rw.addWidget(QLabel("×"))
        rw.addWidget(self.sp_h)
        rw.addStretch(1)
        form.addRow("宽 × 高", rw)

        self.sp_steps = QSpinBox()
        self.sp_steps.setRange(1, 150)
        self.sp_steps.setValue(int(b.get("steps", 28)))
        form.addRow("步数", self.sp_steps)
        self.sp_cfg = QDoubleSpinBox()
        self.sp_cfg.setRange(0.0, 30.0)
        self.sp_cfg.setSingleStep(0.5)
        self.sp_cfg.setDecimals(1)
        self.sp_cfg.setValue(float(b.get("cfg", 7.0)))
        form.addRow("CFG", self.sp_cfg)

        self.cmb_sampler = QComboBox()
        self.cmb_sampler.setEditable(True)
        for s in (list(self._choices.get("samplers") or []) or [str(b.get("sampler_name", "dpmpp_2m"))]):
            self.cmb_sampler.addItem(s)
        self.cmb_sampler.setCurrentText(str(b.get("sampler_name", "dpmpp_2m")))
        form.addRow("采样器", self.cmb_sampler)
        self.cmb_sched = QComboBox()
        self.cmb_sched.setEditable(True)
        for s in (list(self._choices.get("schedulers") or []) or [str(b.get("scheduler", "karras"))]):
            self.cmb_sched.addItem(s)
        self.cmb_sched.setCurrentText(str(b.get("scheduler", "karras")))
        form.addRow("调度器", self.cmb_sched)
        lay.addLayout(form)
        lay.addWidget(self._muted("采样器/调度器名必须是你这台 ComfyUI 认的（列表来自 /object_info）；改完保存后，模板会在下次启动时重新生成。"))
        for sb in (self.sp_w, self.sp_h, self.sp_steps, self.sp_cfg):
            sb.valueChanged.connect(lambda *_: self._update_tier_hint())
        self._update_tier_hint()
        lay.addStretch(1)
        return w

    def _recommended_tier(self) -> str:
        """上次连上这台机器时自动选出的档位；没分过档就是空串。"""
        at = self._settings.get("auto_tier") or {}
        t = str(at.get("tier") or "")
        return t if t in config.TIERS else ""

    def _apply_tier(self, tier: str) -> None:
        """把表单里的尺寸 / 步数 / CFG / 采样器 / 调度器一键换成某一档。"""
        if tier not in config.TIERS:
            return
        v = config.tier_values(tier)
        self.sp_w.setValue(int(v["width"]))
        self.sp_h.setValue(int(v["height"]))
        self.sp_steps.setValue(int(v["steps"]))
        self.sp_cfg.setValue(float(v["cfg"]))
        self.cmb_sampler.setCurrentText(str(v["sampler_name"]))
        self.cmb_sched.setCurrentText(str(v["scheduler"]))
        self._update_tier_hint()

    def _update_tier_hint(self) -> None:
        if not hasattr(self, "lbl_tier"):
            return
        at = self._settings.get("auto_tier") or {}
        rec = self._recommended_tier()
        if rec:
            base = f"{config.auto_tier_hint(at)}。"
        else:
            base = "还没连上 ComfyUI 自动分档：连上后会按本机显存 / 内存自动选一次；默认用最轻的轻量档（768×768 · 20 步 · CFG 6）。"
        w, h = int(self.sp_w.value()), int(self.sp_h.value())
        steps, cfg = int(self.sp_steps.value()), float(self.sp_cfg.value())
        tier_now = ""
        for key in config.TIER_KEYS:
            t = config.TIERS[key]
            if (w, h, steps) == (t["width"], t["height"], t["steps"]) and abs(cfg - float(t["cfg"])) < 1e-6:
                tier_now = key
                break
        warn = False
        if tier_now:
            extra = f"当前选的是：{config.tier_spec_text(tier_now)}。"
        else:
            extra = f"当前设置：{w}×{h} · {steps} 步 · CFG {cfg:g}。"
        load_now = w * h * steps
        if tier_now == "light":
            pass  # 已经是最轻的一档
        elif rec:
            rt = config.TIERS[rec]
            load_rec = rt["width"] * rt["height"] * rt["steps"]
            if load_now > load_rec * 1.1:
                warn = True
                extra += f"比本机推荐的 {config.tier_spec_text(rec)} 重约 {load_now / load_rec:.1f} 倍——显存 / 内存不够时可能很慢或爆显存（OOM）。"
            elif load_now < load_rec * 0.9:
                extra += "比本机推荐档更轻，更省显存。"
            else:
                extra += "和本机推荐档差不多轻重。"
        elif load_now > 768 * 768 * 20:
            # 还没连过、不知道本机配置：只要比默认的轻量档重就先提醒一句
            warn = True
            extra += "比默认的轻量档重；如果机器只有 6–8 GB 显存 / 8 GB 内存，可能很慢或爆显存（OOM）。连上后会自动按本机分档。"
        self.lbl_tier.setText(base + "\n" + extra)
        self.lbl_tier.setStyleSheet("color: #fbbf24;" if warn else "color: #9aa7c2;")
        self.btn_tier_rec.setEnabled(bool(rec))
        self.btn_tier_rec.setToolTip("恢复成这台机器上次自动选的那一档" if rec else "还没连上 ComfyUI 自动分档过；连上一次后这里就能用")

    # ------------------------------------------------------------ 输出
    def _tab_output(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(8)
        lab = QLabel("出图保存目录")
        lab.setObjectName("h2")
        lay.addWidget(lab)
        row = QHBoxLayout()
        self.ed_out = QLineEdit(str(self._settings.get("output_dir") or ""))
        self.ed_out.setPlaceholderText("留空 = " + str(config.results_root()))
        btn = QPushButton("浏览…")
        btn.clicked.connect(self._browse_out)
        row.addWidget(self.ed_out, 1)
        row.addWidget(btn)
        lay.addLayout(row)
        lay.addWidget(self._muted("填了目录，生成的图就直接存进这个文件夹（文件名形如 01_01_…….png）。留空的话，图片会存到程序目录下的默认位置（FrameDeck_Data\\results，不写 C 盘），和 ComfyUI 自己的 output 目录不是同一个地方；那时每次点「开始生成」都会先提醒你一次，生成后也可以点右下角「打开输出目录」找到它们。"))
        lay.addStretch(1)
        return w

    def _browse_out(self) -> None:
        start = self.ed_out.text().strip() or str(config.results_root())
        path = QFileDialog.getExistingDirectory(self, "选择输出目录", start)
        if path:
            self.ed_out.setText(path)

    # ------------------------------------------------------------ 结果
    def _on_accept(self) -> None:
        s = self._settings
        s["comfy_url"] = self.ed_url.text().strip()
        s["launcher_standard"] = self.ed_std.text().strip()
        s["launcher_lowvram"] = self.ed_low.text().strip()
        s["output_dir"] = self.ed_out.text().strip()
        s["ai"] = self._collect_ai()
        s["translate"] = self._collect_translate()
        s["builtin"] = {
            "ckpt": self.cmb_ckpt.currentText().strip(),
            "width": int(self.sp_w.value()),
            "height": int(self.sp_h.value()),
            "steps": int(self.sp_steps.value()),
            "cfg": float(self.sp_cfg.value()),
            "sampler_name": self.cmb_sampler.currentText().strip(),
            "scheduler": self.cmb_sched.currentText().strip(),
        }
        self.accept()

    def result_settings(self) -> dict:
        return self._settings
