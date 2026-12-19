from __future__ import annotations

import ctypes
import time
import tkinter as tk
from ctypes import wintypes
from typing import Callable

from PIL import ImageGrab, ImageTk

DURATION = 0.28


def _frame_rect(win) -> tuple[int, int, int, int]:
    hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
    r = wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)):
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def crossfade(win, change: Callable[[], None], done: Callable[[], None]) -> None:
    try:
        x0, y0, x1, y1 = _frame_rect(win)
        photo = ImageTk.PhotoImage(ImageGrab.grab((x0, y0, x1, y1), all_screens=True))
        cover = tk.Toplevel(win)
        cover.withdraw()
        cover.overrideredirect(True)
        cover.attributes("-topmost", True)
        cover.geometry(f"{x1 - x0}x{y1 - y0}+{x0}+{y0}")
        tk.Label(cover, image=photo, bd=0, highlightthickness=0).pack()
        cover.photo = photo
        cover.attributes("-alpha", 1.0)
        cover.deiconify()
        cover.update()
    except (OSError, tk.TclError):
        change()
        done()
        return

    change()
    win.update()

    def step(start: float) -> None:
        t = min((time.perf_counter() - start) / DURATION, 1.0)
        if t < 1:
            cover.attributes("-alpha", 1 - t * t * (3 - 2 * t))
            win.after(8, step, start)
        else:
            cover.destroy()
            done()

    win.after(30, lambda: step(time.perf_counter()))
