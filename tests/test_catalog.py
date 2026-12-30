# -*- coding: utf-8 -*-
"""模型清单（framedeck/catalog.py）测试：只用构造的 object_info，不连 ComfyUI、不读磁盘。"""
from __future__ import annotations

import unittest

from framedeck import catalog as cat


def _combo(options):
    return [list(options), {}]


def fake_object_info() -> dict:
    """一份贴近真实 /object_info 结构的假定义（包含用户本机几类节点与别人可能有的 moss / minimax 等）。"""
    loras_lora_loader = [
        "ANIMA\\Anima_Lumen.safetensors",
        "ANIMA\\deep\\DuskGlow_anima.safetensors",
        "K2\\krea2_pose_lora.safetensors",
        "Styles\\watercolor.safetensors",
    ]
    loras_model_only = [
        "K2\\BODY\\krea2_body_pose.safetensors",
        "krea2_style_light.safetensors",
        "flux-detail.safetensors",
        "illustrious-lineart.safetensors",
        "WarmCozyLine_Illust_v1.safetensors",
        "AnimeDetailEnhance_v2.safetensors",
        "SANGO_Flex.safetensors",
    ]
    return {
        "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": _combo([
            "animagine-xl-4.0.safetensors",
            "waiNSFWIllustrious_v140.safetensors",
            "moss-image-x.safetensors",
            "minimax-v1.safetensors",
            "mystery-model-7b.safetensors",
            "depth_anything_vitl14.pth",          # checkpoints 目录里混着的辅助权重（不是生图 Checkpoint）
        ])}}},
        "UnetLoaderGGUF": {"input": {"required": {"unet_name": _combo([
            "krea-2-turbo-Q3_K_M.gguf",
            "animagine-xl-4.0.safetensors",      # 同一个名字既是 ckpt 又出现在 UNET → 只算一次
            "anima-base-v1.0.safetensors",       # ANIMA 的 UNET，和 Animagine XL（SDXL）不是一族
        ])}}},
        "CLIPLoader": {"input": {"required": {
            "clip_name": _combo(["qwen3vl_4b_fp8_scaled.safetensors", "qwen_3_06b_base.safetensors"]),
            "type": _combo(["stable_diffusion", "krea2", "flux"]),
        }}},
        "VAELoader": {"input": {"required": {"vae_name": _combo(["qwen_image_vae.safetensors", "taesd"])}}},
        "LoraLoader": {"input": {"required": {
            "model": ["MODEL"], "clip": ["CLIP"], "lora_name": _combo(loras_lora_loader),
            "strength_model": ["FLOAT", {"default": 1.0}], "strength_clip": ["FLOAT", {"default": 1.0}],
        }}},
        "LoraLoaderModelOnly": {"input": {"required": {
            "model": ["MODEL"], "lora_name": _combo(loras_model_only),
            "strength_model": ["FLOAT", {"default": 1.0}],
        }}},
    }


class TestCatalog(unittest.TestCase):
    def setUp(self):
        self.oi = fake_object_info()
        self.cat = cat.build_catalog(self.oi)
        self.fams = {f["id"]: f for f in self.cat["families"]}

    # ---- 基本收集 ----
    def test_counts(self):
        c = self.cat["counts"]
        self.assertTrue(self.cat["available"])
        self.assertEqual(c["checkpoints"], 5)         # depth_anything 是 .pth 辅助权重，不算 Checkpoint
        self.assertEqual(c["unets"], 2)              # 重复的 animagine 被去掉；anima-base 是 ANIMA 的 UNET
        self.assertEqual(c["aux"], 1)
        self.assertEqual(c["models"], 8)
        self.assertEqual(c["loras"], 11)             # 两个加载器节点的 lora_name 都收
        self.assertEqual(c["clips"], 2)
        self.assertEqual(c["vaes"], 1)

    def test_unet_kind_label(self):
        krea = [m for m in self.cat["models"] if "krea-2-turbo" in m["name"]][0]
        self.assertEqual(krea["kind"], "unet")
        self.assertEqual(krea["kind_label"], "UNET / GGUF")
        self.assertEqual(krea["family"], "krea2")
        ani = [m for m in self.cat["models"] if m["name"] == "animagine-xl-4.0.safetensors"][0]
        self.assertEqual(ani["kind"], "checkpoint")
        self.assertEqual(ani["kind_label"], "Checkpoint")
        self.assertEqual(ani["family"], "animagine")
        ab = [m for m in self.cat["models"] if m["name"] == "anima-base-v1.0.safetensors"][0]
        self.assertEqual((ab["kind"], ab["family"]), ("unet", "anima"))
        aux = [m for m in self.cat["models"] if m["name"] == "depth_anything_vitl14.pth"][0]
        self.assertEqual((aux["kind"], aux["kind_label"], aux["family"]), ("aux", "其他权重", "auxweights"))

    def test_extras(self):
        ex = self.cat["extras"]
        self.assertEqual(ex["clips"], ["qwen3vl_4b_fp8_scaled.safetensors", "qwen_3_06b_base.safetensors"])
        self.assertEqual(ex["clip_types"], ["stable_diffusion", "krea2", "flux"])
        self.assertEqual(ex["vaes"], ["qwen_image_vae.safetensors"])   # 内置别名 taesd 被过滤掉

    def test_vae_alias_only_fallback(self):
        oi = {"VAELoader": {"input": {"required": {"vae_name": _combo(["taesd", "taef1"])}}}}
        self.assertEqual(cat.build_catalog(oi)["extras"]["vaes"], ["taesd", "taef1"])

    # ---- 模型按家族归类（含别人可能有的 moss / minimax / 不认识的品牌） ----
    def test_model_families(self):
        self.assertEqual([m["name"] for m in self.fams["animagine"]["models"]], ["animagine-xl-4.0.safetensors"])
        self.assertEqual(self.fams["animagine"]["label"], "Animagine XL")
        self.assertEqual([m["name"] for m in self.fams["anima"]["models"]], ["anima-base-v1.0.safetensors"])
        self.assertEqual(self.fams["anima"]["label"], "ANIMA")
        self.assertEqual([m["name"] for m in self.fams["auxweights"]["models"]], ["depth_anything_vitl14.pth"])
        self.assertEqual([m["name"] for m in self.fams["illustrious"]["models"]], ["waiNSFWIllustrious_v140.safetensors"])
        self.assertEqual([m["name"] for m in self.fams["moss"]["models"]], ["moss-image-x.safetensors"])
        self.assertEqual([m["name"] for m in self.fams["minimax"]["models"]], ["minimax-v1.safetensors"])
        self.assertIn("auto:mystery", self.fams)
        self.assertEqual(self.fams["auto:mystery"]["label"], "Mystery")
        self.assertEqual(self.fams["auto:mystery"]["models"][0]["name"], "mystery-model-7b.safetensors")

    def test_known_labels(self):
        self.assertEqual(cat._auto_label("moss"), "MOSS")
        self.assertEqual(cat._auto_label("minimax"), "MiniMax")
        self.assertEqual(cat._auto_label("zzz"), "ZZZ")
        self.assertEqual(cat._auto_label("somebrand"), "Somebrand")

    # ---- LoRA 按模型分类 ----
    def test_lora_folder_grouping(self):
        ani = self.fams["anima"]["loras"]
        self.assertEqual(ani, ["ANIMA\\Anima_Lumen.safetensors", "ANIMA\\deep\\DuskGlow_anima.safetensors"])
        self.assertEqual(self.fams["animagine"]["loras"], [])        # ANIMA 的 LoRA 不会出现在 Animagine XL 里
        k2 = self.fams["krea2"]["loras"]
        self.assertEqual(k2, [
            "K2\\krea2_pose_lora.safetensors", "K2\\BODY\\krea2_body_pose.safetensors",
            "krea2_style_light.safetensors",
        ])

    def test_lora_root_keywords(self):
        self.assertEqual(self.fams["flux"]["loras"], ["flux-detail.safetensors"])
        self.assertEqual(self.fams["illustrious"]["loras"], ["illustrious-lineart.safetensors", "WarmCozyLine_Illust_v1.safetensors"])

    def test_unknown_folder_is_its_own_family(self):
        self.assertIn("dir:styles", self.fams)
        self.assertEqual(self.fams["dir:styles"]["label"], "Styles")
        self.assertEqual(self.fams["dir:styles"]["loras"], ["Styles\\watercolor.safetensors"])
        self.assertEqual(self.fams["dir:styles"]["models"], [])

    def test_unclassified_lora(self):
        other = self.fams["other"]
        self.assertEqual(other["models"], [])
        self.assertEqual(other["label"], "其他 / 未分类 LoRA")
        self.assertEqual(set(other["loras"]), {"AnimeDetailEnhance_v2.safetensors", "SANGO_Flex.safetensors"})
        # 「AnimeDetailEnhance」不是 Animagine（anime ≠ anima）
        self.assertNotIn("AnimeDetailEnhance_v2.safetensors", self.fams["anima"]["loras"])
        self.assertNotIn("AnimeDetailEnhance_v2.safetensors", self.fams["animagine"]["loras"])

    def test_classify_lora_direct(self):
        self.assertEqual(cat.classify_lora("ANIMA\\x.safetensors")[0], "anima")
        self.assertEqual(cat.classify_lora("k2/a/b/c.safetensors")[0], "krea2")
        self.assertEqual(cat.classify_lora("Weird\\x.safetensors")[:2], ("dir:weird", "Weird"))
        self.assertEqual(cat.classify_lora("flux-lora.safetensors")[0], "flux")
        self.assertEqual(cat.classify_lora("AnimeDetailEnhance_v2.safetensors")[0], None)
        self.assertEqual(cat.classify_lora("CHILLMIX\\x.safetensors")[0], "dir:chillmix")

    # ---- 选一个模型 → 只出现它这一类的 LoRA ----
    def test_iter_view_filters_by_family(self):
        v = cat.iter_view(self.cat, "anima")
        self.assertEqual(len(v), 1)
        self.assertEqual(v[0]["label"], "ANIMA")
        self.assertEqual(v[0]["total_loras"], 2)
        self.assertTrue(all(n.startswith("ANIMA\\") for n in v[0]["loras"]))
        self.assertEqual([m["name"] for m in v[0]["models"]], ["anima-base-v1.0.safetensors"])
        # 选 Animagine XL → 只看到 Animagine XL 的模型，不混入任何 ANIMA 文件夹的 LoRA
        v_ag = cat.iter_view(self.cat, "animagine")
        self.assertEqual(v_ag[0]["loras"], [])
        self.assertEqual(v_ag[0]["total_loras"], 0)
        v2 = cat.iter_view(self.cat, "illustrious")
        self.assertEqual(v2[0]["loras"], ["illustrious-lineart.safetensors", "WarmCozyLine_Illust_v1.safetensors"])

    def test_iter_view_all_and_query(self):
        v = cat.iter_view(self.cat, cat.ALL_FAMILIES)
        self.assertEqual(len(v), len(self.cat["families"]))
        totals = {x["id"]: x for x in v}
        self.assertEqual(totals["krea2"]["total_loras"], 3)
        hit = cat.iter_view(self.cat, cat.ALL_FAMILIES, "pose")
        ids = [x["id"] for x in hit]
        self.assertEqual(ids, ["krea2"])
        self.assertEqual(hit[0]["loras"], ["K2\\krea2_pose_lora.safetensors", "K2\\BODY\\krea2_body_pose.safetensors"])
        self.assertEqual(hit[0]["total_loras"], 3)              # 该类总数不变，只是视图被筛了
        # 选定了 animagine 后搜 pose → 不显示别的类
        self.assertEqual(cat.iter_view(self.cat, "anima", "pose"), [])
        # 按家族名搜
        self.assertEqual([x["id"] for x in cat.iter_view(self.cat, cat.ALL_FAMILIES, "MOSS")], ["moss"])

    # ---- 排序 ----
    def test_order_known_first_then_auto_then_dir_then_other(self):
        ids = [f["id"] for f in self.cat["families"]]
        self.assertLess(ids.index("animagine"), ids.index("anima"))
        self.assertLess(ids.index("anima"), ids.index("krea2"))
        self.assertLess(ids.index("krea2"), ids.index("moss"))
        self.assertLess(ids.index("minimax"), ids.index("auto:mystery"))
        self.assertLess(ids.index("auto:mystery"), ids.index("dir:styles"))
        self.assertLess(ids.index("dir:styles"), ids.index("auxweights"))
        self.assertEqual(ids[-2:], ["auxweights", "other"])

    # ---- 文本清单 ----
    def test_format_catalog_full(self):
        txt = cat.format_catalog(self.cat)
        self.assertIn("画格 FrameDeck · 本机可用模型与 LoRA 清单", txt)
        self.assertIn("模型 8 个（Checkpoint 5 · UNET/GGUF 2 · 其他权重 1） · LoRA 11 个", txt)
        self.assertIn("CLIPLoader 可用类型：stable_diffusion、krea2、flux", txt)
        self.assertIn("【ANIMA】模型 1 个 · LoRA 2 个", txt)
        self.assertIn("【Animagine XL】模型 1 个 · LoRA 0 个", txt)
        self.assertIn("【其他权重（非生图 Checkpoint）】模型 1 个 · LoRA 0 个", txt)
        self.assertIn("depth_anything_vitl14.pth   [其他权重]", txt)
        self.assertIn("文本编码器（CLIP）：qwen3vl_4b_fp8_scaled.safetensors、qwen_3_06b_base.safetensors", txt)
        self.assertIn("VAE：qwen_image_vae.safetensors", txt)
        self.assertNotIn("VAE：qwen_image_vae.safetensors、taesd", txt)
        self.assertIn("【ANIMA】模型 1 个 · LoRA 2 个", txt)
        self.assertIn("模型  krea-2-turbo-Q3_K_M.gguf   [UNET / GGUF]", txt)
        self.assertIn("  LoRA  ANIMA\\Anima_Lumen.safetensors", txt)
        self.assertIn("【MOSS】模型 1 个 · LoRA 0 个", txt)
        self.assertIn("【其他 / 未分类 LoRA】模型 0 个 · LoRA 2 个", txt)

    def test_format_catalog_filtered(self):
        txt = cat.format_catalog(self.cat, family_id="anima")
        self.assertIn("筛选 — 类别：ANIMA", txt)
        self.assertIn("ANIMA\\Anima_Lumen.safetensors", txt)
        self.assertNotIn("K2\\krea2_pose_lora.safetensors", txt)
        txt2 = cat.format_catalog(self.cat, query="minimax")
        self.assertIn("筛选 — 搜索：minimax", txt2)
        self.assertIn("【MiniMax】", txt2)
        self.assertNotIn("【ANIMA】", txt2)

    # ---- 没连上 / 空 ----
    def test_not_available(self):
        c = cat.build_catalog(None)
        self.assertFalse(c["available"])
        self.assertEqual(c["counts"]["models"], 0)
        self.assertEqual(c["families"], [])
        self.assertEqual(cat.iter_view(c), [])
        self.assertIn("还没有连上 ComfyUI", cat.format_catalog(c))
        c2 = cat.build_catalog({})
        self.assertFalse(c2["available"])

    def test_only_loras_no_models(self):
        oi = {"LoraLoader": {"input": {"required": {"lora_name": _combo(["ANIMA\\only.safetensors"])}}}}
        c = cat.build_catalog(oi)
        self.assertEqual([f["id"] for f in c["families"]], ["anima"])
        self.assertEqual(c["counts"]["models"], 0)
        self.assertEqual(c["counts"]["loras"], 1)
        self.assertIn("【ANIMA】模型 0 个 · LoRA 1 个", cat.format_catalog(c))

    def test_folder_matching_auto_model_family_merges(self):
        oi = {"CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": _combo(["moss-image-x.safetensors"])}}},
              "LoraLoader": {"input": {"required": {"lora_name": _combo(["MOSS\\style.safetensors"])}}}}
        c = cat.build_catalog(oi)
        self.assertEqual([f["id"] for f in c["families"]], ["moss"])
        self.assertEqual(c["families"][0]["loras"], ["MOSS\\style.safetensors"])

    def test_other_label_when_models_and_loras_both_unknown(self):
        oi = {"CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": _combo(["quux-model.safetensors", "sdxl-base.safetensors"])}}}, }
        c = cat.build_catalog(oi)
        fams = {f["id"]: f for f in c["families"]}
        self.assertEqual(fams["sdxl"]["label"], "SDXL 通用")
        self.assertIn("auto:quux", fams)
        self.assertEqual(fams["auto:quux"]["label"], "QUUX")


if __name__ == "__main__":
    unittest.main()
