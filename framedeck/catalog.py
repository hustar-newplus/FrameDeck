"""本机可用模型 / LoRA 的清单与分类（只读 ComfyUI 的 /object_info，不访问磁盘、不下载任何东西）。

用途：FrameDeck「模型清单」窗口 + 「复制清单」文本。

  * 模型：Checkpoint（ckpt_name）、UNET / GGUF（unet_name，如 UnetLoaderGGUF）、其他权重（.pth 等，单列）
  * 附加：CLIP / 文本编码器、CLIPLoader 类型、VAE（只列出来，方便核对链路缺什么）
  * LoRA：lora_name，并按「模型家族」分类

LoRA 分类优先级：
  1) 子文件夹的第一层：ANIMA\\xxx → ANIMA 族；K2\\xxx → Krea 2 族；
     其它没登记过的文件夹（如 Styles\\xxx）自成一族；嵌套的 K2\\BODY\\xxx 仍按第一层 K2 算。
  2) 根目录的 LoRA 看文件名关键词（illustrious / ill / illust、flux、pony、qwen…）。
  3) 都不匹配 → 「未分类 LoRA」。

模型分类：文件名关键词（animagine、anima、illustrious、krea、flux、pony、qwen、moss、minimax…）；
不认识的模型按「名字里的第一个品牌词」自动成族（比如 mystery-model → Mystery），所以以后
新出的模型家族不用登记也能各自归到一起。某个文件夹名恰好等于这个品牌词时，两族会合并。
"""
from __future__ import annotations

import re
from typing import Any

from .comfy_client import _flatten_options, collect_options

ALL_FAMILIES = "__all__"

# 每个家族：id / 显示名 / 子串命中 / 词元命中（按非字母数字切词后整词比较）/ 认得的 LoRA 子文件夹名
_FAMILIES: list[dict[str, Any]] = [
    {"id": "animagine", "label": "Animagine XL", "substr": ("animagine",), "tokens": {"animagine"}, "folders": {"animagine"}},
    {"id": "anima", "label": "ANIMA", "substr": (), "tokens": {"anima"}, "folders": {"anima"}},
    {"id": "illustrious", "label": "Illustrious / NoobAI", "substr": ("illustrious", "noobai"), "tokens": {"ill", "illust", "noob", "noobai"}, "folders": {"illustrious", "ill", "noobai"}},
    {"id": "krea2", "label": "Krea 2（K2）", "substr": ("krea",), "tokens": {"k2", "krea"}, "folders": {"k2", "krea2", "krea"}},
    {"id": "pony", "label": "Pony", "substr": ("pony",), "tokens": {"pony"}, "folders": {"pony"}},
    {"id": "qwen", "label": "Qwen-Image", "substr": ("qwen",), "tokens": {"qwen", "qwenimage"}, "folders": {"qwen", "qwenimage"}},
    {"id": "flux", "label": "FLUX", "substr": ("flux",), "tokens": {"flux"}, "folders": {"flux"}},
    {"id": "sdxl", "label": "SDXL 通用", "substr": ("sdxl", "sd_xl"), "tokens": {"xl", "sdxl"}, "folders": {"sdxl", "xl"}},
    {"id": "sd15", "label": "SD 1.5", "substr": ("sd15", "sd1.5", "sd_1.5", "sd-v1", "v1-5", "v1_5"), "tokens": {"sd15"}, "folders": {"sd15", "sd1.5", "sd1_5"}},
    {"id": "sd3", "label": "SD 3 / 3.5", "substr": ("sd3.5", "sd3_5", "sd3-", "sd_3", "sd3."), "tokens": {"sd3", "sd35"}, "folders": {"sd3", "sd35", "sd3.5"}},
    {"id": "moss", "label": "MOSS", "substr": ("moss",), "tokens": {"moss"}, "folders": {"moss"}},
    {"id": "minimax", "label": "MiniMax", "substr": ("minimax", "hailuo"), "tokens": {"minimax", "hailuo"}, "folders": {"minimax", "hailuo"}},
    {"id": "wan", "label": "Wan", "substr": ("wan2.1", "wan2.2", "wan2_1", "wan2_2", "wan_2", "wan2-"), "tokens": {"wan", "wan2", "wan21", "wan22", "wanvideo"}, "folders": {"wan", "wan2", "wan2.1", "wan2.2"}},
    {"id": "hunyuan", "label": "Hunyuan", "substr": ("hunyuan",), "tokens": {"hunyuan"}, "folders": {"hunyuan"}},
    {"id": "ltx", "label": "LTX-Video", "substr": ("ltx",), "tokens": {"ltx"}, "folders": {"ltx"}},
    {"id": "cogvideo", "label": "CogVideo", "substr": ("cogvideo",), "tokens": {"cogvideo"}, "folders": {"cogvideo"}},
    {"id": "hidream", "label": "HiDream", "substr": ("hidream",), "tokens": {"hidream"}, "folders": {"hidream"}},
    {"id": "chroma", "label": "Chroma", "substr": ("chroma",), "tokens": {"chroma"}, "folders": {"chroma"}},
    {"id": "lumina", "label": "Lumina", "substr": ("lumina",), "tokens": {"lumina"}, "folders": {"lumina"}},
    {"id": "kolors", "label": "Kolors", "substr": ("kolors",), "tokens": {"kolors"}, "folders": {"kolors"}},
    {"id": "zimage", "label": "Z-Image", "substr": ("z-image", "zimage", "z_image"), "tokens": {"zimage"}, "folders": {"zimage", "z-image"}},
    {"id": "seedream", "label": "Seedream", "substr": ("seedream",), "tokens": {"seedream"}, "folders": {"seedream"}},
    {"id": "seedance", "label": "Seedance", "substr": ("seedance",), "tokens": {"seedance"}, "folders": {"seedance"}},
    {"id": "ernie", "label": "ERNIE-Image", "substr": ("ernie",), "tokens": {"ernie"}, "folders": {"ernie"}},
    {"id": "longcat", "label": "LongCat", "substr": ("longcat",), "tokens": {"longcat"}, "folders": {"longcat"}},
    {"id": "cosmos", "label": "Cosmos", "substr": ("cosmos",), "tokens": {"cosmos"}, "folders": {"cosmos"}},
]

_LABEL = {f["id"]: f["label"] for f in _FAMILIES}
_ORDER = {f["id"]: i for i, f in enumerate(_FAMILIES)}
AUX_FAMILY = "auxweights"
AUX_LABEL = "其他权重（非生图 Checkpoint）"
AUX_EXTS = (".pth", ".pt", ".bin")
_VAE_EXTS = (".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".sft", ".gguf")
_FOLDER_ALIAS: dict[str, str] = {}
for _f in _FAMILIES:
    for _folder in _f["folders"]:
        _FOLDER_ALIAS.setdefault(_folder, _f["id"])

# 给「不认识的模型名」取品牌词时要跳过的通用词
_BRAND_STOP = {
    "model", "models", "image", "images", "img", "edit", "editing", "dev", "base", "lite", "mini", "pro", "max",
    "turbo", "flash", "distill", "distilled", "fp8", "fp16", "bf16", "fp32", "scaled", "scale", "safetensors",
    "gguf", "ckpt", "pth", "bin", "q2", "q3", "q4", "q5", "q6", "q7", "q8", "q4km", "iq4xs", "iq3", "k", "m", "s",
    "v1", "v2", "v3", "v4", "v5", "v01", "v10", "v11", "v12", "v20", "xl", "lora", "checkpoint", "sampler",
    "text", "encoder", "vae", "video", "audio", "tts", "plus", "ultra", "large", "small", "full", "final", "new",
    "test", "preview", "inpaint", "refiner", "unet", "comfyui", "official", "release", "merge", "merged",
}


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", str(text).lower()) if t]


def _stem(name: str) -> str:
    base = str(name).replace("\\", "/").split("/")[-1]
    low = base.lower()
    for ext in (".safetensors", ".gguf", ".ckpt", ".pt", ".pth", ".bin", ".sft"):
        if low.endswith(ext):
            return base[: -len(ext)]
    return base


def _classify_text(name: str) -> str | None:
    """按文件名关键词认家族；认不出返回 None。"""
    low = str(name).replace("\\", "/").lower()
    toks = set(_tokens(low))
    for fam in _FAMILIES:
        if any(s in low for s in fam["substr"]):
            return fam["id"]
        if toks & fam["tokens"]:
            return fam["id"]
    return None


def _brand(name: str) -> str | None:
    """认不出的模型名 → 取第一个像品牌名的词（mystery-model-x → mystery）。"""
    toks = _tokens(_stem(name))
    for t in toks:
        if t.isdigit() or t in _BRAND_STOP:
            continue
        return t
    return None


def _auto_label(token: str) -> str:
    # 已知家族显示名（如 moss → MOSS、minimax → MiniMax）直接沿用；否则短词全大写，长词首字母大写
    if token in _LABEL:
        return _LABEL[token]
    return token.upper() if len(token) <= 6 else token.capitalize()


def _collect_by_class(object_info: dict | None, want_class, want_inputs) -> list[str]:
    """按「节点类名」+「输入名」收集下拉选项（去重、保序）。"""
    seen: set[str] = set()
    out: list[str] = []
    for cname, nd in (object_info or {}).items():
        if not isinstance(nd, dict) or not want_class(str(cname)):
            continue
        inp = nd.get("input") or {}
        for section in ("required", "optional"):
            for iname, spec in (inp.get(section) or {}).items():
                if not want_inputs(str(iname)):
                    continue
                for o in _flatten_options(spec):
                    if o not in seen:
                        seen.add(o)
                        out.append(o)
    return out


def _is_unet_loader(cname: str) -> bool:
    low = cname.lower()
    return "unetloader" in low or "diffusionmodelloader" in low


def _is_clip_loader(cname: str) -> bool:
    low = cname.lower()
    return low == "cliploader" or low.endswith("cliploader")


def classify_lora(name: str) -> tuple[str | None, str | None, str]:
    """返回 (family_id, folder, label_hint)。

    - 子文件夹已登记：("animagine", None, "") 之类；
    - 子文件夹没登记：("dir:<folder>", "<folder>", "") —— 自成一族；
    - 根目录文件：命中关键词返回 (fid, None, "")；否则 (None, None, "")（未分类）。
    """
    path = str(name).replace("\\", "/")
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2:
        folder = parts[0].strip()
        fl = folder.lower()
        fid = _FOLDER_ALIAS.get(fl)
        if fid:
            return fid, None, ""
        return "dir:" + fl, folder, ""
    fid = _classify_text(parts[-1] if parts else name)
    return fid, None, ""


def build_catalog(object_info: dict | None) -> dict:
    """从 /object_info 整理出模型 / LoRA 清单（带家族分组）。object_info 为空也能安全调用。"""
    oi = object_info if isinstance(object_info, dict) else {}
    available = bool(oi)

    ckpts = collect_options(oi, "ckpt_name")
    # checkpoints 目录里常混着 depth_anything / gmflow 这类给 ControlNet 用的 .pth：不是生图 Checkpoint，单列成「其他权重」
    aux = [n for n in ckpts if n.lower().endswith(AUX_EXTS)]
    ckpts = [n for n in ckpts if not n.lower().endswith(AUX_EXTS)]
    unets = _collect_by_class(oi, _is_unet_loader, lambda i: i in ("unet_name", "model_name", "unet_name_gguf"))
    # 已经作为 UNET 出现的名字就不再算成第二个模型
    unets = [u for u in unets if u not in ckpts]
    loras = collect_options(oi, "lora_name")
    clips = _collect_by_class(oi, _is_clip_loader, lambda i: i.startswith("clip_name"))
    vaes = _collect_by_class(oi, lambda c: c.lower() == "vaeloader", lambda i: i == "vae_name")
    # VAE 列表里常混着 taesd / taef1 / taesdxl / pixel_space 这些内置别名（不是文件）；有真实文件时只列真实文件
    real_vaes = [v for v in vaes if v.lower().endswith(_VAE_EXTS)]
    if real_vaes:
        vaes = real_vaes
    clip_types: list[str] = []
    nd = oi.get("CLIPLoader")
    if isinstance(nd, dict):
        inp = nd.get("input") or {}
        for section in ("required", "optional"):
            clip_types += _flatten_options((inp.get(section) or {}).get("type"))

    found: dict[str, dict[str, Any]] = {}

    def ensure(fid: str, label: str, order: int) -> dict[str, Any]:
        if fid not in found:
            found[fid] = {"id": fid, "label": label, "models": [], "loras": [], "_order": order}
        return found[fid]

    models: list[dict[str, Any]] = []
    for name in ckpts:
        fid = _classify_text(name)
        if fid:
            fam = ensure(fid, _LABEL[fid], _ORDER[fid])
        else:
            brand = _brand(name)
            if brand:
                fid = "auto:" + brand
                fam = ensure(fid, _auto_label(brand), 500)
            else:
                fid = "other"
                fam = ensure(fid, "其他 / 未分类", 2000)
        item = {"name": name, "kind": "checkpoint", "kind_label": "Checkpoint", "family": fid, "family_label": fam["label"]}
        fam["models"].append(item)
        models.append(item)

    for name in unets:
        fid = _classify_text(name)
        if fid:
            fam = ensure(fid, _LABEL[fid], _ORDER[fid])
        else:
            brand = _brand(name)
            if brand:
                fid = "auto:" + brand
                fam = ensure(fid, _auto_label(brand), 500)
            else:
                fid = "other"
                fam = ensure(fid, "其他 / 未分类", 2000)
        item = {"name": name, "kind": "unet", "kind_label": "UNET / GGUF", "family": fid, "family_label": fam["label"]}
        fam["models"].append(item)
        models.append(item)

    for name in aux:
        fam = ensure(AUX_FAMILY, AUX_LABEL, 1500)
        item = {"name": name, "kind": "aux", "kind_label": "其他权重", "family": AUX_FAMILY, "family_label": AUX_LABEL}
        fam["models"].append(item)
        models.append(item)

    lora_items: list[dict[str, Any]] = []
    for name in loras:
        fid, folder, _hint = classify_lora(name)
        if folder is not None:
            # 文件夹：先看是不是某个模型品牌自动成族的（MOSS\xxx → auto:moss）
            auto_id = "auto:" + folder.lower()
            if auto_id in found:
                fid = auto_id
                label = found[auto_id]["label"]
            else:
                fid = "dir:" + folder.lower()
                if fid not in found:
                    found[fid] = {"id": fid, "label": folder, "models": [], "loras": [], "_order": 800}
                label = folder
            item = {"name": name, "family": fid, "family_label": label}
        elif fid:
            fam = ensure(fid, _LABEL.get(fid, fid), _ORDER.get(fid, 500))
            item = {"name": name, "family": fid, "family_label": fam["label"]}
        else:
            fid = "other"
            fam = ensure(fid, "其他 / 未分类 LoRA", 2000)
            item = {"name": name, "family": fid, "family_label": fam["label"]}
        found[fid]["loras"].append(name)
        lora_items.append(item)

    # 「其他 / 未分类」模型与「其他 / 未分类 LoRA」如果同时存在，并成一组，显示名取通用的那个
    if "other" in found:
        other = found["other"]
        if other["models"] and other["loras"]:
            other["label"] = "其他 / 未分类"
        elif other["loras"] and not other["models"]:
            other["label"] = "其他 / 未分类 LoRA"

    families = sorted(found.values(), key=lambda f: (f["_order"], f["label"].lower()))
    for f in families:
        f.pop("_order", None)

    counts = {
        "checkpoints": len(ckpts),
        "unets": len(unets),
        "aux": len(aux),
        "models": len(models),
        "loras": len(loras),
        "families": len(families),
        "clips": len(clips),
        "vaes": len(vaes),
    }
    return {
        "available": available,
        "models": models,
        "loras": lora_items,
        "families": families,
        "extras": {"clips": clips, "clip_types": clip_types, "vaes": vaes},
        "counts": counts,
    }


def iter_view(catalog: dict, family_id: str | None = None, query: str = "") -> list[dict]:
    """按「当前选中的类别 + 搜索词」过滤后的视图：[{id,label,models:[...],loras:[...],total_loras}]。"""
    q = (query or "").strip().lower()
    out: list[dict] = []
    for fam in catalog.get("families") or []:
        if family_id and family_id != ALL_FAMILIES and fam["id"] != family_id:
            continue
        fam_hit = bool(q) and (q in fam["label"].lower() or any(q in m["name"].lower() for m in fam["models"]))
        models = [m for m in fam["models"] if not q or fam_hit or q in m["name"].lower()]
        loras = [n for n in fam["loras"] if not q or fam_hit or q in n.lower()]
        if q and not fam_hit and not models and not loras:
            continue
        out.append({"id": fam["id"], "label": fam["label"], "models": models, "loras": loras, "total_loras": len(fam["loras"])})
    return out


def format_catalog(catalog: dict, family_id: str | None = None, query: str = "") -> str:
    """清单的纯文本版（「复制清单」用；受当前类别 / 搜索筛选影响）。"""
    c = catalog.get("counts") or {}
    ex = catalog.get("extras") or {}
    lines = ["画格 FrameDeck · 本机可用模型与 LoRA 清单"]
    if not catalog.get("available"):
        lines.append("（还没有连上 ComfyUI，读不到模型清单——先在设置里填好地址或启动 ComfyUI）")
        return "\n".join(lines)
    aux_txt = f" · 其他权重 {c['aux']}" if c.get("aux") else ""
    lines.append(
        f"模型 {c.get('models', 0)} 个（Checkpoint {c.get('checkpoints', 0)} · UNET/GGUF {c.get('unets', 0)}{aux_txt}）"
        f" · LoRA {c.get('loras', 0)} 个 · 分类 {c.get('families', 0)} 个")
    if ex.get("clips"):
        lines.append("文本编码器（CLIP）：" + "、".join(ex["clips"]))
    if ex.get("clip_types"):
        lines.append("CLIPLoader 可用类型：" + "、".join(ex["clip_types"]))
    if ex.get("vaes"):
        lines.append("VAE：" + "、".join(ex["vaes"]))
    filt: list[str] = []
    if family_id and family_id != ALL_FAMILIES:
        for fam in catalog.get("families") or []:
            if fam["id"] == family_id:
                filt.append("类别：" + fam["label"])
                break
    if query:
        filt.append("搜索：" + query.strip())
    if filt:
        lines.append("筛选 — " + "；".join(filt))
    lines.append("=" * 46)
    views = iter_view(catalog, family_id, query)
    if not views:
        lines.append("（没有匹配的模型或 LoRA）")
        return "\n".join(lines)
    for v in views:
        extra = ""
        if v["total_loras"] and len(v["loras"]) != v["total_loras"]:
            extra = f"（该类共 {v['total_loras']} 个）"
        lines.append(f"【{v['label']}】模型 {len(v['models'])} 个 · LoRA {len(v['loras'])} 个{extra}")
        for m in v["models"]:
            lines.append(f"  模型  {m['name']}   [{m['kind_label']}]")
        for n in v["loras"]:
            lines.append(f"  LoRA  {n}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
