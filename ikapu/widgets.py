from __future__ import annotations

import ctypes
import math
import tkinter as tk
from pathlib import Path
import tkinter.font

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFilter, ImageTk

SS = 4
FRAMES = 12
DURATION_MS = 200


def _mix(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _rgb(hex_color: str) -> tuple:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _ease(t: float) -> float:
    return t * t * (3 - 2 * t)


def _native_icon(win, icon: Path) -> None:
    if not win.winfo_exists():
        return
    win.iconbitmap(str(icon))
    try:
        u = ctypes.windll.user32
        hwnd = u.GetParent(win.winfo_id()) or win.winfo_id()
        for which, metric in ((1, 11), (0, 49)):
            n = u.GetSystemMetrics(metric)
            h = u.LoadImageW(None, str(icon), 1, n, n, 0x10)
            if h:
                u.SendMessageW(hwnd, 0x80, which, h)
    except Exception:
        pass


def set_icon(win) -> None:
    icon = Path(__file__).with_name("icon.ico")
    if icon.exists():
        _native_icon(win, icon)
        win.after(300, lambda: _native_icon(win, icon))


def paint_titlebar(win, mode: str) -> None:
    hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
    value = ctypes.c_int(mode.lower() == "dark")
    for attribute in (20, 19):
        if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), 4) == 0:
            break
    active = ctypes.windll.user32.GetForegroundWindow() == hwnd
    for state in (not active, active):
        ctypes.windll.user32.SendMessageW(hwnd, 0x86, int(state), 0)


class ChildWindow(ctk.CTkToplevel):
    def __init__(self, master) -> None:
        super().__init__(master)
        self.withdraw()
        self.transient(master)
        self.after_idle(self._reveal)

    def _reveal(self) -> None:
        self.update_idletasks()
        paint_titlebar(self, ctk.get_appearance_mode())
        self.deiconify()

    def _windows_set_titlebar_color(self, color_mode: str) -> None:
        paint_titlebar(self, color_mode)


class IOSSwitch(tk.Canvas):
    W, H = 51, 31

    def __init__(self, master, variable: tk.BooleanVar, command=None,
                 bg=("#FFFFFF", "#1C1C1E"), on=("#34C759", "#30D158"), off=("#DCDCE1", "#39393D")):
        self.scale = ctk.ScalingTracker.get_widget_scaling(master)
        self.w, self.h = round(self.W * self.scale), round(self.H * self.scale)
        self.colors = {"bg": bg, "on": on, "off": off}
        super().__init__(master, width=self.w, height=self.h, highlightthickness=0, bd=0,
                         bg=self._c("bg"), cursor="hand2")
        self.var = variable
        self.command = command
        self.enabled = True
        self.pos = 1.0 if variable.get() else 0.0
        self._anim = None
        self._cache: dict = {}
        self._img = self.create_image(0, 0, anchor="nw")
        self.bind("<Button-1>", self._toggle)
        self._draw()
        ctk.AppearanceModeTracker.add(lambda _mode: self._draw() if self.winfo_exists() else None, self)

    def _c(self, key: str) -> str:
        light, dark = self.colors[key]
        return dark if ctk.get_appearance_mode() == "Dark" else light

    def configure(self, cnf=None, **kw):
        if "state" in kw:
            self.enabled = kw.pop("state") != "disabled"
            self.configure(cursor="hand2" if self.enabled else "arrow")
            self._draw()
        if cnf or kw:
            return super().configure(cnf, **kw)

    config = configure

    def _toggle(self, _event=None) -> None:
        if not self.enabled:
            return
        self.var.set(not self.var.get())
        self._animate(1.0 if self.var.get() else 0.0)
        if self.command:
            self.command()

    def refresh(self) -> None:
        target = 1.0 if self.var.get() else 0.0
        if self.pos != target:
            self._animate(target)

    def _animate(self, target: float) -> None:
        if self._anim:
            self.after_cancel(self._anim)
        start = self.pos
        step_ms = DURATION_MS // FRAMES

        def tick(i: int = 1) -> None:
            self.pos = start + (target - start) * _ease(i / FRAMES)
            self._draw()
            self._anim = self.after(step_ms, tick, i + 1) if i < FRAMES else None

        tick()

    def _draw(self) -> None:
        key = (round(self.pos, 3), self.enabled, ctk.get_appearance_mode())
        if key not in self._cache:
            if len(self._cache) > 200:
                self._cache.clear()
            self._cache[key] = ImageTk.PhotoImage(self._render(self.pos))
        self.config(bg=self._c("bg"))
        self.itemconfigure(self._img, image=self._cache[key])

    def _render(self, pos: float) -> Image.Image:
        w, h = self.w * SS, self.h * SS
        pad = round(2 * self.scale * SS)
        d = h - 2 * pad
        track = _mix(_rgb(self._c("off")), _rgb(self._c("on")), _ease(pos))

        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle((0, 0, w - 1, h - 1), radius=h // 2, fill=track + (255,))

        x = pad + (w - 2 * pad - d) * pos
        shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        off_y = round(1.5 * self.scale * SS)
        ImageDraw.Draw(shadow).ellipse((x, pad + off_y, x + d, pad + d + off_y), fill=(0, 0, 0, 70))
        shadow = shadow.filter(ImageFilter.GaussianBlur(2 * self.scale * SS))
        img = Image.alpha_composite(img, shadow)
        ImageDraw.Draw(img).ellipse((x, pad, x + d, pad + d), fill=(255, 255, 255, 255))

        if not self.enabled:
            img.putalpha(img.getchannel("A").point(lambda a: a * 45 // 100))
        return img.resize((self.w, self.h), Image.LANCZOS)


class IOSSegmented(tk.Canvas):
    H = 32

    def __init__(self, master, values: list[str], command=None, family: str = "Segoe UI",
                 bg=("#F2F2F7", "#000000"), track=("#E3E3E8", "#1C1C1E"), pill=("#FFFFFF", "#636366"),
                 text=("#000000", "#FFFFFF")):
        self.scale = ctk.ScalingTracker.get_widget_scaling(master)
        self.values = values
        self.command = command
        self.colors = {"bg": bg, "track": track, "pill": pill, "text": text}
        self.f_norm = (family, -round(13 * self.scale))
        self.f_bold = (family, -round(13 * self.scale), "bold")

        probe = tk.font.Font(font=self.f_bold)
        self.seg_w = max(probe.measure(v) for v in values) + round(28 * self.scale)
        self.pad = round(2 * self.scale)
        self.margin = round(4 * self.scale)
        self.w = self.seg_w * len(values) + 2 * self.pad
        self.h = round(self.H * self.scale)
        super().__init__(master, width=self.w, height=self.h, highlightthickness=0, bd=0,
                         bg=self._c("bg"), cursor="hand2")

        self.index = 0
        self.pos = 0.0
        self._anim = None
        self._mode = None
        self._track_item = self.create_image(0, 0, anchor="nw")
        self._pill_item = self.create_image(0, 0, anchor="nw")
        self._texts = [self.create_text(self.pad + self.seg_w * (i + 0.5), self.h / 2, text=v,
                                        fill=self._c("text"), font=self.f_norm)
                       for i, v in enumerate(values)]
        self.bind("<Button-1>", self._click)
        self._draw()

    def _c(self, key: str) -> str:
        light, dark = self.colors[key]
        return dark if ctk.get_appearance_mode() == "Dark" else light

    def get(self) -> str:
        return self.values[self.index]

    def set(self, value: str) -> None:
        self.index = self.values.index(value)
        self.pos = float(self.index)
        self._draw()

    def _click(self, e) -> None:
        i = min(len(self.values) - 1, max(0, int((e.x - self.pad) // self.seg_w)))
        if i == self.index:
            return
        self.index = i
        self._animate(float(i))
        if self.command:
            self.command(self.values[i])

    def _animate(self, target: float) -> None:
        if self._anim:
            self.after_cancel(self._anim)
        start = self.pos
        frames = 14
        step = 240 // frames

        def tick(n: int = 1) -> None:
            t = n / frames
            self.pos = start + (target - start) * (1 - (1 - t) ** 3)
            self._draw()
            self._anim = self.after(step, tick, n + 1) if n < frames else None

        tick()

    def _draw(self) -> None:
        mode = ctk.get_appearance_mode()
        if mode != self._mode:
            self._mode = mode
            self._track_img = ImageTk.PhotoImage(self._render_track())
            self._pill_img = ImageTk.PhotoImage(self._render_pill())
            self.config(bg=self._c("bg"))
            self.itemconfigure(self._track_item, image=self._track_img)
            self.itemconfigure(self._pill_item, image=self._pill_img)
        self.coords(self._pill_item, self.pad + self.pos * self.seg_w - self.margin, 0)
        nearest = round(self.pos)
        for i, t in enumerate(self._texts):
            self.itemconfigure(t, font=self.f_bold if i == nearest else self.f_norm, fill=self._c("text"))

    def _radius(self) -> int:
        return round(9 * self.scale * SS)

    def _render_track(self) -> Image.Image:
        w, h = self.w * SS, self.h * SS
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle((0, 0, w - 1, h - 1), radius=self._radius(),
                                              fill=_rgb(self._c("track")) + (255,))
        return img.resize((self.w, self.h), Image.LANCZOS)

    def _render_pill(self) -> Image.Image:
        m, pad = self.margin * SS, self.pad * SS
        w, h = (self.seg_w + 2 * self.margin) * SS, self.h * SS
        box = (m, pad, w - m, h - pad)
        r = self._radius() - pad
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        oy = round(1 * self.scale * SS)
        ImageDraw.Draw(img).rounded_rectangle((box[0], box[1] + oy, box[2], box[3] + oy), radius=r,
                                              fill=(0, 0, 0, 45))
        img = img.filter(ImageFilter.GaussianBlur(2 * self.scale * SS))
        ImageDraw.Draw(img).rounded_rectangle(box, radius=r, fill=_rgb(self._c("pill")) + (255,))
        return img.resize((self.seg_w + 2 * self.margin, self.h), Image.LANCZOS)


def theme_icon(light: str, dark: str) -> ctk.CTkImage:
    n = 160
    moon = Image.new("RGBA", (n, n), light)
    mask = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(mask)
    d.ellipse((18, 18, 142, 142), fill=255)
    d.ellipse((62, 2, 170, 110), fill=0)
    moon.putalpha(mask)

    sun = Image.new("RGBA", (n, n), dark)
    mask = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(mask)
    d.ellipse((48, 48, 112, 112), fill=255)
    for i in range(8):
        dx, dy = math.cos(i * math.pi / 4), math.sin(i * math.pi / 4)
        x0, y0, x1, y1 = 80 + 48 * dx, 80 + 48 * dy, 80 + 68 * dx, 80 + 68 * dy
        d.line((x0, y0, x1, y1), fill=255, width=12)
        for x, y in ((x0, y0), (x1, y1)):
            d.ellipse((x - 6, y - 6, x + 6, y + 6), fill=255)
    sun.putalpha(mask)
    return ctk.CTkImage(moon, sun, size=(20, 20))


class ChevronButton(tk.Canvas):
    W, H = 44, 72

    def __init__(self, master, direction: str, command, bg: str = "#0B0B0C",
                 color: str = "#8D8D93", hover: str = "#FFFFFF", disabled: str = "#2C2C2E"):
        self.scale = ctk.ScalingTracker.get_widget_scaling(master)
        self.w, self.h = round(self.W * self.scale), round(self.H * self.scale)
        super().__init__(master, width=self.w, height=self.h, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        self.enabled = True
        self.imgs = {k: ImageTk.PhotoImage(self._render(direction, c))
                     for k, c in (("normal", color), ("hover", hover), ("disabled", disabled))}
        self.item = self.create_image(0, 0, anchor="nw", image=self.imgs["normal"])
        self.bind("<Enter>", lambda e: self._set("hover"))
        self.bind("<Leave>", lambda e: self._set("normal"))
        self.bind("<Button-1>", lambda e: self.enabled and self.command())

    def _set(self, state: str) -> None:
        if self.enabled:
            self.itemconfigure(self.item, image=self.imgs[state])

    def set_enabled(self, on: bool) -> None:
        self.enabled = on
        self.configure(cursor="hand2" if on else "arrow")
        self.itemconfigure(self.item, image=self.imgs["normal" if on else "disabled"])

    def _render(self, direction: str, color: str) -> Image.Image:
        w, h = self.w * SS, self.h * SS
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        half_h = round(14 * self.scale * SS)
        depth = round(8 * self.scale * SS)
        cx, cy = w / 2, h / 2
        if direction == "left":
            pts = [(cx + depth / 2, cy - half_h), (cx - depth / 2, cy), (cx + depth / 2, cy + half_h)]
        else:
            pts = [(cx - depth / 2, cy - half_h), (cx + depth / 2, cy), (cx - depth / 2, cy + half_h)]
        width = round(3 * self.scale * SS)
        d = ImageDraw.Draw(img)
        d.line(pts, fill=color, width=width, joint="curve")
        r = width / 2
        for x, y in (pts[0], pts[2]):
            d.ellipse((x - r, y - r, x + r, y + r), fill=color)
        return img.resize((self.w, self.h), Image.LANCZOS)
