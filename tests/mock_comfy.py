"""一个够真的假 ComfyUI：实现了 FrameDeck 用到的全部 HTTP 接口，用来离线跑测试。

单独跑： python -m tests.mock_comfy 8188
"""
from __future__ import annotations

import io
import json
import base64
import hashlib
import struct
import sys
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image, ImageDraw
from PIL.PngImagePlugin import PngInfo

OBJECT_INFO = {
    "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["mock.safetensors", "sdxl.safetensors"]]}},
                              "output": ["MODEL", "CLIP", "VAE"], "name": "CheckpointLoaderSimple"},
    "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {"multiline": True, "dynamicPrompts": True}], "clip": ["CLIP"]}},
                       "output": ["CONDITIONING"], "name": "CLIPTextEncode"},
    "EmptyLatentImage": {"input": {"required": {"width": ["INT", {"default": 512, "min": 16, "max": 16384, "step": 8}],
                                                "height": ["INT", {"default": 512, "min": 16, "max": 16384, "step": 8}],
                                                "batch_size": ["INT", {"default": 1, "min": 1, "max": 64}]}},
                         "output": ["LATENT"], "name": "EmptyLatentImage"},
    "KSampler": {"input": {"required": {
        "model": ["MODEL"],
        "seed": ["INT", {"default": 0, "min": 0, "max": 18446744073709551615, "control_after_generate": True}],
        "steps": ["INT", {"default": 20, "min": 1, "max": 10000}],
        "cfg": ["FLOAT", {"default": 8.0, "min": 0.0, "max": 100.0, "round": 0.1}],
        "sampler_name": [["euler", "euler_ancestral", "dpmpp_2m", "dpmpp_2m_sde", "ddim"]],
        "scheduler": [["normal", "karras", "exponential", "sgm_uniform"]],
        "positive": ["CONDITIONING"], "negative": ["CONDITIONING"], "latent_image": ["LATENT"],
        "denoise": ["FLOAT", {"default": 1.0, "min": 0.0, "max": 1.0, "step": 0.01}]}},
        "output": ["LATENT"], "name": "KSampler"},
    "VAEDecode": {"input": {"required": {"samples": ["LATENT"], "vae": ["VAE"]}}, "output": ["IMAGE"], "name": "VAEDecode"},
    "SaveImage": {"input": {"required": {"images": ["IMAGE"], "filename_prefix": ["STRING", {"default": "ComfyUI"}]}},
                  "output": [], "name": "SaveImage"},
    "LoraLoader": {"input": {"required": {"model": ["MODEL"], "clip": ["CLIP"],
                                          "lora_name": [["mock_lora.safetensors", "detail.safetensors"]],
                                          "strength_model": ["FLOAT", {"default": 1.0, "min": -100.0, "max": 100.0, "step": 0.01}],
                                          "strength_clip": ["FLOAT", {"default": 1.0, "min": -100.0, "max": 100.0, "step": 0.01}]}},
                    "output": ["MODEL", "CLIP"], "name": "LoraLoader"},
    "LoraLoaderModelOnly": {"input": {"required": {"model": ["MODEL"],
                                                    "lora_name": [["mock_lora.safetensors", "detail.safetensors"]],
                                                    "strength_model": ["FLOAT", {"default": 1.0, "min": -100.0, "max": 100.0, "step": 0.01}]}},
                             "output": ["MODEL"], "name": "LoraLoaderModelOnly"},
    # UNET / GGUF 链用的加载器（模拟 Krea2、Anima 这类模型）
    "UnetLoaderGGUF": {"input": {"required": {"unet_name": [["krea2-turbo-Q4.gguf", "anima-base-v1.0.safetensors"]]}},
                        "output": ["MODEL"], "name": "UnetLoaderGGUF"},
    "CLIPLoader": {"input": {"required": {"clip_name": [["clip_l.safetensors", "qwen3vl_4b_fp8.safetensors"]],
                                            "type": [["stable_diffusion", "krea2", "anima", "qwen_image"]]}},
                   "output": ["CLIP"], "name": "CLIPLoader"},
    "VAELoader": {"input": {"required": {"vae_name": [["vae-ft-mse.safetensors", "qwen_image_vae.safetensors"]]}},
                  "output": ["VAE"], "name": "VAELoader"},
    "LoadImage": {"input": {"required": {"image": [["a.png", "b.png"], {"image_upload": True}]}}, "output": ["IMAGE", "MASK"], "name": "LoadImage"},
    "LatentUpscaleBy": {"input": {"required": {"samples": ["LATENT"],
                                                "upscale_method": [["nearest-exact", "bilinear", "area", "bicubic", "lanczos"]],
                                                "scale_by": ["FLOAT", {"default": 1.5, "min": 0.0, "max": 8.0, "step": 0.05}]}},
                        "output": ["LATENT"], "name": "LatentUpscaleBy"},
}


def make_png(text_chunks: dict | None = None, size=(96, 96), color=(40, 44, 70), seed: int = 0) -> bytes:
    img = Image.new("RGB", size, color)
    d = ImageDraw.Draw(img)
    d.ellipse([20, 20, size[0] - 20, size[1] - 20], outline=(240, 200, 120), width=3)
    # 只画后 5 位：默认位图字体很小，写全 15 位会溢出 96px 的图
    d.text((6, 6), f"mock {seed % 100000:05d}", fill=(255, 255, 255))
    info = PngInfo()
    for k, v in (text_chunks or {}).items():
        info.add_text(k, v)
    buf = io.BytesIO()
    img.save(buf, format="PNG", pnginfo=info)
    return buf.getvalue()


class MockState:
    def __init__(self, gen_time: float = 0.15):
        self.lock = threading.RLock()
        self.gen_time = gen_time
        self.pending: list[dict] = []
        self.running: dict | None = None
        self.history: dict[str, dict] = {}
        self.images: dict[str, bytes] = {}
        self.seq = 0
        self.requests: list[tuple[str, str]] = []
        self.fail_pids: set[str] = set()
        self.ws_clients: list = []          # 连上 /ws 的客户端（_WSSink）

    # ---- /ws 推送（只在有客户端连着时发，普通测试不受影响）----
    def _broadcast(self, obj: dict):
        if not self.ws_clients:
            return
        txt = json.dumps(obj, ensure_ascii=False)
        for c in list(self.ws_clients):
            c.send(txt)

    # ---- 队列推进 ----
    def advance(self):
        with self.lock:
            now = time.time()
            if self.running and now - self.running["t0"] >= self.gen_time:
                pid = self.running["pid"]
                self._finalize(self.running)
                ok = (self.history.get(pid, {}).get("status", {}) or {}).get("status_str") == "success"
                self._broadcast({"type": "executing", "data": {"node": None, "prompt_id": pid}})
                if ok:
                    self._broadcast({"type": "execution_success", "data": {"prompt_id": pid}})
                else:
                    self._broadcast({"type": "execution_error", "data": {"prompt_id": pid, "exception_message": "mock error"}})
                self.running = None
            if self.running is None and self.pending:
                job = self.pending.pop(0)
                job["state"] = "running"
                job["t0"] = now
                job["ws_step"] = 0
                self.running = job
                self._broadcast({"type": "execution_start", "data": {"prompt_id": job["pid"]}})
            # 采样进度：按已用时间线性折算成 8 步（和真 ComfyUI 的 ws 消息同形状）
            if self.running:
                steps = 8
                frac = min(1.0, max(0.0, (now - self.running["t0"]) / max(0.01, self.gen_time)))
                cur = min(steps, int(frac * steps))
                if cur > self.running.get("ws_step", 0):
                    for s in range(self.running.get("ws_step", 0) + 1, cur + 1):
                        self._broadcast({"type": "progress", "data": {"value": s, "max": steps,
                                                                      "prompt_id": self.running["pid"], "node": "5"}})
                    self.running["ws_step"] = cur

    def _finalize(self, job: dict):
        pid = job["pid"]
        api = job["api"]
        if job.get("interrupted"):
            self.history[pid] = {"prompt": [0, pid, api, {}, []], "outputs": {},
                                 "status": {"status_str": "error", "completed": True,
                                            "messages": [["execution_interrupted", {"prompt_id": pid}]]}}
            return
        texts = []
        for node in api.values():
            if isinstance(node, dict):
                t = (node.get("inputs") or {}).get("text")
                if isinstance(t, str):
                    texts.append(t)
        pos = texts[0] if texts else ""
        if "[FAIL]" in pos or "失败测试" in pos:
            self.history[pid] = {"prompt": [0, pid, api, {}, []], "outputs": {},
                                 "status": {"status_str": "error", "completed": True,
                                            "messages": [["execution_error", {
                                                "prompt_id": pid, "node_id": "5", "node_type": "KSampler",
                                                "exception_type": "torch.OutOfMemoryError",
                                                "exception_message": "CUDA out of memory. Tried to allocate 2.00 GiB"}]]}}
            return
        images = []
        with self.lock:
            self.seq += 1
            seq = self.seq
        # 从 SaveImage 里拿前缀
        prefix = "FrameDeck"
        out_id = "7"
        for nid, node in api.items():
            if isinstance(node, dict) and str(node.get("class_type", "")).startswith("SaveImage"):
                prefix = str((node.get("inputs") or {}).get("filename_prefix") or "FrameDeck")
                out_id = str(nid)
        sub = prefix.rsplit("/", 1)[0] if "/" in prefix else ""
        base = prefix.rsplit("/", 1)[-1]
        filename = f"{base}_{seq:05d}_.png"
        seed = 0
        for node in api.values():
            if isinstance(node, dict) and isinstance((node.get("inputs") or {}).get("seed"), (int, float)):
                seed = int(node["inputs"]["seed"])
        png = make_png({"prompt": json.dumps(api, ensure_ascii=False), "seed": str(seed)}, seed=seed)
        self.images[filename] = png
        # 输出的 node id 用实际 SaveImage 节点的（内置模板里是 "7"；带 LoRA / 高清修复的工作流 id 会后移）
        self.history[pid] = {"prompt": [0, pid, api, {}, []],
                             "outputs": {out_id: {"images": [{"filename": filename, "subfolder": sub, "type": "output"}]}},
                             "status": {"status_str": "success", "completed": True, "messages": [
                                 ["execution_start", {"prompt_id": pid}],
                                 ["execution_success", {"prompt_id": pid}]]}}


class _WSSink:
    """一个连上 /ws 的客户端：只管把文本帧发过去（服务端 → 客户端不掩码）。"""
    def __init__(self, sock, lock):
        self.sock = sock
        self.lock = lock
        self.alive = True

    def send(self, text: str):
        data = text.encode("utf-8")
        n = len(data)
        if n < 126:
            hdr = bytes([0x81, n])
        elif n < 65536:
            hdr = bytes([0x81, 126]) + struct.pack(">H", n)
        else:
            hdr = bytes([0x81, 127]) + struct.pack(">Q", n)
        with self.lock:
            if not self.alive:
                return
            try:
                self.sock.sendall(hdr + data)
            except Exception:
                self.alive = False


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "MockComfy/1.0"

    def log_message(self, *a):  # 安静
        pass

    # ------------------------------------------------------------ helpers
    @property
    def st(self) -> MockState:
        return self.server.state  # type: ignore[attr-defined]

    def _json(self, code: int, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _bytes(self, code: int, body: bytes, ctype="image/png"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> bytes:
        ln = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(ln) if ln else b""

    # ------------------------------------------------------------ GET
    def do_GET(self):
        self.st.requests.append(("GET", self.path))
        u = urllib.parse.urlparse(self.path)
        path = u.path
        q = urllib.parse.parse_qs(u.query)
        self.st.advance()
        if path == "/ws" and (self.headers.get("Upgrade") or "").lower() == "websocket":
            self._serve_ws()
            return
        if path == "/system_stats":
            self._json(200, {
                "system": {"os": "nt", "comfyui_version": "0.9.9-mock", "python_version": "3.12.7",
                           "pytorch_version": "2.9.0+mock", "embedded_python": False,
                           "argv": ["main.py", "--lowvram", "--port", str(self.server.server_port)]},
                "devices": [{"name": "cuda:0 NVIDIA GeForce RTX 4060 Laptop GPU : cudaMallocAsync", "type": "cuda",
                             "index": 0, "vram_total": 8589934592, "vram_free": 7000000000,
                             "torch_vram_total": 0, "torch_vram_free": 0}]})
            return
        if path == "/object_info":
            self._json(200, OBJECT_INFO)
            return
        if path == "/queue":
            with self.st.lock:
                run = [] if self.st.running is None else [[0, self.st.running["pid"], self.st.running["api"], {}, []]]
                pend = [[i + 1, j["pid"], j["api"], {}, []] for i, j in enumerate(self.st.pending)]
            self._json(200, {"queue_running": run, "queue_pending": pend})
            return
        if path == "/history":
            self._json(200, self.st.history)
            return
        if path.startswith("/history/"):
            pid = path.split("/", 2)[2]
            self._json(200, {pid: self.st.history[pid]} if pid in self.st.history else {})
            return
        if path == "/view":
            fn = (q.get("filename") or [""])[0]
            data = self.st.images.get(fn)
            if data is None:
                self._json(404, {"error": "not found"})
            else:
                self._bytes(200, data)
            return
        self._json(404, {"error": "not found", "path": path})

    # ------------------------------------------------------------ /ws（假的，只推进度）
    def _serve_ws(self):
        key = self.headers.get("Sec-WebSocket-Key") or ""
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.close_connection = True
        try:
            self.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                              f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
            self.wfile.flush()
        except Exception:
            return
        sink = _WSSink(self.connection, self.st.lock)
        with self.st.lock:
            self.st.ws_clients.append(sink)
        try:
            self.connection.settimeout(60)
            while sink.alive:
                data = self.connection.recv(4096)
                if not data:
                    break
                # 收到 ping（0x89）就回 pong；收到 close 就退出
                if data[0] & 0x0F == 0x8:
                    break
                if data[0] & 0x0F == 0x9:
                    try:
                        self.connection.sendall(bytes([0x8A, 0]))
                    except Exception:
                        break
        except Exception:
            pass
        finally:
            sink.alive = False
            with self.st.lock:
                if sink in self.st.ws_clients:
                    self.st.ws_clients.remove(sink)

    # ------------------------------------------------------------ POST
    def do_POST(self):
        self.st.requests.append(("POST", self.path))
        u = urllib.parse.urlparse(self.path)
        path = u.path
        raw = self._body()
        self.st.advance()
        if path == "/prompt":
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                self._json(400, {"error": {"type": "invalid_json", "message": "bad json"}})
                return
            prompt = data.get("prompt") if isinstance(data, dict) else None
            if not isinstance(prompt, dict) or not prompt or not all(isinstance(v, dict) and "class_type" in v for v in prompt.values()):
                self._json(400, {"error": {"type": "invalid_prompt", "message": "Prompt is not in API format"}})
                return
            node_errors = {}
            for nid, node in prompt.items():
                if node["class_type"] not in OBJECT_INFO:
                    node_errors[nid] = {"class_type": node["class_type"], "errors": [{"type": "invalid_node", "message": f"Cannot execute because node {node['class_type']} does not exist."}]}
            if node_errors:
                self._json(400, {"error": {"type": "prompt_outputs_failed_validation", "message": "Prompt outputs failed validation"}, "node_errors": node_errors})
                return
            with self.st.lock:
                pid = str(uuid.uuid4())
                job = {"pid": pid, "api": prompt, "state": "pending", "t0": 0.0}
                self.st.pending.append(job)
            self._json(200, {"prompt_id": pid, "number": len(self.st.pending), "node_errors": {}})
            return
        if path == "/queue":
            try:
                data = json.loads(raw.decode("utf-8") or "{}")
            except Exception:
                data = {}
            ids = set(data.get("delete") or [])
            with self.st.lock:
                self.st.pending = [j for j in self.st.pending if j["pid"] not in ids]
            self._json(200, {})
            return
        if path == "/interrupt":
            with self.st.lock:
                if self.st.running is not None:
                    self.st.running["interrupted"] = True
                    self.st._finalize(self.st.running)
                    self.st.running = None
                # 顺带清掉排队里的也不对——ComfyUI 的 interrupt 只停当前，排队保留
                self.st.pending = [j for j in self.st.pending if False] if False else self.st.pending
            self._json(200, {})
            return
        self._json(404, {"error": "not found", "path": path})


class MockComfy:
    def __init__(self, port: int = 0, gen_time: float = 0.15):
        self.state = MockState(gen_time)
        self.server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
        self.server.state = self.state  # type: ignore[attr-defined]
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._thread: threading.Thread | None = None

    def start(self) -> "MockComfy":
        self._thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        try:
            self.server.shutdown()
            self.server.server_close()
        except Exception:
            pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8188
    m = MockComfy(port=port, gen_time=0.6).start()
    print(f"MockComfy listening on {m.url}  (Ctrl+C to stop)", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        m.stop()
