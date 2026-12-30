"""核心逻辑测试（不需要真的 ComfyUI，用 tests/mock_comfy.py 的假服务）。运行： python -m unittest tests.test_core -v"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from framedeck import config, meta, progress as pg  # noqa: E402
from framedeck import tasks  # noqa: E402
from framedeck import translate as tr_mod  # noqa: E402
from framedeck import workflow as wf  # noqa: E402
from framedeck.comfy_client import (ComfyClient, ComfyError, autodetect, collect_options,  # noqa: E402
                                    describe_line, describe_stats, normalize_url)
from framedeck.tasks import BatchEngine, Card, STATUS_CANCELED, STATUS_DONE, STATUS_FAILED  # noqa: E402
from framedeck.translate import Translator  # noqa: E402
from tests.mock_comfy import OBJECT_INFO, MockComfy, make_png  # noqa: E402


def basic_api():
    return wf.build_basic_txt2img("mock.safetensors", "a cat", "lowres", width=512, height=512, seed=7)


def ui_workflow():
    """手搓一个界面版工作流：带 control_after_generate、Reroute、Note。"""
    return {
        "last_node_id": 11, "last_link_id": 12,
        "nodes": [
            {"id": 1, "type": "CheckpointLoaderSimple", "mode": 0, "widgets_values": ["mock.safetensors"], "inputs": [], "outputs": []},
            {"id": 2, "type": "CLIPTextEncode", "mode": 0, "widgets_values": ["a cat"], "inputs": [{"name": "clip", "type": "CLIP", "link": 1}]},
            {"id": 3, "type": "CLIPTextEncode", "mode": 0, "widgets_values": ["lowres"], "inputs": [{"name": "clip", "type": "CLIP", "link": 2}]},
            {"id": 4, "type": "EmptyLatentImage", "mode": 0, "widgets_values": [512, 512, 1], "inputs": []},
            {"id": 5, "type": "KSampler", "mode": 0, "widgets_values": [123, "randomize", 20, 7.0, "dpmpp_2m", "karras", 1.0],
             "inputs": [{"name": "model", "type": "MODEL", "link": 3}, {"name": "positive", "type": "CONDITIONING", "link": 4},
                        {"name": "negative", "type": "CONDITIONING", "link": 5}, {"name": "latent_image", "type": "LATENT", "link": 6}]},
            {"id": 6, "type": "VAEDecode", "mode": 0, "widgets_values": [], "inputs": [{"name": "samples", "type": "LATENT", "link": 7}, {"name": "vae", "type": "VAE", "link": 8}]},
            {"id": 7, "type": "SaveImage", "mode": 0, "widgets_values": ["ComfyUI"], "inputs": [{"name": "images", "type": "IMAGE", "link": 9}]},
            {"id": 10, "type": "Reroute", "mode": 0, "widgets_values": [], "inputs": [{"name": "", "type": "*", "link": 10}]},
            {"id": 11, "type": "Note", "mode": 0, "widgets_values": ["just a note"], "inputs": []},
        ],
        "links": [
            [1, 1, 1, 2, 0, "CLIP"], [2, 1, 1, 3, 0, "CLIP"], [3, 1, 0, 5, 0, "MODEL"],
            [4, 10, 0, 5, 1, "CONDITIONING"], [5, 3, 0, 5, 2, "CONDITIONING"], [6, 4, 0, 5, 3, "LATENT"],
            [7, 5, 0, 6, 0, "LATENT"], [8, 1, 2, 6, 1, "VAE"], [9, 6, 0, 7, 0, "IMAGE"],
            [10, 2, 0, 10, 0, "CONDITIONING"],
        ],
        "groups": [],
    }


def lora_api():
    api = basic_api()
    api["8"] = {"class_type": "LoraLoader", "inputs": {"model": ["1", 0], "clip": ["1", 1], "lora_name": "mock_lora.safetensors",
                                                         "strength_model": 0.8, "strength_clip": 0.8}}
    api["5"]["inputs"]["model"] = ["8", 0]
    api["2"]["inputs"]["clip"] = ["8", 1]
    api["3"]["inputs"]["clip"] = ["8", 1]
    return api


class TestWorkflow(unittest.TestCase):
    def test_build_and_analyze(self):
        api = basic_api()
        self.assertTrue(wf.is_api_prompt(api))
        info = wf.analyze(api)
        self.assertEqual(wf.get_prompt(api, info, "positive"), "a cat")
        self.assertEqual(wf.get_prompt(api, info, "negative"), "lowres")
        self.assertEqual(info.sampler_ids, ["5"])
        self.assertEqual((info.seed_targets), [("5", "seed")])
        self.assertEqual(info.width, 512)
        self.assertEqual(info.steps, 28)
        self.assertEqual(info.sampler_name, "dpmpp_2m")
        self.assertEqual(info.scheduler, "karras")
        wf.set_prompt(api, info, "positive", "一只猫")
        wf.set_seed(api, info, 99)
        self.assertEqual(api["2"]["inputs"]["text"], "一只猫")
        self.assertEqual(api["5"]["inputs"]["seed"], 99)
        self.assertIn("512×512", wf.params_text(info))

    def test_ui_to_api(self):
        api, note = wf.parse_workflow(ui_workflow(), OBJECT_INFO)
        self.assertIn("界面版", note)
        self.assertEqual(sorted(api.keys()), ["1", "2", "3", "4", "5", "6", "7"])
        self.assertEqual(api["1"]["inputs"]["ckpt_name"], "mock.safetensors")
        self.assertEqual(api["2"]["inputs"]["text"], "a cat")
        self.assertEqual(api["2"]["inputs"]["clip"], ["1", 1])
        self.assertEqual(api["5"]["inputs"]["positive"], ["2", 0])   # 穿过了 Reroute
        self.assertEqual(api["5"]["inputs"]["negative"], ["3", 0])
        self.assertEqual(api["5"]["inputs"]["seed"], 123)           # control_after_generate 占位被跳过
        self.assertEqual(api["5"]["inputs"]["steps"], 20)
        self.assertEqual(api["5"]["inputs"]["cfg"], 7.0)
        self.assertEqual(api["5"]["inputs"]["sampler_name"], "dpmpp_2m")
        self.assertEqual(api["5"]["inputs"]["latent_image"], ["4", 0])
        self.assertEqual(api["7"]["inputs"]["images"], ["6", 0])
        info = wf.analyze(api)
        self.assertEqual(wf.get_prompt(api, info, "negative"), "lowres")

    def test_ui_needs_object_info(self):
        with self.assertRaises(wf.WorkflowError):
            wf.parse_workflow(ui_workflow(), None)

    def test_ui_missing_node(self):
        ui = ui_workflow()
        ui["nodes"][0]["type"] = "SomeCustomLoader"
        with self.assertRaises(wf.WorkflowError) as cm:
            wf.parse_workflow(ui, OBJECT_INFO)
        self.assertIn("SomeCustomLoader", str(cm.exception))

    def test_garbage(self):
        for bad in ({"a": 1}, [], {}, {"hello": "world"}, None, "text"):
            with self.assertRaises(wf.WorkflowError):
                wf.parse_workflow(bad, OBJECT_INFO)

    def test_no_sampler(self):
        api = basic_api()
        del api["5"]
        with self.assertRaises(wf.WorkflowError):
            wf.analyze(api)

    def test_lora_targets(self):
        api = lora_api()
        info = wf.analyze(api)
        self.assertEqual(len(info.lora_targets), 1)
        t = info.lora_targets[0]
        self.assertEqual(t["node"], "8")
        self.assertEqual(t["name"], "mock_lora.safetensors")
        self.assertEqual(t["strength"], 0.8)
        wf.set_lora(api, info, 0, strength=1.1)
        self.assertEqual(api["8"]["inputs"]["strength_model"], 1.1)
        self.assertEqual(api["8"]["inputs"]["strength_clip"], 1.1)
        wf.set_lora(api, info, 0, name="detail.safetensors", strength=0.5)
        self.assertEqual(api["8"]["inputs"]["lora_name"], "detail.safetensors")
        self.assertEqual(api["8"]["inputs"]["strength_model"], 0.5)

    def test_validate(self):
        api = basic_api()
        self.assertEqual(wf.validate_api(api, OBJECT_INFO), [])
        bad = basic_api()
        bad["1"]["inputs"]["ckpt_name"] = "missing.safetensors"
        probs = wf.validate_api(bad, OBJECT_INFO)
        self.assertEqual(len(probs), 1)
        self.assertIn("missing.safetensors", probs[0])
        bad2 = basic_api()
        bad2["9"] = {"class_type": "FancyCustomNode", "inputs": {}}
        probs = wf.validate_api(bad2, OBJECT_INFO)
        self.assertTrue(any("FancyCustomNode" in p for p in probs))

    def test_extract_choices(self):
        ch = wf.extract_choices(OBJECT_INFO)
        self.assertIn("mock.safetensors", ch["checkpoints"])
        self.assertIn("mock_lora.safetensors", ch["loras"])
        self.assertIn("dpmpp_2m", ch["samplers"])
        self.assertIn("karras", ch["schedulers"])
        self.assertEqual(collect_options(None, "ckpt_name"), [])


class TestMeta(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, data: bytes) -> str:
        p = self.dir / name
        p.write_bytes(data)
        return str(p)

    def test_comfyui_png(self):
        api = wf.build_basic_txt2img("mock.safetensors", "masterpiece, a girl, <lora:x:0.8>, 长发", "lowres, bad hands", width=1024, height=1024, steps=28, cfg=7.0)
        api["8"] = {"class_type": "LoraLoader", "inputs": {"model": ["1", 0], "clip": ["1", 1], "lora_name": "mock_lora.safetensors", "strength_model": 0.7, "strength_clip": 0.7}}
        api["5"]["inputs"]["model"] = ["8", 0]
        p = self._write("comfy.png", make_png({"prompt": json.dumps(api, ensure_ascii=False), "workflow": "{}"}))
        m = meta.read_image_meta(p)
        self.assertTrue(m["ok"])
        self.assertEqual(m["source"], "ComfyUI")
        self.assertEqual(m["prompt"], "masterpiece, a girl, <lora:x:0.8>, 长发")
        self.assertEqual(m["negative"], "lowres, bad hands")
        self.assertIn("mock_lora.safetensors@0.7", m["params"])
        self.assertIn("1024×1024", m["params"])

    def test_a1111_parameters(self):
        text = ("masterpiece, best quality, 1girl, blue eyes\nNegative prompt: lowres, bad anatomy, watermark\n"
                "Steps: 28, Sampler: DPM++ 2M Karras, CFG scale: 7, Seed: 123456, Size: 832x1216, Model: dream.safetensors")
        p = self._write("a1111.png", make_png({"parameters": text}))
        m = meta.read_image_meta(p)
        self.assertTrue(m["ok"])
        self.assertEqual(m["prompt"], "masterpiece, best quality, 1girl, blue eyes")
        self.assertEqual(m["negative"], "lowres, bad anatomy, watermark")
        self.assertIn("Steps: 28", m["params"])

    def test_novelai(self):
        comment = json.dumps({"prompt": "1girl, sunset", "uc": "lowres", "steps": 28, "scale": 5, "sampler": "k_euler", "seed": 7})
        p = self._write("nai.png", make_png({"Comment": comment}))
        m = meta.read_image_meta(p)
        self.assertTrue(m["ok"])
        self.assertEqual(m["prompt"], "1girl, sunset")
        self.assertEqual(m["negative"], "lowres")

    def test_plain_png_and_missing(self):
        p = self._write("plain.png", make_png({}))
        self.assertFalse(meta.read_image_meta(p)["ok"])
        self.assertFalse(meta.read_image_meta(str(self.dir / "nope.png"))["ok"])
        self.assertFalse(meta.read_image_meta(str(self.dir)).get("ok", False))

    def test_workflow_only_ui(self):
        p = self._write("ui.png", make_png({"workflow": json.dumps(ui_workflow())}))
        m = meta.read_image_meta(p)
        self.assertTrue(m["ok"])
        self.assertEqual(m["prompt"], "a cat")
        self.assertEqual(m["negative"], "lowres")

    def test_jpeg_exif_usercomment(self):
        from PIL import Image
        img = Image.new("RGB", (32, 32), (0, 0, 0))   # 只用 Pillow，CI 不需要装 numpy
        ex = img.getexif()
        txt = "a dog in the snow\nNegative prompt: blurry\nSteps: 20, Sampler: Euler, CFG scale: 7, Seed: 1, Size: 512x512"
        ex[0x9286] = b"UNICODE\x00" + txt.encode("utf-16-be")
        jp = self.dir / "exif.jpg"
        img.save(jp, exif=ex)
        m = meta.read_image_meta(str(jp))
        self.assertTrue(m["ok"], m)
        self.assertEqual(m["prompt"], "a dog in the snow")
        self.assertEqual(m["negative"], "blurry")


class TestTranslate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"FRAMEDECK_DATA_DIR": self.tmp.name})
        self.env.start()
        self.t = Translator()
        self.t._cache_loaded = True
        self.off = {"use_translation": True, "free_mymemory": False, "free_google": False, "free_youdao": False, "custom_mode": "none"}

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_dictionary_only_keeps_structure(self):
        text = "masterpiece, 1girl, <lora:my_lora_v2:0.8>, (long hair:1.2), [[blue eyes]], BREAK, cyberpunk, embedding:easynegative"
        out, info = self.t.translate_prompt(text, self.off)
        self.assertIn("杰作", out)
        self.assertIn("1名女孩", out)
        self.assertIn("<lora:my_lora_v2:0.8>", out)       # LoRA 标签原样
        self.assertIn("(长发:1.2)", out)                   # 权重括号原样
        self.assertIn("蓝眼睛", out)
        self.assertIn("BREAK", out)
        self.assertIn("赛博朋克", out)
        self.assertIn("embedding:easynegative", out)      # embedding 原样
        self.assertIn("[[", out)
        self.assertEqual(info["engine"], "词典")
        self.assertTrue(info["translated"] > 0)

    def test_engine_and_cache(self):
        calls = []

        def fake(run, st):
            calls.append(run)
            return "中文[" + run + "]"

        with mock.patch.object(Translator, "_engines", return_value=[("Fake", fake)]):
            out, info = self.t.translate_prompt("sunny meadow, (masterpiece:1.2)", self.off)
            self.assertEqual(out, "中文[sunny meadow], (杰作:1.2)")
            self.assertEqual(calls, ["sunny meadow"])
            self.assertIn("Fake", info["engine"])
            # 第二次：同一个片段命中缓存，不再调引擎
            out2, _ = self.t.translate_prompt("sunny meadow, <lora:abc:1>", self.off)
            self.assertEqual(out2, "中文[sunny meadow], <lora:abc:1>")
            self.assertEqual(calls, ["sunny meadow"])

    def test_engine_failure_falls_back(self):
        def boom(run, st):
            raise RuntimeError("network down")

        with mock.patch.object(Translator, "_engines", return_value=[("Boom", boom)]):
            out, info = self.t.translate_prompt("masterpiece, zxqv blorf", self.off)
            self.assertEqual(out, "杰作, zxqv blorf")   # 翻不出就保留英文
            self.assertGreaterEqual(info["failed"], 1)

    def test_engine_bad_output_rejected(self):
        with mock.patch.object(Translator, "_engines", return_value=[("Same", lambda run, st: run)]):
            out, info = self.t.translate_prompt("unknownwords", self.off)
            self.assertEqual(out, "unknownwords")

    def test_long_sentence_is_chunked_not_skipped(self):
        # 长句（>80 字符）以前会被 _translate_run 直接判死；现在应切块后逐块送去翻译
        calls = []

        def fake(run, st):
            calls.append(run)
            return "译文" + str(len(run))

        long_run = ("her other big plush paw is stretched out straight toward the camera "
                    "as if to shake hands with the viewer softly " * 2).strip()
        self.assertGreater(len(long_run), Translator.MAX_CHUNK)
        with mock.patch.object(Translator, "_engines", return_value=[("Fake", fake)]):
            out, info = self.t.translate_prompt("masterpiece, " + long_run, self.off)
        self.assertGreaterEqual(len(calls), 2)
        self.assertTrue(all(len(c) <= Translator.MAX_CHUNK for c in calls))
        self.assertTrue(out.startswith("杰作, 译文"), out)
        self.assertEqual(info["failed"], 0)
        self.assertEqual(info["translated"], 2)      # masterpiece（词典）+ 长句（切块后由引擎译出）

    def test_single_engine_error_does_not_kill_engine(self):
        # 偶发一次异常只算这一段失败，不该把引擎冷却 90 秒连累后面的片段
        state = {"n": 0}

        def flaky(run, st):
            state["n"] += 1
            if state["n"] == 1:
                raise RuntimeError("temporary hiccup")
            return "顺利译出"

        with mock.patch.object(Translator, "_engines", return_value=[("Flaky", flaky)]):
            out, info = self.t.translate_prompt("zxqv blorf, qqqq wwww", self.off)
        self.assertIn("顺利译出", out)
        self.assertEqual(info["translated"], 1)
        self.assertEqual(info["failed"], 1)
        self.assertFalse(self.t._cool("Flaky"))

    def test_disabled(self):
        out, info = self.t.translate_prompt("masterpiece", {"use_translation": False})
        self.assertEqual(out, "masterpiece")

    def test_live_mymemory_optional(self):
        st = {"use_translation": True, "free_mymemory": True, "free_google": False, "free_youdao": False, "custom_mode": "none"}
        try:
            out, info = self.t.translate_prompt("masterpiece, a girl with long hair, turquoise sunset", st)
        except Exception as e:  # pragma: no cover
            self.skipTest(f"网络不可用: {e}")
        if not info["translated"]:
            self.skipTest("MyMemory 当前不可用（离线环境属正常）")
        self.assertTrue(info["ok"])
        self.assertTrue(any("\u4e00" <= ch <= "\u9fff" for ch in out), out)


class TestClient(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mock = MockComfy(gen_time=0.05).start()
        cls.url = cls.mock.url
        cls.client = ComfyClient(cls.url)

    @classmethod
    def tearDownClass(cls):
        cls.mock.stop()

    def test_normalize(self):
        self.assertEqual(normalize_url("127.0.0.1:8188"), "http://127.0.0.1:8188")
        self.assertEqual(normalize_url("http://127.0.0.1:8188/"), "http://127.0.0.1:8188")
        self.assertEqual(normalize_url("  https://x.example  "), "https://x.example")
        self.assertEqual(normalize_url(""), "http://127.0.0.1:8188")

    def test_probe_and_describe(self):
        stats = self.client.probe()
        self.assertIsNotNone(stats)
        self.assertEqual(stats["system"]["comfyui_version"], "0.9.9-mock")
        info = describe_stats(stats)
        self.assertEqual(info["version"], "0.9.9-mock")
        self.assertEqual(info["mode"], "低显存模式")          # argv 里带 --lowvram
        self.assertIn("8 GB", info["vram"])
        line = describe_line(info)
        self.assertIn("ComfyUI 0.9.9-mock", line)
        self.assertIn("低显存模式", line)
        # 标准模式：不带 --lowvram 的 argv
        self.assertEqual(describe_stats({"system": {"argv": ["main.py"]}})["mode"], "标准模式")

    def test_unreachable(self):
        c = ComfyClient("http://127.0.0.1:9")
        self.assertIsNone(c.probe(0.3))
        with self.assertRaises(ComfyError):
            c.queue_prompt({"1": {"class_type": "X", "inputs": {}}})

    def test_autodetect(self):
        url, stats = autodetect(self.url, include_process_scan=False)
        self.assertEqual(url, self.url)
        self.assertIsNotNone(stats)

    def test_object_info_and_choices(self):
        oi = self.client.object_info()
        self.assertIn("KSampler", oi)
        ch = wf.extract_choices(oi)
        self.assertEqual(ch["checkpoints"], ["mock.safetensors", "sdxl.safetensors"])

    def test_queue_and_bad_prompt(self):
        pid = self.client.queue_prompt(basic_api(), extra_data={"client_id": "t"})
        self.assertTrue(pid)
        with self.assertRaises(ComfyError) as cm:
            self.client.queue_prompt({"1": {"class_type": "NotInstalledNode", "inputs": {}}})
        self.assertIn("NotInstalledNode", str(cm.exception))
        for _ in range(100):
            h = self.client.history_one(pid)
            if pid in h:
                break
            time.sleep(0.02)
        entry = self.client.history_one(pid)[pid]
        imgs = entry["outputs"]["7"]["images"]
        data = self.client.view(imgs[0]["filename"], imgs[0]["subfolder"], "output")
        self.assertTrue(data.startswith(b"\x89PNG"))


class TestEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = self.tmp.name
        self.mock = MockComfy(gen_time=0.12).start()
        self.client = ComfyClient(self.mock.url)
        self.template = basic_api()
        self.info = wf.analyze(self.template)

    def tearDown(self):
        self.mock.stop()
        self.tmp.cleanup()

    def test_full_batch(self):
        settings = {"translate": {"use_translation": False}}
        cards = [
            Card(prompt="a cat", count=2, seed_mode="random"),
            Card(prompt="a dog", neg_mode="custom", negative="lowres", count=1, seed_mode="fixed", seed=42),
            Card(prompt="[FAIL] a car", neg_mode="none", count=1),
        ]
        events = []
        eng = BatchEngine(self.client)
        eng.start(cards, self.template, self.info, settings, "worst quality", self.out, lambda k, p: events.append((k, p)))
        eng.wait(30)
        self.assertFalse(eng.busy)
        a, b, c = cards
        self.assertEqual(a.status, STATUS_DONE, a.message)
        self.assertEqual(len(a.outputs), 2)
        self.assertEqual(len(a.seeds_used), 2)
        self.assertNotEqual(a.seeds_used[0], a.seeds_used[1])
        for p in a.outputs:
            self.assertTrue(Path(p).exists())
        self.assertEqual(b.status, STATUS_DONE, b.message)
        self.assertEqual(b.seeds_used, [42])
        self.assertEqual(c.status, STATUS_FAILED)
        self.assertIn("out of memory", c.message)
        # 真正提交给 ComfyUI 的提示词
        positives, negatives = set(), set()
        for entry in self.mock.state.history.values():
            api = entry["prompt"][2]
            positives.add(api["2"]["inputs"]["text"])
            negatives.add(api["3"]["inputs"]["text"])
        self.assertEqual(positives, {"a cat", "a dog", "[FAIL] a car"})
        self.assertEqual(negatives, {"worst quality", "lowres", ""})
        # 下载回来的图带着提交时的 prompt（可二次读回）
        m = meta.read_image_meta(a.outputs[0])
        self.assertTrue(m["ok"])
        self.assertEqual(m["prompt"], "a cat")
        kinds = [k for k, _ in events]
        self.assertIn("batch", kinds)
        batch = [p for k, p in events if k == "batch"][-1]
        self.assertEqual(batch["total"], 4)
        self.assertEqual(batch["done"], 3)
        self.assertEqual(batch["failed"], 1)

    def test_fixed_seed_increments_per_image(self):
        settings = {"translate": {"use_translation": False}}
        cards = [Card(prompt="a cat", count=3, seed_mode="fixed", seed=100)]
        eng = BatchEngine(self.client)
        eng.start(cards, self.template, self.info, settings, "", self.out, lambda k, p: None)
        eng.wait(30)
        self.assertEqual(cards[0].status, STATUS_DONE)
        self.assertEqual(sorted(cards[0].seeds_used), [100, 101, 102])

    def test_stop(self):
        self.mock.state.gen_time = 0.35
        settings = {"translate": {"use_translation": False}}
        cards = [Card(prompt=f"a cat {i}", count=1) for i in range(4)]
        eng = BatchEngine(self.client)
        fired = {"n": 0}

        def hook(card):
            fired["n"] += 1
            if fired["n"] == 1:
                threading.Timer(0.1, eng.stop).start()

        eng.on_card_submitted = hook
        eng.start(cards, self.template, self.info, settings, "", self.out, lambda k, p: None)
        eng.wait(30)
        self.assertFalse(eng.busy)
        states = [c.status for c in cards]
        self.assertTrue(all(s in (STATUS_DONE, STATUS_CANCELED) for s in states), states)
        self.assertIn(STATUS_CANCELED, states)      # 至少后面没跑的被取消，且没有卡在 pending/queued


class TestCardSize(unittest.TestCase):
    """每张卡自定义尺寸：snap 规则、草稿存取、模板覆写、整批混用。"""

    def test_snap_size(self):
        self.assertEqual(tasks.snap_size(1024), 1024)
        self.assertEqual(tasks.snap_size(1001), 1000)        # 向下取到 8 的倍数
        self.assertEqual(tasks.snap_size(1), 64)              # 下限
        self.assertEqual(tasks.snap_size(99999), 8192)        # 上限
        self.assertEqual(tasks.snap_size("abc"), 1024)        # 兜底

    def test_card_custom_size(self):
        c = Card()
        self.assertEqual(c.size_mode, "template")
        self.assertIsNone(tasks.card_custom_size(c))          # 跟随模板
        c.size_mode = "custom"
        self.assertIsNone(tasks.card_custom_size(c))          # 0×0 视为无效
        c.width, c.height = 1001, 700
        self.assertEqual(tasks.card_custom_size(c), (1000, 696))
        c.size_mode = "template"
        self.assertIsNone(tasks.card_custom_size(c))

    def test_draft_roundtrip(self):
        c = Card(size_mode="custom", width=1536, height=640)
        c2 = Card.from_dict(c.to_dict())
        self.assertEqual((c2.size_mode, c2.width, c2.height), ("custom", 1536, 640))
        old = Card.from_dict({"prompt": "x"})                 # 老草稿没有这些字段
        self.assertEqual((old.size_mode, old.width, old.height), ("template", 0, 0))
        bad = Card.from_dict({"size_mode": "weird", "width": "-5", "height": "abc"})
        self.assertEqual((bad.size_mode, bad.width, bad.height), ("template", 0, 0))

    def test_build_card_prompt_override(self):
        tpl = basic_api()
        info = wf.analyze(tpl)
        api = tasks.build_card_prompt(tpl, info, "a dog", "", 7, "pfx", width=1001, height=641)
        self.assertEqual((api["4"]["inputs"]["width"], api["4"]["inputs"]["height"]), (1000, 640))
        self.assertEqual(api["4"]["inputs"]["batch_size"], 1)
        self.assertEqual((tpl["4"]["inputs"]["width"], tpl["4"]["inputs"]["height"]), (512, 512))   # 模板没被改
        self.assertEqual(api["4"]["class_type"], "EmptyLatentImage")
        self.assertEqual(api["7"]["inputs"]["filename_prefix"], "pfx")
        # 不传宽高 → 保持模板尺寸；只传一个也不生效
        self.assertEqual(tasks.build_card_prompt(tpl, info, "a dog", "", 7, "pfx")["4"]["inputs"]["width"], 512)
        self.assertEqual(tasks.build_card_prompt(tpl, info, "a dog", "", 7, "pfx", width=1000)["4"]["inputs"]["width"], 512)

    def test_engine_mixed_sizes(self):
        with tempfile.TemporaryDirectory() as out:
            mock_srv = MockComfy(gen_time=0.05).start()
            try:
                client = ComfyClient(mock_srv.url)
                tpl = basic_api()
                info = wf.analyze(tpl)
                cards = [
                    Card(prompt="a cat", count=1, size_mode="custom", width=1024, height=768),
                    Card(prompt="a dog", count=2, size_mode="custom", width=512, height=1024),
                    Card(prompt="a bird", count=1),                       # 跟随模板 512×512
                ]
                eng = BatchEngine(client)
                eng.start(cards, tpl, info, {"translate": {"use_translation": False}}, "", out, lambda k, p: None)
                eng.wait(30)
                self.assertTrue(all(c.status == STATUS_DONE for c in cards), [c.message for c in cards])
                got = {}
                for entry in mock_srv.state.history.values():
                    api = entry["prompt"][2]
                    latent = next(n["inputs"] for n in api.values() if n.get("class_type") == "EmptyLatentImage")
                    got[api["2"]["inputs"]["text"]] = (latent["width"], latent["height"])
                self.assertEqual(got, {"a cat": (1024, 768), "a dog": (512, 1024), "a bird": (512, 512)})
                self.assertEqual(len(cards[1].outputs), 2)               # 同一张卡的 2 张用同一个自定义尺寸
            finally:
                mock_srv.stop()


class TestTiers(unittest.TestCase):
    """默认档位 / 按机器自动分档 / 提示文案。"""
    GB = 1024 ** 3

    def test_tiers_and_defaults(self):
        self.assertEqual(config.TIER_KEYS, ("light", "standard", "high"))
        light = config.TIERS["light"]
        self.assertEqual((light["width"], light["height"], light["steps"], light["cfg"]), (768, 768, 20, 6.0))
        self.assertEqual((config.DEFAULT_BUILTIN["width"], config.DEFAULT_BUILTIN["height"],
                          config.DEFAULT_BUILTIN["steps"], config.DEFAULT_BUILTIN["cfg"]), (768, 768, 20, 6.0))
        self.assertEqual(config.DEFAULT_BUILTIN["ckpt"], "")         # 默认不再是某个具体模型
        # 三档的轻重：轻量 < 标准 < 高配
        load = [config.TIERS[k]["width"] * config.TIERS[k]["height"] * config.TIERS[k]["steps"] for k in config.TIER_KEYS]
        self.assertEqual(load, sorted(load))
        self.assertEqual(len(set(load)), 3)
        self.assertEqual(config.tier_spec_text("light"), "轻量档（768×768 · 20 步 · CFG 6）")
        self.assertEqual(config.tier_spec_text("standard"), "标准档（1024×1024 · 24 步 · CFG 7）")
        self.assertIn("高配档", config.tier_spec_text("high"))

    def test_suggest_tier(self):
        G = self.GB
        self.assertEqual(config.suggest_tier(0), "light")             # 不知道显存 → 最轻
        self.assertEqual(config.suggest_tier(None), "light")
        self.assertEqual(config.suggest_tier(4 * G), "light")
        self.assertEqual(config.suggest_tier(6 * G, 64 * G), "light")
        self.assertEqual(config.suggest_tier(8 * G, 16 * G), "standard")   # 8 GB 显存 + 16 GB 内存
        self.assertEqual(config.suggest_tier(8 * G, 8 * G), "light")       # 内存只有 8 GB → 轻量
        self.assertEqual(config.suggest_tier(11 * G, 16 * G), "standard")
        self.assertEqual(config.suggest_tier(12 * G, 32 * G), "high")
        self.assertEqual(config.suggest_tier(24 * G, 0), "high")
        self.assertEqual(config.clean_device_name("NVIDIA GeForce RTX 4060 Laptop GPU"), "NVIDIA GeForce RTX 4060 Laptop GPU")

    def test_hint_text(self):
        at = {"tier": "standard", "device": "NVIDIA GeForce RTX 4060 Laptop GPU", "vram_total": 8 * self.GB, "ram_total": 16 * self.GB}
        self.assertEqual(config.auto_tier_hint(at),
                         "已按本机自动分档：NVIDIA GeForce RTX 4060 Laptop GPU · 8 GB 显存 · 16 GB 内存 → 标准档（1024×1024 · 24 步 · CFG 7）")
        # 旧版 ComfyUI 不报内存：只写显存
        at2 = {"tier": "standard", "device": "NVIDIA GeForce RTX 4060 Laptop GPU", "vram_total": 8 * self.GB}
        self.assertEqual(config.auto_tier_hint(at2),
                         "已按本机自动分档：NVIDIA GeForce RTX 4060 Laptop GPU · 8 GB 显存 → 标准档（1024×1024 · 24 步 · CFG 7）")
        self.assertEqual(config.auto_tier_hint({"tier": "light"}), "已按本机自动分档：轻量档（768×768 · 20 步 · CFG 6）")

    def test_describe_stats_has_hardware(self):
        stats = {"system": {"comfyui_version": "0.9.9", "argv": ["main.py"], "ram_total": 16 * self.GB},
                 "devices": [{"name": "cpu", "type": "cpu", "vram_total": 0},
                             {"name": "cuda:0 NVIDIA GeForce RTX 4060 Laptop GPU : cudaMallocAsync", "type": "cuda", "vram_total": 8 * self.GB}]}
        info = describe_stats(stats)
        self.assertTrue(info["device"].startswith("NVIDIA GeForce RTX 4060"))
        self.assertEqual(info["vram_total"], 8 * self.GB)
        self.assertEqual(info["ram_total"], 16 * self.GB)
        self.assertIn(info["device"], info["fingerprint"])
        self.assertEqual(config.suggest_tier(info["vram_total"], info["ram_total"]), "standard")
        # 没有设备信息也不炸
        info2 = describe_stats({"system": {}})
        self.assertEqual(info2["vram_total"], 0)
        self.assertEqual(config.suggest_tier(info2["vram_total"], info2["ram_total"]), "light")


class TestProgressEvents(unittest.TestCase):
    def test_ws_url(self):
        self.assertEqual(pg.ws_url("http://127.0.0.1:8188", "abc"), "ws://127.0.0.1:8188/ws?clientId=abc")
        self.assertEqual(pg.ws_url("https://box.example.com:9443", "x1"), "wss://box.example.com:9443/ws?clientId=x1")
        self.assertEqual(pg.ws_url("http://127.0.0.1:8188/", "a b"), "ws://127.0.0.1:8188/ws?clientId=a+b")

    def test_parse_messages(self):
        p = pg.parse_ws_message
        m = p(json.dumps({"type": "progress", "data": {"value": 3, "max": 20, "prompt_id": "p1", "node": "6"}}))
        self.assertEqual((m["kind"], m["value"], m["max"], m["prompt_id"], m["node"]), ("progress", 3, 20, "p1", "6"))
        m = p(json.dumps({"type": "execution_start", "data": {"prompt_id": "p1"}}).encode())
        self.assertEqual((m["kind"], m["prompt_id"]), ("start", "p1"))
        m = p(json.dumps({"type": "executing", "data": {"node": "7", "prompt_id": "p1"}}))
        self.assertEqual((m["kind"], m["node"]), ("executing", "7"))
        m = p(json.dumps({"type": "executing", "data": {"node": None, "prompt_id": "p1"}}))
        self.assertEqual((m["kind"], m["node"]), ("executing", None))
        self.assertEqual(p(json.dumps({"type": "execution_success", "data": {"prompt_id": "p1"}}))["kind"], "success")
        m = p(json.dumps({"type": "execution_error", "data": {"prompt_id": "p1", "exception_message": "boom"}}))
        self.assertEqual((m["kind"], m["message"]), ("error", "boom"))
        self.assertEqual(p(json.dumps({"type": "execution_interrupted", "data": {"prompt_id": "p1"}}))["kind"], "idle")
        self.assertEqual(p(json.dumps({"type": "progress", "data": {"value": 0, "max": 0}})), None)  # 分母 0 → 忽略
        self.assertIsNone(p("not json"))
        self.assertIsNone(p(json.dumps({"type": "crystools.monitor", "data": {}})))
        self.assertIsNone(p(json.dumps({"type": "progress"})))      # 缺字段不炸

    def test_engine_emits_phase_and_job_events(self):
        mock_srv = MockComfy(gen_time=0.05).start()
        try:
            client = ComfyClient(mock_srv.url)
            info = describe_stats(client.probe())
            self.assertTrue(info["vram_total"] > 0)
            settings = {"translate": {"use_translation": False}}
            cards = [Card(prompt="a cat", count=3, seed_mode="random"),
                     Card(prompt="a dog", count=1, seed_mode="fixed", seed=5)]
            template = basic_api()
            events = []
            with tempfile.TemporaryDirectory() as out:
                eng = BatchEngine(client)
                eng.start(cards, template, wf.analyze(template), settings, "", out, lambda k, p: events.append((k, p)))
                eng.wait(30)
            self.assertEqual(cards[0].status, STATUS_DONE, cards[0].message)
            self.assertEqual(cards[1].status, STATUS_DONE, cards[1].message)
            kinds = [k for k, _ in events]
            phases = [p for k, p in events if k == "phase"]
            self.assertEqual(phases[0], "submitting")
            self.assertIn("running", phases)
            jobs = [p for k, p in events if k == "job"]
            self.assertEqual(len(jobs), 4)
            for j in jobs:
                self.assertTrue({"pid", "card_id", "idx", "no", "seed"} <= set(j))
            self.assertEqual({j["card_id"] for j in jobs}, {cards[0].id, cards[1].id})
            self.assertEqual([j["seed"] for j in jobs if j["card_id"] == cards[1].id], [5])
            # job 里的 pid 就是 ComfyUI 的 prompt_id，/history 里查得到
            self.assertTrue({j["pid"] for j in jobs} <= set(mock_srv.state.history.keys()))
            # 事件顺序：submitting 在第一个 job 之前，running 在最后一个 job 之后
            i_sub, i_first_job = kinds.index("phase"), kinds.index("job")
            i_last_job = len(kinds) - 1 - kinds[::-1].index("job")
            i_run = len(kinds) - 1 - kinds[::-1].index("phase")
            self.assertLess(i_sub, i_first_job)
            self.assertLess(i_last_job, i_run)
        finally:
            mock_srv.stop()

    def test_card_extract_note_roundtrip(self):
        c = Card(mode="import", input_image="a.png", extract_note="没能提取到提示词")
        d = c.to_dict()
        self.assertEqual(d["extract_note"], "没能提取到提示词")
        c2 = Card.from_dict(d)
        self.assertEqual(c2.extract_note, "没能提取到提示词")
        self.assertEqual(c2.mode, "import")
        c2.reset_runtime()
        self.assertEqual(c2.extract_note, "没能提取到提示词")     # 状态重置不清标注
        self.assertEqual(Card.from_dict({"prompt": "x"}).extract_note, "")   # 老草稿没有这个字段


class TestConfig(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"FRAMEDECK_DATA_DIR": d}):
            self.assertEqual(config.app_data_dir(), Path(d))
            self.assertTrue(str(config.results_root()).startswith(d))
            s = config.load_settings()
            self.assertEqual(s["comfy_url"], "")                 # 未设置 = 自动探测
            s["comfy_url"] = "http://127.0.0.1:9000"
            config.save_settings(s)
            s2 = config.load_settings()
            self.assertEqual(s2["comfy_url"], "http://127.0.0.1:9000")
            self.assertIn("use_translation", s2["translate"])    # 默认值合并
            cards = [Card(prompt="x", count=2).to_dict()]
            config.save_drafts({"cards": cards})
            self.assertEqual(config.load_drafts()["cards"][0]["prompt"], "x")

    def test_portable_data_dir_next_to_program(self):
        """不设 FRAMEDECK_DATA_DIR 时：数据目录 = 程序目录 / FrameDeck_Data（不写 C 盘用户目录）。"""
        self.assertEqual(config.program_dir(), Path(config.__file__).resolve().parent.parent)
        self.assertEqual(config.DATA_DIR_NAME, "FrameDeck_Data")
        with tempfile.TemporaryDirectory() as d:
            prog = Path(d) / "prog"
            env = {k: v for k, v in os.environ.items() if k != "FRAMEDECK_DATA_DIR"}
            env["APPDATA"] = str(Path(d) / "appdata")          # 没有旧目录可迁移
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(config, "program_dir", lambda: prog):
                got = config.app_data_dir()
                self.assertEqual(got, prog / "FrameDeck_Data")
                self.assertTrue(got.is_dir())
                self.assertEqual(config.results_root(), prog / "FrameDeck_Data" / "results")
                config.save_settings(config.load_settings())
                self.assertTrue((prog / "FrameDeck_Data" / "settings.json").is_file())
                self.assertFalse((Path(d) / "appdata").exists())     # 没往「用户目录」里写任何东西

    def test_legacy_appdata_is_moved_next_to_program(self):
        """更早版本的 %APPDATA%\\BatchDeck 里的设置 / 草稿 / 图，第一次用绿色版目录时搬过去并清掉旧目录。"""
        with tempfile.TemporaryDirectory() as d:
            prog = Path(d) / "prog"
            prog.mkdir()
            old = Path(d) / "appdata" / "BatchDeck"
            (old / "results").mkdir(parents=True)
            (old / "settings.json").write_text('{"comfy_url": "http://127.0.0.1:9000"}', encoding="utf-8")
            (old / "drafts.json").write_text('{"cards": []}', encoding="utf-8")
            (old / "results" / "a.png").write_bytes(b"png")
            env = {k: v for k, v in os.environ.items() if k != "FRAMEDECK_DATA_DIR"}
            env["APPDATA"] = str(Path(d) / "appdata")
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(config, "program_dir", lambda: prog):
                got = config.app_data_dir()
                self.assertEqual(got, prog / "FrameDeck_Data")
                self.assertEqual(config.load_settings()["comfy_url"], "http://127.0.0.1:9000")
                self.assertEqual((got / "drafts.json").read_text(encoding="utf-8"), '{"cards": []}')
                self.assertEqual((got / "results" / "a.png").read_bytes(), b"png")
                self.assertFalse(old.exists())                  # 旧目录搬完即删

    def test_renamed_from_batchdeck_folder_is_moved(self):
        """1.3 改名：exe 旁边旧的 BatchDeck_Data 会被整个搬进 FrameDeck_Data，旧的删掉。"""
        with tempfile.TemporaryDirectory() as d:
            prog = Path(d) / "prog"
            prog.mkdir()
            old = prog / "BatchDeck_Data"
            (old / "results").mkdir(parents=True)
            (old / "settings.json").write_text('{"comfy_url": "http://127.0.0.1:9000"}', encoding="utf-8")
            (old / "drafts.json").write_text('{"cards": []}', encoding="utf-8")
            (old / "translate_cache.json").write_text("{}", encoding="utf-8")
            (old / "results" / "a.png").write_bytes(b"png")
            env = {k: v for k, v in os.environ.items() if k not in ("FRAMEDECK_DATA_DIR", "BATCHDECK_DATA_DIR")}
            env["APPDATA"] = str(Path(d) / "appdata")
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(config, "program_dir", lambda: prog):
                got = config.app_data_dir()
                self.assertEqual(got, prog / "FrameDeck_Data")
                self.assertEqual(config.load_settings()["comfy_url"], "http://127.0.0.1:9000")
                self.assertEqual((got / "drafts.json").read_text(encoding="utf-8"), '{"cards": []}')
                self.assertEqual((got / "translate_cache.json").read_text(encoding="utf-8"), "{}")
                self.assertEqual((got / "results" / "a.png").read_bytes(), b"png")
                self.assertFalse(old.exists())

    def test_new_folder_wins_over_old_batchdeck_folder(self):
        """FrameDeck_Data 里已经有自己的数据时，旧目录不覆盖它、也不删。"""
        with tempfile.TemporaryDirectory() as d:
            prog = Path(d) / "prog"
            new = prog / "FrameDeck_Data"
            old = prog / "BatchDeck_Data"
            new.mkdir(parents=True)
            old.mkdir(parents=True)
            (new / "settings.json").write_text('{"comfy_url": "http://127.0.0.1:7777"}', encoding="utf-8")
            (old / "settings.json").write_text('{"comfy_url": "http://127.0.0.1:9000"}', encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k not in ("FRAMEDECK_DATA_DIR", "BATCHDECK_DATA_DIR")}
            env["APPDATA"] = str(Path(d) / "appdata")
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(config, "program_dir", lambda: prog):
                got = config.app_data_dir()
                self.assertEqual(got, new)
                self.assertEqual(config.load_settings()["comfy_url"], "http://127.0.0.1:7777")
                self.assertTrue(old.is_dir())                   # 旧目录原样保留

    def test_old_env_var_still_honoured(self):
        """旧环境变量名 BATCHDECK_DATA_DIR 仍认（向后兼容测试脚本）。"""
        with tempfile.TemporaryDirectory() as d:
            env = {k: v for k, v in os.environ.items() if k not in ("FRAMEDECK_DATA_DIR", "BATCHDECK_DATA_DIR")}
            env["BATCHDECK_DATA_DIR"] = d
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(config.app_data_dir(), Path(d))


class TestWindowSlots(unittest.TestCase):
    """多窗口：主窗口用 settings.json / drafts.json，副窗口用 *_N.json，槽位锁互斥。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old_env = os.environ.get("FRAMEDECK_DATA_DIR")
        os.environ["FRAMEDECK_DATA_DIR"] = self.tmp.name
        config.set_slot(1)

    def tearDown(self):
        config.set_slot(1)
        if self._old_env is None:
            os.environ.pop("FRAMEDECK_DATA_DIR", None)
        else:
            os.environ["FRAMEDECK_DATA_DIR"] = self._old_env
        self.tmp.cleanup()

    def test_slot_filenames(self):
        self.assertEqual(config.settings_file().name, "settings.json")
        self.assertEqual(config.drafts_file().name, "drafts.json")
        self.assertEqual(config.settings_file(2).name, "settings_2.json")
        self.assertEqual(config.drafts_file(2).name, "drafts_2.json")
        config.set_slot(3)
        self.assertEqual(config.get_slot(), 3)
        self.assertEqual(config.settings_file().name, "settings_3.json")
        config.set_slot(99)                       # 越界回落到主窗口
        self.assertEqual(config.get_slot(), 1)

    def test_secondary_slot_gets_copy_then_saves_independently(self):
        config.save_settings({**config.load_settings(), "output_dir": "D:/main_out"})
        config.save_drafts({"cards": [{"id": "main1", "prompt": "a cat"}], "global_negative": "lowres"})
        # 第一次开副窗口 2：只沿用主窗口的设置（AI 接口、输出目录等）；任务台/模板不继承，是一张空台
        config.set_slot(2)
        config.ensure_slot_files(2)
        self.assertTrue((Path(self.tmp.name) / "settings_2.json").is_file())
        self.assertFalse((Path(self.tmp.name) / "drafts_2.json").exists())
        s2 = config.load_settings()
        self.assertEqual(s2["output_dir"], "D:/main_out")
        self.assertEqual(config.load_drafts(), {})
        # 副窗口改设置、改草稿 → 只写 *_2.json，主窗口文件不变
        s2["output_dir"] = "D:/sub_out"
        config.save_settings(s2)
        config.save_drafts({"cards": [{"id": "sub1", "prompt": "a dog"}], "global_negative": "blurry"})
        config.set_slot(1)
        self.assertEqual(config.load_settings()["output_dir"], "D:/main_out")
        self.assertEqual(config.load_drafts()["cards"][0]["id"], "main1")
        # 主窗口之后再改，也不会覆盖副窗口已存在的东西（ensure 不覆盖已有 *_2 文件）
        config.save_drafts({"cards": [{"id": "main2", "prompt": "a bird"}], "global_negative": "x"})
        config.ensure_slot_files(2)
        config.set_slot(2)
        self.assertEqual(config.load_drafts()["cards"][0]["id"], "sub1")
        self.assertEqual(config.load_settings()["output_dir"], "D:/sub_out")

    def test_slot_locks_are_exclusive_and_auto_fallback(self):
        from framedeck import slots

        self.assertEqual(slots.acquire_for_window(0)[0], 1)
        # 上面拿的锁对象没释放：再要一个窗口就自动变副窗口 2
        lf1 = slots.try_acquire(1)
        self.assertIsNotNone(lf1)
        self.assertIsNone(slots.try_acquire(1))      # 同一个槽位拿不到第二把锁
        self.assertTrue(slots.slot_in_use(1))
        self.assertFalse(slots.slot_in_use(2))
        s, lf = slots.acquire_for_window(0)
        self.assertEqual(s, 2)
        self.assertIsNotNone(lf)
        self.assertEqual(slots.find_free_slot(2), 3)
        s3, lf3 = slots.acquire_for_window(2)        # 2 被占 → 顺延到 3
        self.assertEqual(s3, 3)
        lf.unlock()
        lf3.unlock()
        lf1.unlock()
        self.assertEqual(slots.acquire_for_window(0)[0], 1)


class TestPrivacyDefaults(unittest.TestCase):
    """1.7.1：三个免费在线翻译引擎默认关闭；旧版设置（没有 engines_ack 键）自动迁移成关闭；用户亲手勾选后保留。"""

    def test_fresh_defaults_do_not_send_prompts_online(self):
        self.assertFalse(config.DEFAULT_TRANSLATE["free_mymemory"])
        self.assertFalse(config.DEFAULT_TRANSLATE["free_google"])
        self.assertFalse(config.DEFAULT_TRANSLATE["free_youdao"])
        self.assertFalse(config.DEFAULT_TRANSLATE["api_translate"])
        self.assertTrue(config.DEFAULT_TRANSLATE["use_translation"])   # 离线词典对照仍默认开
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"FRAMEDECK_DATA_DIR": d}):
            tr = config.load_settings()["translate"]
            for k in ("free_mymemory", "free_google", "free_youdao", "api_translate"):
                self.assertFalse(tr[k], k)
        # 默认配置下翻译器没有任何在线引擎可用，只剩离线词典
        from framedeck import translate as T
        t = T.Translator()
        self.assertEqual(t._engines(dict(config.DEFAULT_TRANSLATE)), [])

    def test_legacy_settings_with_implicit_online_engines_are_migrated_off(self):
        legacy = {"use_translation": True, "free_mymemory": True, "free_google": True, "free_youdao": True,
                  "custom_mode": "none", "openai_key": ""}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"FRAMEDECK_DATA_DIR": d}):
            config.save_json(Path(d) / "settings.json", {"translate": legacy})
            tr = config.load_settings()["translate"]
            self.assertFalse(tr["free_mymemory"])
            self.assertFalse(tr["free_google"])
            self.assertFalse(tr["free_youdao"])
            self.assertTrue(tr["engines_ack"])

    def test_explicit_opt_in_is_kept(self):
        chosen = {"use_translation": True, "free_mymemory": True, "free_google": False, "free_youdao": True,
                  "engines_ack": True, "custom_mode": "none"}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"FRAMEDECK_DATA_DIR": d}):
            config.save_json(Path(d) / "settings.json", {"translate": chosen})
            tr = config.load_settings()["translate"]
            self.assertTrue(tr["free_mymemory"])
            self.assertFalse(tr["free_google"])
            self.assertTrue(tr["free_youdao"])


class TestImporters(unittest.TestCase):
    """v1.8.0：CSV / TSV / JSON / JSONL 批量导入与投递文件夹。"""

    def test_csv_header_aliases_quotes_and_validation(self):
        from framedeck import importers
        text = ('提示词,负面,张数,seed,宽,高\n'
                '"a cat, sitting",lowres,2,123,,,\n'
                '"a dog, ""golden"", rain",,1,,1024,768\n'
                'a bird,,abc,,,\n'
                'x,,1,,100,200\n'
                ',no prompt,1,,,\n')
        cards, errs = importers.parse_csv_text(text)
        self.assertEqual(len(cards), 3)
        self.assertEqual(cards[0]["prompt"], "a cat, sitting")
        self.assertEqual(cards[0]["neg_mode"], "custom")
        self.assertEqual(cards[0]["count"], 2)
        self.assertEqual(cards[0]["seed_mode"], "fixed")
        self.assertEqual(cards[0]["seed"], 123)
        self.assertEqual(cards[0]["size_mode"], "template")
        self.assertEqual(cards[1]["prompt"], 'a dog, "golden", rain')
        self.assertEqual((cards[1]["width"], cards[1]["height"]), (1024, 768))
        self.assertEqual(cards[1]["neg_mode"], "default")
        self.assertEqual((cards[2]["width"], cards[2]["height"]), (96, 200))  # 向下取整到 8
        self.assertEqual(len(errs), 2)
        self.assertIn("第 4 行", errs[0]); self.assertIn("张数", errs[0])
        self.assertIn("第 6 行", errs[1]); self.assertIn("提示词为空", errs[1])

    def test_tsv_autodetect_and_no_header_positional(self):
        from framedeck import importers
        tsv = 'prompt\tcount\tnegative\n"hello, world"\t3\tblurry\n'
        cards, errs = importers.parse_csv_text(tsv)
        self.assertEqual(errs, [])
        self.assertEqual(cards[0]["prompt"], "hello, world")
        self.assertEqual(cards[0]["count"], 3)
        self.assertEqual(cards[0]["negative"], "blurry")
        cards, errs = importers.parse_csv_text("just a prompt\nsecond one,,2,7,512,512\n")
        self.assertEqual(errs, [])
        self.assertEqual(cards[0]["count"], 1)
        self.assertEqual(cards[1]["count"], 2)
        self.assertEqual((cards[1]["seed_mode"], cards[1]["seed"]), ("fixed", 7))
        self.assertEqual((cards[1]["width"], cards[1]["height"]), (512, 512))

    def test_bad_width_height_pairs_are_reported(self):
        from framedeck import importers
        cards, errs = importers.parse_csv_text("只有宽,,1,,1024,\n太低,,1,,32,32\n")
        self.assertEqual(cards, [])
        self.assertEqual(len(errs), 3)   # 只有宽 1 条 + 太低（宽、高各 1 条）
        self.assertIn("一起填", errs[0]); self.assertIn("超出范围", errs[1])

    def test_json_and_jsonl_tasks(self):
        from framedeck import importers
        cards, errs = importers.parse_json_tasks('[{"prompt":"p1","count":2,"seed":"42","width":"1536","height":"640","negative":"bad"},{"positive":"p2"}]')
        self.assertEqual(errs, [])
        self.assertEqual(cards[0]["neg_mode"], "custom")
        self.assertEqual((cards[0]["width"], cards[0]["height"]), (1536, 640))
        self.assertEqual(cards[1]["prompt"], "p2")
        cards, errs = importers.parse_json_tasks('{"prompt":"a"}\n{"prompt":"b","bad":"x"\n', jsonl=True)
        self.assertEqual(len(cards), 1); self.assertEqual(len(errs), 1)
        cards, errs = importers.parse_json_tasks('{"cards":[{"prompt":"c1","count":3}]}')
        self.assertEqual(cards[0]["count"], 3)

    def test_inbox_scan_and_archive(self):
        import os, time
        from framedeck import importers
        d = importers.inbox_dir(); d.mkdir(parents=True, exist_ok=True)
        p = d / "job.jsonl"
        p.write_text('{"prompt":"from inbox","count":2}\n', encoding="utf-8")
        old = time.time() - 10
        os.utime(p, (old, old))
        items = importers.scan_inbox(min_age=1.0)
        self.assertEqual(len(items), 1)
        path, cards, errs = items[0]
        self.assertEqual(cards[0]["prompt"], "from inbox")
        self.assertEqual(errs, [])
        done = importers.archive_inbox(path, ok=True)
        self.assertEqual(done.parent.name, "done")
        self.assertFalse(p.exists())
        self.assertEqual(importers.scan_inbox(min_age=1.0), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
