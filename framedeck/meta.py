"""从已有图片里读回提示词：ComfyUI（PNG tEXt: prompt / workflow）、A1111/WebUI（parameters / EXIF）、NovelAI（Comment）。"""
from __future__ import annotations

import json
import struct
import zlib

from . import workflow as wf

IMAGE_EXTS = (".png", ".webp", ".jpg", ".jpeg", ".bmp", ".gif")


# --------------------------------------------------------------------------- #
#  读容器里的文本块
# --------------------------------------------------------------------------- #
def _dec(b: bytes) -> str:
    for enc in ("utf-8", "gb18030", "latin-1"):
        try:
            return b.decode(enc)
        except Exception:
            continue
    return b.decode("utf-8", "ignore")


def png_text_chunks(data: bytes) -> dict:
    out: dict[str, str] = {}
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return out
    pos, n = 8, len(data)
    while pos + 8 <= n:
        try:
            ln = struct.unpack(">I", data[pos:pos + 4])[0]
            typ = data[pos + 4:pos + 8]
            body = data[pos + 8:pos + 8 + ln]
        except Exception:
            break
        pos += 12 + ln
        if typ == b"tEXt":
            k, _, v = body.partition(b"\x00")
            out[_dec(k)] = _dec(v)
        elif typ == b"zTXt":
            k, _, rest = body.partition(b"\x00")
            try:
                out[_dec(k)] = _dec(zlib.decompress(rest[1:]))
            except Exception:
                pass
        elif typ == b"iTXt":
            k, _, rest = body.partition(b"\x00")
            try:
                flag = rest[0]
                r = rest[2:]
                _lang, _, r = r.partition(b"\x00")
                _tlang, _, txt = r.partition(b"\x00")
                if flag:
                    txt = zlib.decompress(txt)
                out[_dec(k)] = _dec(txt)
            except Exception:
                pass
        elif typ == b"IEND":
            break
    return out


def _exif_strings(path: str) -> list[str]:
    """JPEG/WebP 的 EXIF：UserComment / ImageDescription / XPComment / XPSubject 等。"""
    result: list[str] = []
    try:
        from PIL import Image
    except Exception:
        return result
    try:
        with Image.open(path) as im:
            ex = im.getexif()
            if not ex:
                return result
            for tag in (0x9286, 0x010E, 0x013B, 0x9C9C, 0x9C9D, 0x0110):
                v = ex.get(tag)
                if v is None:
                    continue
                if isinstance(v, bytes):
                    if tag == 0x9286 and v[:8] in (b"UNICODE\x00", b"ASCII\x00\x00\x00", b"JIS\x00\x00\x00\x00\x00"):
                        body = v[8:]
                        if v[:8] == b"UNICODE\x00":
                            s = body.decode("utf-16-be", "ignore")
                        elif v[:8] == b"JIS\x00\x00\x00\x00\x00":
                            s = body.decode("shift_jis", "ignore")
                        else:
                            s = body.decode("utf-8", "ignore")
                    elif tag in (0x9C9C, 0x9C9D):
                        s = v.decode("utf-16-le", "ignore").rstrip("\x00")
                    else:
                        s = _dec(v)
                    s = s.strip("\x00").strip()
                    if s:
                        result.append(s)
                elif isinstance(v, str) and v.strip():
                    result.append(v.strip())
    except Exception:
        pass
    return result


# --------------------------------------------------------------------------- #
#  各家格式解析
# --------------------------------------------------------------------------- #
def _parse_a1111(text: str) -> dict | None:
    if not text or ("Steps:" not in text and "Sampler:" not in text and "Negative prompt:" not in text):
        return None
    lines = text.replace("\r\n", "\n").split("\n")
    neg_i = next((i for i, l in enumerate(lines) if l.startswith("Negative prompt:")), None)
    steps_i = next((i for i, l in enumerate(lines) if l.startswith("Steps:") or l.startswith("Sampler:")), None)
    if steps_i is None and neg_i is None:
        return None
    pos_end = neg_i if neg_i is not None else steps_i
    pos = "\n".join(lines[:pos_end]).strip()
    neg = ""
    if neg_i is not None:
        neg = "\n".join(lines[neg_i:steps_i]).strip()
        neg = neg[len("Negative prompt:"):].strip()
    params = " ".join(lines[steps_i:]).strip() if steps_i is not None else ""
    return {"source": "A1111 / WebUI", "prompt": pos, "negative": neg, "params": params}


def _parse_novelai(meta: dict) -> dict | None:
    raw = meta.get("Comment") or meta.get("comment")
    if not isinstance(raw, str):
        return None
    try:
        j = json.loads(raw)
    except Exception:
        return None
    if not isinstance(j, dict) or not ("prompt" in j and ("uc" in j or "steps" in j)):
        return None
    params = []
    for k in ("steps", "scale", "sampler", "seed", "sm", "sm_dyn", "dynamic_thresholding", "size"):
        if k in j:
            params.append(f"{k}={j[k]}")
    return {"source": "NovelAI", "prompt": str(j.get("prompt") or ""), "negative": str(j.get("uc") or ""), "params": " ".join(params) if False else ", ".join(params)}


def _api_prompt_to_meta(api: dict) -> dict | None:
    if not isinstance(api, dict) or not api:
        return None
    try:
        info = wf.analyze(api)
        pos = wf.get_prompt(api, info, "positive")
        neg = wf.get_prompt(api, info, "negative")
        parts = []
        if info.checkpoints:
            parts.append("模型 " + ", ".join(info.checkpoints))
        if info.lora_targets:
            parts.append("LoRA " + ", ".join(
                t["name"] + (f"@{t['strength']:g}" if t["strength"] is not None else "") for t in info.lora_targets))
        pts = wf.params_text(info)
        if pts and pts != "—":
            parts.append(pts)
        # 高清修复（潜空间放大 → 二次采样）：读图时也让人看得出来
        for node in api.values():
            if isinstance(node, dict) and node.get("class_type") == "LatentUpscaleBy":
                inp = node.get("inputs") or {}
                try:
                    parts.append(f"高清修复 ×{float(inp.get('scale_by', 1.5)):g}")
                except Exception:  # noqa: BLE001
                    parts.append("高清修复")
        return {"source": "ComfyUI", "prompt": pos, "negative": neg, "params": " · ".join(parts)}
    except Exception:
        pass
    # 宽松兜底：直接找带 text 的文本编码节点
    texts: list[str] = []
    for v in api.values():
        if isinstance(v, dict):
            inp = v.get("inputs") or {}
            t = inp.get("text")
            if isinstance(t, str) and t and t not in texts:
                texts.append(t)
    if not texts:
        return None
    return {"source": "ComfyUI", "prompt": texts[0], "negative": texts[1] if len(texts) > 1 else "", "params": ""}


def _ui_workflow_to_meta(ui: dict) -> dict | None:
    nodes = ui.get("nodes")
    if not isinstance(nodes, list):
        return None
    by_id = {str(n.get("id")): n for n in nodes if isinstance(n, dict)}
    link_origin: dict[str, str] = {}
    for l in ui.get("links") or []:
        if isinstance(l, (list, tuple)) and len(l) >= 3:
            link_origin[str(l[0])] = str(l[1])
        elif isinstance(l, dict):
            link_origin[str(l.get("id"))] = str(l.get("origin_id"))

    def widget0(node: dict):
        ws = node.get("widgets_values")
        if isinstance(ws, list) and ws and isinstance(ws[0], str):
            return ws[0]
        if isinstance(ws, dict):
            for k in ("text", "string", "value"):
                if isinstance(ws.get(k), str):
                    return ws[k]
        return None

    def trace(link):
        seen = 0
        while link is not None and seen < 64:
            seen += 1
            oid = link_origin.get(str(link))
            node = by_id.get(oid)
            if node is None:
                return None
            t = str(node.get("type") or "")
            if t == "Reroute":
                ins = [e for e in (node.get("inputs") or []) if isinstance(e, dict) and e.get("link") is not None]
                link = ins[0]["link"] if ins else None
                continue
            w = widget0(node)
            if w is not None:
                return w
            return None
        return None

    pos = neg = None
    for n in nodes:
        if not isinstance(n, dict):
            continue
        ins = {e.get("name"): e.get("link") for e in (n.get("inputs") or []) if isinstance(e, dict)}
        if "positive" in ins and "negative" in ins:
            pos = trace(ins.get("positive"))
            neg = trace(ins.get("negative"))
            if pos or neg:
                break
    if pos is None and neg is None:
        return None
    return {"source": "ComfyUI（workflow）", "prompt": pos or "", "negative": neg or "", "params": ""}


def read_image_meta(path: str) -> dict:
    """返回 {"source","prompt","negative","params","ok":bool}；读不到时 ok=False。"""
    empty = {"source": "", "prompt": "", "negative": "", "params": "", "ok": False}
    low = path.lower()
    if low.endswith(".png"):
        try:
            with open(path, "rb") as f:
                data = f.read(24 * 1024 * 1024)
        except Exception:
            return empty
        chunks = png_text_chunks(data)
        # 1) ComfyUI：prompt（API 格式）优先；workflow 兜底
        p = chunks.get("prompt")
        if p:
            try:
                m = _api_prompt_to_meta(json.loads(p))
                if m and (m["prompt"] or m["negative"]):
                    m["ok"] = True
                    return m
            except Exception:
                pass
        w = chunks.get("workflow")
        if w:
            try:
                m = _ui_workflow_to_meta(json.loads(w))
                if m and (m["prompt"] or m["negative"]):
                    m["ok"] = True
                    return m
            except Exception:
                pass
        # 2) NovelAI
        for key in ("Comment", "comment"):
            if key in chunks:
                m = _parse_novelai(chunks)
                if m:
                    m["ok"] = True
                    return m
        # 3) A1111 parameters
        for key in ("parameters", "Parameters", "Parameters-json"):
            if key in chunks and key.lower() == "parameters":
                m = _parse_a1111(chunks[key])
                if m:
                    m["ok"] = True
                    return m
        # 4) 其它字段里藏着的 parameters
        for v in chunks.values():
            m = _parse_a1111(v) if isinstance(v, str) and len(v) < 200000 else None
            if m:
                m["ok"] = True
                return m
        return empty
    # JPEG / WebP：EXIF / XMP
    for s in _exif_strings(path):
        m = _parse_a1111(s)
        if m:
            m["ok"] = True
            return m
    try:
        from PIL import Image
        with Image.open(path) as im:
            xmp = im.info.get("xmp") or im.info.get("XML:com.adobe.xmp")
            if isinstance(xmp, bytes):
                xmp = xmp.decode("utf-8", "ignore")
            if isinstance(xmp, str) and xmp:
                # XMP 里一般把换行写成 &#10;
                m = _parse_a1111(xmp.replace("&#10;", "\n").replace("&quot;", '"'))
                if m:
                    m["ok"] = True
                    return m
    except Exception:
        pass
    return empty
