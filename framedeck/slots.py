"""多窗口槽位：每个 FrameDeck 窗口（独立进程）占一个槽位。

- 槽位 1 = 主窗口：settings.json / drafts.json
- 槽位 n（2..MAX_SLOTS）= 副窗口：settings_n.json / drafts_n.json（第一次打开时只沿用主窗口的 settings；草稿不复制，是空任务台）
- 占用靠 FrameDeck_Data 里的 slot_<n>.lock（QLockFile）：进程活着锁就在，窗口关掉 / 进程崩溃后
  系统会自动把它当过期锁清掉，下次还能接着用这个槽位。
"""
from __future__ import annotations

from . import config

MIN_SLOT = 1
MAX_SLOT = config.MAX_SLOTS


def lock_path(slot: int) -> str:
    return str(config.app_data_dir() / f"slot_{int(slot)}.lock")


def try_acquire(slot: int):
    """尝试占用槽位。成功返回 QLockFile 对象（要一直拿着，窗口关掉再释放），失败返回 None。"""
    n = int(slot)
    if n < MIN_SLOT or n > MAX_SLOT:
        return None
    try:
        from PySide6.QtCore import QLockFile

        lf = QLockFile(lock_path(n))
        if lf.tryLock(0):
            return lf
    except Exception:
        return None
    return None


def slot_in_use(slot: int) -> bool:
    lf = try_acquire(slot)
    if lf is None:
        return True
    lf.unlock()
    return False


def find_free_slot(start: int = 2) -> int | None:
    """找一个空闲的副窗口槽位（只试 >= start 的 2..MAX_SLOT），没有就返回 None。"""
    for n in range(max(2, int(start)), MAX_SLOT + 1):
        lf = try_acquire(n)
        if lf is not None:
            lf.unlock()
            return n
    return None


def acquire_for_window(requested: int = 0):
    """为当前进程拿一个槽位。

    requested=0（没带 --slot）：优先 1；主窗口已被占就自动顺延成副窗口 2、3…
    requested>=1：先试它；被占了就往后找副窗口槽位，最后再试主窗口。
    返回 (slot, QLockFile)；全被占时返回 (None, None)。
    """
    order: list[int] = []
    if requested and requested >= 1 and requested <= MAX_SLOT:
        order.append(int(requested))
    if (requested or 0) >= 2:
        order += [n for n in range(2, MAX_SLOT + 1) if n not in order]
        order += [1]
    else:
        order += [n for n in range(1, MAX_SLOT + 1) if n not in order]
    for n in order:
        lf = try_acquire(n)
        if lf is not None:
            return n, lf
    return None, None
