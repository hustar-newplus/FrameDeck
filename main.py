"""画格 FrameDeck · 出图任务台 —— 程序入口。

用法：
    python main.py            # 在 comfyui/ 目录下运行
    python -m framedeck.main  # 或者当包运行
    FrameDeck.exe             # 打包后双击
    FrameDeck.exe --slot 2    # 副窗口 2：独立任务台 / 模板 / 草稿，可以同时排队另一批工作流
    python main.py --version  # 只打印版本号
    python main.py --selftest # 无界面自检（起一个假 ComfyUI，把主流程走一遍）
"""
from __future__ import annotations

import sys
from pathlib import Path


def _bootstrap() -> None:
    """允许直接 `python main.py`：把 comfyui 目录放进 sys.path。"""
    here = Path(__file__).resolve().parent
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))


def _asset_path(name: str) -> str:
    """随包资源（图标等）的路径：打包后从 PyInstaller 的解包目录取，源码运行时从本项目目录取。"""
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) if base else Path(__file__).resolve().parent
    return str(root / "assets" / name)


def _apply_app_icon(app) -> None:
    """给 Qt 应用装上图标：窗口标题栏、任务栏、消息框、对话框都会用它（不只是 exe 文件的图标）。"""
    from PySide6.QtGui import QIcon

    path = _asset_path("framedeck.ico")
    if Path(path).is_file():
        icon = QIcon(path)
        app.setWindowIcon(icon)


def _selftest() -> int:
    """无界面自检：起一个进程内 MockComfy，走一遍 探测→模板→添加卡片→出图→读元数据。

    离屏运行，不弹任何窗口；返回 0 表示全部通过。
    """
    import os
    import tempfile
    import time

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["FRAMEDECK_DATA_DIR"] = tempfile.mkdtemp(prefix="framedeck_selftest_")

    from tests.mock_comfy import MockComfy

    from framedeck import __version__, meta
    from framedeck.ui import theme
    from framedeck.ui.main_window import MainWindow
    from PySide6.QtWidgets import QApplication, QMessageBox

    # 离屏下模态框会永远等下去：自检时把它们换成只记录
    def _warn(parent, title, text, *a, **k):
        print("[warn]", title, "|", str(text).replace("\n", " / "), flush=True)
        return QMessageBox.Ok

    QMessageBox.warning = staticmethod(_warn)
    QMessageBox.information = staticmethod(_warn)
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

    mock = MockComfy(port=0, gen_time=0.05).start()
    app = QApplication.instance() or QApplication(["FrameDeck", "-platform", "offscreen"])
    _apply_app_icon(app)
    theme.apply_theme(app)
    win = MainWindow()
    win.show()
    win.settings["comfy_url"] = mock.url
    win.settings["translate"]["use_translation"] = False
    win._apply_settings_to_ui()
    win._wake.set()

    checks: dict[str, bool] = {}
    end = time.time() + 15
    while time.time() < end and not (win._conn_ok and win.template and win.choices.get("checkpoints")):
        app.processEvents()
        time.sleep(0.02)
    checks["connect"] = bool(win._conn_ok and win.client_url == mock.url)
    checks["template"] = bool(win.template and not win.template_problems)
    checks["choices"] = bool(win.choices.get("checkpoints"))

    os.environ["FRAMEDECK_DATA_DIR"] = tempfile.mkdtemp(prefix="framedeck_selftest_out_")
    win.settings["output_dir"] = os.path.join(os.environ["FRAMEDECK_DATA_DIR"], "out")
    win.input_edit.setPlainText("a cat sitting on a windowsill, sunlit, best quality")
    win.spin_perline.setValue(2)
    win.neg_global.setPlainText("lowres, watermark")
    win._add_from_input()
    app.processEvents()
    win._on_start()
    end = time.time() + 30
    while time.time() < end and win._running:
        app.processEvents()
        time.sleep(0.02)
    checks["batch_two_outputs"] = (len(win.outputs) == 2)
    checks["saved_to_disk"] = bool(win.outputs) and all(os.path.isfile(e["path"]) for e in win.outputs)
    if win.outputs:
        m = meta.read_image_meta(win.outputs[0]["path"])
        checks["meta_prompt"] = bool(m.get("ok") and "cat" in (m.get("prompt") or "").lower())
        checks["meta_negative"] = bool("lowres" in (m.get("negative") or "").lower())
    else:
        checks["meta_prompt"] = False
        checks["meta_negative"] = False
    checks["ab_view"] = win.cmb_a.count() == 2 and win.cmb_b.count() == 2

    win.close()
    app.processEvents()
    mock.stop()
    ok = all(checks.values())
    print(f"FrameDeck {__version__} selftest {'OK' if ok else 'FAILED'}: {checks}", flush=True)
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    _bootstrap()
    args = list(sys.argv if argv is None else argv)
    if "--version" in args:
        from framedeck import __version__

        print(f"FrameDeck {__version__}", flush=True)
        return 0
    if "--selftest" in args:
        return _selftest()

    from PySide6.QtWidgets import QApplication

    from framedeck.ui.main_window import MainWindow
    from framedeck.ui.theme import apply_theme

    app = QApplication.instance() or QApplication(args)
    app.setApplicationName("FrameDeck")
    app.setOrganizationName("FrameDeck")
    # 注意：不要设 setApplicationDisplayName —— Windows 上 Qt 会把它再拼到每个窗口标题后面，
    # 变成「…· 出图任务台 · 画格 FrameDeck · 出图任务台」这种重复。窗口标题各自由 MainWindow 设置。
    _apply_app_icon(app)
    apply_theme(app)

    # ---- 多窗口槽位：主窗口用 settings.json / drafts.json；副窗口用 settings_N.json / drafts_N.json
    from framedeck import config, slots

    requested = 0
    if "--slot" in args:
        try:
            requested = int(args[args.index("--slot") + 1])
        except Exception:
            requested = 0
    slot, slot_lock = slots.acquire_for_window(requested)
    if slot is None or slot_lock is None:
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.warning(
            None, "窗口已经开满了",
            f"最多同时开 {slots.MAX_SLOT} 个画格 FrameDeck 窗口（1 个主窗口 + {slots.MAX_SLOT - 1} 个副窗口）。\n先关掉一个再开。",
        )
        return 0
    config.ensure_slot_files(slot)
    config.set_slot(slot)
    try:
        win = MainWindow()
    except OSError as exc:
        # 绿色版：设置 / 草稿 / 默认出图都在 exe 旁边的 FrameDeck_Data 里。那个位置写不进去时给个明白话。
        from PySide6.QtWidgets import QMessageBox

        from framedeck import config

        QMessageBox.critical(
            None, "程序目录写不进去",
            "画格 FrameDeck 会在程序（exe）所在目录下建一个 FrameDeck_Data 文件夹，用来保存设置、草稿和默认出图。\n\n"
            f"现在这个位置写不进去：\n{config.program_dir() / config.DATA_DIR_NAME}\n\n"
            f"系统提示：{exc}\n\n"
            "请把 FrameDeck.exe 放到你有写入权限的文件夹（比如桌面，或 D 盘自己建的目录）后再运行。",
        )
        return 1
    win._slot_lock = slot_lock          # 窗口活着就一直拿着槽位锁；窗口关掉 / 进程退出自动释放
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
