# -*- coding: utf-8 -*-
"""隐私与密钥保护：

* 隐私默认值：默认只用离线词典，三个免费在线翻译引擎关；旧设置里“默认开”的会被迁成关。
* API Key 静态加密（Windows DPAPI）：settings.json 里不出现明文，拷走也解不开；旧明文自动升级。
* Key 传输守卫：远程必须 https、不跟随重定向、错误信息脱敏。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from framedeck import ai as ai_core
from framedeck import config, secrets

SECRET = "sk-unit-test-SECRET-0123456789"


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("FRAMEDECK_DATA_DIR")
        os.environ["FRAMEDECK_DATA_DIR"] = self.tmp.name
        config.set_slot(1)

    def tearDown(self):
        config.set_slot(1)
        if self._old is None:
            os.environ.pop("FRAMEDECK_DATA_DIR", None)
        else:
            os.environ["FRAMEDECK_DATA_DIR"] = self._old
        self.tmp.cleanup()


class TestSecretsCrypto(_Base):
    @unittest.skipUnless(sys.platform == "win32", "DPAPI 只在 Windows 上有")
    def test_dpapi_roundtrip_and_ciphertext_format(self):
        enc = secrets.protect(SECRET)
        self.assertTrue(enc.startswith("dpapi:v1:"))
        self.assertNotIn(SECRET, enc)
        self.assertNotIn("SECRET-0123456789", enc)
        self.assertEqual(secrets.unprotect(enc), SECRET)
        self.assertEqual(secrets.protect(enc), enc)             # 已加密的不再套一层
        self.assertEqual(secrets.protect(""), "")
        self.assertEqual(secrets.unprotect(""), "")
        self.assertEqual(secrets.unprotect("plain-old-key"), "plain-old-key")   # 老明文原样返回
        self.assertEqual(secrets.unprotect("dpapi:v1:AAAA"), "")                # 解不开 → 空，不当明文

    def test_redact(self):
        msg = "upstream said: bad key sk-unit-test-SECRET-0123456789 for request"
        out = secrets.redact(msg, SECRET)
        self.assertNotIn(SECRET, out)
        self.assertIn("***", out)


class TestKeyAtRest(_Base):
    def test_save_settings_encrypts_key_and_load_returns_plain(self):
        s = config.load_settings()
        s["ai"]["base"] = "https://api.deepseek.com/v1"
        s["ai"]["key"] = SECRET
        s["translate"]["deepl_key"] = "deepl-SECRET-xyz"
        s["translate"]["libre_key"] = "libre-SECRET-xyz"
        s["translate"]["openai_key"] = "legacy-openai-SECRET"
        config.save_settings(s)
        text = (Path(self.tmp.name) / "settings.json").read_text(encoding="utf-8")
        self.assertNotIn(SECRET, text)
        self.assertNotIn("deepl-SECRET-xyz", text)
        self.assertNotIn("libre-SECRET-xyz", text)
        self.assertNotIn("legacy-openai-SECRET", text)
        raw = json.loads(text)
        for enc in (raw["ai"]["key"], raw["translate"]["deepl_key"], raw["translate"]["libre_key"], raw["translate"]["openai_key"]):
            if secrets.available():
                self.assertTrue(enc.startswith("dpapi:v1:"), enc[:20])
        # 调用方手里的明文对象没有被改写
        self.assertEqual(s["ai"]["key"], SECRET)
        back = config.load_settings()
        self.assertEqual(back["ai"]["key"], SECRET)
        self.assertEqual(back["translate"]["deepl_key"], "deepl-SECRET-xyz")
        self.assertEqual(back["translate"]["libre_key"], "libre-SECRET-xyz")

    @unittest.skipUnless(sys.platform == "win32", "DPAPI 只在 Windows 上有")
    def test_legacy_plaintext_on_disk_is_upgraded_on_load(self):
        p = Path(self.tmp.name) / "settings.json"
        p.write_text(json.dumps({"ai": {"base": "https://api.deepseek.com/v1", "key": SECRET, "model": "deepseek-chat"}}), encoding="utf-8")
        s = config.load_settings()
        self.assertEqual(s["ai"]["key"], SECRET)                 # 读得到
        text = p.read_text(encoding="utf-8")
        self.assertNotIn(SECRET, text)                           # 已自动加密重写
        self.assertIn("dpapi:v1:", text)
        self.assertEqual(config.load_settings()["ai"]["key"], SECRET)

    def test_unreadable_ciphertext_is_treated_as_empty(self):
        p = Path(self.tmp.name) / "settings.json"
        p.write_text(json.dumps({"ai": {"base": "https://api.deepseek.com/v1", "key": "dpapi:v1:AAAA", "model": "deepseek-chat"}}), encoding="utf-8")
        s = config.load_settings()
        self.assertEqual(s["ai"]["key"], "")                     # 不会把密文当明文发出去

    def test_drafts_and_other_files_never_contain_key(self):
        s = config.load_settings()
        s["ai"]["key"] = SECRET
        config.save_settings(s)
        config.save_drafts({"cards": [{"id": "a", "prompt": "a cat"}], "global_negative": "lowres"})
        for f in Path(self.tmp.name).rglob("*"):
            if f.is_file():
                self.assertNotIn(SECRET, f.read_text(encoding="utf-8", errors="ignore"), str(f))


class TestKeyTransport(unittest.TestCase):
    def test_plain_http_remote_with_key_is_refused_before_any_request(self):
        cfg = {"base": "http://api.example.com/v1", "model": "m", "key": SECRET}
        with mock.patch.object(ai_core.requests, "post", side_effect=AssertionError("不该发出请求")) as post:
            with self.assertRaises(ai_core.AIError) as ctx:
                ai_core.chat(cfg, [{"role": "user", "content": "hi"}])
        self.assertIn("https", str(ctx.exception))
        self.assertNotIn(SECRET, str(ctx.exception))
        post.assert_not_called()

    def test_local_http_is_allowed(self):
        self.assertIsNone(ai_core.transport_problem("http://127.0.0.1:11434/v1", "any-key"))
        self.assertIsNone(ai_core.transport_problem("http://localhost:1234/v1", ""))
        self.assertIsNone(ai_core.transport_problem("https://api.deepseek.com/v1", SECRET))
        self.assertIsNotNone(ai_core.transport_problem("http://api.deepseek.com/v1", SECRET))

    def test_https_request_does_not_follow_redirects_and_redacts_detail(self):
        cfg = {"base": "https://api.example.com/v1", "model": "m", "key": SECRET}
        resp = mock.Mock(status_code=401)
        resp.json.return_value = {"error": {"message": f"invalid api key: {SECRET}"}}
        with mock.patch.object(ai_core.requests, "post", return_value=resp) as post:
            with self.assertRaises(ai_core.AIError) as ctx:
                ai_core.chat(cfg, [{"role": "user", "content": "hi"}])
        self.assertFalse(post.call_args.kwargs.get("allow_redirects", True))     # 明确不跟随重定向
        self.assertNotIn(SECRET, str(ctx.exception))
        self.assertIn("***", str(ctx.exception))

    def test_redirect_is_refused(self):
        cfg = {"base": "https://api.example.com/v1", "model": "m", "key": SECRET}
        resp = mock.Mock(status_code=302)
        with mock.patch.object(ai_core.requests, "post", return_value=resp):
            with self.assertRaises(ai_core.AIError) as ctx:
                ai_core.chat(cfg, [{"role": "user", "content": "hi"}])
        self.assertIn("重定向", str(ctx.exception))
        self.assertNotIn(SECRET, str(ctx.exception))

    def test_request_exception_text_is_redacted(self):
        cfg = {"base": "https://api.example.com/v1", "model": "m", "key": SECRET}
        with mock.patch.object(ai_core.requests, "post", side_effect=ai_core.requests.RequestException(f"boom {SECRET}")):
            with self.assertRaises(ai_core.AIError) as ctx:
                ai_core.chat(cfg, [{"role": "user", "content": "hi"}])
        self.assertNotIn(SECRET, str(ctx.exception))
        self.assertIn("***", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
