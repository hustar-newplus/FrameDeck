# -*- coding: utf-8 -*-
"""批量任务导入：CSV / TSV 表格、JSON / JSONL 任务文件，以及「投递文件夹」inbox。

一行 / 一条 JSON 就是一张卡，字段对应 Card：
    提示词, 负面, 张数, seed, 宽, 高
英文或中文列名都认；字段缺失用默认（张数 1，种子随机，宽高跟随模板）。
这里只做纯解析 / 文件搬运，不依赖 Qt，方便单元测试。
"""
from __future__ import annotations

import csv
import io
import json
import time
from pathlib import Path

from . import config

CARD_KEYS = ("prompt", "negative", "count", "seed", "width", "height")
ALIASES = {
    "prompt": ("提示词", "正向提示词", "正向", "提示", "prompt", "positive", "positive prompt", "tags", "text"),
    "negative": ("负面", "负面提示词", "反向提示词", "负向提示词", "negative", "negative prompt", "neg"),
    "count": ("张数", "数量", "张", "次数", "count", "n", "num", "images"),
    "seed": ("种子", "随机种子", "seed"),
    "width": ("宽", "宽度", "width", "w"),
    "height": ("高", "高度", "height", "h"),
}
_ALIAS = {a.casefold(): k for k, names in ALIASES.items() for a in names}
SIZE_MIN, SIZE_MAX, SIZE_STEP = 64, 8192, 8
INBOX_SUFFIXES = (".json", ".jsonl")


def _key(cell: str) -> str | None:
    return _ALIAS.get(str(cell or "").strip().lstrip("\ufeff").casefold())


def _row_to_card(values: dict, where: str) -> tuple[dict | None, list[str]]:
    """把一行字段校验 / 规范成 Card.from_dict 能吃的 dict；出错则跳过并给出原因。"""
    errs: list[str] = []
    prompt = str(values.get("prompt", "") or "").strip()
    if not prompt:
        errs.append(f"{where}：提示词为空，已跳过")
    negative = str(values.get("negative", "") or "").strip()

    count_raw = str(values.get("count", "") or "").strip()
    count = 1
    if count_raw:
        try:
            count = int(float(count_raw))
        except Exception:
            errs.append(f"{where}：张数「{count_raw}」不是整数（应为 1–99）")
            count = -1
        if count != -1 and not (1 <= count <= 99):
            errs.append(f"{where}：张数「{count_raw}」超出范围（应为 1–99）")
            count = -1

    seed_raw = str(values.get("seed", "") or "").strip()
    seed: int | None = None
    if seed_raw:
        try:
            seed = int(float(seed_raw))
        except Exception:
            errs.append(f"{where}：seed「{seed_raw}」不是整数")
            seed = -1
        if seed is not None and seed < 0:
            if seed != -1:
                errs.append(f"{where}：seed 不能是负数")
            seed = None

    w_raw = str(values.get("width", "") or "").strip()
    h_raw = str(values.get("height", "") or "").strip()
    width = height = 0
    if bool(w_raw) != bool(h_raw):
        errs.append(f"{where}：宽和高要一起填，或者都留空跟随模板")
    elif w_raw and h_raw:
        try:
            w, h = int(float(w_raw)), int(float(h_raw))
        except Exception:
            errs.append(f"{where}：宽 / 高「{w_raw} × {h_raw}」不是整数")
        else:
            ok = True
            for label, v in (("宽", w), ("高", h)):
                if not (SIZE_MIN <= v <= SIZE_MAX):
                    errs.append(f"{where}：{label}「{v}」超出范围（应为 64–8192）")
                    ok = False
            if ok:
                # 和卡片的手动输入一致：向下取整到 8 的倍数
                width, height = max(SIZE_MIN, w - w % SIZE_STEP), max(SIZE_MIN, h - h % SIZE_STEP)

    if errs:
        return None, errs
    card = {
        "prompt": prompt,
        "negative": negative,
        "neg_mode": "custom" if negative else "default",
        "count": count,
        "seed_mode": "fixed" if seed is not None else "random",
        "seed": int(seed or 0),
        "size_mode": "custom" if width else "template",
        "width": width,
        "height": height,
    }
    return card, []


def parse_csv_text(text: str) -> tuple[list[dict], list[str]]:
    """解析 CSV / TSV 文本。

    - 分隔符自动判断：首行（首个非空行）含 Tab 就当 TSV，否则按逗号（用 csv 模块，支持带引号的逗号、换行）。
    - 有表头：按中英文列名映射（提示词 / prompt、负面 / negative、张数 / count、seed、宽 / width、高 / height），顺序随意。
    - 没表头：按位置解释 `提示词, 负面, 张数, seed, 宽, 高`（后面的列可省）。
    返回 (cards, errors)：cards 是可直接 Card.from_dict 的 dict 列表；errors 是「第 N 行：原因」。
    """
    raw = (text or "").lstrip("\ufeff")
    lines = [ln for ln in raw.splitlines() if ln.strip()]
    if not lines:
        return [], []
    delimiter = "\t" if "\t" in lines[0] else ","
    rows = [r for r in csv.reader(io.StringIO(raw), delimiter=delimiter) if any((c or "").strip() for c in r)]
    if not rows:
        return [], []

    first_keys = [_key(c) for c in rows[0]]
    header: dict[str, int] = {}
    if any(first_keys):
        for idx, k in enumerate(first_keys):
            if k and k not in header:
                header[k] = idx
        start = 1
    else:
        # 没有表头：按位置，第一列是提示词
        for idx, k in enumerate(CARD_KEYS):
            header[k] = idx
        start = 0

    cards: list[dict] = []
    errors: list[str] = []
    for i, cells in enumerate(rows[start:], start=start):
        values = {k: (cells[idx] if idx < len(cells) else "") for k, idx in header.items()}
        card, errs = _row_to_card(values, f"第 {i + 1} 行")
        if card is not None:
            cards.append(card)
        errors.extend(errs)
    return cards, errors


def parse_json_tasks(text: str, jsonl: bool = False) -> tuple[list[dict], list[str]]:
    """解析 JSON / JSONL 任务。

    - JSON：顶层是对象数组，或 {"cards": [...]} / {"tasks": [...]} / {"items": [...]}，或单个任务对象。
    - JSONL：每行一个 JSON 对象（空行忽略）。
    每个对象的键同 CSV：prompt/positive/提示词、negative、count/张数、seed、width/height（宽、高）。
    """
    raw = (text or "").lstrip("\ufeff")
    items: list[tuple[str, object]] = []
    errors: list[str] = []
    if jsonl:
        for i, line in enumerate(raw.splitlines(), 1):
            if not line.strip():
                continue
            try:
                items.append((f"第 {i} 行", json.loads(line)))
            except Exception as e:  # noqa: BLE001
                errors.append(f"第 {i} 行：不是合法的 JSON（{e}）")
    else:
        try:
            data = json.loads(raw)
        except Exception as e:  # noqa: BLE001
            return [], [f"文件不是合法的 JSON：{e}"]
        if isinstance(data, dict):
            for k in ("cards", "tasks", "items"):
                if k in data:
                    data = data[k]
                    break
        if isinstance(data, dict):
            data = [data]
        if not isinstance(data, list):
            return [], ["JSON 顶层应为对象数组，或 {\"cards\": [...]}"]
        items = [(f"第 {i} 项", o) for i, o in enumerate(data, 1)]

    cards: list[dict] = []
    for where, obj in items:
        if not isinstance(obj, dict):
            errors.append(f"{where}：应为 JSON 对象")
            continue
        values: dict[str, str] = {}
        for k, v in obj.items():
            key = _key(k)
            if key and key not in values:
                values[key] = "" if v is None else str(v)
        card, errs = _row_to_card(values, where)
        if card is not None:
            cards.append(card)
        errors.extend(errs)
    return cards, errors


# --------------------------------------------------------------------------- #
# 投递文件夹（inbox）：脚本把 .json / .jsonl 丢进 FrameDeck_Data/inbox/，FrameDeck 自动读成任务卡
# --------------------------------------------------------------------------- #
def inbox_dir() -> Path:
    return config.app_data_dir() / "inbox"


def scan_inbox(min_age: float = 1.0, now: float | None = None) -> list[tuple[Path, list[dict], list[str]]]:
    """扫描投递文件夹里「已经写完」的任务文件并解析（不移动文件）。

    - 只看 inbox 顶层的 *.json / *.jsonl；子目录 done/ failed/ 不扫。
    - 刚写入不到 min_age 秒的文件先跳过，避免读到脚本正在写一半的内容。
    - 返回 [(path, cards, errors)]。
    """
    d = inbox_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: BLE001
        return []
    now = time.time() if now is None else now
    out: list[tuple[Path, list[dict], list[str]]] = []
    try:
        paths = sorted(d.iterdir(), key=lambda p: p.name)
    except Exception:  # noqa: BLE001
        return []
    for p in paths:
        try:
            if not p.is_file() or p.suffix.lower() not in INBOX_SUFFIXES:
                continue
            if now - p.stat().st_mtime < min_age:
                continue
            text = p.read_text(encoding="utf-8-sig", errors="replace")
            if p.suffix.lower() == ".jsonl":
                cards, errors = parse_json_tasks(text, jsonl=True)
            else:
                cards, errors = parse_json_tasks(text, jsonl=False)
        except Exception as e:  # noqa: BLE001
            cards, errors = [], [f"读取失败：{e}"]
        out.append((p, cards, errors))
    return out


def archive_inbox(path: Path, ok: bool) -> Path:
    """把处理过的任务文件挪到 inbox/done（全部成功）或 inbox/failed（有错误）；重名时加时间戳。"""
    path = Path(path)
    sub = "done" if ok else "failed"
    target_dir = path.parent / sub
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / path.name
    if target.exists():
        target = target_dir / f"{path.stem}_{time.strftime('%H%M%S')}{path.suffix}"
        n = 1
        while target.exists():
            target = target_dir / f"{path.stem}_{time.strftime('%H%M%S')}_{n}{path.suffix}"
            n += 1
    try:
        path.replace(target)
    except Exception:  # noqa: BLE001
        import shutil
        shutil.move(str(path), str(target))
    return target
