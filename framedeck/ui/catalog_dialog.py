"""模型清单窗口：检索本机可用模型与 LoRA；LoRA 按模型家族分组，选中某个模型只看这一类的 LoRA。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSplitter,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .. import catalog as cat_core

_ALL = cat_core.ALL_FAMILIES


class ModelCatalogDialog(QDialog):
    """只读的「模型 / LoRA 清单」窗口。catalog 来自 catalog.build_catalog(object_info)。"""

    def __init__(self, catalog: dict, parent=None):
        super().__init__(parent)
        self.cat = catalog or cat_core.build_catalog({})
        self.setWindowTitle("模型清单 · 画格 FrameDeck")
        self.resize(960, 680)
        self.setMinimumSize(760, 520)
        self._fam_by_id = {f["id"]: f for f in self.cat.get("families", [])}
        self._sel = _ALL
        self._build_ui()
        self._rebuild_tree()
        self._refresh_loras()
        self._update_count_label()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)

        title = QLabel("🔎 模型清单")
        title.setObjectName("title")
        root.addWidget(title)

        c = self.cat.get("counts") or {}
        ex = self.cat.get("extras") or {}
        summary = QLabel()
        summary.setObjectName("muted")
        summary.setWordWrap(True)
        if not self.cat.get("available"):
            summary.setText("还没连上 ComfyUI，读不到模型清单。先在「设置 → 连接与启动」里填好地址或启动 ComfyUI，再点一次「模型清单」。")
        else:
            aux_txt = f" · 其他权重 {c['aux']}" if c.get("aux") else ""
            summary.setText(
                f"从这台 ComfyUI 的节点列表里检索到：模型 {c.get('models', 0)} 个（Checkpoint {c.get('checkpoints', 0)} · UNET/GGUF {c.get('unets', 0)}{aux_txt}）"
                f" · LoRA {c.get('loras', 0)} 个，分成 {c.get('families', 0)} 类。"
                "LoRA 已按模型家族分好（例如 ANIMA 文件夹 → ANIMA、K2 文件夹 → Krea 2（K2），根目录的按文件名关键词认）；"
                "点左边某一类，右边就只列这一类的 LoRA。"
            )
        root.addWidget(summary)

        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("检索名字的一部分：animagine、illus、Krea、角色名…（只筛清单，不影响别的地方）")
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(self._on_query_changed)
        root.addWidget(self.ed_search)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        lh = QLabel("模型 / 类别（点选一类，只看这一类）")
        lh.setObjectName("muted")
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.setMinimumWidth(320)
        self.tree.setUniformRowHeights(True)
        self.tree.setToolTip("顶层是模型家族；展开后是这一族的模型（Checkpoint / UNET / GGUF）。点哪一项，右边都只显示那一类的 LoRA。")
        self.tree.itemSelectionChanged.connect(self._on_family_changed)
        lv.addWidget(lh)
        lv.addWidget(self.tree, 1)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(6)
        self.lbl_right = QLabel("LoRA 清单")
        self.lbl_right.setObjectName("h2")
        self.lbl_right.setWordWrap(True)
        self.lbl_right_sub = QLabel("")
        self.lbl_right_sub.setObjectName("muted")
        self.lbl_right_sub.setWordWrap(True)
        self.lst = QListWidget()
        self.lst.setToolTip("双击某一行可以只复制这个 LoRA 的名字")
        self.lst.itemDoubleClicked.connect(self._on_item_dblclicked)
        rv.addWidget(self.lbl_right)
        rv.addWidget(self.lbl_right_sub)
        rv.addWidget(self.lst, 1)

        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([360, 560])
        root.addWidget(split, 1)

        bot = QHBoxLayout()
        self.lbl_count = QLabel("")
        self.lbl_count.setObjectName("muted")
        bot.addWidget(self.lbl_count, 1)
        self.btn_copy = QPushButton("复制清单")
        self.btn_copy.setToolTip("把当前看到的清单（受搜索 / 类别筛选影响）复制成纯文本，可以贴给 AI 或别人看")
        self.btn_copy.clicked.connect(self._copy_catalog)
        bot.addWidget(self.btn_copy)
        btn_close = QPushButton("关闭")
        btn_close.clicked.connect(self.accept)
        bot.addWidget(btn_close)
        root.addLayout(bot)

    # ------------------------------------------------------------- helpers
    def _current_fid(self) -> str:
        it = self.tree.currentItem()
        if it is None:
            return _ALL
        if it.parent() is not None:
            it = it.parent()
        fid = it.data(0, Qt.UserRole)
        return fid or _ALL

    def _counts_text(self) -> str:
        c = self.cat.get("counts") or {}
        ex = self.cat.get("extras") or {}
        aux_txt = f" · 其他权重 {c['aux']}" if c.get("aux") else ""
        parts = [f"模型 {c.get('models', 0)} 个（Checkpoint {c.get('checkpoints', 0)} · UNET/GGUF {c.get('unets', 0)}{aux_txt}）", f"LoRA {c.get('loras', 0)} 个"]
        if ex.get("clips"):
            parts.append(f"CLIP {len(ex['clips'])} 个")
        if ex.get("vaes"):
            parts.append(f"VAE {len(ex['vaes'])} 个")
        return " · ".join(parts)

    def _update_count_label(self, tip: str = "") -> None:
        base = self._counts_text() if self.cat.get("available") else "还没有连上 ComfyUI"
        if tip:
            self.lbl_count.setText(tip)
            QTimer.singleShot(2000, lambda: self.lbl_count.setText(self._counts_text()) if self.cat.get("available") else None)
        else:
            self.lbl_count.setText(base + "　|　双击 LoRA 名字可单独复制")

    # -------------------------------------------------------------- events
    def _on_query_changed(self, _text: str) -> None:
        self._rebuild_tree()
        self._refresh_loras()

    def _on_family_changed(self) -> None:
        fid = self._current_fid()
        if fid != self._sel:
            self._sel = fid
        self._refresh_loras()

    def _rebuild_tree(self) -> None:
        q = self.ed_search.text().strip().lower()
        c = self.cat.get("counts") or {}
        views = cat_core.iter_view(self.cat, None, q)
        self.tree.blockSignals(True)
        self.tree.clear()
        if not self.cat.get("available"):
            top = QTreeWidgetItem(["（还没连上 ComfyUI）"])
            top.setFlags(Qt.NoItemFlags)
            self.tree.addTopLevelItem(top)
            self.tree.blockSignals(False)
            return
        if q and not views:
            top = QTreeWidgetItem([f"全部类别   模型 {c.get('models', 0)} · LoRA {c.get('loras', 0)}"])
            top.setData(0, Qt.UserRole, _ALL)
            self.tree.addTopLevelItem(top)
            hint = QTreeWidgetItem([f"（没有匹配「{self.ed_search.text().strip()}」的模型或 LoRA）"])
            hint.setFlags(Qt.NoItemFlags)
            top.addChild(hint)
            top.setExpanded(True)
            self.tree.setCurrentItem(top)
            self.tree.blockSignals(False)
            return
        top = QTreeWidgetItem([f"全部类别   模型 {c.get('models', 0)} · LoRA {c.get('loras', 0)}"])
        top.setData(0, Qt.UserRole, _ALL)
        top.setToolTip(0, "不筛选：右边列出全部 LoRA")
        self.tree.addTopLevelItem(top)
        for v in views:
            bits: list[str] = []
            if v["models"]:
                bits.append(f"模型 {len(v['models'])}")
            if v["loras"] or v["total_loras"]:
                bits.append(f"LoRA {len(v['loras']) if q else v['total_loras']}")
            item = QTreeWidgetItem([f"{v['label']}   " + " · ".join(bits)])
            item.setData(0, Qt.UserRole, v["id"])
            item.setToolTip(0, f"只看「{v['label']}」这一类的 LoRA")
            for m in v["models"]:
                ch = QTreeWidgetItem([f"{m['name']}   [{m['kind_label']}]"])
                ch.setData(0, Qt.UserRole, v["id"])
                ch.setToolTip(0, "点它也只看这一类的 LoRA")
                item.addChild(ch)
            self.tree.addTopLevelItem(item)
            item.setExpanded(bool(v["models"]) and not q)
        # 还原之前选中的类别
        target = top
        if self._sel != _ALL:
            for i in range(self.tree.topLevelItemCount()):
                it = self.tree.topLevelItem(i)
                if it.data(0, Qt.UserRole) == self._sel:
                    target = it
                    break
            else:
                self._sel = _ALL
        self.tree.setCurrentItem(target)
        self.tree.blockSignals(False)

    def _refresh_loras(self) -> None:
        fid = self._sel
        q_raw = self.ed_search.text().strip()
        q = q_raw.lower()
        self.lst.clear()
        views = cat_core.iter_view(self.cat, fid, q)
        shown = 0
        for v in views:
            for name in v["loras"]:
                text = name if fid != _ALL else f"{name}    【{v['label']}】"
                it = QListWidgetItem(text)
                it.setData(Qt.UserRole, name)
                it.setToolTip(f"{name}\n类别：{v['label']}\n（双击只复制这个 LoRA 的名字）")
                self.lst.addItem(it)
                shown += 1
        if fid == _ALL:
            self.lbl_right.setText(f"LoRA 清单 · 全部类别（{shown} 个）")
            if q:
                self.lbl_right_sub.setText(f"检索「{q_raw}」：命中 {shown} 个 LoRA。")
            else:
                self.lbl_right_sub.setText("点左边某一类模型（如 ANIMA、Krea 2（K2）、Animagine XL），右侧只显示这一类的 LoRA。")
        else:
            fam = self._fam_by_id.get(fid, {})
            total = len(fam.get("loras") or [])
            self.lbl_right.setText(f"LoRA 清单 · {fam.get('label', fid)}（{shown} / {total}）")
            models = fam.get("models") or []
            mtxt = "、".join(m["name"] for m in models) if models else "这一类没有登记对应的主模型（只是 LoRA 分类）"
            if q:
                self.lbl_right_sub.setText(f"检索「{q_raw}」：在这一类里命中 {shown} 个。本类模型：{mtxt}")
            else:
                self.lbl_right_sub.setText(f"本类模型：{mtxt}")
        if shown == 0:
            if not self.cat.get("available"):
                msg = "（还没连上 ComfyUI）"
            elif q:
                msg = "（这一筛选下没有 LoRA）"
            elif fid != _ALL:
                msg = "（这一类的文件夹里还没有 LoRA）"
            else:
                msg = "（这台 ComfyUI 上没有检索到 LoRA）"
            it = QListWidgetItem(msg)
            it.setFlags(Qt.NoItemFlags)
            self.lst.addItem(it)

    def _copy_catalog(self) -> None:
        text = cat_core.format_catalog(self.cat, family_id=self._sel, query=self.ed_search.text().strip())
        QGuiApplication.clipboard().setText(text)
        self.btn_copy.setText("已复制 ✓")
        QTimer.singleShot(1400, lambda: self.btn_copy.setText("复制清单"))

    def _on_item_dblclicked(self, item: QListWidgetItem) -> None:
        name = item.data(Qt.UserRole)
        if not name:
            return
        QGuiApplication.clipboard().setText(str(name))
        self.lbl_count.setText(f"已复制 LoRA 名字：{name}")
        QTimer.singleShot(2000, self._update_count_label)
