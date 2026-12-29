"""卡片模型 + 批量提交引擎（后台线程，事件回调）。"""
from __future__ import annotations

import copy
import random
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import ai as ai_core
from . import workflow as wf
from .config import results_root
from .translate import get_translator

STATUS_PENDING = "pending"
STATUS_TRANSLATING = "translating"
STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
STATUS_CANCELED = "canceled"

STATUS_LABEL = {
    STATUS_PENDING: "待提交",
    STATUS_TRANSLATING: "翻译中…",
    STATUS_QUEUED: "排队中",
    STATUS_RUNNING: "生成中",
    STATUS_DONE: "已完成",
    STATUS_FAILED: "失败",
    STATUS_CANCELED: "已取消",
}

DRAFT_FIELDS = ("id", "mode", "prompt", "negative", "neg_mode", "input_image", "count", "seed_mode", "seed", "extract_note",
                "size_mode", "width", "height")

# 每张卡自定义尺寸时的范围与步进（ComfyUI 的 latent 要求宽高是 8 的倍数）
SIZE_MIN = 64
SIZE_MAX = 8192
SIZE_STEP = 8


@dataclass
class Card:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    mode: str = "txt2img"          # txt2img | import（导入已有图片，读回提示词再来）
    prompt: str = ""
    negative: str = ""             # default 模式下 = 追加负面；custom 模式下 = 完整自定义负面
    neg_mode: str = "default"      # default 继承全局负面 | none 不用负面 | custom 自定义
    input_image: str = ""
    count: int = 1
    seed_mode: str = "random"      # random | fixed
    seed: int = 0
    size_mode: str = "template"    # template 跟随当前模板 | custom 自定义宽高（只改这一张卡）
    width: int = 0                 # 仅 size_mode == "custom" 时有效
    height: int = 0
    extract_note: str = ""         # 导入的图片没读到元数据时，卡片上要显示的说明
    # ---- 运行时 ----
    status: str = STATUS_PENDING
    progress: int = 0
    message: str = ""
    outputs: list = field(default_factory=list)
    seeds_used: list = field(default_factory=list)
    prompt_en: str = ""
    prompt_zh: str = ""
    error: str = ""
    total_jobs: int = 0
    done_jobs: int = 0
    finished_at: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Card":
        card = cls()
        for k in DRAFT_FIELDS:
            if k in d and d[k] is not None:
                setattr(card, k, d[k])
        try:
            card.count = max(1, min(99, int(card.count)))
        except Exception:
            card.count = 1
        if card.size_mode not in ("template", "custom"):
            card.size_mode = "template"
        try:
            card.width = max(0, min(SIZE_MAX, int(card.width or 0)))
            card.height = max(0, min(SIZE_MAX, int(card.height or 0)))
        except Exception:
            card.width, card.height = 0, 0
        return card

    def reset_runtime(self):
        self.status = STATUS_PENDING
        self.progress = 0
        self.message = ""
        self.outputs = []
        self.seeds_used = []
        self.error = ""
        self.prompt_en = ""
        self.prompt_zh = ""
        self.total_jobs = 0
        self.done_jobs = 0
        self.finished_at = 0.0


def build_card_prompt(template: dict, info: wf.WorkflowInfo, positive: str, negative: str, seed: int,
                      filename_prefix: str, width: int | None = None, height: int | None = None) -> dict:
    """从模板复制一份 API 工作流，填入提示词/种子/输出前缀，并强制单张（batch_size=1）。

    width / height 都给了的时候，把模板里所有「带 width、height、batch_size 三个数值输入的节点」
    （EmptyLatentImage、EmptySD3LatentImage 之类）的宽高改掉——这就是单张卡的「自定义尺寸」。
    其余节点（二次采样 / 放大等）保持模板原样。"""
    api = copy.deepcopy(template)
    wf.set_prompt(api, info, "positive", positive)
    wf.set_prompt(api, info, "negative", negative)
    wf.set_seed(api, info, int(seed))
    ov = None
    if width and height:
        try:
            ov = (snap_size(width), snap_size(height))
        except Exception:
            ov = None
    for node in api.values():
        if not isinstance(node, dict):
            continue
        ct = str(node.get("class_type") or "")
        inputs = node.setdefault("inputs", {})
        if ct.startswith("SaveImage"):
            inputs["filename_prefix"] = filename_prefix
        if _is_num(inputs.get("batch_size")) and _is_num(inputs.get("width")) and _is_num(inputs.get("height")):
            inputs["batch_size"] = 1
            if ov is not None:
                inputs["width"], inputs["height"] = int(ov[0]), int(ov[1])
    return api


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def snap_size(value, default: int = 1024) -> int:
    """把宽/高夹进 64..8192，并取整到 8 的倍数（向下取，不会超出上限）。"""
    try:
        n = int(round(float(value)))
    except Exception:
        n = int(default)
    n = max(SIZE_MIN, min(SIZE_MAX, n))
    return max(SIZE_MIN, (n // SIZE_STEP) * SIZE_STEP)


def card_custom_size(card) -> tuple[int, int] | None:
    """这张卡自定义的 (宽, 高)；「跟随模板」或数值无效时返回 None。"""
    if getattr(card, "size_mode", "template") != "custom":
        return None
    try:
        w, h = int(card.width), int(card.height)
    except Exception:
        return None
    if w <= 0 or h <= 0:
        return None
    return snap_size(w), snap_size(h)


def _is_cancel_err(status: dict) -> bool:
    for m in status.get("messages") or []:
        if isinstance(m, (list, tuple)) and m and m[0] in ("execution_interrupted",):
            return True
    return False


def _extract_error(status: dict, entry: dict) -> str:
    for m in status.get("messages") or []:
        if isinstance(m, (list, tuple)) and len(m) >= 2 and m[0] == "execution_error" and isinstance(m[1], dict):
            d = m[1]
            msg = str(d.get("exception_message") or "").strip()
            ntype = d.get("node_type") or ""
            if msg:
                return f"{ntype + '：' if ntype else ''}{msg[:300]}"
    for m in status.get("messages") or []:
        if isinstance(m, (list, tuple)) and len(m) >= 2 and m[0] == "execution_start":
            pass
    st = str(status.get("status_str") or "")
    return f"执行失败（{st or '未知原因'}）"


class BatchEngine:
    """一次 start() = 一个批次。事件回调 on_event(kind, payload) 在后台线程里被调用。"""

    def __init__(self, client):
        self.client = client
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._busy = False

    @property
    def busy(self) -> bool:
        return self._busy

    # ------------------------------------------------------------------ API
    def start(self, cards: list[Card], template: dict, info: wf.WorkflowInfo, settings: dict,
              global_negative: str, outputs_dir: str | None, on_event) -> None:
        if self._busy:
            raise RuntimeError("已有一个批次正在运行")
        self._stop.clear()
        self._busy = True
        self._thread = threading.Thread(
            target=self._run, name="FrameDeck-engine", daemon=True,
            args=(list(cards), template, info, settings, global_negative or "", outputs_dir, on_event))
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self.client.interrupt()
        except Exception:
            pass

    def wait(self, timeout: float | None = None) -> None:
        t = self._thread
        if t is not None:
            t.join(timeout)

    # -------------------------------------------------------------- helpers
    @staticmethod
    def _emit(on_event, kind: str, payload) -> None:
        try:
            on_event(kind, payload)
        except Exception:
            pass

    def _run(self, cards: list[Card], template: dict, info: wf.WorkflowInfo, settings: dict,
             global_negative: str, outputs_dir: str | None, on_event) -> None:
        rng = random.SystemRandom()
        run_id = time.strftime("%m%d-%H%M%S")
        try:
            out_dir = Path(outputs_dir) if outputs_dir else results_root()
            out_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            out_dir = results_root()
            try:
                out_dir.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
        # 翻译和写词/搭工作流共用同一套 AI 接口；没配 AI 时退回免费在线引擎
        tcfg = ai_core.translator_cfg(settings)
        tr_on = bool(tcfg.get("use_translation", True))
        translator = get_translator()
        jobs: list[dict] = []
        stats = {"total": 0, "done": 0, "failed": 0, "canceled": 0}
        stop_deadline: float | None = None
        stop_started = False
        # 进度用的事件：先「提交中」（翻译 + 排队），全部提交完再转「生成中」
        self._emit(on_event, "phase", "submitting")

        # ---------------- 第一段：逐张翻译并提交 ----------------
        for no, card in enumerate(cards, start=1):
            card.reset_runtime()
            if self._stop.is_set():
                card.status = STATUS_CANCELED
                card.message = "已取消"
                stats["canceled"] += 1
                self._emit(on_event, "card", card.id)
                continue
            try:
                pos_en = (card.prompt or "").strip()
                pos_zh = pos_en
                if tr_on and pos_en and any("a" <= c.lower() <= "z" for c in pos_en):
                    card.status = STATUS_TRANSLATING
                    card.message = "正在翻译提示词…"
                    self._emit(on_event, "card", card.id)
                    try:
                        pos_zh, _ = translator.translate_prompt(pos_en, tcfg)
                    except Exception:
                        pos_zh = pos_en
                # 负面提示词
                nm = card.neg_mode or "default"
                if nm == "none":
                    neg_en = ""
                elif nm == "custom":
                    neg_en = (card.negative or "").strip()
                else:
                    base = global_negative.strip()
                    extra = (card.negative or "").strip()
                    neg_en = (base + (", " + extra if base else extra)) if extra else base
                neg_zh = neg_en
                if tr_on and neg_en and any("a" <= c.lower() <= "z" for c in neg_en):
                    try:
                        neg_zh, _ = translator.translate_prompt(neg_en, tcfg)
                    except Exception:
                        neg_zh = neg_en
                # 翻译结果只给界面展示（prompt_zh），发给 ComfyUI 的永远是用户写的原文；
                # 提示词交给 CLIP 的是英文 tag，翻成中文再提交只会把画面弄坏。
                use_pos = pos_en or " "
                card.prompt_en = pos_en
                card.prompt_zh = pos_zh if pos_zh.strip() else ""
                # 种子
                n = max(1, int(card.count or 1))
                seeds: list[int] = []
                for k in range(n):
                    if (card.seed_mode or "random") == "fixed":
                        seeds.append(int(card.seed) + k)
                    else:
                        seeds.append(rng.randrange(1, 1 << 48))
                card.total_jobs = n
                card.done_jobs = 0
                for k, seed in enumerate(seeds):
                    prefix = f"FrameDeck/{run_id}/{no:02d}-{k + 1:02d}"
                    try:
                        csz = card_custom_size(card)
                        api = build_card_prompt(template, info, use_pos, neg_en or "", seed, prefix,
                                                width=csz[0] if csz else None, height=csz[1] if csz else None)
                        pid = self.client.queue_prompt(api, extra_data={"client_id": "framedeck"})
                    except Exception as e:
                        card.status = STATUS_FAILED
                        card.error = str(e)
                        card.message = str(e)[:300]
                        stats["failed"] += 1
                        break
                    jobs.append({"card": card, "pid": pid, "idx": k, "seed": seed, "no": no})
                    stats["total"] += 1
                    # 告诉界面：这个 ComfyUI 任务号（pid）属于哪张卡的第几张、种子是多少
                    self._emit(on_event, "job", {"pid": pid, "card_id": card.id, "idx": k, "no": no, "seed": seed})
                if card.status != STATUS_FAILED:
                    card.status = STATUS_QUEUED
                    card.message = "排队中"
                card.submitted_at = time.time()
                self._emit(on_event, "card", card.id)
                # 给测试/UI 用的可选钩子（一张卡已提交完）
                hook = getattr(self, "on_card_submitted", None)
                if hook:
                    try:
                        hook(card)
                    except Exception:
                        pass
            except Exception as e:  # 单张卡出意外不拖垮整批
                card.status = STATUS_FAILED
                card.error = f"{type(e).__name__}: {e}"
                card.message = card.error[:300]
                stats["failed"] += 1
                self._emit(on_event, "card", card.id)

        if not jobs:
            self._emit(on_event, "batch", {"state": "done", **stats})
            self._busy = False
            return

        self._emit(on_event, "phase", "running")
        # ---------------- 第二段：轮询队列与历史 + 下载 ----------------
        last_status: dict[str, str] = {}
        try:
            while jobs:
                now = time.time()
                if self._stop.is_set() and not stop_started:
                    stop_started = True
                    stop_deadline = now + 20.0
                    try:
                        q = self.client.queue_json()
                    except Exception:
                        q = {}
                    pend = {it[1] for it in (q.get("queue_pending") or []) if isinstance(it, (list, tuple)) and len(it) > 1}
                    run = {it[1] for it in (q.get("queue_running") or []) if isinstance(it, (list, tuple)) and len(it) > 1}
                    mine_pend = [j for j in jobs if j["pid"] in pend]
                    mine_run = [j for j in jobs if j["pid"] in run]
                    if mine_pend:
                        try:
                            self.client.delete_queue([j["pid"] for j in mine_pend])
                        except Exception:
                            pass
                        for j in mine_pend:
                            self._finish(j, STATUS_CANCELED, "已取消", out_dir=None, on_event=on_event, stats=stats, jobs=jobs)
                    if mine_run:
                        try:
                            self.client.interrupt()
                        except Exception:
                            pass
                if stop_started and stop_deadline is not None and now > stop_deadline:
                    for j in list(jobs):
                        self._finish(j, STATUS_CANCELED, "已取消", out_dir=None, on_event=on_event, stats=stats, jobs=jobs)
                    break

                try:
                    running_ids = set()
                    try:
                        q = self.client.queue_json()
                        running_ids = {it[1] for it in (q.get("queue_running") or []) if isinstance(it, (list, tuple)) and len(it) > 1}
                    except Exception:
                        running_ids = set()
                    for j in list(jobs):
                        card: Card = j["card"]
                        try:
                            hist = self.client.history_one(j["pid"]) or {}
                        except Exception:
                            hist = {}
                        entry = hist.get(j["pid"]) if isinstance(hist, dict) else None
                        if entry is None:
                            # 还没结束：更新状态
                            if j["pid"] in running_ids and card.status not in (STATUS_RUNNING, STATUS_DONE, STATUS_FAILED, STATUS_CANCELED):
                                card.status = STATUS_RUNNING
                                card.message = f"生成中（{card.done_jobs + 1}/{card.total_jobs}）"
                            if last_status.get(j["pid"]) != card.status:
                                last_status[j["pid"]] = card.status
                                self._emit(on_event, "card", card.id)
                            if stop_started and self._stop.is_set() and j["pid"] not in running_ids:
                                # 既不在队列也不在运行，也不在历史 → 可能已被别的进程清掉
                                self._finish(j, STATUS_CANCELED, "已取消", out_dir=None, on_event=on_event, stats=stats, jobs=jobs)
                            continue
                        status = entry.get("status") or {}
                        completed = bool(status.get("completed")) or str(status.get("status_str")) in ("success", "error")
                        if not completed:
                            continue
                        self._collect(j, entry, status, out_dir, on_event, stats, jobs)
                except Exception as e:
                    self._emit(on_event, "log", f"轮询出错：{e}")
                if jobs:
                    time.sleep(0.45)
        finally:
            for j in list(jobs):
                self._finish(j, STATUS_CANCELED if self._stop.is_set() else STATUS_FAILED, "已取消" if self._stop.is_set() else "未收到结果", out_dir=None, on_event=on_event, stats=stats, jobs=jobs)
            try:
                translator.flush()
            except Exception:
                pass
            self._emit(on_event, "batch", {"state": "done", **stats})
            self._busy = False

    # -------------------------------------------------------------- 收尾逻辑
    def _collect(self, j: dict, entry: dict, status: dict, out_dir: Path, on_event, stats: dict, jobs: list) -> None:
        card: Card = j["card"]
        ok = str(status.get("status_str")) == "success"
        images: list[dict] = []
        for node_out in (entry.get("outputs") or {}).values():
            if not isinstance(node_out, dict):
                continue
            for im in node_out.get("images") or []:
                if isinstance(im, dict) and im.get("filename"):
                    images.append(im)
        if ok and images:
            saved: list[str] = []
            for k, im in enumerate(images):
                try:
                    data = self.client.view(str(im.get("filename")), str(im.get("subfolder") or ""), str(im.get("type") or "output"))
                except Exception as e:
                    card.error = f"下载失败：{e}"
                    continue
                fname = str(im.get("filename"))
                name = f"{j['no']:02d}_{j['idx'] + 1:02d}_{fname}"
                try:
                    p = out_dir / name
                    p.write_bytes(data)
                    saved.append(str(p))
                except Exception as e:
                    card.error = f"保存失败：{e}"
                if saved:
                    self._emit(on_event, "image", {"path": saved[-1], "card_id": card.id, "no": j["no"], "idx": j["idx"], "seed": j["seed"]})
            if saved:
                card.outputs.extend(saved)
                card.seeds_used.append(j["seed"])
                card.done_jobs = len(card.seeds_used)
                card.progress = int(round(100 * card.done_jobs / max(1, card.total_jobs)))
                card.status = STATUS_RUNNING if card.done_jobs < card.total_jobs else STATUS_DONE
                card.message = f"{card.done_jobs}/{card.total_jobs}" + (" 完成" if card.status == STATUS_DONE else " 生成中")
                if card.status == STATUS_DONE:
                    card.finished_at = time.time()
                stats["done"] += 1
                self._emit(on_event, "card", card.id)
                jobs.remove(j)
                return
            # 下载全失败
            card.status = STATUS_FAILED
            card.error = card.error or "下载失败"
            card.message = card.error[:300]
            stats["failed"] += 1
            self._emit(on_event, "card", card.id)
            jobs.remove(j)
            return
        # 失败 / 被中断
        if _is_cancel_err(status) or (self._stop.is_set() and not ok):
            self._finish(j, STATUS_CANCELED, "已取消", out_dir=None, on_event=on_event, stats=stats, jobs=jobs)
        else:
            msg = _extract_error(status, entry)
            self._finish(j, STATUS_FAILED, msg, out_dir=None, on_event=on_event, stats=stats, jobs=jobs)

    def _finish(self, j: dict, state: str, message: str, out_dir, on_event, stats: dict, jobs: list) -> None:
        card: Card = j["card"]
        if j in jobs:
            jobs.remove(j)
        if state == STATUS_CANCELED:
            stats["canceled"] += 1
        elif state == STATUS_FAILED:
            stats["failed"] += 1
        card.error = message if state == STATUS_FAILED else ""
        # 同一张卡还有别的图没结束时，先不把它标成终态
        same_card_jobs = [x for x in jobs if x["card"] is card]
        has_more = bool(same_card_jobs)
        if state == STATUS_CANCELED and has_more:
            card.message = "部分已取消"
            card.status = STATUS_RUNNING
        else:
            card.status = state
            card.message = message[:300]
            if state != STATUS_CANCELED or not has_more:
                card.finished_at = time.time()
                if state == STATUS_CANCELED:
                    card.progress = int(round(100 * card.done_jobs / max(1, card.total_jobs))) if card.total_jobs else 0
        self._emit(on_event, "card", card.id)
