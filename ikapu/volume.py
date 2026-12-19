from __future__ import annotations

import ctypes
import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

from .widgets import SS

WHITE, DIM, TRACK, PILL = "#FFFFFF", "#AEAEB2", "#5A5A5E", "#242426"


def set_system_volume(level: float) -> None:
    v = round(max(0.0, min(1.0, level)) ** 2 * 0xFFFF)
    ctypes.windll.winmm.waveOutSetVolume(None, ctypes.c_uint32(v << 16 | v))


class VolumeControl:
    level = 1.0
    last = 1.0
    ICON, BAR_W, BAR_H = 24, 28, 122

    def __init__(self, master, parent, bg: str, scale: float) -> None:
        self.master, self.sc, self.bg = master, scale, bg
        self.hover = self.dragging = False
        self._hide_job = None
        self._images: dict = {}
        n = round(self.ICON * scale)
        self.button = tk.Canvas(parent, width=n, height=n, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.button_img = self.button.create_image(0, 0, anchor="nw")
        self.w, self.h = round(self.BAR_W * scale), round(self.BAR_H * scale)
        self.slider = tk.Canvas(master, width=self.w, height=self.h, bg=PILL, highlightthickness=0, bd=0, cursor="hand2")
        self.slider_img = self.slider.create_image(0, 0, anchor="nw")
        self.slider.bind("<Configure>", self._round)
        self.button.bind("<Button-1>", lambda e: self.toggle())
        self.slider.bind("<Button-1>", self._drag)
        self.slider.bind("<B1-Motion>", self._drag)
        self.slider.bind("<ButtonRelease-1>", self._release)
        for w in (self.button, self.slider):
            w.bind("<Enter>", self._enter)
            w.bind("<Leave>", self._leave)
        self.apply()

    def _round(self, _e=None) -> None:
        region = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, self.w + 1, self.h + 1, self.w, self.w)
        ctypes.windll.user32.SetWindowRgn(self.slider.winfo_id(), region, True)

    def apply(self) -> None:
        set_system_volume(self.level)
        self._draw()

    def set(self, level: float) -> None:
        VolumeControl.level = max(0.0, min(1.0, level))
        if self.level > 0:
            VolumeControl.last = self.level
        self.apply()

    def toggle(self) -> None:
        self.set(0.0 if self.level > 0 else self.last)

    def hide(self) -> None:
        self._hide_job = None
        self.dragging = False
        self.slider.place_forget()

    def _enter(self, _e=None) -> None:
        if self._hide_job:
            self.master.after_cancel(self._hide_job)
            self._hide_job = None
        self.hover = True
        if not self.slider.winfo_ismapped():
            x = self.button.winfo_rootx() - self.master.winfo_rootx() + self.button.winfo_width() // 2
            y = self.button.winfo_rooty() - self.master.winfo_rooty()
            self.slider.place(x=x, y=y - round(4 * self.sc), anchor="s")
            tk.Misc.tkraise(self.slider)
        self._draw()

    def _leave(self, _e=None) -> None:
        self.hover = False
        self._draw()
        if not self.dragging and not self._hide_job:
            self._hide_job = self.master.after(300, self.hide)

    def _drag(self, e) -> None:
        self.dragging = True
        m = 14 * self.sc
        self.set(1 - (e.y - m) / (self.h - 2 * m))

    def _release(self, _e) -> None:
        self.dragging = False
        if not self.hover:
            self._leave()

    def _draw(self) -> None:
        state = 0 if self.level <= 0 else 1 if self.level <= 0.5 else 2
        key = (state, self.hover)
        if key not in self._images:
            self._images[key] = self._icon(*key)
        self.button.itemconfigure(self.button_img, image=self._images[key])
        self._bar = self._bar_image()
        self.slider.itemconfigure(self.slider_img, image=self._bar)

    def _icon(self, state: int, hover: bool) -> ImageTk.PhotoImage:
        n = round(self.ICON * self.sc)
        s = n * SS / 24
        img = Image.new("RGBA", (n * SS, n * SS), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        color = DIM if hover else WHITE
        d.rounded_rectangle((2 * s, 8.5 * s, 8 * s, 15.5 * s), radius=s, fill=color)
        d.polygon([(6 * s, 9 * s), (12 * s, 4 * s), (12 * s, 20 * s), (6 * s, 15 * s)], fill=color)
        for i in range(state):
            r = (4 + 3.6 * i) * s
            d.arc((12.2 * s - r, 12 * s - r, 12.2 * s + r, 12 * s + r), -42, 42, fill=color, width=round(1.7 * s))
        if not state:
            d.line((4 * s, 2.5 * s, 21 * s, 21.5 * s), fill=self.bg, width=round(4.6 * s))
            d.line((4 * s, 2.5 * s, 21 * s, 21.5 * s), fill=color, width=round(1.8 * s))
        return ImageTk.PhotoImage(img.resize((n, n), Image.LANCZOS))

    def _bar_image(self) -> ImageTk.PhotoImage:
        s = self.sc * SS
        w, h = self.w * SS, self.h * SS
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        cx, m, t, r = w / 2, 14 * s, 2.2 * s, 7 * s
        y = m + (h - 2 * m) * (1 - self.level)
        d.rounded_rectangle((cx - t, m, cx + t, h - m), radius=t, fill=TRACK)
        d.rounded_rectangle((cx - t, min(y, h - m - 2 * t), cx + t, h - m), radius=t, fill=WHITE if self.level else TRACK)
        d.ellipse((cx - r, y - r, cx + r, y + r), fill=WHITE)
        return ImageTk.PhotoImage(img.resize((self.w, self.h), Image.LANCZOS))
