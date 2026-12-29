"""离屏 GUI 冒烟：连 MockComfy → 填提示词 → 批量生成 → A/B 对比 → 截图。"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

TMP = Path(tempfile.mkdtemp(prefix="framedeck_gui_"))
os.environ["FRAMEDECK_DATA_DIR"] = str(TMP)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SHOTS = HERE / "docs" / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)

from tests.mock_comfy import MockComfy  # noqa: E402

# 默认 8188；如果 8188 被真 ComfyUI 占着，可用环境变量换端口：FRAMEDECK_SMOKE_PORT=8189
PORT = int(os.environ.get("FRAMEDECK_SMOKE_PORT", "8188"))
mock = MockComfy(PORT)
mock.start()
print("mock:", mock.url)

from PySide6.QtWidgets import QApplication  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from framedeck import config  # noqa: E402
from framedeck.ui import dialogs, theme  # noqa: E402
from framedeck.ui.main_window import MainWindow  # noqa: E402

# 离屏下不要弹模态框：记录下来即可
def _fake_warning(parent, title, text, *a, **k):
    print("[QMessageBox.warning]", title, "|", str(text).replace("\n", " / "))
    return QMessageBox.Ok


def _fake_info(parent, title, text, *a, **k):
    print("[QMessageBox.information]", title, "|", str(text).replace("\n", " / "))
    return QMessageBox.Ok


QMessageBox.warning = staticmethod(_fake_warning)
QMessageBox.information = staticmethod(_fake_info)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

app = QApplication.instance() or QApplication(sys.argv[:1])
theme.apply_theme(app)

s = config.load_settings()
s["comfy_url"] = "" if PORT == 8188 else mock.url
s["output_dir"] = str(TMP / "out")
config.save_settings(s)

win = MainWindow()
win.show()


def pump(sec: float):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def wait_until(cond, timeout: float):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def shot(name: str):
    print("shot:", name, win.size().width(), win.size().height())
    win.grab().save(str(SHOTS / name))


ok = wait_until(lambda: win._conn_ok, 12)
print("connected:", ok, "|", win.lbl_conn.text())
wait_until(lambda: bool(win.choices.get("checkpoints")), 8)
pump(0.4)
print("choices:", {k: len(v) for k, v in win.choices.items()})
print("template label:", win.lbl_template.text(), "| problems:", win.template_problems)
print("start enabled (0 cards):", win.btn_start.isEnabled(), "|", win.btn_start.toolTip())
shot("01_empty.png")

# 填提示词
win.input_edit.setPlainText("a cat sitting on a windowsill, sunlit, best quality\n一只淋雨的狗 失败测试\n一只戴着帽子的可爱猫咪，水彩画")
win.spin_perline.setValue(2)
win.neg_global.setPlainText("lowres, watermark, text")
pump(0.2)
win._add_from_input()
pump(0.5)
print("cards:", len(win.cards), "| label:", win.lbl_cards_count.text(), "| start enabled:", win.btn_start.isEnabled(), "|", win.btn_start.toolTip())
print("card widgets:", len(win.card_widgets))
shot("02_cards.png")

# 开始生成
win._on_start()
pump(0.3)
print("running:", win._running, "| btn_stop visible:", win.btn_stop.isVisible())
shot("03_running.png")
done = wait_until(lambda: not win._running, 40)
pump(0.6)
print("batch finished:", done, "| outputs:", len(win.outputs))
for c in win.cards:
    print("  card:", c.no if hasattr(c, "no") else "", c.prompt[:24], "|", c.status, "|", c.message[:60] if c.message else "", "| outputs", len(c.outputs), "| seeds", c.seeds_used, "| status_en", c.prompt_en[:40] if c.prompt_en else "")
print("summary:", win.lbl_summary.text())
shot("04_done.png")

# 导航 + A/B 对比
win._step_output(-1)
pump(0.3)
shot("05_nav.png")
win.ab_check.setChecked(True)
pump(0.4)
print("ab combos:", win.cmb_a.count(), win.cmb_b.count(), "| a,b:", win.ab_a, win.ab_b)
shot("06_ab.png")
win.ab_check.setChecked(False)
pump(0.2)

# 设置对话框（不 exec，直接渲染）
dlg = dialogs.SettingsDialog(win.settings, win.choices, win, start_tab=0)
dlg.show()
pump(0.5)
dlg.grab().save(str(SHOTS / "07_settings_conn.png"))
dlg.tabs.setCurrentIndex(1)
pump(0.3)
dlg.grab().save(str(SHOTS / "08_settings_translate.png"))
dlg.tabs.setCurrentIndex(2)
pump(0.3)
dlg.grab().save(str(SHOTS / "09_settings_builtin.png"))
dlg.close()
pump(0.2)

# 工作流结构查看
from framedeck.ui.main_window import _summary_text  # noqa: E402
vd_text = json.dumps(win.template, ensure_ascii=False, indent=2) + chr(10) + chr(10) + "——— 结构说明 ———" + chr(10) + _summary_text(win.template, win.template_info)
vd = dialogs.TextViewDialog("工作流结构 · 内置零 LoRA", vd_text, win)
vd.show()
pump(0.3)
vd.grab().save(str(SHOTS / "10_view.png"))
vd.close()

# 界面版（UI）工作流：连上之后要拿 /object_info 自动转成 API 再载入
# （回归：之前 _load_workflow_file 调 load_workflow_json_file 时漏传 object_info，
#   导致任何界面版工作流都报「需要先连上 ComfyUI 拿到节点定义」）
from tests.test_core import ui_workflow  # noqa: E402
ui_path = os.path.join(TMP, "ui_demo_workflow.json")
with open(ui_path, "w", encoding="utf-8") as f:
    json.dump(ui_workflow(), f, ensure_ascii=False)
ok_ui = win._load_workflow_file(str(ui_path))
pump(0.3)
print("UI workflow loaded:", ok_ui, "| label:", win.lbl_template.text(),
      "| nodes:", sorted((win.template or {}).keys()), "| problems:", win.template_problems)
print("  sample: steps=", (win.template or {}).get("5", {}).get("inputs", {}).get("steps"),
      "seed=", (win.template or {}).get("5", {}).get("inputs", {}).get("seed"),
      "positive_link=", (win.template or {}).get("5", {}).get("inputs", {}).get("positive"))
win._reset_builtin()
pump(0.2)
print("after reset builtin:", win.lbl_template.text(), "| nodes:", len(win.template or {}))

# 导入已有图片
outs = [e["path"] for e in win.outputs]
win._import_images(outs[:1])
pump(0.6)
print("after import cards:", len(win.cards), "| last mode:", win.cards[-1].mode, "| neg_mode:", win.cards[-1].neg_mode, "| prompt:", win.cards[-1].prompt[:40])
shot("11_import_card.png")

# ===================== 统一 AI 接口：设置页 / AI 写词 / AI 搭工作流 =====================
from tests.test_ai import MockAI, GOOD_PLAN  # noqa: E402
from framedeck import workflow as wf  # noqa: E402
from framedeck.ui.ai_dialogs import AIPromptDialog, AIWorkflowDialog  # noqa: E402

ai_api = MockAI().start()
print("mock AI:", ai_api.url)
win.settings["ai"] = {"preset": "deepseek", "base": ai_api.url, "key": "sk-demo-key", "model": "deepseek-chat", "temperature": 0.7}
win.settings["translate"].update({"free_mymemory": False, "free_google": False, "free_youdao": False})
win._apply_settings_to_ui()
print("AI tip:", win.btn_ai_prompt.toolTip().splitlines()[-1])

# 12 设置 → AI 接口（统一一套配置）
dlg_ai = dialogs.SettingsDialog(win.settings, win.choices, win, start_tab=1)
dlg_ai.show()
pump(0.4)
dlg_ai.grab().save(str(SHOTS / "12_settings_ai.png"))
dlg_ai.close()
pump(0.2)

# 13 AI 写词
ai_api.state.push("\n".join([
    "a cozy orange cat sleeping on a rainy neon-lit windowsill, reflections on wet glass, cinematic lighting, film grain",
    "a fluffy cat sitting on a neon-lit street corner at night, umbrella, glowing puddles, bokeh, photography",
    "close-up of a cat's face lit by pink and blue neon signs, rain droplets, moody atmosphere, 85mm lens",
    "watercolor painting of a cat watching the rain from a cafe window, warm lamp light, soft pastel colors",
]))
dlgp = AIPromptDialog(win.settings["ai"], win, count=4)
dlgp.show()
pump(0.2)
dlgp.ed_idea.setPlainText("雨夜霓虹街角的一只橘猫，倒影，电影感")
dlgp.ed_extra.setText("胶片感")
pump(0.1)
dlgp.btn_gen.click()
okp = wait_until(lambda: (not dlgp._busy) and "写好了" in dlgp.lab_status.text(), 15)
pump(0.2)
print("AI prompt dialog ok:", okp, "|", dlgp.lab_status.text())
dlgp.grab().save(str(SHOTS / "13_ai_prompts.png"))
dlgp._use()
pump(0.2)
print("AI prompts accepted:", len(dlgp.prompts), "| result code:", dlgp.result())

# 14 AI 搭工作流
ai_api.state.push("```json\n" + json.dumps(GOOD_PLAN, ensure_ascii=False, indent=2) + "\n```")
dlgw = AIWorkflowDialog(win.settings["ai"], win.choices, win._builtin_base(), win)
dlgw.show()
pump(0.2)
dlgw.ed_idea.setPlainText("雨夜霓虹街头的少女，电影感，加一点细节（细节 LoRA 强度 0.8），再 1.5 倍高清修复，竖构图")
pump(0.1)
dlgw.btn_gen.click()
okw = wait_until(lambda: (not dlgw._busy) and dlgw.api is not None, 15)
pump(0.2)
print("AI workflow dialog ok:", okw, "|", dlgw.lab_status.text(), "| title:", dlgw.title)
dlgw.grab().save(str(SHOTS / "14_ai_workflow.png"))
dlgw._apply()
pump(0.2)

# 15 主窗应用 AI 方案（与 _on_ai_workflow 里 accept 之后的逻辑一致）
if dlgw.api:
    info = wf.analyze(dlgw.api)
    probs = wf.validate_api(dlgw.api, win.object_info or {})
    win.template = dlgw.api
    win.template_info = info
    win.template_is_builtin = False
    win.template_path = ""
    win.template_label = "AI 搭建 · " + (dlgw.title or "自定义方案")
    win.template_problems = probs
    win._update_template_ui()
    win._schedule_save()
    pump(0.3)
    print("template label:", win.lbl_template.text(), "| problems:", probs)
    print("after AI apply -> running:", win._running, "| start enabled:", win.btn_start.isEnabled(), "| tip:", win.btn_start.toolTip(),
          "| view enabled:", win.btn_view_wf.isEnabled(), "| ai_wf enabled:", win.btn_ai_wf.isEnabled(), "| cards:", len(win.cards))
    shot("15_ai_template.png")

# 16 用 AI 搭出来的工作流（LoRA 链 + 高清修复）真跑一批
win._clear_cards()
pump(0.3)
win.input_edit.setPlainText(GOOD_PLAN["positive"])
win.spin_perline.setValue(2)
win.neg_global.setPlainText(GOOD_PLAN["negative"])
pump(0.2)
win._add_from_input()
pump(0.4)
print("AI-template cards:", len(win.cards), "| start enabled:", win.btn_start.isEnabled(), "|", win.btn_start.toolTip())
win._on_start()
done2 = wait_until(lambda: not win._running, 60)
pump(0.8)
print("AI-template batch finished:", done2, "| outputs:", len(win.outputs))
for c in win.cards:
    print("  card:", c.status, "|", (c.message or "")[:80], "| outputs", len(c.outputs), "| seeds", c.seeds_used)
print("summary:", win.lbl_summary.text())
shot("16_ai_done.png")

# 16b 英文 → 中文对照：译文只显示在卡片上，提交给 ComfyUI 的仍是英文原文
from framedeck.meta import read_image_meta  # noqa: E402
win._clear_cards()
pump(0.3)
win.settings["translate"].update({"use_translation": True, "api_translate": True})
ai_api.state.push("雨夜霓虹街道上，一个打着透明雨伞的女孩，电影感光影")
win.input_edit.setPlainText("a girl with a transparent umbrella on a rainy neon street")
win.spin_perline.setValue(1)
win.neg_global.setPlainText("lowres, watermark, text")
pump(0.2)
win._add_from_input()
pump(0.4)
win._on_start()
done3 = wait_until(lambda: not win._running, 60)
pump(0.8)
print("gloss batch finished:", done3, "| outputs:", len(win.outputs))
for c in win.cards:
    print("  card zh:", (c.prompt_zh or "")[:70], "| en:", (c.prompt_en or "")[:70], "| status:", c.status, c.error or "")
from framedeck.ui.card_widget import CardWidget  # noqa: E402
print("  zh_label visible:", [w.zh_label.isVisible() for w in win.findChildren(CardWidget)][:1])
if win.cards and win.cards[0].outputs:
    m = read_image_meta(win.cards[0].outputs[0])
    print("  submitted prompt:", (m.get("prompt") or "")[:100])
    print("  submitted negative:", (m.get("negative") or "")[:60])
shot("18_zh_gloss.png")

# 17 按本机自动分档：mock 报 RTX 4060 8 GB（旧版格式不带内存）→ 应自动选「标准档」
print("auto_tier:", win.settings.get("auto_tier"))
print("builtin after auto:", {k: win.settings["builtin"].get(k) for k in ("width", "height", "steps", "cfg")})
print("template label:", win.lbl_template.text())
print("template tooltip:", win.lbl_template.toolTip()[:160])

# 18 没有元数据的图：也要能放进任务台，并在卡片上标注「没提取到提示词」
from PIL import Image as _PILImage  # noqa: E402
plain = TMP / "plain_no_meta.png"
_PILImage.new("RGB", (96, 96), (36, 52, 84)).save(plain)
win._clear_cards()
pump(0.3)
win._import_images([str(plain)])
pump(0.5)
for c in win.cards:
    print("  no-meta card: mode", c.mode, "| prompt", repr(c.prompt), "| note", c.extract_note[:26], "| img", bool(c.input_image))
from framedeck.ui.card_widget import CardWidget as _CW  # noqa: E402
_w = win.findChildren(_CW)[-1]
print("  placeholder:", _w.prompt_edit.placeholderText())
print("  msg visible:", _w.msg.isVisible(), "|", _w.msg.text()[:56])
shot("21_no_meta_import.png")

# 19 进度页：生成中点「显示进度」，结果区切成进度页；采样步数来自 /ws（mock 会推送）
win.settings["translate"].update({"use_translation": False})
ai_api.state.push("一条清晨薄雾里的安静灯塔小路，广角")          # 让「失败测试」那张也走 AI 翻译
mock.state.gen_time = 0.55
win._clear_cards()
pump(0.3)
win.input_edit.setPlainText("a cat sitting on a windowsill, sunlit, best quality\n一只淋雨的狗 失败测试\na quiet lighthouse at dawn, soft fog, wide shot")
win.spin_perline.setValue(1)
win.neg_global.setPlainText("lowres, watermark, text")
pump(0.2)
win._add_from_input()
pump(0.3)
print("cards for progress:", len(win.cards), "| start enabled:", win.btn_start.isEnabled(), win.btn_start.toolTip())
win.btn_progress.setChecked(True)
pump(0.3)
print("view index:", win.view_stack.currentIndex(), "| title:", win.lbl_pg_head.text(), "| btn:", win.btn_progress.text())
print("before start:", win.lbl_pg_head.text(), "|", win.lbl_pg_pct.text(), "|", win.lbl_pg_counts.text())
shot("20_progress_idle.png")
win._on_start()
_captured = False
_end = time.time() + 8
while time.time() < _end and win._running:
    pump(0.05)
    if not _captured and win._ws_step and "采样" in win.lbl_pg_step.text():
        print("WS STEP:", win._ws_step, "|", win.lbl_pg_step.text()[:80], "| ws_state:", win._ws_state)
        print("  pct:", win.lbl_pg_pct.text(), "| counts:", win.lbl_pg_counts.text())
        shot("19_progress_running.png")
        _captured = True
done4 = wait_until(lambda: not win._running, 90)
pump(0.8)
print("progress captured step:", _captured, "| finished:", done4, "| title:", win.lbl_pg_head.text(), "| pct:", win.lbl_pg_pct.text())
print("counts:", win.lbl_pg_counts.text())
print("now:", win.lbl_pg_now.text())
print("list rows:", [win.pg_list.item(i).text() for i in range(win.pg_list.count())])
shot("19_progress_done.png")
win.btn_progress.setChecked(False)
pump(0.4)
print("back to result view:", win.view_stack.currentIndex(), "| btn:", win.btn_progress.text(), "| outputs:", len(win.outputs))
shot("22_back_to_result.png")
mock.state.gen_time = 0.12
ai_api.stop()

# 23 每张卡自定义尺寸：同一批里「跟随模板」和不同自定义分辨率混用
from framedeck.tasks import card_custom_size as _card_size  # noqa: E402
win._clear_cards()
pump(0.3)
win.input_edit.setPlainText("a fox under aurora, wide shot\n一条深夜的雨巷，霓虹")
win.spin_perline.setValue(1)
pump(0.2)
win._add_from_input()
pump(0.4)
_c0, _c1 = win.cards[0], win.cards[1]
_w0, _w1 = win.card_widgets[_c0.id], win.card_widgets[_c1.id]
print("size default:", _c0.size_mode, _w0.size_combo.currentText(), _w0.size_w.value(), _w0.size_h.value(),
      "| template size:", win._card_template_size())
_w0.size_combo.setCurrentIndex(1)
pump(0.2)
print("after choosing custom:", _c0.size_mode, _c0.width, _c0.height, "| spins:", _w0.size_w.value(), _w0.size_h.value(),
      "| spin enabled:", _w0.size_w.isEnabled(), _w0.size_h.isEnabled(), "| note:", _w0.size_note.text())
_w0.size_w.setValue(1024)
_w0.size_h.setValue(768)
pump(0.2)
_c1.size_mode = "custom"
_c1.width, _c1.height = 1536, 640
_w1.refresh()
pump(0.2)
print("card sizes:", [(_c.prompt[:10], _c.size_mode, _card_size(_c)) for _c in (_c0, _c1)])
print("card widget texts:", _w0.size_note.text(), "|", _w1.size_note.text())
shot("23_card_sizes.png")
win._on_start()
done5 = wait_until(lambda: not win._running, 90)
pump(0.8)
print("size batch finished:", done5, "| outputs:", len(win.outputs), "| statuses:", [_c.status for _c in (_c0, _c1)])
_lat = []
for _e in mock.state.history.values():
    _api = _e["prompt"][2]
    _ln = next(n["inputs"] for n in _api.values() if n.get("class_type") == "EmptyLatentImage")
    _texts = [n["inputs"].get("text", "") for n in _api.values() if n.get("class_type") == "CLIPTextEncode"]
    _lat.append((_ln["width"], _ln["height"], (_texts[0] if _texts else "")[:22]))
print("submitted latent sizes:", _lat)
shot("24_size_done.png")

# 关闭 → 保存草稿
win.close()
pump(0.3)
d = config.load_drafts()
print("drafts cards:", len(d.get("cards", [])), "| template:", type(d.get("template")).__name__)

mock.stop()
shutil.rmtree(TMP, ignore_errors=True)
print("SMOKE_OK")
