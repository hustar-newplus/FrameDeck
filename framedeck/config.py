"""路径、默认设置与 JSON 读写。"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from . import secrets

APP_NAME = "FrameDeck"              # 英文名（1.3 起由 BatchDeck 改名）
APP_TITLE = "画格"                 # 中文名
APP_SUBTITLE = "出图任务台"
VERSION = "1.8.1"
DATA_DIR_NAME = "FrameDeck_Data"   # 绿色版数据目录：建在程序（exe）所在目录下
# 多窗口：每个窗口占一个「槽位」。槽位 1 = 主窗口（settings.json / drafts.json）；
# 槽位 n（2..8）= 副窗口，用各自的 settings_n.json / drafts_n.json，互不覆盖；首次打开只沿用主窗口的设置，不继承任务台/模板。
MAX_SLOTS = 8
_window_slot: int = 1
# 改名前（1.2 及以前）的目录名：同级还有旧的 BatchDeck_Data 时自动搬进新目录；%APPDATA% 里的旧数据同理。
LEGACY_PORTABLE_DIR_NAMES = ("BatchDeck_Data",)
LEGACY_APPDATA_NAME = "BatchDeck"

# 统一的 AI 接口（OpenAI 兼容的 /chat/completions）：翻译、写提示词、搭工作流共用这一套
DEFAULT_AI = {
    "preset": "deepseek",               # deepseek | openai | ollama | custom
    "base": "https://api.deepseek.com/v1",
    "key": "",
    "model": "deepseek-chat",
    "temperature": 0.7,                 # 写词 / 搭方案时的发散度
}

AI_PRESETS = [
    ("deepseek", "DeepSeek（官方）", "https://api.deepseek.com/v1", "deepseek-chat"),
    ("openai", "OpenAI", "https://api.openai.com/v1", "gpt-4o-mini"),
    ("ollama", "本地 Ollama（无需 Key）", "http://127.0.0.1:11434/v1", "qwen3:8b"),
    ("custom", "自定义 / 其他 OpenAI 兼容接口", "", ""),
]

DEFAULT_TRANSLATE = {
    "custom_mode": "none",          # none | openai | deepl
    "openai_base": "https://api.deepseek.com/v1",
    "openai_key": "",
    "openai_model": "deepseek-chat",
    "deepl_key": "",
    # 三个免费在线翻译引擎默认全部关闭：不勾选就绝不把提示词发给第三方。
    # 默认的「中文对照」只用本地离线词典（约 230 个常用 tag），不联网。
    "free_mymemory": False,
    "free_google": False,
    "free_youdao": False,
    "engines_ack": True,            # 用户是否已就「在线翻译引擎」做过选择（新装 = 已确认默认关闭；旧版设置没有这个键 → 自动关掉三个在线引擎）
    "libre_url": "",
    "libre_key": "",
    "use_translation": True,
    "api_translate": False,         # 保险：默认不拿 AI 接口做翻译，显式勾选才用（会消耗额度）
}

# 这些键里放的是密钥 / Key：保存时用 Windows DPAPI 加密，读取时解密，绝不以明文落盘
_TRANSLATE_SECRET_KEYS = ("openai_key", "deepl_key", "libre_key")

DEFAULT_SETTINGS = {
    "comfy_url": "",
    "output_dir": "",
    "launcher_standard": "",
    "launcher_lowvram": "",
    "ai": DEFAULT_AI,
    "translate": DEFAULT_TRANSLATE,
}

# 内置模板的三档「省显存套餐」。默认是最轻的一档：6 GB 显存 / 8 GB 内存的机器也能跑；
# 第一次连上某台机器时，会按那台机器的显存 / 内存自动选一档（见 suggest_tier）。
TIERS = {
    "light": {
        "label": "轻量档", "hint": "6 GB 级显存 / 8 GB 内存也能跑",
        "width": 768, "height": 768, "steps": 20, "cfg": 6.0,
        "sampler_name": "dpmpp_2m", "scheduler": "karras",
    },
    "standard": {
        "label": "标准档", "hint": "8–11 GB 显存",
        "width": 1024, "height": 1024, "steps": 24, "cfg": 7.0,
        "sampler_name": "dpmpp_2m", "scheduler": "karras",
    },
    "high": {
        "label": "高配档", "hint": "12 GB 显存及以上",
        "width": 1024, "height": 1024, "steps": 28, "cfg": 7.0,
        "sampler_name": "dpmpp_2m", "scheduler": "karras",
    },
}
TIER_KEYS = ("light", "standard", "high")
_TIER_VALUE_KEYS = ("width", "height", "steps", "cfg", "sampler_name", "scheduler")

DEFAULT_BUILTIN = {"ckpt": "", **{k: TIERS["light"][k] for k in _TIER_VALUE_KEYS}}


def tier_values(tier: str) -> dict:
    """某一档对应的模板参数；不认识的档位按最轻的来。"""
    t = TIERS.get(tier) or TIERS["light"]
    return {k: t[k] for k in _TIER_VALUE_KEYS}


def suggest_tier(vram_total, ram_total=None) -> str:
    """按本机显存 / 内存给内置模板选一档。

    - 读不到显存（没有 CUDA / 信息缺失）：按最保守的轻量档；
    - 显存不到 7.5 GB（6 GB 级显卡）：轻量档；
    - 内存只有 8 GB 左右：不管显存多大都走轻量档（模型搬运时内存也吃紧）；
    - 显存 8–11 GB：标准档；12 GB 及以上：高配档。
    """
    try:
        v = float(vram_total or 0)
    except (TypeError, ValueError):
        v = 0.0
    try:
        r = float(ram_total or 0)
    except (TypeError, ValueError):
        r = 0.0
    if v <= 0:
        return "light"
    gb = v / (1024 ** 3)
    ram_gb = r / (1024 ** 3) if r > 0 else 0.0
    if gb < 7.5:
        return "light"
    if ram_gb and ram_gb <= 8.5:
        return "light"
    if gb < 12:
        return "standard"
    return "high"


def tier_spec_text(tier: str) -> str:
    """「轻量档（768×768 · 20 步 · CFG 6）」这样的一句话。"""
    t = TIERS.get(tier) or TIERS["light"]
    key = tier if tier in TIERS else "light"
    return f"{t['label']}（{t['width']}×{t['height']} · {t['steps']} 步 · CFG {t['cfg']:g}）"


def clean_device_name(name: str) -> str:
    """把 'cuda:0 NVIDIA GeForce RTX 4060 Laptop GPU : cudaMallocAsync' 这种清洗成好看的显卡名。"""
    s = str(name or "").strip().split(" : ")[0].strip()
    for prefix in ("cuda:0 ", "cuda:1 ", "mps:0 ", "xpu:0 ", "privateuseone:0 "):
        if s.startswith(prefix):
            s = s[len(prefix):].strip()
    return s


def _gb_text(n, unit="GB") -> str:
    try:
        v = float(n or 0) / (1024 ** 3)
    except (TypeError, ValueError):
        return ""
    if v <= 0:
        return ""
    if abs(v - round(v)) < 0.08:
        return f"{int(round(v))} {unit}"
    return f"{v:.1f} {unit}"


def auto_tier_hint(at: dict) -> str:
    """把 auto_tier 记录（设备 / 显存 / 内存 / 档位）拼成一句给人看的说明。"""
    at = at or {}
    parts = []
    dev = clean_device_name(at.get("device") or "")
    if dev:
        parts.append(dev)
    v = _gb_text(at.get("vram_total"))
    if v:
        parts.append(v + " 显存")
    r = _gb_text(at.get("ram_total"), "GB 内存")
    if r:
        parts.append(r)
    head = " · ".join(parts)
    spec = tier_spec_text(at.get("tier") or "light")
    return f"已按本机自动分档：{head} → {spec}" if head else f"已按本机自动分档：{spec}"


def program_dir() -> Path:
    """程序所在目录：打包后是 exe 所在目录；源码运行时是项目根目录（comfyui/）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def app_data_dir() -> Path:
    """数据目录（绿色版，不写 C 盘用户目录）。

    - 环境变量 FRAMEDECK_DATA_DIR 优先（测试 / 自检用）；
    - 否则为程序所在目录下的 FrameDeck_Data：settings.json、drafts.json、
      translate_cache.json、results\\ 都放这里。目录在第一次用到时才创建。
    """
    env = os.environ.get("FRAMEDECK_DATA_DIR") or os.environ.get("BATCHDECK_DATA_DIR")
    p = Path(env) if env else program_dir() / DATA_DIR_NAME
    p.mkdir(parents=True, exist_ok=True)
    if not env:
        _migrate_portable(p)      # 先看同目录有没有改名前留下的 BatchDeck_Data
        _migrate_legacy(p)        # 再看更早的 %APPDATA%\\BatchDeck
    return p


def _migrate_portable(target: Path) -> None:
    """1.3 改名（BatchDeck → FrameDeck）：把 exe 旁边旧的 BatchDeck_Data 整个搬进 FrameDeck_Data。

    目标目录里已经有 settings.json 或 drafts.json 时不搬（避免覆盖新数据）；
    搬的时候逐项移动，旧的 results 里已有的图也一起带走，全部成功后删掉旧目录；任何一步失败就保留旧目录。
    """
    try:
        if (target / "settings.json").exists() or (target / "drafts.json").exists():
            return
        for name in LEGACY_PORTABLE_DIR_NAMES:
            old = target.parent / name
            if not old.is_dir():
                continue
            if old.resolve() == target.resolve():
                continue
            ok = True
            for src in list(old.iterdir()):
                dst = target / src.name
                try:
                    if dst.exists():
                        if src.is_dir() and dst.is_dir():
                            for f in src.iterdir():
                                if not (dst / f.name).exists():
                                    shutil.move(str(f), str(dst / f.name))
                        continue
                    shutil.move(str(src), str(dst))
                except OSError:
                    ok = False
            if ok:
                shutil.rmtree(old, ignore_errors=True)
    except Exception:
        pass


def _legacy_data_dir() -> Path | None:
    """1.2 之前的数据目录 %APPDATA%\\BatchDeck（只用于一次性搬迁）。"""
    base = os.environ.get("APPDATA")
    if not base:
        return None
    old = Path(base) / LEGACY_APPDATA_NAME
    return old if old.is_dir() else None


def _migrate_legacy(target: Path) -> None:
    """更早的绿色版之前，数据放在 %APPDATA%\\BatchDeck；第一次用绿色版目录时把那里的数据搬过来（拷完再删旧的）。

    只搬配置文件（settings.json / drafts.json / translate_cache.json），
    旧 results 里若还有图也一并搬；任何一步失败就保留旧目录不动。
    """
    try:
        old = _legacy_data_dir()
        if not old:
            return
        if old.resolve() == target.resolve():
            return
        if (target / "settings.json").exists() and (target / "drafts.json").exists():
            return
        ok = True
        for name in ("settings.json", "drafts.json", "translate_cache.json"):
            src, dst = old / name, target / name
            if src.is_file() and not dst.exists():
                try:
                    shutil.copy2(src, dst)
                except OSError:
                    ok = False
        old_results, new_results = old / "results", target / "results"
        if old_results.is_dir():
            for f in old_results.iterdir():
                if f.is_file() and not (new_results / f.name).exists():
                    try:
                        new_results.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(f, new_results / f.name)
                    except OSError:
                        ok = False
        if ok:
            shutil.rmtree(old, ignore_errors=True)
    except Exception:
        pass


def results_root() -> Path:
    p = app_data_dir() / "results"
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_json(path: Path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return copy.deepcopy(default)


def save_json(path: Path, data) -> bool:
    """原子写：先写临时文件再替换，写到一半崩溃也不会把原文件写坏。"""
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
            return True
        finally:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
    except Exception:
        return False


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_settings() -> dict:
    raw = load_json(settings_file(), {})
    if not isinstance(raw, dict):
        raw = {}
    s = _merge(DEFAULT_SETTINGS, raw)
    s["ai"] = _merge(DEFAULT_AI, s.get("ai") or {})
    # 翻译子项也做一次合并，防止旧版本缺键
    s["translate"] = _merge(DEFAULT_TRANSLATE, s.get("translate") or {})
    # 1.7.1 隐私默认值迁移：旧版默认把三个免费在线引擎设为开，用户没有主动选过。
    # 旧设置里没有 engines_ack 这个键 → 视为没做过选择 → 强制关掉（用户之后在设置里亲手勾选会连同 engines_ack 一起存盘，不再被重置）。
    old_tr = raw.get("translate")
    if isinstance(old_tr, dict) and "engines_ack" not in old_tr:
        s["translate"]["free_mymemory"] = False
        s["translate"]["free_google"] = False
        s["translate"]["free_youdao"] = False
    # 1.0 的 API 配置只放在「翻译」里：读旧设置时自动搬进统一 AI 接口，不丢 Key
    if not isinstance(raw.get("ai"), dict):
        old = raw.get("translate") or {}
        if old.get("openai_base") and old.get("openai_model"):
            s["ai"]["base"] = str(old.get("openai_base") or "")
            s["ai"]["key"] = str(old.get("openai_key") or "")
            s["ai"]["model"] = str(old.get("openai_model") or "")
            if old.get("custom_mode") == "openai":
                s["ai"]["preset"] = "custom"
    # ---- 密钥解密：磁盘上应为 dpapi:v1:…（老版本留下的明文也能读）；解不开的密文当空 Key 处理
    raw_ai = raw.get("ai") if isinstance(raw.get("ai"), dict) else {}
    raw_tr = raw.get("translate") if isinstance(raw.get("translate"), dict) else {}
    s["ai"]["key"] = secrets.unprotect(str(s["ai"].get("key") or ""))
    for k in _TRANSLATE_SECRET_KEYS:
        if s["translate"].get(k):
            s["translate"][k] = secrets.unprotect(str(s["translate"][k]))
    # ---- 自动升级：发现磁盘上还是明文 Key（老版本留下的）→ 立刻用密文重写一次
    try:
        plain_on_disk = False
        for val in [raw_ai.get("key")] + [raw_tr.get(k) for k in _TRANSLATE_SECRET_KEYS]:
            if isinstance(val, str) and val.strip() and not secrets.is_protected(val):
                plain_on_disk = True
        if plain_on_disk and secrets.available():
            save_settings(s)
    except Exception:  # noqa: BLE001
        pass
    return s


def _seal_secrets(settings: dict) -> dict:
    """返回一份副本：把 Key 类字段加密后再落盘（不动调用方手里的明文对象）。"""
    out = copy.deepcopy(settings)
    ai = out.get("ai")
    if isinstance(ai, dict) and ai.get("key"):
        ai["key"] = secrets.protect(str(ai.get("key")))
    tr = out.get("translate")
    if isinstance(tr, dict):
        for k in _TRANSLATE_SECRET_KEYS:
            if tr.get(k):
                tr[k] = secrets.protect(str(tr.get(k)))
    return out


def save_settings(settings: dict):
    save_json(settings_file(), _seal_secrets(settings))


def load_drafts() -> dict:
    d = load_json(drafts_file(), {})
    return d if isinstance(d, dict) else {}


def save_drafts(d: dict):
    save_json(drafts_file(), d)


# --------------------------------------------------------------------------- #
# 多窗口槽位：主窗口照旧用 settings.json / drafts.json，副窗口用带 _N 后缀的文件
# --------------------------------------------------------------------------- #
def get_slot() -> int:
    """当前进程的窗口槽位：1 = 主窗口，2..MAX_SLOTS = 副窗口。"""
    return int(_window_slot)


def set_slot(slot: int) -> None:
    """设置当前窗口用哪个槽位（只影响本进程的读写路径）。"""
    global _window_slot
    try:
        n = int(slot)
    except Exception:
        n = 1
    _window_slot = n if 1 <= n <= MAX_SLOTS else 1


def _slot_suffix(slot: int | None = None) -> str:
    n = _window_slot if slot is None else int(slot)
    return "" if n <= 1 else f"_{n}"


def settings_file(slot: int | None = None) -> Path:
    return app_data_dir() / f"settings{_slot_suffix(slot)}.json"


def drafts_file(slot: int | None = None) -> Path:
    return app_data_dir() / f"drafts{_slot_suffix(slot)}.json"


def ensure_slot_files(slot: int) -> None:
    """第一次开副窗口时，只把主窗口的 settings.json 复制一份成 settings_N（AI 接口、输出目录、启动脚本这些不用重配）。

    任务台和模板（drafts.json）**不复制**：副窗口是一张空任务台 + 默认的内置模板，自己载入要跑的工作流。
    之后两边各存各的；已经存在的 *_N 文件绝不覆盖。主窗口文件不存在时什么都不做（副窗口就用默认值）。
    """
    n = int(slot)
    if n <= 1:
        return
    try:
        src = app_data_dir() / "settings.json"
        dst = settings_file(n)
        if not dst.exists() and src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    except Exception:
        # 复制失败不该拦着窗口打开：副窗口顶多从默认设置开始
        pass
