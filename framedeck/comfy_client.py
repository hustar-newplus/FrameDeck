"""与 ComfyUI HTTP API 通信的轻量客户端。

探测 = 拿网址去问 /system_stats 是不是 ComfyUI；低显存版 / 标准版只是 ComfyUI 的
启动参数不同，HTTP API 与默认端口完全一样，所以这里不区分它们（只从 argv 里读出来展示）。
"""
from __future__ import annotations

import re
import subprocess
import sys
import uuid
from typing import Any

import requests

from .config import clean_device_name

DEFAULT_URL = "http://127.0.0.1:8188"
# 常见端口：标准版 / 便携版 8188，Desktop 版 8000，其它整合包常见 8189/8080…
DEFAULT_PORTS = (8188, 8000, 8189, 8080, 8001, 8888, 8190, 3000)


class ComfyError(RuntimeError):
    """ComfyUI 报错（连接失败、工作流校验失败等），message 直接给人看。"""


def normalize_url(url: str | None) -> str:
    url = (url or "").strip()
    if not url:
        return DEFAULT_URL
    if "://" not in url:
        url = "http://" + url
    return url.rstrip("/")


def _flatten_options(spec: Any) -> list[str]:
    """object_info 里一个输入定义 -> 可选项列表；不是下拉就返回 []。"""
    if not isinstance(spec, (list, tuple)) or not spec:
        return []
    first = spec[0]
    if isinstance(first, list):
        return [str(x) for x in first]
    if first == "COMBO" and len(spec) > 1 and isinstance(spec[1], dict):
        opts = spec[1].get("options")
        if isinstance(opts, list):
            return [str(x) for x in opts]
    return []


def collect_options(object_info: dict | None, input_name: str) -> list[str]:
    """扫描 object_info 所有节点，收集名为 input_name 的下拉选项（去重、保序）。"""
    seen: set[str] = set()
    out: list[str] = []
    for nd in (object_info or {}).values():
        if not isinstance(nd, dict):
            continue
        inp = nd.get("input") or {}
        for section in ("required", "optional"):
            options = _flatten_options((inp.get(section) or {}).get(input_name))
            for o in options:
                if o not in seen:
                    seen.add(o)
                    out.append(o)
    return out


def node_input_info(object_info: dict | None, class_type: str):
    """返回 (specs: {name: spec}, order: {"required": [...], "optional": [...]})；没这个节点返回 None。"""
    nd = (object_info or {}).get(class_type)
    if not isinstance(nd, dict):
        return None
    inp = nd.get("input") or {}
    specs: dict[str, Any] = {}
    for section in ("required", "optional"):
        for name, spec in (inp.get(section) or {}).items():
            specs[name] = spec
    order = nd.get("input_order")
    if not isinstance(order, dict):
        order = {s: list((inp.get(s) or {}).keys()) for s in ("required", "optional")}
    else:
        order = {"required": list(order.get("required") or (inp.get("required") or {}).keys()),
                 "optional": list(order.get("optional") or (inp.get("optional") or {}).keys())}
    return specs, order


def spec_is_widget(spec: Any) -> bool:
    if not isinstance(spec, (list, tuple)) or not spec:
        return False
    t = spec[0]
    if isinstance(t, list):
        return True
    return t in ("INT", "FLOAT", "STRING", "BOOLEAN", "COMBO")


def spec_options(spec: Any) -> dict:
    if isinstance(spec, (list, tuple)) and len(spec) > 1 and isinstance(spec[1], dict):
        return spec[1]
    return {}


def describe_stats(stats: dict | None) -> dict:
    """把 /system_stats 变成人能看的几个字段。"""
    stats = stats or {}
    system = stats.get("system") or {}
    devices = stats.get("devices") or []
    ver = system.get("comfyui_version") or stats.get("comfyui_version") or "?"
    vram = ""
    vram_total = 0
    device_name = ""
    if devices:
        # 有多张卡时挑显存最大的那张来说（CPU 设备的 vram_total 是 0，自动落选）
        best = None
        for d in devices:
            if not isinstance(d, dict):
                continue
            try:
                total = int(d.get("vram_total") or 0)
            except Exception:
                total = 0
            if best is None or total > best[0]:
                best = (total, d)
        if best is not None:
            vram_total = best[0]
            device_name = clean_device_name(str(best[1].get("name") or ""))   # 去掉 cuda:0 / : cudaMallocAsync 之类的前后缀
        try:
            gb = float(vram_total) / 1024 ** 3
            vram = (f"{gb:.1f} GB").replace(".0 GB", " GB") if vram_total > 0 else ""
        except Exception:
            vram = ""
    # 内存：新版 ComfyUI 的 system_stats 里带 ram_total；旧版没有就是 0（不参与分档）
    ram_total = 0
    for src in (system, stats):
        if isinstance(src, dict):
            try:
                val = int(src.get("ram_total") or 0)
            except Exception:
                val = 0
            if val > 0:
                ram_total = val
                break
    argv = system.get("argv") or []
    try:
        joined = " ".join(str(a) for a in argv)
    except Exception:
        joined = ""
    mode = "标准模式"
    if "--lowvram" in joined:
        mode = "低显存模式"
    elif "--novram" in joined:
        mode = "无显存模式"
    elif "--highvram" in joined:
        mode = "高显存模式"
    elif "--gpu-only" in joined:
        mode = "仅 GPU 模式"
    elif "--cpu" in joined:
        mode = "CPU 模式"
    return {
        "version": str(ver), "vram": vram, "mode": mode, "argv": argv,
        "device": device_name, "vram_total": vram_total, "ram_total": ram_total,
        # 「这台机器」的指纹：换显卡 / 换机器就会变，用来判断要不要重新自动分档
        "fingerprint": f"{device_name}|{vram_total}|{ram_total}",
    }


def describe_line(info: dict) -> str:
    parts = [f"ComfyUI {info.get('version', '?')}"]
    if info.get("vram"):
        parts.append(info["vram"])
    parts.append(info.get("mode", "标准模式"))
    return " · ".join(parts)


def guess_ports_from_processes() -> list[int]:
    """从本机 ComfyUI 进程命令行里找 --port（找不到就猜 8188）。失败返回 []。"""
    ports: list[int] = []
    try:
        if sys.platform == "win32":
            cmd = [
                "powershell", "-NoProfile", "-Command",
                "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'ComfyUI|main\\.py' } "
                "| Select-Object -ExpandProperty CommandLine",
            ]
            kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        else:
            cmd = ["bash", "-lc", "ps -eo args | grep -E 'ComfyUI|main\\.py' | grep -v grep"]
            kw = {}
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=6, errors="ignore", **kw)
        for line in (r.stdout or "").splitlines():
            low = line.lower()
            if not low.strip():
                continue
            m = re.search(r"--port[=\s]+(\d{2,5})", line)
            if m:
                ports.append(int(m.group(1)))
            elif "comfyui" in low or "main.py" in low:
                ports.append(8188)
    except Exception:
        pass
    out: list[int] = []
    for p in ports:
        if 0 < p < 65536 and p not in out:
            out.append(p)
    return out


def _format_node_errors(node_errors: Any) -> str:
    parts: list[str] = []
    if isinstance(node_errors, dict):
        for nid, info in node_errors.items():
            ct = info.get("class_type") if isinstance(info, dict) else ""
            for err in (info.get("errors") or []) if isinstance(info, dict) else []:
                if not isinstance(err, dict):
                    continue
                msg = err.get("message") or err.get("type") or "错误"
                det = err.get("details") or ""
                extra = err.get("extra_info") or {}
                inp = extra.get("input_name") if isinstance(extra, dict) else ""
                s = f"节点 #{nid}「{ct}」"
                if inp:
                    s += f" 的输入 {inp}："
                else:
                    s += "："
                s += str(msg)
                if det:
                    s += f"（{det}）"
                parts.append(s)
    return "；".join(parts)


def _format_rejected(response: requests.Response) -> str:
    try:
        d = response.json()
    except Exception:
        text = (response.text or "").strip().replace("\n", " ")
        return f"ComfyUI 返回 HTTP {response.status_code}：{text[:200]}"
    err = d.get("error")
    head = ""
    if isinstance(err, dict):
        head = err.get("message") or err.get("type") or ""
        det = err.get("details")
        if det and det != head:
            head = f"{head}：{det}" if head else str(det)
    elif isinstance(err, str):
        head = err
    ne = _format_node_errors(d.get("node_errors"))
    msg = "；".join(x for x in (head, ne) if x)
    return msg or f"ComfyUI 返回 HTTP {response.status_code}"


class ComfyClient:
    def __init__(self, base_url: str = DEFAULT_URL, timeout: float = 20.0):
        self.base_url = normalize_url(base_url)
        self.timeout = float(timeout)
        self.session = requests.Session()
        # 本机 ComfyUI 不走系统代理（远程地址一般也没必要走代理）
        self.session.trust_env = False
        self.client_id = uuid.uuid4().hex

    # ---------- 基础 ----------
    def _url(self, path: str) -> str:
        return self.base_url + path

    def probe(self, timeout: float = 1.0) -> dict | None:
        """问 /system_stats：是 ComfyUI 就返回它的 JSON，否则 None。"""
        try:
            r = self.session.get(self._url("/system_stats"), timeout=(min(timeout, 1.5), timeout))
            if r.status_code != 200:
                return None
            d = r.json()
            if isinstance(d, dict) and ("comfyui_version" in d or "system" in d or "devices" in d):
                return d
        except Exception:
            return None
        return None

    def object_info(self) -> dict:
        try:
            r = self.session.get(self._url("/object_info"), timeout=(5, 40))
            r.raise_for_status()
            d = r.json()
            if isinstance(d, dict):
                return d
        except Exception as e:
            raise ComfyError(f"读取 /object_info 失败：{e}")
        return {}

    # ---------- 提交 / 查询 ----------
    def queue_prompt(self, prompt: dict, extra_data: dict | None = None) -> str:
        payload: dict[str, Any] = {"prompt": prompt, "client_id": self.client_id}
        if extra_data:
            payload["extra_data"] = extra_data
        try:
            r = self.session.post(self._url("/prompt"), json=payload, timeout=(3, 40))
        except requests.RequestException as e:
            raise ComfyError(f"连不上 ComfyUI（{self.base_url}）：{e.__class__.__name__}")
        if r.status_code != 200:
            raise ComfyError(_format_rejected(r))
        try:
            d = r.json()
        except Exception:
            raise ComfyError(f"ComfyUI 返回了看不懂的内容：{(r.text or '')[:160]}")
        if isinstance(d, dict) and d.get("node_errors"):
            raise ComfyError(_format_node_errors(d.get("node_errors")) or "工作流校验失败")
        if not isinstance(d, dict) or "prompt_id" not in d:
            if isinstance(d, dict) and d.get("error"):
                raise ComfyError(_format_rejected(r))
            raise ComfyError(f"ComfyUI 没有返回 prompt_id：{str(d)[:160]}")
        return str(d["prompt_id"])

    def history_one(self, prompt_id: str) -> dict:
        try:
            r = self.session.get(self._url(f"/history/{prompt_id}"), timeout=(3, 20))
            if r.status_code != 200:
                return {}
            d = r.json()
            return d if isinstance(d, dict) else {}
        except requests.RequestException:
            return {}

    def queue_json(self) -> dict:
        try:
            r = self.session.get(self._url("/queue"), timeout=(3, 10))
            d = r.json()
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def view(self, filename: str, subfolder: str = "", type_: str = "output") -> bytes:
        params = {"filename": filename, "subfolder": subfolder or "", "type": type_ or "output"}
        try:
            r = self.session.get(self._url("/view"), params=params, timeout=(4, 120))
            r.raise_for_status()
            return r.content
        except requests.RequestException as e:
            raise ComfyError(f"下载图片 {filename} 失败：{e.__class__.__name__}")

    def interrupt(self) -> bool:
        try:
            r = self.session.post(self._url("/interrupt"), timeout=(2, 5))
            return r.status_code == 200
        except Exception:
            return False

    def delete_queue(self, prompt_ids: list[str]) -> bool:
        try:
            r = self.session.post(self._url("/queue"), json={"delete": list(prompt_ids)}, timeout=(2, 5))
            return r.status_code == 200
        except Exception:
            return False


def autodetect(configured_url: str = "", probe_timeout: float = 0.9, include_process_scan: bool = True):
    """按候选地址逐个问 /system_stats；返回 (url, stats) 或 (None, None)。"""
    cands: list[str] = []
    if (configured_url or "").strip():
        cands.append(normalize_url(configured_url))
    for p in DEFAULT_PORTS:
        cands.append(f"http://127.0.0.1:{p}")
    tried: set[str] = set()
    for url in cands:
        if url in tried:
            continue
        tried.add(url)
        st = ComfyClient(url, timeout=probe_timeout + 0.6).probe(timeout=probe_timeout)
        if st:
            return url, st
    if include_process_scan:
        for p in guess_ports_from_processes():
            url = f"http://127.0.0.1:{p}"
            if url in tried:
                continue
            tried.add(url)
            st = ComfyClient(url, timeout=probe_timeout + 0.6).probe(timeout=probe_timeout)
            if st:
                return url, st
    return None, None
