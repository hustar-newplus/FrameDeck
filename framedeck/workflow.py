"""工作流解析、界面版→API 版转换、提示词/种子/LoRA 注入、内置零 LoRA 模板。

ComfyUI 的两种工作流 JSON：
  * API 格式（Export (API)）：{ "3": {"class_type": "...", "inputs": {...}}, ... } —— 可直接提交
  * 界面版（Save / workflow）：{ "nodes": [...], "links": [...] } —— 需要节点定义(object_info)才能转
"""
from __future__ import annotations

import copy
import json
from typing import Any

from .comfy_client import collect_options, node_input_info, spec_is_widget, spec_options

INPUT_IMAGE_EXTS = (".png", ".webp", ".jpg", ".jpeg", ".bmp")


class WorkflowError(ValueError):
    """工作流相关的、给人看的错误。"""


# --------------------------------------------------------------------------- #
#  识别与转换
# --------------------------------------------------------------------------- #
def is_api_prompt(d: Any) -> bool:
    return isinstance(d, dict) and len(d) > 0 and all(
        isinstance(v, dict) and "class_type" in v for v in d.values()
    )


def ui_to_api(ui: dict, object_info: dict | None) -> dict:
    """把界面版工作流（nodes/links）尽量转成 API 格式。"""
    nodes = ui.get("nodes")
    if not isinstance(nodes, list):
        raise WorkflowError("不是 ComfyUI 界面版工作流（缺 nodes）")
    if not object_info:
        raise WorkflowError("这是界面版（UI）工作流，需要先连上 ComfyUI 拿到节点定义才能自动转换；或者改用 Export (API) 导出的 JSON。")
    nodes_by_id = {str(n.get("id")): n for n in nodes if isinstance(n, dict)}
    links: dict[str, tuple[str, int]] = {}
    for l in ui.get("links") or []:
        if isinstance(l, (list, tuple)) and len(l) >= 5:
            links[str(l[0])] = (str(l[1]), int(l[2]))
        elif isinstance(l, dict) and "id" in l:
            links[str(l.get("id"))] = (str(l.get("origin_id")), int(l.get("origin_slot", 0)))

    def resolve(link_id: Any, depth: int = 0):
        """把一条 link 追到真正的来源；穿过 Reroute，遇到 PrimitiveNode 直接取值。"""
        if link_id is None or depth > 64 or str(link_id) not in links:
            return None
        oid, oslot = links[str(link_id)]
        onode = nodes_by_id.get(oid)
        if onode is None:
            return None
        otype = onode.get("type")
        if otype == "Reroute":
            for e in onode.get("inputs") or []:
                if isinstance(e, dict) and e.get("link") is not None:
                    return resolve(e.get("link"), depth + 1)
            return None
        if otype == "PrimitiveNode":
            vals = onode.get("widgets_values") or []
            return ("value", vals[0] if vals else None)
        return ("link", [oid, oslot])

    api: dict[str, dict] = {}
    for n in nodes:
        if not isinstance(n, dict):
            continue
        ntype = n.get("type")
        nid = str(n.get("id"))
        if ntype in ("Note", "MarkdownNote", "Reroute", "PrimitiveNode"):
            continue
        if n.get("mode") in (2, 4):
            # 静音/绕过节点：转换容易出错，直接提示
            raise WorkflowError(
                f"工作流里有被静音或绕过的节点（#{nid}「{ntype}」），自动转换可能不准。\n"
                "请在 ComfyUI 里启用/删除它，或用 Export (API) 导出后再拖进来。")
        info = node_input_info(object_info, ntype)
        if info is None:
            raise WorkflowError(
                f"本机 ComfyUI 里没有节点类型「{ntype}」(# {nid})，没法把界面版工作流转成 API 格式。\n"
                "请装好对应自定义节点，或在 ComfyUI 里用 Export (API) 导出后再拖进来。")
        specs, order = info
        widgets = n.get("widgets_values")
        if widgets is None:
            widgets = []
        widx = 0
        inputs: dict[str, Any] = {}
        linked: dict[str, Any] = {}
        for e in n.get("inputs") or []:
            if isinstance(e, dict) and e.get("link") is not None and e.get("name"):
                linked[e.get("name")] = e.get("link")
        for section in ("required", "optional"):
            for name in order.get(section) or []:
                spec = specs.get(name)
                if spec is None:
                    continue
                if spec_is_widget(spec):
                    opts = spec_options(spec)
                    if isinstance(widgets, dict):
                        if name in widgets and widgets[name] is not None:
                            inputs[name] = widgets[name]
                    elif widx < len(widgets):
                        inputs[name] = widgets[widx]
                        widx += 1
                        if opts.get("control_after_generate"):
                            widx += 1  # 后面跟的是 "fixed"/"randomize" 控制值
                        if opts.get("image_upload"):
                            widx += 1  # LoadImage 的 "image" 上传按钮占位
                    # 控件被转成了连线（Convert to input）
                    if name in linked:
                        val = resolve(linked[name])
                        if val and val[0] == "link":
                            inputs[name] = val[1]
                        elif val and val[0] == "value" and val[1] is not None:
                            inputs[name] = val[1]
                else:
                    lk = linked.get(name)
                    if lk is not None:
                        val = resolve(lk)
                        if val and val[0] == "link":
                            inputs[name] = val[1]
                        elif val and val[0] == "value" and val[1] is not None:
                            inputs[name] = val[1]
        # 节点定义里没有、但界面节点上连着的输入（个别自定义节点 input_order 不全）
        for name, lk in linked.items():
            if name in inputs or name in specs:
                continue
            val = resolve(lk)
            if val and val[0] == "link":
                inputs[name] = val[1]
            elif val and val[0] == "value" and val[1] is not None:
                inputs[name] = val[1]
        api[nid] = {"class_type": ntype, "inputs": inputs,
                    "_meta": {"title": n.get("title") or ntype}}
    if not api:
        raise WorkflowError("工作流里没有可转换的节点")
    return api


def parse_workflow(d: Any, object_info: dict | None = None, _depth: int = 0):
    """把任意候选 JSON 解析成 (api, note)。"""
    if not isinstance(d, dict) or _depth > 3:
        raise WorkflowError("工作流不是 JSON 对象")
    if is_api_prompt(d):
        return copy.deepcopy(d), "API 格式"
    if isinstance(d.get("prompt"), dict) and is_api_prompt(d["prompt"]):
        return copy.deepcopy(d["prompt"]), "API 格式（内嵌 prompt）"
    if isinstance(d.get("nodes"), list):
        return ui_to_api(d, object_info), "界面版工作流 → 自动转 API"
    if isinstance(d.get("workflow"), dict):
        return parse_workflow(d["workflow"], object_info, _depth + 1)
    raise WorkflowError("认不出这个 JSON 是不是 ComfyUI 工作流（既不是 API 格式，也没有界面版的 nodes/links）。")


def load_workflow_json_file(path: str, object_info: dict | None = None):
    with open(path, "r", encoding="utf-8-sig") as f:
        try:
            d = json.load(f)
        except Exception as e:
            raise WorkflowError(f"JSON 解析失败：{e}")
    return parse_workflow(d, object_info)


# --------------------------------------------------------------------------- #
#  分析
# --------------------------------------------------------------------------- #
class WorkflowInfo:
    def __init__(self):
        self.positive: list[dict] = []      # [{"node": id, "keys": ["text"]}]
        self.negative: list[dict] = []
        self.seed_targets: list[tuple[str, str]] = []   # (node_id, input_key)
        self.lora_targets: list[dict] = []  # {"node","key","name","strength_keys","strength"}
        self.sampler_ids: list[str] = []
        self.class_types: set[str] = set()
        self.checkpoints: list[str] = []
        self.width: int | None = None
        self.height: int | None = None
        self.steps: int | None = None
        self.cfg: float | None = None
        self.sampler_name: str | None = None
        self.scheduler: str | None = None
        self.denoise: float | None = None
        self.outputs: list[str] = []


def _is_link(v: Any) -> bool:
    return isinstance(v, list) and len(v) == 2 and isinstance(v[0], (str, int)) and isinstance(v[1], int)


def _node_text_keys(inputs: dict) -> list[str] | None:
    if isinstance(inputs.get("text"), str):
        return ["text"]
    keys = [k for k in ("text_g", "text_l") if isinstance(inputs.get(k), str)]
    return keys or None


def _collect_text_nodes(api: dict, link: Any, seen: set, result: list):
    if not _is_link(link):
        return
    nid = str(link[0])
    node = api.get(nid)
    if not isinstance(node, dict) or nid in seen:
        return
    seen.add(nid)
    inputs = node.get("inputs") or {}
    keys = _node_text_keys(inputs)
    if keys:
        result.append({"node": nid, "keys": keys})
        return
    for v in inputs.values():
        if _is_link(v):
            _collect_text_nodes(api, v, seen, result)


def _dedupe(targets: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for t in targets:
        if t["node"] not in seen:
            seen.add(t["node"])
            out.append(t)
    return out


def analyze(api: dict) -> WorkflowInfo:
    if not is_api_prompt(api):
        raise WorkflowError("不是 API 格式的提示词工作流")
    info = WorkflowInfo()
    for nid, node in api.items():
        if not isinstance(node, dict):
            continue
        ct = str(node.get("class_type") or "")
        inputs = node.get("inputs") or {}
        info.class_types.add(ct)
        ck = inputs.get("ckpt_name")
        if isinstance(ck, str) and ck and ck not in info.checkpoints:
            info.checkpoints.append(ck)
        if "positive" in inputs and "negative" in inputs and any(k in inputs for k in ("seed", "noise_seed")):
            info.sampler_ids.append(str(nid))
    for sid in info.sampler_ids:
        inputs = api[sid].get("inputs") or {}
        _collect_text_nodes(api, inputs.get("positive"), set(), info.positive)
        _collect_text_nodes(api, inputs.get("negative"), set(), info.negative)
    info.positive = _dedupe(info.positive)
    info.negative = _dedupe(info.negative)
    if not info.sampler_ids:
        raise WorkflowError("没在 API 工作流里找到采样器（带 positive / negative / seed 的节点，比如 KSampler）。\n这个工作流可能不是文生图流程，暂不支持自动填提示词。")
    if not info.positive:
        raise WorkflowError("没找到正面提示词节点（CLIPTextEncode 之类）。\n这个工作流可能是图生图/重绘流程，暂不支持自动填提示词。")
    for nid, node in api.items():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs") or {}
        for k in ("seed", "noise_seed"):
            v = inputs.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                info.seed_targets.append((str(nid), k))
        if isinstance(inputs.get("lora_name"), str):
            sk = [k for k in ("strength_model", "strength_clip") if isinstance(inputs.get(k), (int, float))]
            info.lora_targets.append({
                "node": str(nid), "key": "lora_name", "name": inputs["lora_name"],
                "strength_keys": sk,
                "strength": float(inputs[sk[0]]) if sk else None,
            })
        if info.width is None:
            w, h = inputs.get("width"), inputs.get("height")
            if isinstance(w, (int, float)) and isinstance(h, (int, float)) and not isinstance(w, bool) and not isinstance(h, bool):
                info.width, info.height = int(w), int(h)
        ct = str(node.get("class_type") or "")
        if ct.startswith("SaveImage") or ct.startswith("PreviewImage") or ct.startswith("SaveAnimated") or ct.startswith("SaveWEBM"):
            info.outputs.append(ct)
    for sid in info.sampler_ids:
        inputs = api[sid].get("inputs") or {}
        for key in ("steps", "cfg", "sampler_name", "scheduler", "denoise"):
            v = inputs.get(key)
            if isinstance(v, (str, int, float)) and not isinstance(v, bool) and getattr(info, key) is None:
                setattr(info, key, v)
        if info.steps is not None:
            break
    return info


# --------------------------------------------------------------------------- #
#  读写提示词 / 种子 / LoRA
# --------------------------------------------------------------------------- #
def get_prompt(api: dict, info: WorkflowInfo, which: str = "positive") -> str:
    targets = info.positive if which == "positive" else info.negative
    for t in targets:
        node = api.get(t["node"]) or {}
        v = (node.get("inputs") or {}).get(t["keys"][0])
        if isinstance(v, str):
            return v
    return ""


def set_prompt(api: dict, info: WorkflowInfo, which: str, text: str):
    targets = info.positive if which == "positive" else info.negative
    for t in targets:
        inputs = api[t["node"]].setdefault("inputs", {})
        for k in t["keys"]:
            inputs[k] = text


def set_seed(api: dict, info: WorkflowInfo, seed: int) -> int:
    n = 0
    for nid, key in info.seed_targets:
        if nid in api:
            api[nid].setdefault("inputs", {})[key] = int(seed)
            n += 1
    return n


def set_lora(api: dict, info: WorkflowInfo, index: int, name: str | None = None, strength: float | None = None):
    if index < 0 or index >= len(info.lora_targets):
        return
    t = info.lora_targets[index]
    inputs = api[t["node"]].setdefault("inputs", {})
    if name:
        inputs[t["key"]] = name
    if strength is not None:
        for k in t["strength_keys"]:
            inputs[k] = float(strength)


def params_text(info: WorkflowInfo) -> str:
    parts: list[str] = []
    if info.width and info.height:
        parts.append(f"{info.width}×{info.height}")
    if info.steps is not None:
        parts.append(f"{info.steps} 步")
    if info.cfg is not None:
        parts.append(f"CFG {info.cfg:g}" if isinstance(info.cfg, float) else f"CFG {info.cfg}")
    if info.sampler_name:
        parts.append(str(info.sampler_name))
    if info.scheduler:
        parts.append(str(info.scheduler))
    if info.denoise is not None and float(info.denoise) != 1.0:
        parts.append(f"denoise {info.denoise:g}")
    return " · ".join(parts) or "—"


def summary(api: dict, info: WorkflowInfo | None = None) -> dict:
    info = info or analyze(api)
    return {
        "model": ", ".join(info.checkpoints) or "—",
        "loras": [{"name": t["name"], "strength": t["strength"]} for t in info.lora_targets],
        "positive": get_prompt(api, info, "positive"),
        "negative": get_prompt(api, info, "negative"),
        "params": params_text(info),
        "outputs": ", ".join(info.outputs) or "—",
    }


# --------------------------------------------------------------------------- #
#  内置零 LoRA 模板
# --------------------------------------------------------------------------- #
def build_basic_txt2img(ckpt: str, positive: str, negative: str, width: int = 1024, height: int = 1024,
                        steps: int = 28, cfg: float = 7.0, sampler_name: str = "dpmpp_2m",
                        scheduler: str = "karras", seed: int = 0,
                        filename_prefix: str = "FrameDeck") -> dict:
    """标准文生图链路；不含 LoRA，不依赖任何自定义节点。"""
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt},
              "_meta": {"title": "加载模型"}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": positive, "clip": ["1", 1]},
              "_meta": {"title": "正面提示词"}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["1", 1]},
              "_meta": {"title": "负面提示词"}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": int(width), "height": int(height), "batch_size": 1},
              "_meta": {"title": "空 Latent（尺寸）"}},
        "5": {"class_type": "KSampler", "inputs": {
            "seed": int(seed), "steps": int(steps), "cfg": float(cfg), "sampler_name": sampler_name,
            "scheduler": scheduler, "denoise": 1.0, "model": ["1", 0], "positive": ["2", 0],
            "negative": ["3", 0], "latent_image": ["4", 0]}, "_meta": {"title": "采样器"}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]},
              "_meta": {"title": "VAE 解码"}},
        "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": filename_prefix},
              "_meta": {"title": "保存图片"}},
    }


# --------------------------------------------------------------------------- #
#  提交前体检（缺节点 / 缺模型）
# --------------------------------------------------------------------------- #
def _spec_options_list(spec: Any) -> list[str]:
    if not isinstance(spec, (list, tuple)) or not spec:
        return []
    if isinstance(spec[0], list):
        return [str(x) for x in spec[0]]
    if spec[0] == "COMBO" and len(spec) > 1 and isinstance(spec[1], dict) and isinstance(spec[1].get("options"), list):
        return [str(x) for x in spec[1]["options"]]
    return []


def validate_api(api: dict, object_info: dict | None) -> list[str]:
    """对照本机 /object_info 找问题：缺节点类型、下拉值（模型/LoRA/采样器…）对不上。"""
    problems: list[str] = []
    if not object_info:
        return problems
    missing_nodes: set[str] = set()
    for nid, node in api.items():
        if not isinstance(node, dict):
            continue
        ct = str(node.get("class_type") or "")
        info = node_input_info(object_info, ct)
        if info is None:
            if ct not in missing_nodes:
                missing_nodes.add(ct)
                problems.append(f"本机没安装节点「{ct}」(#{nid})，缺自定义节点")
            continue
        specs, _ = info
        for name, val in (node.get("inputs") or {}).items():
            spec = specs.get(name)
            if spec is None:
                continue
            options = _spec_options_list(spec)
            if options and isinstance(val, str) and val and val not in options:
                problems.append(f"节点 #{nid}「{ct}」的 {name} = “{val}” 不在本机可选列表里（缺模型 / 文件？）")
    return problems


def extract_choices(object_info: dict | None) -> dict:
    return {
        "checkpoints": collect_options(object_info, "ckpt_name"),
        "loras": collect_options(object_info, "lora_name"),
        "samplers": collect_options(object_info, "sampler_name"),
        "schedulers": collect_options(object_info, "scheduler"),
    }


# --------------------------------------------------------------------------- #
#  AI 搭工作流：把「方案」（一小段 JSON）拼成真正能提交的 API 工作流
# --------------------------------------------------------------------------- #
UPSCALE_METHODS = ("nearest-exact", "bilinear", "area", "bicubic", "lanczos")
MAX_PLAN_LORAS = 6


def _num(v, lo, hi, typ):
    """把 v 转成 typ 并夹到 [lo, hi]；转不了返回 None。"""
    try:
        if isinstance(v, bool):
            return None
        x = typ(v)
    except Exception:  # noqa: BLE001
        return None
    if x != x:  # NaN
        return None
    return max(lo, min(hi, x))


def normalize_plan(plan: dict, choices: dict, base: dict | None = None) -> dict:
    """规整 AI 给的方案：本机没有的模型/LoRA 不硬塞，数值夹到安全范围。"""
    if not isinstance(plan, dict):
        raise WorkflowError("AI 返回的方案不是 JSON 对象")
    ch = choices or {}
    base = base or {}
    ckpts = [str(x) for x in (ch.get("checkpoints") or [])]
    loras_av = [str(x) for x in (ch.get("loras") or [])]
    samplers = [str(x) for x in (ch.get("samplers") or [])]
    schedulers = [str(x) for x in (ch.get("schedulers") or [])]

    ckpt = str(plan.get("checkpoint") or "").strip()
    if ckpt not in ckpts:
        b = str(base.get("ckpt") or "")
        ckpt = b if b in ckpts else (ckpts[0] if ckpts else "")
    if not ckpt:
        raise WorkflowError("这台 ComfyUI 没有可用的 Checkpoint，搭不了工作流")

    width = _num(plan.get("width", base.get("width", 1024)), 256, 4096, int) or 1024
    height = _num(plan.get("height", base.get("height", 1024)), 256, 4096, int) or 1024
    # 尺寸对齐到 8 的倍数（SD 系列对 latent 步长的要求）
    width = max(256, int(round(width / 8.0)) * 8)
    height = max(256, int(round(height / 8.0)) * 8)
    steps = _num(plan.get("steps", base.get("steps", 28)), 1, 150, int) or 28
    cfg = _num(plan.get("cfg", base.get("cfg", 7.0)), 0.0, 30.0, float)
    cfg = 7.0 if cfg is None else round(cfg, 2)

    sampler = str(plan.get("sampler_name") or "").strip()
    if sampler not in samplers:
        b = str(base.get("sampler_name") or "")
        sampler = b if b in samplers else (samplers[0] if samplers else "euler")
    scheduler = str(plan.get("scheduler") or "").strip()
    if scheduler not in schedulers:
        b = str(base.get("scheduler") or "")
        scheduler = b if b in schedulers else (schedulers[0] if schedulers else "normal")

    loras: list[dict] = []
    dropped: list[str] = []
    raw_loras = plan.get("loras")
    if isinstance(raw_loras, (list, tuple)):
        for item in raw_loras:
            if isinstance(item, str):
                item = {"name": item}
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            if name not in loras_av:
                dropped.append(name)
                continue
            if any(x["name"] == name for x in loras):
                continue
            strength = _num(item.get("strength", 0.7), -2.0, 2.0, float)
            strength = 0.7 if strength is None else strength
            loras.append({"name": name, "strength": round(strength, 2)})
            if len(loras) >= MAX_PLAN_LORAS:
                break

    hires = None
    h = plan.get("hires")
    if isinstance(h, dict):
        scale = _num(h.get("scale", 1.5), 1.0, 4.0, float) or 1.0
        if scale > 1.02:
            den = _num(h.get("denoise", 0.45), 0.05, 1.0, float)
            den = 0.45 if den is None else den
            hs = _num(h.get("steps", 0), 0, 150, int) or 0
            if hs <= 0:
                hs = max(8, min(150, int(round(steps * 0.5))))
            um = str(h.get("upscale_method") or "bicubic").strip()
            if um not in UPSCALE_METHODS:
                um = "bicubic"
            hires = {"scale": round(scale, 2), "denoise": round(den, 2), "steps": int(hs), "upscale_method": um}

    title = " ".join(str(plan.get("title") or "AI 方案").split())[:40] or "AI 方案"
    return {
        "title": title, "checkpoint": ckpt, "width": width, "height": height, "steps": steps, "cfg": cfg,
        "sampler_name": sampler, "scheduler": scheduler,
        "positive": str(plan.get("positive") or "").strip(),
        "negative": str(plan.get("negative") or "").strip(),
        "loras": loras, "hires": hires, "dropped_loras": dropped,
    }


def build_plan_workflow(plan: dict, choices: dict, base: dict | None = None) -> tuple[dict, dict]:
    """由方案拼出 API 工作流。返回 (api, 规整后的方案)。

    链路：CheckpointLoaderSimple →（LoraLoader 链）→ CLIPTextEncode ×2 / KSampler
          → [LatentUpscaleBy → 第二次 KSampler] → VAEDecode → SaveImage
    只用 ComfyUI 自带节点（三个都是核心节点），不依赖任何自定义节点。
    """
    p = normalize_plan(plan, choices, base)
    nodes: dict[str, dict] = {}
    counter = {"n": 0}

    def add(class_type: str, title: str, **inputs) -> str:
        counter["n"] += 1
        nid = str(counter["n"])
        nodes[nid] = {"class_type": class_type, "inputs": inputs, "_meta": {"title": title}}
        return nid

    ck = add("CheckpointLoaderSimple", "加载模型", ckpt_name=p["checkpoint"])
    model: list = [ck, 0]
    clip: list = [ck, 1]
    for i, lo in enumerate(p["loras"], start=1):
        lid = add("LoraLoader", f"LoRA {i} · {lo['name']}",
                  lora_name=lo["name"], strength_model=lo["strength"], strength_clip=lo["strength"],
                  model=model, clip=clip)
        model, clip = [lid, 0], [lid, 1]
    pos = add("CLIPTextEncode", "正面提示词", text=p["positive"] or " ", clip=clip)
    neg = add("CLIPTextEncode", "负面提示词", text=p["negative"] or "", clip=clip)
    lat = add("EmptyLatentImage", "空 Latent（尺寸）", width=p["width"], height=p["height"], batch_size=1)
    first = add("KSampler", "采样器", seed=0, steps=p["steps"], cfg=p["cfg"], sampler_name=p["sampler_name"],
                scheduler=p["scheduler"], denoise=1.0, model=model, positive=[pos, 0], negative=[neg, 0],
                latent_image=[lat, 0])
    last = first
    if p.get("hires"):
        h = p["hires"]
        up = add("LatentUpscaleBy", f"潜空间放大 ×{h['scale']}", samples=[last, 0],
                 upscale_method=h["upscale_method"], scale_by=h["scale"])
        last = add("KSampler", f"高清修复（{h['steps']} 步 · 重绘 {h['denoise']}）", seed=0, steps=h["steps"], cfg=p["cfg"],
                   sampler_name=p["sampler_name"], scheduler=p["scheduler"], denoise=h["denoise"], model=model,
                   positive=[pos, 0], negative=[neg, 0], latent_image=[up, 0])
    dec = add("VAEDecode", "VAE 解码", samples=[last, 0], vae=[ck, 2])
    add("SaveImage", "保存图片", images=[dec, 0], filename_prefix="FrameDeck")
    return nodes, p


def plan_text(p: dict) -> str:
    """把规整后的方案写成给人看的一段话（对话框里展示）。"""
    lines = [f"标题：{p.get('title') or 'AI 方案'}"]
    lines.append(f"模型：{p.get('checkpoint')}    采样器：{p.get('sampler_name')} / {p.get('scheduler')}")
    lines.append(f"尺寸：{p.get('width')} × {p.get('height')}    步数：{p.get('steps')}    CFG：{p.get('cfg')}")
    loras = p.get("loras") or []
    if loras:
        lines.append("LoRA：" + "；".join(f"{x['name']}（强度 {x['strength']}）" for x in loras))
    else:
        lines.append("LoRA：无")
    h = p.get("hires")
    if h:
        lines.append(f"高清修复：潜空间放大 ×{h['scale']}（{h['upscale_method']}）→ 二次采样 {h['steps']} 步，重绘幅度 {h['denoise']}")
    else:
        lines.append("高清修复：无")
    if p.get("dropped_loras"):
        lines.append("⚠ 本机没有这些 LoRA，已忽略：" + "、".join(p["dropped_loras"]))
    lines.append("")
    lines.append("正面提示词：" + (p.get("positive") or "（空）"))
    lines.append("负面提示词：" + (p.get("negative") or "（空）"))
    return "\n".join(lines)
