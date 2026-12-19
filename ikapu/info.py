from __future__ import annotations

import ctypes
import re
import struct
import tkinter as tk
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import customtkinter as ctk
from PIL import Image, ImageDraw

from . import convert
from .texts import format_date, t as tr

PANEL, CARD, LINE, SPLIT = "#1C1C1E", "#2C2C2E", "#3F3F42", "#5A5A5E"
WHITE, GRAY = "#FFFFFF", "#98989F"
FORMATS = {"HEIF": "HEIC", "JPEG": "JPEG", "MPO": "JPEG", "PNG": "PNG", "GIF": "GIF", "WEBP": "WebP",
           "TIFF": "TIFF", "DNG": "DNG"}
CODECS = {"hevc": "HEVC", "h264": "H.264", "prores": "ProRes", "mpeg4": "MPEG-4", "mjpeg": "MJPEG"}
LENS_RE = re.compile(rb"data\0\0\0\x01.{4}([ -~]+ f/[\d.]+)(?:.{0,24}?data\0\0\0\x01.{4}(\d{1,3})\0)?", re.S)


@dataclass
class MediaInfo:
    taken: datetime | None = None
    device: str = ""
    kind: str = ""
    lens: str = ""
    size: tuple[int, int] = (0, 0)
    video: bool = False
    hdr: str = ""
    details: list[str] = field(default_factory=list)


def _num(value) -> float | None:
    try:
        n = float(value)
        return n if n > 0 else None
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _clean(value) -> str:
    return str(value or "").replace("\0", "").strip()


def _parse_date(text: str) -> datetime | None:
    m = re.search(r"(\d{4})[:-](\d{2})[:-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})", text)
    try:
        return datetime(*map(int, m.groups())) if m else None
    except ValueError:
        return None


def _device(make: str, model: str) -> str:
    return model if not make or model.lower().startswith(make.lower()) else f"{make} {model}"


def _lens(model: str, focal: float | None, aperture: float | None) -> str:
    name = ""
    if "iphone" in model.lower():
        if "front" in model.lower():
            name = tr("cam_front")
        elif focal and focal <= 18:
            name = tr("cam_ultra")
        elif focal and focal >= 45 and (aperture or 0) >= 2:
            name = tr("cam_tele")
        elif focal:
            name = tr("cam_main")
    parts = [name, f"{focal:.0f} mm" if focal else "", f"ƒ/{aperture:.2g}" if aperture else ""]
    return "  ·  ".join(p for p in parts if p)


def read_photo(img: Image.Image) -> MediaInfo:
    exif = img.getexif()
    ifd = exif.get_ifd(0x8769)
    w, h = img.size
    if exif.get(274) in (5, 6, 7, 8):
        w, h = h, w
    info = MediaInfo(size=(w, h), kind=FORMATS.get(img.format or "", img.format or ""))
    info.taken = _parse_date(_clean(ifd.get(36867) or exif.get(306)))
    info.device = _device(_clean(exif.get(271)), _clean(exif.get(272)))
    info.lens = _lens(_clean(ifd.get(42036)), _num(ifd.get(41989)), _num(ifd.get(33437)))
    if "hdrgainmap" in str(img.info.get("aux", "")).lower() or img.info.get("bit_depth", 8) > 8:
        info.hdr = "HDR"
    iso = ifd.get(34855)
    iso = _num(iso[0] if isinstance(iso, tuple) and iso else iso)
    shutter = _num(ifd.get(33434))
    if iso:
        info.details.append(f"ISO {iso:.0f}")
    if shutter:
        info.details.append(f"1/{1 / shutter:.0f} s" if shutter < 0.5 else f"{shutter:.1f} s")
    return info


def _moov(path: Path) -> bytes:
    with open(path, "rb") as f:
        while len(head := f.read(8)) == 8:
            size, name = struct.unpack(">I4s", head)
            skip = 8
            if size == 1:
                size, skip = struct.unpack(">Q", f.read(8))[0], 16
            if name == b"moov":
                return f.read(size - skip if size else -1)
            if size < skip:
                break
            f.seek(size - skip, 1)
    return b""


def read_video(path: Path, probe: str) -> MediaInfo:
    def tag(name: str) -> str:
        m = re.search(rf"^\s*com\.apple\.quicktime\.{name}\s*: (.+)$", probe, re.M)
        return _clean(m[1]) if m else ""

    line = convert._main_video(probe)
    info = MediaInfo(video=True, taken=_parse_date(tag("creationdate")), device=_device(tag("make"), tag("model")))
    codec = re.search(r"Video: (\w+)", line)
    info.kind = CODECS.get(codec[1], codec[1].upper()) if codec else ""
    if m := re.search(r", (\d{2,5})x(\d{2,5})", line):
        info.size = (int(m[1]), int(m[2]))
        rot = re.search(r"rotation of (-?[\d.]+)", probe)
        if rot and round(abs(float(rot[1]))) % 180 == 90:
            info.size = info.size[::-1]
    if convert.hdr_transfer(probe):
        info.hdr = "HDR  ·  Dolby Vision" if "DOVI configuration" in probe else "HDR"
    if m := re.search(r"([\d.]+) fps", line):
        info.details.append(f"{float(m[1]):.0f} FPS")
    if m := re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe):
        sec = int(int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]))
        info.details.append(f"{sec // 60:02d}:{sec % 60:02d}")
    if m := LENS_RE.search(_moov(path)):
        model = m[1].decode("ascii", "ignore")
        info.lens = _lens(model, _num((m[2] or b"").decode()), _num(model.rsplit("f/", 1)[1]))
    return info


def _resolution(info: MediaInfo) -> str:
    w, h = info.size
    if not w or not h:
        return ""
    if info.video:
        name = {3840: "4K", 1920: "1080p HD", 1280: "720p HD"}.get(max(w, h), "")
    else:
        mp = w * h / 1e6
        name = f"{mp:.0f} MP" if mp >= 1 else ""
    return "  ·  ".join(x for x in (name, f"{w} × {h}") if x)


def info_icons(color: str) -> dict[bool, ctk.CTkImage]:
    icons = {}
    for active in (False, True):
        img = Image.new("RGBA", (176, 176), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((10, 10, 166, 166), fill=color if active else None, outline=color, width=13)
        ink = "#0B0B0C" if active else color
        d.ellipse((77, 43, 99, 65), fill=ink)
        d.rounded_rectangle((79, 78, 97, 132), radius=9, fill=ink)
        icons[active] = ctk.CTkImage(img, size=(22, 22))
    return icons


def _close_icon() -> ctk.CTkImage:
    img = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for x0, x1 in ((22, 106), (106, 22)):
        d.line((x0, 22, x1, 106), fill=WHITE, width=14)
        for x, y in ((x0, 22), (x1, 106)):
            d.ellipse((x - 7, y - 7, x + 7, y + 7), fill=WHITE)
    return ctk.CTkImage(img, size=(15, 15))


class InfoPanel(ctk.CTkFrame):
    W, PAD, RADIUS = 320, 12, 14

    def __init__(self, master, family: str, on_close) -> None:
        super().__init__(master, width=self.W, fg_color=PANEL, bg_color=PANEL, corner_radius=0)
        self.family = family
        self.sc = ctk.ScalingTracker.get_widget_scaling(master)
        self.card: ctk.CTkFrame | None = None
        self.sections = 0
        head = ctk.CTkFrame(self, height=44, fg_color="transparent")
        head.pack(fill="x")
        close = ctk.CTkLabel(head, text="", image=_close_icon(), width=32, height=32, cursor="hand2")
        close.place(x=self.PAD, rely=0.5, y=3, anchor="w")
        close.bind("<Button-1>", lambda e: on_close())
        title = self._label(head, tr("info"), 16, WHITE, True)
        title.place(relx=0.5, rely=0.5, y=3, anchor="center")
        self.bind("<Configure>", self._round)

    def _round(self, _e=None) -> None:
        w, h, r = self.winfo_width(), self.winfo_height(), round(2 * self.RADIUS * self.sc)
        region = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, r, r)
        ctypes.windll.user32.SetWindowRgn(self.winfo_id(), region, True)

    def _label(self, parent, text: str, size: int = 13, color: str = GRAY, bold: bool = False) -> ctk.CTkLabel:
        return ctk.CTkLabel(parent, text=text, height=20, text_color=color, anchor="w", justify="left",
                            wraplength=self.W - 2 * self.PAD - 28,
                            font=ctk.CTkFont(family=self.family, size=size, weight="bold" if bold else "normal"))

    def _section(self) -> ctk.CTkFrame:
        if self.sections:
            tk.Frame(self.card, height=1, bg=LINE).pack(fill="x")
        self.sections += 1
        row = ctk.CTkFrame(self.card, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=9)
        return row

    def fill(self, name: str, size: str, when: datetime, info: MediaInfo | None) -> None:
        old, self.sections = self.card, 0
        self.card = ctk.CTkFrame(self, width=self.W - 2 * self.PAD, fg_color=CARD, bg_color=PANEL, corner_radius=10)
        tk.Frame(self.card, width=round((self.W - 2 * self.PAD - 28) * self.sc), height=1, bg=CARD).pack(padx=14)
        when = info.taken if info and info.taken else when
        row = self._section()
        self._label(row, f"{format_date(when)}  ·  {when:%H:%M}", color=WHITE).pack(fill="x")
        self._label(row, name).pack(fill="x")
        if info and (info.device or info.kind):
            row = self._section()
            if info.kind:
                ctk.CTkLabel(row, text=info.kind, height=22, corner_radius=11, fg_color=LINE, text_color=WHITE,
                             font=ctk.CTkFont(family=self.family, size=12)).pack(side="right")
            self._label(row, info.device or tr("photo" if not info.video else "video"), 14, WHITE, True).pack(side="left")
        row = self._section()
        if info and info.lens:
            self._label(row, info.lens).pack(fill="x")
        parts = [_resolution(info) if info else "", size]
        self._label(row, "  ·  ".join(p for p in parts if p)).pack(fill="x")
        if info and info.hdr:
            self._label(row, info.hdr).pack(fill="x")
        if info and info.details:
            row = self._section()
            for i, text in enumerate(info.details):
                row.grid_columnconfigure(2 * i, weight=1, uniform="d")
                if i:
                    tk.Frame(row, width=1, height=round(16 * self.sc), bg=SPLIT).grid(row=0, column=2 * i - 1)
                label = self._label(row, text)
                label.configure(anchor="center")
                label.grid(row=0, column=2 * i, sticky="ew")
        self.card.update_idletasks()
        if old:
            old.pack_forget()
        self.card.pack(fill="x", padx=self.PAD, pady=(4, self.PAD))
        self.update_idletasks()
        if old:
            old.destroy()
