from __future__ import annotations

import time
import tkinter as tk
from typing import Callable

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageGrab, ImageTk

from .theme import BLUE, LABEL, SECONDARY, pick
from .widgets import SS, _ease

Button = tuple[str, bool, Callable[[], None]]


class Alert(tk.Canvas):
    W, TEXT_H, LINK_H, ROW = 300, 106, 26, 46

    def __init__(self, win, family: str) -> None:
        self.win, self.family = win, family
        self.sc = ctk.ScalingTracker.get_widget_scaling(win)
        self.dark = ctk.get_appearance_mode() == "Dark"
        win.update_idletasks()
        try:
            shot = ImageGrab.grab(window=win.winfo_id()).convert("RGB")
        except Exception:
            shot = Image.new("RGB", (win.winfo_width(), win.winfo_height()), "#000000" if self.dark else "#F2F2F7")
        self.back = Image.blend(shot, Image.new("RGB", shot.size, "#000000"), 0.5 if self.dark else 0.28)
        self.shot = shot
        super().__init__(win, highlightthickness=0, bd=0, bg="#000000" if self.dark else "#AEAEB2")
        self.item = self.create_image(0, 0, anchor="nw")
        self.hover: int | None = None
        self.buttons: list[Button] = []
        self.title = self.text = ""
        self.link: tuple[str, str, Callable[[], None]] | None = None
        self.progress: float | None = None
        self.alpha = 0.0
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self.bind("<ButtonRelease-1>", self._on_click)
        self.bind("<MouseWheel>", lambda e: "break")
        self.focus_set()

    def show(self, title: str, text: str, buttons: list[Button], progress: float | None = None,
             link: tuple[str, str, Callable[[], None]] | None = None) -> None:
        self.title, self.text, self.buttons, self.progress, self.link = title, text, buttons, progress, link
        self.hover = None
        self._draw()
        if self.alpha == 0.0:
            self._fade(time.perf_counter())

    def set_progress(self, value: float) -> None:
        self.progress = value
        self._draw()

    def _fade(self, start: float) -> None:
        if not self.winfo_exists():
            return
        t = min((time.perf_counter() - start) / 0.15, 1.0)
        self.alpha = _ease(max(t, 0.05))
        self._draw()
        if t < 1:
            self.after(10, self._fade, start)

    def _box(self) -> tuple[int, int, int, int]:
        w, h = round(self.W * self.sc), round((self.TEXT_H + (self.LINK_H if self.link else 0) + self.ROW) * self.sc)
        x, y = (self.winfo_width() - w) // 2, (self.winfo_height() - h) // 2
        return x, y, x + w, y + h

    def _hit(self, e) -> int | None:
        x0, y0, x1, y1 = self._box()
        if not (self.buttons and x0 <= e.x < x1 and y1 - self.ROW * self.sc <= e.y < y1):
            return None
        return min(int((e.x - x0) * len(self.buttons) / (x1 - x0)), len(self.buttons) - 1)

    def _on_link(self, e) -> bool:
        box = self.bbox("link")
        return bool(box) and box[0] <= e.x <= box[2] and box[1] <= e.y <= box[3]

    def _on_motion(self, e) -> None:
        self._set_hover(self._hit(e))
        if self.hover is None:
            self.configure(cursor="hand2" if self._on_link(e) else "")

    def _set_hover(self, i: int | None) -> None:
        if i != self.hover:
            self.hover = i
            self.configure(cursor="hand2" if i is not None else "")
            self._draw()

    def _on_click(self, e) -> None:
        i = self._hit(e)
        if i is not None:
            self.buttons[i][2]()
        elif self.link and self._on_link(e):
            self.link[2]()

    def _draw(self) -> None:
        size = (max(self.winfo_width(), 1), max(self.winfo_height(), 1))
        img = Image.new("RGB", size, self["bg"])
        img.paste(self.back)
        x0, y0, x1, y1 = self._box()
        w, h, u = x1 - x0, y1 - y0, self.sc * SS
        card = Image.new("RGB", (w * SS, h * SS), "#2C2C2E" if self.dark else "#FFFFFF")
        d = ImageDraw.Draw(card)
        line = "#48484A" if self.dark else "#D1D1D6"
        top = h * SS - round(self.ROW * u)
        n = max(len(self.buttons), 1)
        if self.hover is not None:
            d.rectangle((self.hover * w * SS / n, top, (self.hover + 1) * w * SS / n, h * SS),
                        fill="#3A3A3C" if self.dark else "#EDEDF0")
        d.rectangle((0, top, w * SS, top + SS - 1), fill=line)
        for i in range(1, n):
            d.rectangle((i * w * SS // n, top, i * w * SS // n + SS - 1, h * SS), fill=line)
        if self.progress is not None:
            bx0, bx1, by, r = 24 * u, w * SS - 24 * u, 78 * u, 3 * u
            d.rounded_rectangle((bx0, by - r, bx1, by + r), r, fill=line)
            end = bx0 + max(2 * r, (bx1 - bx0) * min(self.progress, 1))
            d.rounded_rectangle((bx0, by - r, end, by + r), r, fill=pick(BLUE))
        mask = Image.new("L", card.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), 14 * u, fill=255)
        img.paste(card.resize((w, h), Image.LANCZOS), (x0, y0), mask.resize((w, h), Image.LANCZOS))
        if self.alpha < 1:
            base = Image.new("RGB", size, self["bg"])
            base.paste(self.shot)
            img = Image.blend(base, img, self.alpha)
        self._photo = ImageTk.PhotoImage(img)
        self.itemconfigure(self.item, image=self._photo)

        self.delete("txt")
        if self.alpha < 0.6:
            return
        cx = (x0 + x1) / 2

        def font(px: int, bold: bool = False) -> tuple:
            return (self.family, -round(px * self.sc), "bold" if bold else "normal")
        self.create_text(cx, y0 + 34 * self.sc, text=self.title, font=font(16, True), fill=pick(LABEL), tags="txt")
        if self.text:
            self.create_text(cx, y0 + 68 * self.sc, text=self.text, font=font(13), fill=pick(SECONDARY),
                             justify="center", width=round((self.W - 32) * self.sc), tags="txt")
        if self.link:
            y = y0 + 106 * self.sc
            hint = self.create_text(0, y, text=self.link[0] + " ", font=font(13), fill=pick(SECONDARY), anchor="w", tags="txt")
            label = self.create_text(0, y, text=self.link[1], font=font(13), fill=pick(BLUE), anchor="w",
                                     tags=("txt", "link"))
            hw, lw = (b[2] - b[0] for b in (self.bbox(hint), self.bbox(label)))
            self.coords(hint, cx - (hw + lw) / 2, y)
            self.coords(label, cx - (hw + lw) / 2 + hw, y)
        for i, (label, bold, _) in enumerate(self.buttons):
            self.create_text(x0 + (i + 0.5) * w / n, y1 - self.ROW * self.sc / 2, text=label,
                             font=font(16, bold), fill=pick(BLUE), tags="txt")
