"""ComfyUI 的 /ws 进度消息：解析 + 一个简单的后台监听器。

FrameDeck（画格）提交任务时带上了自己的 client_id，ComfyUI 只会把「这个客户端提交的任务」的进度
（采样到第几步、开始/结束/报错）发到 ws://host/ws?clientId=... 。监听器放在后台线程，
收到消息就通过回调交给界面；连不上 / 没有 websocket-client 时只是没有「采样步数」看，
出图本身不受影响（外层仍按队列与历史轮询）。
"""
from __future__ import annotations

import json
import threading
from urllib.parse import urlencode, urlparse


def ws_url(base_url: str, client_id: str) -> str:
    """把 http://127.0.0.1:8188 变成 ws://127.0.0.1:8188/ws?clientId=xxx。"""
    p = urlparse(str(base_url or "").rstrip("/"))
    scheme = "wss" if p.scheme in ("https", "wss") else "ws"
    netloc = p.netloc or "127.0.0.1:8188"
    return f"{scheme}://{netloc}/ws?{urlencode({'clientId': client_id})}"


def parse_ws_message(raw) -> dict | None:
    """把一条 ComfyUI /ws 的原始消息解析成 {"kind": ..., ...}；不认识的消息返回 None。"""
    if isinstance(raw, (bytes, bytearray)):
        try:
            raw = raw.decode("utf-8")
        except Exception:
            return None
    if not isinstance(raw, str):
        return None
    try:
        msg = json.loads(raw)
    except Exception:
        return None
    if not isinstance(msg, dict):
        return None
    t = msg.get("type")
    d = msg.get("data") if isinstance(msg.get("data"), dict) else {}

    def _pid() -> str:
        return str(msg.get("prompt_id") or d.get("prompt_id") or "")

    try:
        if t == "progress":
            # 新版：value / max / prompt_id / node 在顶层；老版：在 data 里
            v = msg.get("value") if msg.get("value") is not None else d.get("value")
            m = msg.get("max") if msg.get("max") is not None else d.get("max")
            v = int(v or 0)
            m = int(m or 0)
            if m <= 0:
                return None
            return {"kind": "progress", "value": max(0, min(v, m)), "max": m, "prompt_id": _pid(),
                    "node": str(msg.get("node") or d.get("node") or "")}
        if t == "execution_start":
            return {"kind": "start", "prompt_id": _pid()}
        if t == "executing":
            nid = msg.get("node", d.get("node"))
            return {"kind": "executing", "node": None if nid is None else str(nid), "prompt_id": _pid()}
        if t == "execution_success":
            return {"kind": "success", "prompt_id": _pid()}
        if t == "execution_interrupted":
            return {"kind": "idle", "prompt_id": _pid()}
        if t == "execution_error":
            text = str(msg.get("exception_message") or d.get("exception_message") or "")
            return {"kind": "error", "prompt_id": _pid(), "message": text[:200]}
    except (TypeError, ValueError):
        return None
    return None


class ProgressWatcher:
    """后台线程：连 ws://…/ws?clientId=…，把解析后的消息交给 on_message(msg)；状态变化交给 on_state(state)。

    state: "connected" | "disconnected" | "unavailable"（没装 websocket-client）。
    断开后每 2 秒自动重连，直到 stop()（stop 不阻塞；线程是 daemon，最迟约 1.5 秒后退出）。
    """

    def __init__(self, url: str, on_message, on_state=None):
        self.url = url
        self.on_message = on_message
        self.on_state = on_state
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="framedeck-ws", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _notify(self, state: str) -> None:
        if self.on_state:
            try:
                self.on_state(state)
            except Exception:
                pass

    def _run(self) -> None:
        try:
            import websocket  # type: ignore  # websocket-client
        except Exception:
            self._notify("unavailable")
            return
        while not self._stop.is_set():
            try:
                ws = websocket.create_connection(self.url, timeout=1.0)
            except Exception:
                self._notify("disconnected")
                self._stop.wait(2.0)
                continue
            self._notify("connected")
            try:
                while not self._stop.is_set():
                    try:
                        raw = ws.recv()
                    except websocket.WebSocketTimeoutException:
                        continue
                    except Exception:
                        break
                    if not raw:
                        continue
                    m = parse_ws_message(raw)
                    if m:
                        try:
                            self.on_message(m)
                        except Exception:
                            pass
            finally:
                try:
                    ws.close()
                except Exception:
                    pass
            if not self._stop.is_set():
                self._notify("disconnected")
                self._stop.wait(1.5)
