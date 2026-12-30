"""统一的 AI 接口：翻译 / 写提示词 / 搭工作流 共用同一套 OpenAI 兼容配置。

只依赖一个 HTTP 端点：{base}/chat/completions（DeepSeek、OpenAI、本地 Ollama / LM Studio 等都兼容）。
设置里只有一份 API 地址 / Key / 模型（settings["ai"]），三个功能都从这里取。
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlparse

import requests

from . import config
from . import secrets as _secrets
from . import workflow as wf


class AIError(RuntimeError):
    """给人看的 AI 接口错误。"""


def ai_config(settings: dict) -> dict:
    ai = dict(config.DEFAULT_AI)
    ai.update(settings.get("ai") or {})
    return ai


def normalize_base(base: str) -> str:
    b = str(base or "").strip().rstrip("/")
    for suffix in ("/chat/completions", "/completions"):
        if b.endswith(suffix):
            b = b[: -len(suffix)].rstrip("/")
    # 只填到域名 / 端口的（https://api.deepseek.com、http://127.0.0.1:11434）自动补 /v1；
    # 自己填了路径的原样保留（有些中转站是 /api/v2 之类）。
    if b:
        try:
            u = urlparse(b)
            if u.scheme in ("http", "https") and u.netloc and u.path in ("", "/"):
                b = b + "/v1"
        except Exception:  # noqa: BLE001
            pass
    return b


def is_local_base(base: str) -> bool:
    try:
        host = (urlparse(str(base or "")).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return False
    return host in ("127.0.0.1", "localhost", "::1", "0.0.0.0", "host.docker.internal")


def _safe_base(base: str) -> str:
    """给错误信息显示用的地址：去掉可能被误填进去的 user:pass@ 和 ?query，避免把敏感内容显示出来。"""
    try:
        u = urlparse(str(base or ""))
        host = u.hostname or ""
        if ":" in host and not host.startswith("["):
            host = "[" + host + "]"
        port = (":" + str(u.port)) if u.port else ""
        return f"{u.scheme}://{host}{port}{u.path or ''}"
    except Exception:  # noqa: BLE001
        return "（地址无法解析）"


def transport_problem(base: str, key: str) -> str | None:
    """Key 的传输守卫：远程地址必须 https；返回问题描述，None 表示可以安全发送。

    本机地址（127.0.0.1 / localhost 等）可以走 http，不出本机。
    """
    if not key or is_local_base(base):
        return None
    try:
        scheme = (urlparse(str(base or "")).scheme or "").lower()
    except Exception:  # noqa: BLE001
        scheme = ""
    if scheme != "https":
        return "为保护 API Key，远程 AI 接口必须使用 https:// 地址；不会用明文 http 把 Key 发出去（本机地址 127.0.0.1 / localhost 可以用 http）。"
    return None


def is_configured(ai: dict) -> bool:
    """有地址 + 有模型，并且（有 Key 或 是本机地址）就算配好了。"""
    base = normalize_base(ai.get("base"))
    model = str(ai.get("model") or "").strip()
    key = str(ai.get("key") or "").strip()
    return bool(base and model and (key or is_local_base(base)))


# 生成长文本（写提示词 / 搭工作流）时的等待上限（秒）。
# 云端：一次写很多条提示词、或模型在高峰期排队时可能要等好几分钟，统一给 300 秒。
# 本机（Ollama 等）会先“思考”再写，qwen3:8b 在普通笔记本上实测：写 4 条提示词约 75 秒、
# 搭一套工作流约 4 分钟 —— 本机给得更宽：写词 420 秒、搭工作流 700 秒。
_TIMEOUT_PROMPT = 300.0
_TIMEOUT_PLAN = 300.0
_TIMEOUT_LOCAL_PROMPT = 420.0
_TIMEOUT_LOCAL_PLAN = 700.0


def generate_timeout(ai: dict, kind: str = "prompt") -> float:
    """生成长文本时等多久：本机地址给足时间，云端保持原来的短超时。kind: 'prompt' 写词 / 'plan' 搭工作流。"""
    if is_local_base(str(ai.get("base") or "")):
        return _TIMEOUT_LOCAL_PROMPT if kind == "prompt" else _TIMEOUT_LOCAL_PLAN
    return _TIMEOUT_PROMPT if kind == "prompt" else _TIMEOUT_PLAN


def config_hint(ai: dict) -> str:
    """一句话描述当前 AI 配置状态（给主界面/提示用）。"""
    if is_configured(ai):
        return f"AI 已配置 · {ai.get('model')}"
    if normalize_base(ai.get("base")) and str(ai.get("model") or "").strip():
        return "AI 还没填 Key"
    return "AI 未配置"


def translator_cfg(settings: dict) -> dict:
    """翻译用的引擎配置。

    这里的翻译只用于「把英文提示词翻成中文给用户看」，不会改动发给 ComfyUI 的英文提示词。
    保险开关：只有 translate.api_translate 显式勾选（且统一 AI 接口配置好了）才用 AI 接口翻译；
    否则只用离线词典 + 免费在线引擎，避免悄悄消耗 API 额度。
    """
    tcfg = dict(settings.get("translate") or {})
    ai = ai_config(settings)
    if is_configured(ai) and tcfg.get("api_translate"):
        tcfg["custom_mode"] = "openai"
        tcfg["openai_base"] = normalize_base(ai["base"])
        tcfg["openai_key"] = str(ai.get("key") or "").strip()
        tcfg["openai_model"] = str(ai.get("model") or "").strip()
    else:
        tcfg["custom_mode"] = "none"
    return tcfg


# --------------------------------------------------------------------------- #
#  基础调用
# --------------------------------------------------------------------------- #
def _content_text(data: dict) -> str:
    try:
        content = data["choices"][0]["message"]["content"]
    except Exception as e:  # noqa: BLE001
        raise AIError("AI 接口返回的格式不对（没有 choices[0].message.content）") from e
    if isinstance(content, list):
        content = "".join(str(p.get("text") or "") if isinstance(p, dict) else str(p) for p in content)
    text = str(content or "")
    # 推理模型可能带 <think>…</think>，剥掉
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    return text


def chat(ai: dict, messages: list[dict], temperature: float | None = None, timeout: float = 75.0,
         max_tokens: int | None = None) -> str:
    """一次非流式的 chat 调用，返回助手文本。失败抛 AIError（带人话原因）。"""
    base = normalize_base(ai.get("base"))
    model = str(ai.get("model") or "").strip()
    key = str(ai.get("key") or "").strip()
    if not base:
        raise AIError("还没填 AI 接口地址（例如 https://api.deepseek.com/v1）")
    if not model:
        raise AIError("还没填模型名（例如 deepseek-chat）")
    if not key and not is_local_base(base):
        raise AIError("还没填 API Key（地址不是本机，需要 Key）")
    guard = transport_problem(base, key)
    if guard:
        raise AIError(guard)
    url = base + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    temp = ai.get("temperature", 0.7) if temperature is None else temperature
    payload: dict = {"model": model, "messages": messages, "stream": False}
    try:
        payload["temperature"] = float(temp)
    except Exception:  # noqa: BLE001
        pass
    if max_tokens:
        payload["max_tokens"] = int(max_tokens)
    shown = _safe_base(base)                      # 错误信息里只显示脱敏后的地址
    try:
        # allow_redirects=False：带 Key 的请求绝不跟随重定向（防止 Key 被转发到别的主机）
        r = requests.post(url, headers=headers, json=payload, timeout=(6, max(5.0, float(timeout))),
                          allow_redirects=False)
    except requests.exceptions.ConnectTimeout:
        raise AIError(f"连接 AI 接口超时：{shown}（地址 / 网络对吗？本机模型的话确认服务已启动）") from None
    except requests.exceptions.ReadTimeout:
        raise AIError(f"AI 接口等了 {int(timeout)} 秒还没回（模型太慢或太忙），稍后再试") from None
    except requests.exceptions.ConnectionError:
        raise AIError(f"连不上 AI 接口：{shown}（地址对吗？本机模型的话确认服务已启动）") from None
    except requests.RequestException as e:
        raise AIError("请求 AI 接口出错：" + _secrets.redact(str(e), key)) from None
    if 300 <= r.status_code < 400:
        raise AIError(f"AI 接口返回了重定向（{r.status_code}）。为保护 API Key 不会跟随跳转——请把接口地址直接填成最终地址。")
    if r.status_code != 200:
        detail = ""
        try:
            j = r.json()
            detail = str((j.get("error") or {}).get("message") or j.get("message") or "")
        except Exception:  # noqa: BLE001
            detail = (r.text or "").strip()
        detail = _secrets.redact(" ".join(detail.split())[:200], key)   # 服务器回显里若带了 Key，也要抹掉
        reason = {
            400: "请求被拒绝（400）——模型名 / 参数可能不对",
            401: "API Key 不对或没权限（401）",
            402: "账户余额不足（402）",
            403: "没有权限（403）——Key 可能没有这个模型的权限",
            404: "接口地址不对（404）——地址一般以 /v1 结尾，模型名也要对",
            429: "被限流或额度用完了（429），稍后再试",
        }.get(r.status_code, f"AI 接口返回 {r.status_code}")
        raise AIError(reason + (f"：{detail}" if detail else ""))
    try:
        data = r.json()
    except Exception:  # noqa: BLE001
        raise AIError("AI 接口返回的不是 JSON（地址可能填成了网页而不是 API）") from None
    text = _content_text(data)
    if not text:
        raise AIError("AI 返回了空内容，稍后再试一次")
    return text


def extract_json(text: str):
    """从模型回复里抠出 JSON（容忍 ```json 代码块和前后废话）。"""
    if not isinstance(text, str):
        raise AIError("AI 没有返回文本")
    s = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", s, flags=re.S | re.I)
    candidates = [m.group(1).strip()] if m else []
    candidates.append(s)
    for cand in candidates:
        try:
            return json.loads(cand)
        except Exception:  # noqa: BLE001
            pass
        start = cand.find("{")
        while start != -1:
            depth = 0
            in_str = False
            esc = False
            for i in range(start, len(cand)):
                ch = cand[i]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                    continue
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(cand[start:i + 1])
                        except Exception:  # noqa: BLE001
                            break
            start = cand.find("{", start + 1)
    raise AIError("AI 的输出不是合法 JSON，再试一次（或换个说法 / 换个模型）")


# --------------------------------------------------------------------------- #
#  AI 写提示词
# --------------------------------------------------------------------------- #
_PROMPT_SYS = (
    "你是 Stable Diffusion / Flux 的提示词工程师。用户用中文描述想画的画面，"
    "你把它写成可以直接出图的英文正向提示词：逗号分隔的 tag 或短语，按「主体 → 动作/细节 → 环境 → 光线 → 风格 → 画质词」组织。"
    "只输出提示词本身，不要编号、不要解释、不要引号、不要 markdown。"
)


def _clean_prompt_line(line: str) -> str:
    s = str(line or "").strip()
    # 模型爱写「1. …」「- 2) …」「**3.** …」，剥两层：项目符号 + 编号
    for _ in range(2):
        s = re.sub(r"^\s*(?:[-*•·]+\s*)?(?:[-*•·]|\d+\s*[\.\)、:：](?:\s+|$)|[（(]\d+[)）])\s*", "", s)
        s = s.strip().strip("\"'“”‘’`*").strip()
    s = re.sub(r"^(?:prompt|positive prompt|正向提示词|提示词)\s*[:：]\s*", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s)
    return s


def make_prompts(ai: dict, idea: str, n: int = 4, extra: str = "") -> list[str]:
    """按一句中文需求生成 n 条英文正向提示词（一行一条），失败抛 AIError。"""
    idea = " ".join(str(idea or "").split())
    if not idea:
        raise AIError("先写一句你想画什么")
    try:
        n = max(1, min(12, int(n)))
    except Exception:  # noqa: BLE001
        n = 4
    user = f"画面需求：{idea}\n"
    if str(extra or "").strip():
        user += f"补充要求：{' '.join(str(extra).split())}\n"
    user += f"请给出 {n} 条不同构图或风格的变体，每行一条英文正向提示词。"
    content = chat(ai, [{"role": "system", "content": _PROMPT_SYS}, {"role": "user", "content": user}],
                   temperature=ai.get("temperature", 0.8), timeout=generate_timeout(ai, "prompt"))
    lines: list[str] = []
    seen: set[str] = set()
    for raw in content.splitlines():
        s = _clean_prompt_line(raw)
        if not s or len(s) < 3 or len(s) > 2000:
            continue
        # 过滤掉模型爱说的客套话 / 纯中文解释行
        if re.match(r"^(here are|sure|当然|好的|以下|以下是|希望|these are|note[:：])", s, flags=re.I):
            continue
        if not re.search(r"[A-Za-z]", s):
            continue
        k = s.lower()
        if k in seen:
            continue
        seen.add(k)
        lines.append(s)
    if not lines:
        raise AIError("AI 没给出可用的提示词（回复里没有英文行），再试一次")
    return lines[:n]


# --------------------------------------------------------------------------- #
#  AI 搭工作流
# --------------------------------------------------------------------------- #
_PLAN_SYS = """你是 ComfyUI 工作流架构师。根据用户的需求，从本机可用的选项里挑参数，只输出一个 JSON 对象；不要 markdown 代码块，不要任何解释。

JSON 字段说明：
- title：不超过 20 个字的中文标题
- positive：英文正向提示词（逗号分隔的 tag / 短语）
- negative：英文负面提示词
- kind：主模型类型，二选一："checkpoint" 或 "unet"
  · "checkpoint"：用 Checkpoint 加载器（CheckpointLoaderSimple）。在 checkpoint 字段填「可用 Checkpoint」里的原名之一；unet / clip_name / clip_type / vae_name 一律填空字符串 ""。
  · "unet"：用 UNET / GGUF 模型（UnetLoaderGGUF 或 UnetLoader）。在 unet 字段填「可用 UNET / GGUF」里的原名之一，checkpoint 填 ""；并且必须从「可用文本编码器（CLIPLoader 的 clip_name）」「可用 CLIP 类型（CLIPLoader 的 type）」「可用 VAE（VAELoader 的 vae_name）」里各选一个填进 clip_name / clip_type / vae_name。
    文本编码器 / type / VAE 要和所选的 UNET 配套：以「可用 CLIP 类型」列表为准，看文件名与类型名里的系列词是否相同（krea / k2 ↔ krea2、moss ↔ moss_image、minimax ↔ minimax 等）；Anima 这类基于 Qwen 文本编码器的模型通常选 qwen_image；同系列有多个文本编码器时优先选名字里带该系列词的那个；拿不准就选列表里第一个。
    用户提到 UNET / GGUF / 融合模型 / .gguf 量化文件（例如 Krea2、Anima 的模型），或「可用 UNET / GGUF」里有明显符合需求的模型时，就选 "unet"。
- checkpoint / unet / clip_name / clip_type / vae_name：见 kind
- width、height：512~2048 之间且是 8 的倍数的整数；按画面方向选（竖图高>宽，横图宽>高）
- steps：10~60 的整数；cfg：1~15 的数（Turbo / 蒸馏类模型如 Krea2 常用低 CFG ≈ 1.0、8~16 步；普通 SDXL 模型常用 CFG 5~8、20~30 步）
- sampler_name、scheduler：必须来自「可用采样器 / 可用调度器」列表
- loras：数组，元素形如 {"name": "可用 LoRA 原名", "strength": 0.6}（strength 0~1.2）；只能选与本机主模型同一系列的 LoRA（看名字里的系列 / 文件夹前缀，例如 ANIMA\\ 开头的是 Anima 用的、K2\\ 开头的是 Krea 2 用的）；用户没提 LoRA、或列表里没有合适的，就给 []，绝不能编造
- hires：用户要「高清修复 / 放大 / 更精细」时给 {"scale": 1.2~2.5, "denoise": 0.2~0.6, "steps": 8~30, "upscale_method": "bicubic"}；不需要就给 null

注意：本程序拼的是单文本编码器链路；需要双文本编码器的模型（DualCLIPLoader 一类）不在支持范围，不要为了搭 "unet" 方案去选它们。
只输出这个 JSON 对象本身。"""


def _options_line(label: str, items: list[str], limit: int = 80) -> str:
    items = [str(x) for x in (items or [])]
    if not items:
        return f"{label}：无"
    shown = items[:limit]
    more = f" …等共 {len(items)} 个" if len(items) > limit else ""
    return f"{label}：" + "、".join(shown) + more


def plan_workflow(ai: dict, idea: str, choices: dict, base: dict | None = None) -> tuple[dict, dict, str]:
    """让 AI 出方案并拼成可提交的 API 工作流。返回 (api, 规整后的方案, 标题)。失败抛 AIError。"""
    idea = " ".join(str(idea or "").split())
    if not idea:
        raise AIError("先写一句你想要什么样的工作流")
    ch = choices or {}
    if not (ch.get("checkpoints") or ch.get("unets")):
        raise AIError("这台 ComfyUI 没有可用的 Checkpoint 或 UNET / GGUF 模型，搭不了工作流")
    sys = _PLAN_SYS + "\n\n本机可用选项：\n" + "\n".join([
        _options_line("可用 Checkpoint", ch.get("checkpoints") or []),
        _options_line("可用 UNET / GGUF", ch.get("unets") or []),
        _options_line("可用文本编码器（CLIPLoader 的 clip_name）", ch.get("clip_models") or []),
        _options_line("可用 CLIP 类型（CLIPLoader 的 type）", ch.get("clip_types") or []),
        _options_line("可用 VAE（VAELoader 的 vae_name）", ch.get("vaes") or []),
        _options_line("可用 LoRA", ch.get("loras") or []),
        _options_line("可用采样器", ch.get("samplers") or []),
        _options_line("可用调度器", ch.get("schedulers") or []),
        "可用放大算法：nearest-exact、bilinear、area、bicubic、lanczos",
    ])
    messages = [{"role": "system", "content": sys}, {"role": "user", "content": "需求：" + idea}]
    last_err: Exception | None = None
    for attempt in range(2):
        content = chat(ai, messages, temperature=ai.get("temperature", 0.7), timeout=generate_timeout(ai, "plan"))
        try:
            plan = extract_json(content)
            api, p = wf.build_plan_workflow(plan, ch, base)
            return api, p, p.get("title") or "AI 方案"
        except Exception as e:  # noqa: BLE001
            last_err = e
            messages = messages + [
                {"role": "assistant", "content": content[:1500]},
                {"role": "user", "content": f"上面这段不能用：{e}。请只重新输出一个符合字段说明的合法 JSON 对象。"},
            ]
    raise AIError(f"AI 给的方案没能用起来：{last_err}")
