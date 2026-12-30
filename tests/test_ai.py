"""统一 AI 接口 / 写提示词 / 搭工作流的测试。全部走本机假服务，不碰外网。

运行： PYTHONUTF8=1 python -m unittest tests.test_ai -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from framedeck import ai as ai_core  # noqa: E402
from framedeck import config, tasks  # noqa: E402
from framedeck import translate as tr_mod  # noqa: E402
from framedeck import workflow as wf  # noqa: E402
from framedeck.comfy_client import collect_options  # noqa: E402
from framedeck.tasks import BatchEngine, Card, STATUS_DONE, STATUS_FAILED  # noqa: E402
from framedeck.translate import Translator  # noqa: E402
from tests.mock_comfy import OBJECT_INFO, MockComfy  # noqa: E402


# --------------------------------------------------------------------------- #
#  假的 OpenAI 兼容接口
# --------------------------------------------------------------------------- #
class MockAIState:
    def __init__(self):
        self.lock = threading.Lock()
        self.replies: list[dict] = []
        self.requests: list[dict] = []

    def push(self, content: str, status: int = 200):
        with self.lock:
            self.replies.append({"status": status, "content": content})

    def next(self, rec: dict) -> dict:
        with self.lock:
            self.requests.append(rec)
            if self.replies:
                return self.replies.pop(0)
        return {"status": 200, "content": "{}"}


def _make_handler(st: MockAIState):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # noqa: D401
            pass

        def _send(self, code: int, obj: dict):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):  # noqa: N802
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except Exception:  # noqa: BLE001
                body = {}
            rec = {"path": self.path, "auth": self.headers.get("Authorization") or "", "body": body}
            rep = st.next(rec)
            if rep["status"] != 200:
                self._send(rep["status"], {"error": {"message": rep["content"], "type": "invalid_request_error"}})
                return
            self._send(200, {
                "id": "chatcmpl-mock", "object": "chat.completion", "created": 0, "model": body.get("model") or "mock",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": rep["content"]}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            })

    return H


class MockAI:
    def __init__(self):
        self.state = MockAIState()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self.state))
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/v1"
        self._t: threading.Thread | None = None

    def start(self):
        self._t = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._t.start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


def mock_choices() -> dict:
    return wf.extract_choices(OBJECT_INFO)


def ai_cfg(url: str, key: str = "sk-test") -> dict:
    return {"preset": "custom", "base": url, "key": key, "model": "mock-model", "temperature": 0.7}


GOOD_PLAN = {
    "title": "电影感雨夜",
    "positive": "cinematic photo, rainy neon street at night, 1girl with umbrella, film grain",
    "negative": "lowres, blurry, watermark",
    "checkpoint": "mock.safetensors",
    "width": 832, "height": 1216, "steps": 30, "cfg": 6.5,
    "sampler_name": "dpmpp_2m", "scheduler": "karras",
    "loras": [{"name": "detail.safetensors", "strength": 0.8}, {"name": "not_on_this_machine.safetensors", "strength": 0.5}],
    "hires": {"scale": 1.5, "denoise": 0.45, "steps": 14, "upscale_method": "bicubic"},
}


# --------------------------------------------------------------------------- #
#  配置 & 统一接口
# --------------------------------------------------------------------------- #
class TestUnifiedConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"FRAMEDECK_DATA_DIR": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_defaults_have_ai_section(self):
        s = config.load_settings()
        self.assertIn("ai", s)
        for k in ("base", "key", "model", "preset", "temperature"):
            self.assertIn(k, s["ai"])
        self.assertEqual(s["translate"]["custom_mode"], "none")   # 默认不再让翻译单独挑引擎

    def test_old_translate_api_migrates_to_unified(self):
        old = {"translate": {"custom_mode": "openai", "openai_base": "https://api.deepseek.com/v1",
                             "openai_key": "sk-old-key", "openai_model": "deepseek-chat",
                             "use_translation": True, "free_mymemory": False}}
        (Path(self.tmp.name) / "settings.json").write_text(json.dumps(old), encoding="utf-8")
        s = config.load_settings()
        self.assertEqual(s["ai"]["key"], "sk-old-key")
        self.assertEqual(s["ai"]["base"], "https://api.deepseek.com/v1")
        self.assertEqual(s["ai"]["model"], "deepseek-chat")
        self.assertEqual(s["ai"]["preset"], "custom")
        self.assertEqual(s["translate"]["free_mymemory"], False)  # 旧设置其他项不丢

    def test_new_ai_section_is_not_overwritten_by_old_translate(self):
        both = {"ai": {"base": "https://example.com/v1", "key": "sk-new", "model": "new-model"},
                "translate": {"custom_mode": "openai", "openai_base": "https://old", "openai_key": "sk-old", "openai_model": "old"}}
        (Path(self.tmp.name) / "settings.json").write_text(json.dumps(both), encoding="utf-8")
        s = config.load_settings()
        self.assertEqual(s["ai"]["key"], "sk-new")
        self.assertEqual(s["ai"]["model"], "new-model")

    def test_normalize_base(self):
        self.assertEqual(ai_core.normalize_base(" https://api.deepseek.com "), "https://api.deepseek.com/v1")
        self.assertEqual(ai_core.normalize_base("https://api.openai.com/v1/"), "https://api.openai.com/v1")
        self.assertEqual(ai_core.normalize_base("https://x.com/v1/chat/completions"), "https://x.com/v1")
        self.assertEqual(ai_core.normalize_base("http://127.0.0.1:11434"), "http://127.0.0.1:11434/v1")
        self.assertEqual(ai_core.normalize_base(""), "")

    def test_is_configured_and_hint(self):
        self.assertFalse(ai_core.is_configured({"base": "https://api.deepseek.com/v1", "key": "", "model": "deepseek-chat"}))
        self.assertTrue(ai_core.is_configured({"base": "https://api.deepseek.com/v1", "key": "sk-x", "model": "deepseek-chat"}))
        self.assertTrue(ai_core.is_configured({"base": "http://127.0.0.1:11434/v1", "key": "", "model": "qwen3:8b"}))   # 本机免 Key
        self.assertFalse(ai_core.is_configured({"base": "", "key": "sk", "model": "m"}))
        self.assertIn("Key", ai_core.config_hint({"base": "https://api.deepseek.com/v1", "key": "", "model": "m"}))
        self.assertIn("未配置", ai_core.config_hint({"base": "", "key": "", "model": ""}))
        self.assertIn("mock-model", ai_core.config_hint({"base": "http://127.0.0.1:11434/v1", "key": "", "model": "mock-model"}))

    def test_translator_cfg_uses_unified_ai_first(self):
        s = config.load_settings()
        s["ai"] = ai_cfg("http://127.0.0.1:11434", key="")
        s["translate"]["custom_mode"] = "deepl"   # 旧设置里选过 DeepL，也以统一接口为准
        # 保险开关默认关：就算 AI 接口配好了，翻译也不会去调它
        self.assertEqual(s["translate"].get("api_translate"), False)
        t0 = ai_core.translator_cfg(s)
        self.assertEqual(t0["custom_mode"], "none")
        # 显式勾选保险开关后才用 AI 接口
        s["translate"]["api_translate"] = True
        t = ai_core.translator_cfg(s)
        self.assertEqual(t["custom_mode"], "openai")
        self.assertEqual(t["openai_base"], "http://127.0.0.1:11434/v1")
        self.assertEqual(t["openai_model"], "mock-model")
        self.assertEqual(t["openai_key"], "")
        # 没配置统一接口：翻译只走词典 + 免费在线引擎
        s2 = config.load_settings()
        t2 = ai_core.translator_cfg(s2)
        self.assertEqual(t2["custom_mode"], "none")
        # 不修改传入的 settings
        self.assertEqual(s2["translate"]["custom_mode"], "none")


# --------------------------------------------------------------------------- #
#  chat / 错误提示
# --------------------------------------------------------------------------- #
class TestChat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = MockAI().start()

    @classmethod
    def tearDownClass(cls):
        cls.api.stop()

    def setUp(self):
        self.api.state.replies.clear()
        self.api.state.requests.clear()

    def test_chat_ok_sends_bearer_and_model(self):
        self.api.state.push("<think>先想想…</think>你好，我是 AI")
        out = ai_core.chat(ai_cfg(self.api.url), [{"role": "user", "content": "hi"}])
        self.assertEqual(out, "你好，我是 AI")
        req = self.api.state.requests[0]
        self.assertEqual(req["path"], "/v1/chat/completions")
        self.assertEqual(req["auth"], "Bearer sk-test")
        self.assertEqual(req["body"]["model"], "mock-model")
        self.assertFalse(req["body"]["stream"])
        self.assertEqual(req["body"]["messages"][-1]["content"], "hi")

    def test_local_base_does_not_require_key(self):
        self.api.state.push("本地模型回答")
        out = ai_core.chat(ai_cfg(self.api.url, key=""), [{"role": "user", "content": "hi"}])
        self.assertEqual(out, "本地模型回答")
        self.assertEqual(self.api.state.requests[0]["auth"], "")

    def test_missing_config_raises_ai_error(self):
        with self.assertRaises(ai_core.AIError) as cm:
            ai_core.chat({"base": "", "key": "", "model": "m"}, [{"role": "user", "content": "x"}])
        self.assertIn("接口地址", str(cm.exception))
        with self.assertRaises(ai_core.AIError):
            ai_core.chat({"base": "https://api.deepseek.com/v1", "key": "", "model": "m"}, [{"role": "user", "content": "x"}])
        with self.assertRaises(ai_core.AIError):
            ai_core.chat({"base": "https://api.deepseek.com/v1", "key": "sk", "model": ""}, [{"role": "user", "content": "x"}])

    def test_401_gives_human_message(self):
        self.api.state.push("Incorrect API key provided", status=401)
        with self.assertRaises(ai_core.AIError) as cm:
            ai_core.chat(ai_cfg(self.api.url), [{"role": "user", "content": "x"}])
        msg = str(cm.exception)
        self.assertIn("401", msg)
        self.assertIn("Incorrect API key", msg)

    def test_unreachable_gives_human_message(self):
        cfg = ai_cfg("http://127.0.0.1:9/v1")
        with self.assertRaises(ai_core.AIError) as cm:
            ai_core.chat(cfg, [{"role": "user", "content": "x"}], timeout=2)
        self.assertIn("连不上", str(cm.exception))

    def test_empty_content_is_error(self):
        self.api.state.push("   ")
        with self.assertRaises(ai_core.AIError):
            ai_core.chat(ai_cfg(self.api.url), [{"role": "user", "content": "x"}])


# --------------------------------------------------------------------------- #
#  AI 写提示词
# --------------------------------------------------------------------------- #
class TestMakePrompts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = MockAI().start()

    @classmethod
    def tearDownClass(cls):
        cls.api.stop()

    def setUp(self):
        self.api.state.replies.clear()
        self.api.state.requests.clear()

    def test_cleans_numbering_quotes_and_caps(self):
        self.api.state.push("\n".join([
            "Here are 4 prompts:", "1. \"a cat on a windowsill, sunrise, soft light\"",
            "- 2) a cat sleeping on books, warm lamp", "3) 'a cat in the rain, neon reflections'",
            "4) 一只猫在窗台上（这句是中文，应过滤）", "5) a cat in space, stars, helmet",
            "6) A CAT ON A WINDOWSILL, SUNRISE, SOFT LIGHT", "7) a cat in a teacup, watercolor, pastel",
            "8) a cat in a library, autumn, cozy",
        ]))
        out = ai_core.make_prompts(ai_cfg(self.api.url), "一只猫", n=8)
        self.assertTrue(out)
        self.assertLessEqual(len(out), 8)
        self.assertTrue(all(not any(ch.isdigit() and s.startswith(ch) for ch in "12345678") for s in out))
        self.assertIn("a cat on a windowsill, sunrise, soft light", out)
        self.assertIn("a cat sleeping on books, warm lamp", out)
        self.assertEqual(sum(1 for s in out if s.lower() == "a cat on a windowsill, sunrise, soft light"), 1)   # 去重（不区分大小写）
        self.assertFalse(any("这只" in s or "中文" in s for s in out))
        self.assertFalse(any(s.lower().startswith(("here are", "sure")) for s in out))
        # 请求里有用户的需求 + 条数
        self.assertIn("一只猫", self.api.state.requests[0]["body"]["messages"][-1]["content"])
        self.assertIn("8 条", self.api.state.requests[0]["body"]["messages"][-1]["content"])

    def test_caps_at_12_even_if_asked_more(self):
        self.api.state.push("\n".join(f"prompt number {i}, style {i}, subject {i}" for i in range(30)))
        out = ai_core.make_prompts(ai_cfg(self.api.url), "x", n=99)
        self.assertEqual(len(out), 12)

    def test_no_usable_lines_raises(self):
        self.api.state.push("好的，我来帮你写提示词：\n1. 一只可爱的猫\n2. 一只在雨中的猫")
        with self.assertRaises(ai_core.AIError) as cm:
            ai_core.make_prompts(ai_cfg(self.api.url), "猫", n=4)
        self.assertIn("没给出", str(cm.exception))

    def test_empty_idea_raises_without_network(self):
        with self.assertRaises(ai_core.AIError):
            ai_core.make_prompts(ai_cfg(self.api.url), "   ", n=4)
        self.assertEqual(self.api.state.requests, [])


# --------------------------------------------------------------------------- #
#  翻译走统一 AI 接口
# --------------------------------------------------------------------------- #
class TestTranslateViaUnifiedAI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = MockAI().start()

    @classmethod
    def tearDownClass(cls):
        cls.api.stop()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"FRAMEDECK_DATA_DIR": self.tmp.name})
        self.env.start()
        self.api.state.replies.clear()
        self.api.state.requests.clear()
        self.t = Translator()
        self.t._cache_loaded = True

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _settings(self, key="sk-test"):
        s = config.load_settings()
        s["ai"] = ai_cfg(self.api.url, key=key)
        s["translate"]["free_mymemory"] = False
        s["translate"]["free_google"] = False
        s["translate"]["free_youdao"] = False
        s["translate"]["use_translation"] = True
        s["translate"]["api_translate"] = True
        return s

    def test_unknown_phrase_goes_to_the_ai_api(self):
        self.api.state.push("大雾里安静的灯塔")
        text = "a quiet lighthouse in heavy fog"
        out, info = self.t.translate_prompt(text, ai_core.translator_cfg(self._settings()))
        self.assertEqual(out, "大雾里安静的灯塔")
        self.assertEqual(info["engine"], "AI 接口")
        self.assertEqual(info["translated"], 1)
        req = self.api.state.requests[0]
        self.assertEqual(req["auth"], "Bearer sk-test")
        self.assertEqual(req["body"]["model"], "mock-model")
        self.assertIn("a quiet lighthouse in heavy fog", req["body"]["messages"][-1]["content"])

    def test_dictionary_still_handles_common_tags_without_calling_api(self):
        self.api.state.push("不应该被用到")
        out, info = self.t.translate_prompt("masterpiece, 1girl, cyberpunk", ai_core.translator_cfg(self._settings()))
        self.assertIn("杰作", out)
        self.assertEqual(self.api.state.requests, [])     # 全被词典覆盖，不发请求、不花钱

    def test_ai_failure_falls_back_to_original_text(self):
        self.api.state.push("bad key", status=401)
        settings = self._settings()
        tcfg = ai_core.translator_cfg(settings)
        tcfg["use_translation"] = True
        out, info = self.t.translate_prompt("a quiet lighthouse in heavy fog", tcfg)
        self.assertEqual(out, "a quiet lighthouse in heavy fog")   # 失败保留原文，照样能出图
        self.assertEqual(info["translated"], 0)
        self.assertGreaterEqual(info["failed"], 1)

    def test_unconfigured_ai_does_not_call_network(self):
        s = config.load_settings()
        s["translate"].update({"free_mymemory": False, "free_google": False, "free_youdao": False, "use_translation": True})
        out, info = self.t.translate_prompt("a quiet lighthouse in heavy fog", ai_core.translator_cfg(s))
        self.assertEqual(out, "a quiet lighthouse in heavy fog")
        self.assertEqual(self.api.state.requests, [])


# --------------------------------------------------------------------------- #
#  搭工作流：规整 + 拼图
# --------------------------------------------------------------------------- #
class TestPlanWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = MockAI().start()
        cls.choices = mock_choices()

    @classmethod
    def tearDownClass(cls):
        cls.api.stop()

    def setUp(self):
        self.api.state.replies.clear()
        self.api.state.requests.clear()

    def test_choices_read_from_object_info(self):
        self.assertIn("mock.safetensors", self.choices["checkpoints"])
        self.assertIn("detail.safetensors", self.choices["loras"])
        self.assertIn("dpmpp_2m", self.choices["samplers"])
        self.assertIn("karras", self.choices["schedulers"])

    def test_normalize_plan_drops_unknown_lora_and_clamps(self):
        p = wf.normalize_plan({
            "title": "  测试  方案  ", "checkpoint": "not-exist.safetensors", "width": 833, "height": 99999,
            "steps": 500, "cfg": 99, "sampler_name": "made-up", "scheduler": "made-up",
            "positive": " 1girl ", "negative": " lowres ",
            "loras": [{"name": "not_on_this_machine.safetensors", "strength": 0.9}, {"name": "detail.safetensors", "strength": 5},
                      "detail.safetensors", {"name": "detail.safetensors", "strength": 0.3}, {"name": ""}],
            "hires": {"scale": 9, "denoise": 5, "steps": 999, "upscale_method": "nope"},
        }, self.choices, {"ckpt": "sdxl.safetensors", "steps": 28, "cfg": 7.0, "sampler_name": "dpmpp_2m", "scheduler": "karras"})
        self.assertEqual(p["title"], "测试 方案")
        self.assertEqual(p["checkpoint"], "sdxl.safetensors")      # 不存在的用底模
        self.assertEqual(p["width"] % 8, 0)
        self.assertLessEqual(p["height"], 4096)
        self.assertEqual(p["steps"], 150)
        self.assertEqual(p["cfg"], 30.0)
        self.assertEqual(p["sampler_name"], "dpmpp_2m")
        self.assertEqual(p["scheduler"], "karras")
        self.assertEqual(p["positive"], "1girl")
        self.assertEqual(p["negative"], "lowres")
        self.assertEqual([x["name"] for x in p["loras"]], ["detail.safetensors"])   # 只留存在的、去重、最多 MAX_PLAN_LORAS
        self.assertEqual(p["loras"][0]["strength"], 2.0)             # 5 被夹到上限 2.0；第二条重复的强度 0.3 被忽略
        self.assertEqual(p["dropped_loras"], ["not_on_this_machine.safetensors"])
        self.assertEqual(p["hires"]["scale"], 4.0)
        self.assertEqual(p["hires"]["denoise"], 1.0)
        self.assertEqual(p["hires"]["steps"], 150)
        self.assertEqual(p["hires"]["upscale_method"], "bicubic")

    def test_normalize_rejects_non_dict(self):
        with self.assertRaises(wf.WorkflowError):
            wf.normalize_plan("not a dict", self.choices)  # type: ignore[arg-type]

    def test_build_plan_workflow_plain(self):
        plan = {"title": "简单", "checkpoint": "mock.safetensors", "width": 512, "height": 768, "steps": 20, "cfg": 7,
                "sampler_name": "euler", "scheduler": "normal", "positive": "a cat", "negative": "lowres",
                "loras": [], "hires": None}
        api, p = wf.build_plan_workflow(plan, self.choices)
        self.assertEqual(len(api), 7)
        self.assertFalse(any(n["class_type"] == "LoraLoader" for n in api.values()))
        self.assertFalse(any(n["class_type"] == "LatentUpscaleBy" for n in api.values()))
        info = wf.analyze(api)
        self.assertTrue(info.positive)
        self.assertEqual(info.checkpoints, ["mock.safetensors"])
        self.assertEqual(info.lora_targets, [])
        self.assertEqual(wf.validate_api(api, OBJECT_INFO), [])

    def test_build_plan_workflow_with_loras_and_hires(self):
        api, p = wf.build_plan_workflow(GOOD_PLAN, self.choices)
        classes = [n["class_type"] for n in api.values()]
        self.assertEqual(classes.count("LoraLoader"), 1)
        self.assertEqual(classes.count("KSampler"), 2)
        self.assertEqual(classes.count("LatentUpscaleBy"), 1)
        self.assertEqual(classes.count("CLIPTextEncode"), 2)
        ck = next(n for n in api.values() if n["class_type"] == "CheckpointLoaderSimple")
        lora = next(n for n in api.values() if n["class_type"] == "LoraLoader")
        pos = next(n for n in api.values() if n["class_type"] == "CLIPTextEncode" and n["inputs"]["text"] == GOOD_PLAN["positive"])
        neg = next(n for n in api.values() if n["class_type"] == "CLIPTextEncode" and n["inputs"]["text"] == GOOD_PLAN["negative"])
        self.assertEqual(lora["inputs"]["model"], [id_of(api, ck), 0])
        self.assertEqual(lora["inputs"]["clip"], [id_of(api, ck), 1])
        self.assertEqual(lora["inputs"]["lora_name"], "detail.safetensors")
        self.assertEqual(lora["inputs"]["strength_model"], 0.8)
        self.assertEqual(lora["inputs"]["strength_clip"], 0.8)
        self.assertEqual(pos["inputs"]["clip"], [id_of(api, lora), 1])   # 提示词接在 LoRA 之后
        self.assertEqual(neg["inputs"]["clip"], [id_of(api, lora), 1])
        k1 = next(n for n in api.values() if n["class_type"] == "KSampler" and n["inputs"]["denoise"] == 1.0)
        k2 = next(n for n in api.values() if n["class_type"] == "KSampler" and n["inputs"]["denoise"] == 0.45)
        up = next(n for n in api.values() if n["class_type"] == "LatentUpscaleBy")
        dec = next(n for n in api.values() if n["class_type"] == "VAEDecode")
        save = next(n for n in api.values() if n["class_type"] == "SaveImage")
        self.assertEqual(k1["inputs"]["model"], [id_of(api, lora), 0])
        self.assertEqual(k1["inputs"]["positive"], [id_of(api, pos), 0])
        self.assertEqual(k1["inputs"]["negative"], [id_of(api, neg), 0])
        self.assertEqual(up["inputs"]["samples"], [id_of(api, k1), 0])
        self.assertEqual(up["inputs"]["scale_by"], 1.5)
        self.assertEqual(k2["inputs"]["latent_image"], [id_of(api, up), 0])
        self.assertEqual(k2["inputs"]["steps"], 14)
        self.assertEqual(k2["inputs"]["model"], [id_of(api, lora), 0])
        self.assertEqual(k2["inputs"]["positive"][0], k1["inputs"]["positive"][0])
        self.assertEqual(dec["inputs"]["samples"], [id_of(api, k2), 0])
        self.assertEqual(save["inputs"]["images"], [id_of(api, dec), 0])
        info = wf.analyze(api)
        self.assertEqual(len(info.lora_targets), 1)
        self.assertEqual(info.lora_targets[0]["name"], "detail.safetensors")
        self.assertEqual(info.checkpoints, ["mock.safetensors"])
        self.assertEqual(wf.validate_api(api, OBJECT_INFO), [])
        self.assertEqual(p["dropped_loras"], ["not_on_this_machine.safetensors"])

    def test_plan_workflow_full_roundtrip(self):
        self.api.state.push("```json\n" + json.dumps(GOOD_PLAN, ensure_ascii=False) + "\n```")
        api, p, title = ai_core.plan_workflow(ai_cfg(self.api.url), "雨夜霓虹街头的少女，电影感，加一点细节，高清修复", self.choices,
                                              {"ckpt": "mock.safetensors", "steps": 28, "cfg": 7.0, "sampler_name": "dpmpp_2m", "scheduler": "karras"})
        self.assertEqual(title, "电影感雨夜")
        self.assertEqual(p["loras"][0]["name"], "detail.safetensors")
        self.assertTrue(p["hires"])
        self.assertEqual(wf.validate_api(api, OBJECT_INFO), [])
        sys_prompt = self.api.state.requests[0]["body"]["messages"][0]["content"]
        self.assertIn("detail.safetensors", sys_prompt)       # 把本机可选 LoRA 告诉了模型
        self.assertIn("mock.safetensors", sys_prompt)
        self.assertIn("雨夜霓虹街头", self.api.state.requests[0]["body"]["messages"][-1]["content"])

    def test_plan_workflow_retries_once_after_bad_reply(self):
        self.api.state.push("好的！这是方案：{ not json")
        self.api.state.push(json.dumps(GOOD_PLAN, ensure_ascii=False))
        api, p, title = ai_core.plan_workflow(ai_cfg(self.api.url), "雨夜", self.choices)
        self.assertEqual(title, "电影感雨夜")
        self.assertEqual(len(self.api.state.requests), 2)
        msgs = self.api.state.requests[1]["body"]["messages"]
        self.assertIn("不能用", msgs[-1]["content"])

    def test_plan_workflow_gives_up_after_two_bad_replies(self):
        self.api.state.push("nope")
        self.api.state.push("still nope")
        with self.assertRaises(ai_core.AIError) as cm:
            ai_core.plan_workflow(ai_cfg(self.api.url), "雨夜", self.choices)
        self.assertIn("没能用起来", str(cm.exception))

    def test_plan_workflow_empty_idea(self):
        with self.assertRaises(ai_core.AIError):
            ai_core.plan_workflow(ai_cfg(self.api.url), "  ", self.choices)

    def test_plan_text_mentions_everything(self):
        _, p = wf.build_plan_workflow(GOOD_PLAN, self.choices)
        text = wf.plan_text(p)
        for needle in ("电影感雨夜", "detail.safetensors", "高清修复", "dpmpp_2m", "已忽略", "not_on_this_machine"):
            self.assertIn(needle, text)


class TestPlanWorkflowUnet(unittest.TestCase):
    """AI 搭工作流：UNET / GGUF 分支（UnetLoaderGGUF → LoraLoaderModelOnly 链 → KSampler，
    CLIPLoader(clip_name, type) → CLIPTextEncode ×2，VAELoader → VAEDecode）。"""

    @classmethod
    def setUpClass(cls):
        cls.api = MockAI().start()
        cls.choices = mock_choices()

    @classmethod
    def tearDownClass(cls):
        cls.api.stop()

    def setUp(self):
        self.api.state.replies.clear()
        self.api.state.requests.clear()

    def _unet_plan(self, **over):
        plan = {
            "title": "Krea2 雨夜", "kind": "unet", "checkpoint": "",
            "unet": "krea2-turbo-Q4.gguf", "clip_name": "qwen3vl_4b_fp8.safetensors",
            "clip_type": "krea2", "vae_name": "qwen_image_vae.safetensors",
            "width": 832, "height": 1216, "steps": 12, "cfg": 1.0,
            "sampler_name": "euler", "scheduler": "normal",
            "positive": "1girl, rainy neon street", "negative": "lowres",
            "loras": [], "hires": None,
        }
        plan.update(over)
        return plan

    def test_choices_include_unet_clip_vae(self):
        ch = self.choices
        self.assertEqual(ch["unets"], ["krea2-turbo-Q4.gguf", "anima-base-v1.0.safetensors"])
        self.assertEqual(ch["unet_loaders"]["krea2-turbo-Q4.gguf"], {"class_type": "UnetLoaderGGUF", "input": "unet_name"})
        self.assertEqual(ch["clip_models"], ["clip_l.safetensors", "qwen3vl_4b_fp8.safetensors"])
        self.assertEqual(ch["clip_types"], ["stable_diffusion", "krea2", "anima", "qwen_image"])
        self.assertEqual(ch["vaes"], ["vae-ft-mse.safetensors", "qwen_image_vae.safetensors"])
        self.assertIn("mock.safetensors", ch["checkpoints"])      # 老的仍然有
        self.assertEqual(ch["loras"], collect_options(OBJECT_INFO, "lora_name"))   # 两类 LoRA 加载器同名列表不重复

    def test_extract_choices_empty_is_safe(self):
        ch = wf.extract_choices(None)
        for k in ("checkpoints", "unets", "loras", "samplers", "schedulers", "clip_models", "clip_types", "vaes"):
            self.assertEqual(ch[k], [], k)
        self.assertEqual(ch["unet_loaders"], {})

    def test_normalize_unet_plan(self):
        p = wf.normalize_plan(self._unet_plan(), self.choices)
        self.assertEqual(p["kind"], "unet")
        self.assertEqual(p["checkpoint"], "")
        self.assertEqual(p["unet"], "krea2-turbo-Q4.gguf")
        self.assertEqual(p["clip_name"], "qwen3vl_4b_fp8.safetensors")
        self.assertEqual(p["clip_type"], "krea2")
        self.assertEqual(p["vae_name"], "qwen_image_vae.safetensors")

    def test_normalize_unet_wrong_type_is_guessed_from_name(self):
        p = wf.normalize_plan(self._unet_plan(clip_type="no-such-type"), self.choices)
        self.assertEqual(p["clip_type"], "krea2")              # 名字带 krea → krea2
        p = wf.normalize_plan(self._unet_plan(unet="anima-base-v1.0.safetensors", clip_type="", clip_name="nope.safetensors"), self.choices)
        self.assertEqual(p["unet"], "anima-base-v1.0.safetensors")
        self.assertEqual(p["clip_type"], "anima")              # 名字带 anima → anima
        self.assertEqual(p["clip_name"], "clip_l.safetensors")  # 不存在的文本编码器 → 退回列表第一个

    def test_normalize_unet_without_clip_or_vae_raises(self):
        no_clip = dict(self.choices, clip_models=[])
        with self.assertRaises(wf.WorkflowError) as cm:
            wf.normalize_plan(self._unet_plan(), no_clip)
        self.assertIn("文本编码器", str(cm.exception))
        no_vae = dict(self.choices, vaes=[])
        with self.assertRaises(wf.WorkflowError) as cm:
            wf.normalize_plan(self._unet_plan(), no_vae)
        self.assertIn("VAE", str(cm.exception))

    def test_normalize_without_any_model_raises(self):
        none = {"checkpoints": [], "unets": [], "loras": [], "samplers": ["euler"], "schedulers": ["normal"]}
        with self.assertRaises(wf.WorkflowError) as cm:
            wf.normalize_plan({"checkpoint": "x.safetensors"}, none)
        self.assertIn("Checkpoint 或 UNET", str(cm.exception))

    def test_kind_fallbacks(self):
        # 只有 UNET 的机器：没写 kind 的旧方案 / 写了 checkpoint 但 ckpt 不存在 → 走 unet
        only_unet = dict(self.choices, checkpoints=[])
        p = wf.normalize_plan({"unet": "krea2-turbo-Q4.gguf", "clip_type": "krea2", "clip_name": "qwen3vl_4b_fp8.safetensors",
                               "vae_name": "qwen_image_vae.safetensors", "sampler_name": "euler", "scheduler": "normal"}, only_unet)
        self.assertEqual(p["kind"], "unet")
        p = wf.normalize_plan({"kind": "checkpoint", "checkpoint": "whatever.safetensors"}, only_unet)
        self.assertEqual(p["kind"], "unet")
        # 只有 Checkpoint 的机器：要求 unet 但没有 → 退回 checkpoint
        only_ck = dict(self.choices, unets=[], unet_loaders={})
        p = wf.normalize_plan(self._unet_plan(), only_ck)
        self.assertEqual(p["kind"], "checkpoint")
        self.assertEqual(p["checkpoint"], "mock.safetensors")
        self.assertEqual(p["unet"], "")

    def test_build_unet_workflow_plain(self):
        api, p = wf.build_plan_workflow(self._unet_plan(), self.choices)
        classes = sorted(n["class_type"] for n in api.values())
        self.assertEqual(classes, sorted(["UnetLoaderGGUF", "CLIPLoader", "CLIPTextEncode", "CLIPTextEncode",
                                           "VAELoader", "EmptyLatentImage", "KSampler", "VAEDecode", "SaveImage"]))
        unet = next(n for n in api.values() if n["class_type"] == "UnetLoaderGGUF")
        clip_loader = next(n for n in api.values() if n["class_type"] == "CLIPLoader")
        vae_loader = next(n for n in api.values() if n["class_type"] == "VAELoader")
        ks = next(n for n in api.values() if n["class_type"] == "KSampler")
        pos = next(n for n in api.values() if n["class_type"] == "CLIPTextEncode" and n["inputs"]["text"] == "1girl, rainy neon street")
        dec = next(n for n in api.values() if n["class_type"] == "VAEDecode")
        self.assertEqual(unet["inputs"], {"unet_name": "krea2-turbo-Q4.gguf"})
        self.assertEqual(clip_loader["inputs"], {"clip_name": "qwen3vl_4b_fp8.safetensors", "type": "krea2"})
        self.assertEqual(vae_loader["inputs"], {"vae_name": "qwen_image_vae.safetensors"})
        self.assertEqual(ks["inputs"]["model"], [id_of(api, unet), 0])
        self.assertEqual(ks["inputs"]["steps"], 12)
        self.assertEqual(ks["inputs"]["cfg"], 1.0)
        self.assertEqual(pos["inputs"]["clip"], [id_of(api, clip_loader), 0])
        self.assertEqual(dec["inputs"]["vae"], [id_of(api, vae_loader), 0])
        self.assertFalse(any(n["class_type"] in ("CheckpointLoaderSimple", "LoraLoader") for n in api.values()))
        self.assertEqual(wf.validate_api(api, OBJECT_INFO), [])
        info = wf.analyze(api)                     # 出图引擎仍能分析、注入提示词/种子
        self.assertEqual(info.checkpoints, [])
        self.assertIsNotNone(info.positive)
        self.assertEqual(wf.get_prompt(api, info, "positive"), "1girl, rainy neon street")
        self.assertEqual(wf.set_seed(api, info, 4242), 1)
        self.assertEqual([x["class_type"] for x in api.values()][-1], "SaveImage")

    def test_build_unet_workflow_with_loras_and_hires(self):
        plan = self._unet_plan(loras=[{"name": "detail.safetensors", "strength": 0.6}, {"name": "mock_lora.safetensors", "strength": 5}],
                               hires={"scale": 1.5, "denoise": 0.4, "steps": 10})
        api, p = wf.build_plan_workflow(plan, self.choices)
        classes = [n["class_type"] for n in api.values()]
        self.assertEqual(classes.count("LoraLoaderModelOnly"), 2)
        self.assertEqual(classes.count("LoraLoader"), 0)
        self.assertEqual(classes.count("KSampler"), 2)
        self.assertEqual(classes.count("LatentUpscaleBy"), 1)
        unet = next(n for n in api.values() if n["class_type"] == "UnetLoaderGGUF")
        l1 = next(n for n in api.values() if n["class_type"] == "LoraLoaderModelOnly" and n["inputs"]["lora_name"] == "detail.safetensors")
        l2 = next(n for n in api.values() if n["class_type"] == "LoraLoaderModelOnly" and n["inputs"]["lora_name"] == "mock_lora.safetensors")
        self.assertEqual(l1["inputs"]["model"], [id_of(api, unet), 0])
        self.assertEqual(l1["inputs"]["strength_model"], 0.6)
        self.assertNotIn("strength_clip", l1["inputs"])
        self.assertEqual(l2["inputs"]["model"], [id_of(api, l1), 0])
        self.assertEqual(l2["inputs"]["strength_model"], 2.0)       # 夹到上限
        ks1 = next(n for n in api.values() if n["class_type"] == "KSampler" and n["inputs"]["denoise"] == 1.0)
        ks2 = next(n for n in api.values() if n["class_type"] == "KSampler" and n["inputs"]["denoise"] == 0.4)
        self.assertEqual(ks1["inputs"]["model"], [id_of(api, l2), 0])
        self.assertEqual(ks2["inputs"]["model"], [id_of(api, l2), 0])
        self.assertEqual(ks2["inputs"]["steps"], 10)
        info = wf.analyze(api)
        self.assertEqual([t["name"] for t in info.lora_targets], ["detail.safetensors", "mock_lora.safetensors"])
        self.assertEqual(info.lora_targets[0]["strength_keys"], ["strength_model"])
        self.assertEqual(wf.validate_api(api, OBJECT_INFO), [])

    def test_plan_workflow_unet_roundtrip_tells_ai_about_unet_clip_vae(self):
        self.api.state.push("```json\n" + json.dumps(self._unet_plan(), ensure_ascii=False) + "\n```")
        api, p, title = ai_core.plan_workflow(ai_cfg(self.api.url), "用 Krea2 的 GGUF 搭一套雨夜少女，低 CFG", self.choices)
        self.assertEqual(title, "Krea2 雨夜")
        self.assertEqual(p["kind"], "unet")
        self.assertEqual(wf.validate_api(api, OBJECT_INFO), [])
        sys_prompt = self.api.state.requests[0]["body"]["messages"][0]["content"]
        for needle in ("可用 UNET / GGUF", "krea2-turbo-Q4.gguf", "可用文本编码器", "qwen3vl_4b_fp8.safetensors",
                       "可用 CLIP 类型", "krea2", "可用 VAE", "qwen_image_vae.safetensors", "kind"):
            self.assertIn(needle, sys_prompt)

    def test_plan_workflow_refuses_when_no_models_at_all(self):
        none = {"checkpoints": [], "unets": [], "loras": [], "samplers": ["euler"], "schedulers": ["normal"]}
        with self.assertRaises(ai_core.AIError) as cm:
            ai_core.plan_workflow(ai_cfg(self.api.url), "随便", none)
        self.assertIn("UNET", str(cm.exception))
        self.assertEqual(self.api.state.requests, [])       # 没发请求

    def test_plan_text_mentions_unet_chain(self):
        _, p = wf.build_plan_workflow(self._unet_plan(), self.choices)
        text = wf.plan_text(p)
        for needle in ("krea2-turbo-Q4.gguf", "UNET / GGUF", "qwen3vl_4b_fp8.safetensors", "krea2", "qwen_image_vae.safetensors", "cfg" if False else "CFG：1.0"):
            self.assertIn(needle, text)


def id_of(api: dict, node: dict) -> str:
    for k, v in api.items():
        if v is node:
            return k
    raise AssertionError("node not in api")


# --------------------------------------------------------------------------- #
#  端到端：AI 搭出来的工作流真的能跑（假 ComfyUI）
# --------------------------------------------------------------------------- #
class TestAIPlanEndToEnd(unittest.TestCase):
    def test_generate_with_ai_built_workflow(self):
        mock_comfy = MockComfy().start()
        tmp = tempfile.TemporaryDirectory()
        env = mock.patch.dict(os.environ, {"FRAMEDECK_DATA_DIR": os.path.join(tmp.name, "data")})
        env.start()
        try:
            choices = {
                "checkpoints": collect_options(mock_comfy_object_info(mock_comfy), "ckpt_name"),
                "loras": collect_options(mock_comfy_object_info(mock_comfy), "lora_name"),
                "samplers": collect_options(mock_comfy_object_info(mock_comfy), "sampler_name"),
                "schedulers": collect_options(mock_comfy_object_info(mock_comfy), "scheduler"),
            }
            api, p = wf.build_plan_workflow(GOOD_PLAN, choices)
            info = wf.analyze(api)
            self.assertEqual(wf.validate_api(api, mock_comfy_object_info(mock_comfy)), [])
            settings = config.load_settings()
            settings["ai"] = ai_cfg("http://127.0.0.1:9/v1")
            settings["translate"].update({"free_mymemory": False, "free_google": False, "free_youdao": False})
            card = Card(mode="txt2img", prompt="a girl with umbrella in rainy neon street", negative="extra fingers",
                        neg_mode="default", count=2, seed_mode="fixed", seed=1000)
            client = mock_comfy_client(mock_comfy.url)
            events = []
            eng = BatchEngine(client)
            eng.start([card], api, info, settings, "lowres, watermark", tmp.name, lambda k, v: events.append((k, v)))
            deadline = time.time() + 30
            while eng.busy and time.time() < deadline:
                time.sleep(0.05)
            eng.wait(2)
            self.assertFalse(eng.busy, "批次 30 秒还没跑完")
            self.assertEqual(card.status, STATUS_DONE, card.error)
            self.assertEqual(len(card.outputs), 2)
            for path in card.outputs:
                self.assertTrue(os.path.isfile(path))
                m = __import__("framedeck.meta", fromlist=["read_image_meta"]).read_image_meta(path)
                self.assertIn("detail.safetensors", m["params"])
                self.assertIn("高清修复 ×1.5", m["params"])
                self.assertIn("a girl with umbrella in rainy neon street", m["prompt"])
                self.assertIn("lowres, watermark, extra fingers", m["negative"])
            self.assertEqual(card.seeds_used, [1000, 1001])
            imgs = [v for k, v in events if k == "image"]
            self.assertEqual(len(imgs), 2)
        finally:
            env.stop()
            mock_comfy.stop()
            tmp.cleanup()


class TestTranslationIsDisplayOnly(unittest.TestCase):
    """英文 → 中文的翻译只用于给用户看：卡片上有中文对照，提交给 ComfyUI 的仍是英文原文。"""

    def test_english_submitted_unchanged_and_chinese_shown_on_card(self):
        mock_comfy = MockComfy().start()
        api = MockAI().start()
        tmp = tempfile.TemporaryDirectory()
        env = mock.patch.dict(os.environ, {"FRAMEDECK_DATA_DIR": os.path.join(tmp.name, "data")})
        env.start()
        try:
            api.state.replies.clear()
            api.state.push("大雾里安静的灯塔")
            template = wf.build_basic_txt2img("mock.safetensors", "placeholder", "placeholder", 256, 256, 8, 7.0,
                                              "dpmpp_2m", "karras")
            info = wf.analyze(template)
            settings = config.load_settings()
            settings["ai"] = ai_cfg(api.url)
            settings["output_dir"] = os.path.join(tmp.name, "out")
            settings["translate"].update({
                "use_translation": True, "api_translate": True,
                "free_mymemory": False, "free_google": False, "free_youdao": False,
            })
            card = Card(mode="txt2img", prompt="a quiet lighthouse in heavy fog", negative="",
                        neg_mode="default", count=1, seed_mode="fixed", seed=7)
            eng = BatchEngine(mock_comfy_client(mock_comfy.url))
            eng.start([card], template, info, settings, "lowres, watermark", settings["output_dir"],
                      lambda k, v: None)
            deadline = time.time() + 30
            while eng.busy and time.time() < deadline:
                time.sleep(0.05)
            eng.wait(2)
            self.assertFalse(eng.busy, "批次 30 秒还没跑完")
            self.assertEqual(card.status, STATUS_DONE, card.error)
            self.assertEqual(len(card.outputs), 1)
            # 1) 卡片上给用户看的是中文译文
            self.assertEqual(card.prompt_en, "a quiet lighthouse in heavy fog")
            self.assertIn("大雾里安静的灯塔", card.prompt_zh)
            # 2) 发给 ComfyUI 并落进 PNG 元数据的仍是英文原文，不含译文
            m = __import__("framedeck.meta", fromlist=["read_image_meta"]).read_image_meta(card.outputs[0])
            self.assertIn("a quiet lighthouse in heavy fog", m["prompt"])
            self.assertNotIn("灯塔", m["prompt"])
            self.assertNotIn("灯塔", m["negative"])
            self.assertEqual(m["negative"], "lowres, watermark")
        finally:
            env.stop()
            mock_comfy.stop()
            api.stop()
            tmp.cleanup()


def mock_comfy_object_info(mock_comfy) -> dict:
    import urllib.request
    with urllib.request.urlopen(mock_comfy.url + "/object_info", timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def mock_comfy_client(url: str):
    from framedeck.comfy_client import ComfyClient
    return ComfyClient(url)



class TestGenerateTimeout(unittest.TestCase):
    """本地模型（Ollama 等）写长文本慢：超时要放宽；云端保持原来的短超时。"""

    def test_local_gets_long_timeout(self):
        for base in ("http://127.0.0.1:11434/v1", "http://localhost:1234/v1", "HTTP://LOCALHOST:8000/v1/"):
            local = {"base": base, "model": "qwen3:8b", "key": ""}
            self.assertEqual(ai_core.generate_timeout(local, "prompt"), ai_core._TIMEOUT_LOCAL_PROMPT)
            self.assertEqual(ai_core.generate_timeout(local, "plan"), ai_core._TIMEOUT_LOCAL_PLAN)

    def test_cloud_keeps_short_timeout(self):
        cloud = {"base": "https://api.deepseek.com/v1", "model": "deepseek-chat", "key": "sk-x"}
        self.assertEqual(ai_core.generate_timeout(cloud, "prompt"), ai_core._TIMEOUT_PROMPT)
        self.assertEqual(ai_core.generate_timeout(cloud, "plan"), ai_core._TIMEOUT_PLAN)
        self.assertEqual(ai_core.generate_timeout({}, "prompt"), ai_core._TIMEOUT_PROMPT)

    def test_timeout_values(self):
        """云端写词 / 搭工作流统一 300 秒；本机写词 420 秒、搭工作流 700 秒。"""
        cloud = {"base": "https://api.deepseek.com/v1", "model": "deepseek-chat", "key": "sk-x"}
        local = {"base": "http://127.0.0.1:11434/v1", "model": "qwen3:8b", "key": ""}
        self.assertEqual(ai_core.generate_timeout(cloud, "prompt"), 300.0)
        self.assertEqual(ai_core.generate_timeout(cloud, "plan"), 300.0)
        self.assertEqual(ai_core.generate_timeout(local, "prompt"), 420.0)
        self.assertEqual(ai_core.generate_timeout(local, "plan"), 700.0)
        # 短请求的默认值不变
        import inspect
        sig = inspect.signature(ai_core.chat)
        self.assertEqual(sig.parameters["timeout"].default, 75.0)

    def test_make_prompts_and_plan_use_extended_timeout_for_local(self):
        local = {"base": "http://127.0.0.1:11434/v1", "model": "qwen3:8b", "key": ""}
        seen = []

        def fake_chat(ai, messages, temperature=None, timeout=75.0, max_tokens=None):
            seen.append((messages[0]["content"][:6], timeout))
            if len(seen) == 1:
                return "orange cat in the rain, cinematic\nneon street reflections, film grain\n"
            return json.dumps({"checkpoint": "a.safetensors", "width": 512, "height": 512, "steps": 8, "cfg": 5.0})

        with mock.patch.object(ai_core, "chat", side_effect=fake_chat):
            ai_core.make_prompts(local, "雨夜橘猫", 2, "")
            self.assertEqual(seen[0][1], ai_core._TIMEOUT_LOCAL_PROMPT)
            seen.clear()
            try:
                ai_core.plan_workflow(local, "随便画点什么", {"checkpoints": ["a.safetensors"], "loras": [], "samplers": ["euler"], "schedulers": ["simple"]})
            except Exception:  # noqa: BLE001
                pass
            self.assertTrue(seen)
            self.assertEqual(seen[0][1], ai_core._TIMEOUT_LOCAL_PLAN)
        # 云端：仍是 75 / 90
        cloud = {"base": "https://api.deepseek.com/v1", "model": "deepseek-chat", "key": "sk-x"}
        seen.clear()
        with mock.patch.object(ai_core, "chat", side_effect=fake_chat):
            ai_core.make_prompts(cloud, "雨夜橘猫", 2, "")
            self.assertEqual(seen[0][1], ai_core._TIMEOUT_PROMPT)


if __name__ == "__main__":
    unittest.main()
