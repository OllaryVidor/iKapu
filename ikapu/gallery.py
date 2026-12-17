from __future__ import annotations

import io
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk
from pymobiledevice3.exceptions import AfcFileNotFoundError

from . import convert
from .device import IPhone, RemoteFile
from .texts import format_date, t as tr
from .theme import BG, BLUE, BLUE_HOVER, CARD, LABEL, SECONDARY, SEPARATOR, pick
from .transfer import _fmt_size, file_key
from .preview import MediaCache, Preview
from .widgets import IOSSegmented, set_icon

FILTERS = ["gal_all", "gal_photos", "gal_videos", "gal_new"]


@dataclass
class Item:
    file: RemoteFile
    video: bool
    done: bool
    companions: list[RemoteFile] = field(default_factory=list)

    @property
    def live(self) -> bool:
        return bool(self.companions)

    @property
    def paths(self) -> list[str]:
        return [self.file.path] + [c.path for c in self.companions]

    @property
    def size(self) -> int:
        return self.file.size + sum(c.size for c in self.companions)


def build_items(files: list[RemoteFile], state: dict) -> list[Item]:
    images = {f.group: Item(f, False, file_key(f) in state)
              for f in files if f.ext not in convert.VIDEO_EXT}
    items = list(images.values())
    for f in files:
        if f.ext in convert.VIDEO_EXT:
            owner = images.get(f.group)
            if owner:
                owner.companions.append(f)
            else:
                items.append(Item(f, True, file_key(f) in state))
    items.sort(key=lambda i: i.file.mtime, reverse=True)
    return items


def _font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    for name in (("segoeuib.ttf" if bold else "segoeui.ttf"), "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


class Gallery(ctk.CTkToplevel):
    def __init__(self, master, phone: IPhone, items: list[Item], selected: set[str],
                 family: str, on_done: Callable[[set[str] | None], None]) -> None:
        super().__init__(master)
        set_icon(self)
        self.title(tr("gal_title"))
        self.configure(fg_color=BG)
        self.geometry(f"900x{min(760, self.winfo_screenheight() - 90)}+40+20")
        self.minsize(560, 420)
        self.transient(master)

        self.phone = phone
        self.media = MediaCache(phone)
        self._want_job = None
        self.items = items
        self.family = family
        self.on_done = on_done
        self.sel = {i for i, it in enumerate(items) if it.file.path in selected}
        self.filter = FILTERS[0]

        self.sc = ctk.ScalingTracker.get_window_scaling(self)
        self.tile = round(112 * self.sc)
        self.gap = round(3 * self.sc)
        self.pad = round(18 * self.sc)
        self.hdr = round(46 * self.sc)

        self.visible: list[int] = []
        self.groups: list[tuple[date, list[int]]] = []
        self.pos: dict[int, tuple[int, int]] = {}
        self.photos: dict[int, ImageTk.PhotoImage] = {}
        self.pil: dict[int, Image.Image] = {}
        self.canvas_img: dict[int, int] = {}
        self.canvas_ovl: dict[int, int] = {}
        self.hdr_links: dict[int, int] = {}
        self.anchor: int | None = None
        self.cols = 0
        self._relayout_job = None
        self._prio_job = None
        self._filter_job = None
        self.drag: dict | None = None
        self.preview: Preview | None = None
        self.hover: int | None = None
        self._auto_job = None

        self.queue: deque[int] = deque()
        self.cv = threading.Condition()
        self.results: queue.Queue = queue.Queue()
        self.alive = True
        self._make_overlays()
        self._build()
        self.tried: set[int] = set()
        self.attempts: dict[int, int] = {}
        for _ in range(3):
            threading.Thread(target=self._loader, daemon=True).start()
        self.after(50, self._poll_results)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.after(100, self._grab)

    def _grab(self) -> None:
        try:
            self.grab_set()
            self.focus_force()
        except Exception:
            pass

    def font(self, size: int, weight: str = "normal") -> ctk.CTkFont:
        return ctk.CTkFont(family=self.family, size=size, weight=weight)

    def _build(self) -> None:
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=18, pady=(14, 8))
        self.seg = IOSSegmented(bar, [tr(k) for k in FILTERS], command=self._set_filter, family=self.family, bg=BG)
        self.seg.set(tr(self.filter))
        self.seg.pack(side="left")

        ctk.CTkButton(bar, text=tr("gal_done"), command=self._done, width=90, height=32, corner_radius=16,
                      font=self.font(14, "bold"), fg_color=BLUE, hover_color=BLUE_HOVER).pack(side="right")
        self.all_btn = ctk.CTkButton(bar, text=tr("gal_select_all"), command=self._toggle_all, width=10,
                                     font=self.font(14), fg_color="transparent", hover_color=BG,
                                     text_color=BLUE)
        self.all_btn.pack(side="right", padx=(0, 8))
        info = ctk.CTkFrame(bar, fg_color="transparent")
        info.pack(side="right", padx=(0, 12))
        self.total = ctk.CTkLabel(info, text="", font=self.font(12), text_color=SECONDARY, height=16, anchor="e")
        self.total.pack(fill="x")
        self.count = ctk.CTkLabel(info, text="", font=self.font(12, "bold"), height=16, anchor="e")
        self.count.pack(fill="x")

        body = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12)
        body.pack(fill="both", expand=True, padx=18, pady=(0, 18))
        self.canvas = ctk.CTkCanvas(body, highlightthickness=0, bd=0, bg=pick(CARD),
                                    yscrollincrement=max(1, self.tile // 4))
        sb = ctk.CTkScrollbar(body, command=self._yview)
        sb.pack(side="right", fill="y", padx=(0, 4), pady=8)
        self.canvas.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)
        self.canvas.configure(yscrollcommand=sb.set)
        self.view_item = self.canvas.create_image(0, 0, image=self.view_icon, state="hidden")
        self.canvas.bind("<Configure>", lambda e: self._schedule_relayout())
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._end_drag)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", lambda e: self.canvas.itemconfigure(self.view_item, state="hidden"))
        self.bind("<MouseWheel>", self._on_wheel)

        self.empty = ctk.CTkLabel(body, text=tr("gal_empty"), font=self.font(15),
                                  text_color=SECONDARY, fg_color=CARD)
        self._update_count()

    def _make_overlays(self) -> None:
        ss = 4
        t = self.tile * ss
        img = Image.new("RGBA", (t, t), (255, 255, 255, 60))
        d = ImageDraw.Draw(img)
        r = round(11 * self.sc * ss)
        m = round(6 * self.sc * ss)
        cx, cy = t - m - r, t - m - r
        bw = round(1.6 * self.sc * ss)
        d.ellipse((cx - r - bw, cy - r - bw, cx + r + bw, cy + r + bw), fill="white")
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=pick(BLUE))
        lw = round(2.2 * self.sc * ss)
        d.line([(cx - r * 0.45, cy + r * 0.02), (cx - r * 0.1, cy + r * 0.38), (cx + r * 0.48, cy - r * 0.32)],
               fill="white", width=lw, joint="curve")
        self.overlay = ImageTk.PhotoImage(img.resize((self.tile, self.tile), Image.LANCZOS))

        n = round(26 * self.sc)
        t = n * ss
        img = Image.new("RGBA", (t, t), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((0, 0, t - 1, t - 1), fill=(0, 0, 0, 120))
        c, a, g, hd = t / 2, t * 0.24, t * 0.05, t * 0.11
        lw = round(t * 0.055)
        for sx, sy in ((1, -1), (-1, 1)):
            tip = (c + sx * a, c + sy * a)
            d.line([(c + sx * g, c + sy * g), tip], fill="white", width=lw)
            d.line([(tip[0] - sx * hd, tip[1]), tip, (tip[0], tip[1] - sy * hd)], fill="white", width=lw,
                   joint="curve")
        self.view_icon = ImageTk.PhotoImage(img.resize((n, n), Image.LANCZOS))

    def _set_filter(self, value: str) -> None:
        self.filter = next(k for k in FILTERS if tr(k) == value)
        if self._filter_job:
            self.after_cancel(self._filter_job)
        self._filter_job = self.after(260, self._apply_filter)

    def _apply_filter(self) -> None:
        self._filter_job = None
        self.canvas.yview_moveto(0)
        self._relayout()

    def _passes(self, it: Item) -> bool:
        return (self.filter == "gal_all" or (self.filter == "gal_photos" and not it.video)
                or (self.filter == "gal_videos" and it.video) or (self.filter == "gal_new" and not it.done))

    def _schedule_relayout(self) -> None:
        if self._relayout_job:
            self.after_cancel(self._relayout_job)
        self._relayout_job = self.after(80, self._relayout_if_needed)

    def _relayout_if_needed(self) -> None:
        self._relayout_job = None
        if self._columns() != self.cols:
            self._relayout()

    def _columns(self) -> int:
        w = self.canvas.winfo_width() - 2 * self.pad
        return max(1, (w + self.gap) // (self.tile + self.gap))

    def _relayout(self) -> None:
        c = self.canvas
        c.delete("all")
        self.canvas_img.clear()
        self.canvas_ovl.clear()
        self.hdr_links.clear()
        self.pos.clear()
        self.cols = self._columns()
        self.visible = [i for i, it in enumerate(self.items) if self._passes(it)]

        self.groups = []
        for i in self.visible:
            d = self.items[i].file.mtime.date()
            if not self.groups or self.groups[-1][0] != d:
                self.groups.append((d, []))
            self.groups[-1][1].append(i)

        hfont = (self.family, -round(16 * self.sc), "bold")
        lfont = (self.family, -round(14 * self.sc))
        width = self.canvas.winfo_width()
        y = round(4 * self.sc)
        placeholder = pick(SEPARATOR)
        for g, (d, idxs) in enumerate(self.groups):
            c.create_text(self.pad, y + self.hdr // 2 + 2, text=format_date(d), anchor="w",
                          font=hfont, fill=pick(LABEL))
            self.hdr_links[g] = c.create_text(width - self.pad, y + self.hdr // 2 + 2, anchor="e",
                                              font=lfont, fill=pick(BLUE), tags=(f"h{g}", "link"))
            y += self.hdr
            for n, i in enumerate(idxs):
                col, row = n % self.cols, n // self.cols
                x0 = self.pad + col * (self.tile + self.gap)
                y0 = y + row * (self.tile + self.gap)
                self.pos[i] = (x0, y0)
                if i in self.photos:
                    self.canvas_img[i] = c.create_image(x0, y0, anchor="nw", image=self.photos[i], tags=(f"t{i}",))
                else:
                    self.canvas_img[i] = c.create_rectangle(x0, y0, x0 + self.tile, y0 + self.tile,
                                                            fill=placeholder, width=0, tags=(f"t{i}",))
                self.canvas_ovl[i] = c.create_image(x0, y0, anchor="nw", image=self.overlay, tags=(f"t{i}",),
                                                    state="normal" if i in self.sel else "hidden")
            rows = (len(idxs) + self.cols - 1) // self.cols
            y += rows * (self.tile + self.gap) + round(10 * self.sc)

        c.tag_bind("link", "<Enter>", lambda e: c.config(cursor="hand2"))
        c.tag_bind("link", "<Leave>", lambda e: c.config(cursor=""))
        c.configure(scrollregion=(0, 0, width, y + self.pad))
        self.view_item = c.create_image(0, 0, image=self.view_icon, state="hidden", tags=("view", "link"))
        self.hover = None
        for g in range(len(self.groups)):
            self._update_header(g)
        if self.visible:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.45, anchor="center")
        self._update_count()
        self._prioritize()

    def _hit(self, x: int, y: int, kinds: str = "th") -> str | None:
        cx, cy = self.canvas.canvasx(x), self.canvas.canvasy(y)
        for item in reversed(self.canvas.find_overlapping(cx, cy, cx, cy)):
            tag = next((t for t in self.canvas.gettags(item) if t[0] in kinds and t[1:].isdigit()), None)
            if tag:
                return tag
        return None

    def _on_click(self, e) -> None:
        if self._on_view_icon(e.x, e.y):
            self.open_preview(self.hover)
            return
        tag = self._hit(e.x, e.y)
        if not tag:
            return
        n = int(tag[1:])
        if tag[0] == "h":
            idxs = self.groups[n][1]
            self._set_many(idxs, not all(i in self.sel for i in idxs))
            return
        if e.state & 0x0001 and self.anchor in self.visible:
            a, b = sorted((self.visible.index(self.anchor), self.visible.index(n)))
            self._set_many(self.visible[a:b + 1], self.anchor in self.sel)
        else:
            self._set_many([n], n not in self.sel)
            self.drag = {"start": n, "on": n in self.sel, "base": set(self.sel), "last": n, "xy": (e.x, e.y)}
        self.anchor = n

    def _on_drag(self, e) -> None:
        if not self.drag:
            return
        self.drag["xy"] = (e.x, e.y)
        self.canvas.itemconfigure(self.view_item, state="hidden")
        self._drag_update()
        margin = round(48 * self.sc)
        h = self.canvas.winfo_height()
        self.drag["dir"] = -1 if e.y < margin else 1 if e.y > h - margin else 0
        if self.drag["dir"] and not self._auto_job:
            self._auto_scroll()

    def _auto_scroll(self) -> None:
        self._auto_job = None
        if not self.drag or not self.drag.get("dir"):
            return
        self.canvas.yview_scroll(self.drag["dir"] * 2, "units")
        self._drag_update()
        self._auto_job = self.after(40, self._auto_scroll)

    def _drag_update(self) -> None:
        tag = self._hit(*self.drag["xy"], kinds="t")
        hit = int(tag[1:]) if tag else None
        if hit is None or hit == self.drag["last"] or hit not in self.pos:
            return
        self.drag["last"] = hit
        a, b = sorted((self.visible.index(self.drag["start"]), self.visible.index(hit)))
        span = set(self.visible[a:b + 1])
        target = (self.drag["base"] | span) if self.drag["on"] else (self.drag["base"] - span)
        changed = self.sel ^ target
        self.sel = target
        for i in changed:
            if i in self.canvas_ovl:
                self.canvas.itemconfigure(self.canvas_ovl[i], state="normal" if i in self.sel else "hidden")
        for g, (_, gi) in enumerate(self.groups):
            if changed & set(gi):
                self._update_header(g)
        self._update_count()

    def _end_drag(self, _e=None) -> None:
        if self.drag:
            self.anchor = self.drag["last"]
        self.drag = None
        if self._auto_job:
            self.after_cancel(self._auto_job)
            self._auto_job = None
        self._schedule_prio()

    def _set_many(self, idxs: list[int], on: bool) -> None:
        for i in idxs:
            (self.sel.add if on else self.sel.discard)(i)
            if i in self.canvas_ovl:
                self.canvas.itemconfigure(self.canvas_ovl[i], state="normal" if on else "hidden")
        touched = {g for g, (_, gi) in enumerate(self.groups) if set(gi) & set(idxs)}
        for g in touched:
            self._update_header(g)
        self._update_count()

    def _toggle_all(self) -> None:
        self._set_many(self.visible, not self._all_visible_selected())

    def _all_visible_selected(self) -> bool:
        return bool(self.visible) and all(i in self.sel for i in self.visible)

    def _update_header(self, g: int) -> None:
        idxs = self.groups[g][1]
        txt = tr("deselect" if all(i in self.sel for i in idxs) else "select")
        self.canvas.itemconfigure(self.hdr_links[g], text=txt)

    def _update_count(self) -> None:
        shown = sum(self.items[i].size for i in self.visible)
        self.total.configure(text=f"{tr('items', n=len(self.visible))}  ·  {_fmt_size(shown)}")
        if self.sel:
            size = sum(self.items[i].size for i in self.sel)
            self.count.configure(text=f"{tr('gal_selected', n=len(self.sel))}  ·  {_fmt_size(size)}", text_color=BLUE)
        else:
            self.count.configure(text=tr("gal_none_selected"), text_color=SECONDARY)
        self.all_btn.configure(text=tr("deselect" if self._all_visible_selected() else "gal_select_all"))

    def _yview(self, *args) -> None:
        self.canvas.yview(*args)
        self._schedule_prio()

    def _on_motion(self, e) -> None:
        self._update_hover(e.x, e.y)

    def _update_hover(self, x: int, y: int) -> None:
        tag = self._hit(x, y, kinds="t")
        hover = int(tag[1:]) if tag else None
        if hover != self.hover:
            if self._want_job:
                self.after_cancel(self._want_job)
                self._want_job = None
            if hover is not None:
                self._want_job = self.after(120, lambda: self.media.want(self.items[hover]))
        self.hover = hover
        if self.hover is None or self.drag:
            self.canvas.itemconfigure(self.view_item, state="hidden")
            return
        x0, y0 = self.pos[self.hover]
        m = round(5 * self.sc)
        self.canvas.coords(self.view_item, x0 + self.tile - m - self.view_icon.width() / 2,
                           y0 + m + self.view_icon.height() / 2)
        self.canvas.itemconfigure(self.view_item, state="normal")
        self.canvas.tag_raise(self.view_item)

    def _on_view_icon(self, x: int, y: int) -> bool:
        if self.hover is None or self.canvas.itemcget(self.view_item, "state") == "hidden":
            return False
        cx, cy = self.canvas.canvasx(x), self.canvas.canvasy(y)
        return self.view_item in self.canvas.find_overlapping(cx, cy, cx, cy)

    def open_preview(self, i: int) -> None:
        if self.preview is None and i in self.visible:
            self.preview = Preview(self, self.visible.index(i))

    def _on_wheel(self, e) -> None:
        if self.preview:
            return
        self.canvas.yview_scroll(int(-e.delta / 120 * 3), "units")
        self._hover_from_pointer()
        self._schedule_prio()

    def _hover_from_pointer(self) -> None:
        px, py = self.canvas.winfo_pointerxy()
        x, y = px - self.canvas.winfo_rootx(), py - self.canvas.winfo_rooty()
        if 0 <= x < self.canvas.winfo_width() and 0 <= y < self.canvas.winfo_height():
            self._update_hover(x, y)

    def _schedule_prio(self) -> None:
        if self._prio_job:
            self.after_cancel(self._prio_job)
        self._prio_job = self.after(60, self._prioritize)

    def _prioritize(self) -> None:
        self._prio_job = None
        top = self.canvas.canvasy(0) - self.tile * 2
        bottom = self.canvas.canvasy(self.canvas.winfo_height()) + self.tile * 4
        todo = [i for i in self.visible if i not in self.tried]
        near = [i for i in todo if top <= self.pos[i][1] <= bottom]
        with self.cv:
            self.queue.clear()
            self.queue.extend(near)
            self.queue.extend(i for i in todo if i not in set(near))
            self.cv.notify_all()

    def _loader(self) -> None:
        while self.alive:
            with self.cv:
                while self.alive and not self.queue:
                    self.cv.wait()
                if not self.alive:
                    return
                i = self.queue.popleft()
                if i in self.tried:
                    continue
                self.tried.add(i)
            try:
                self.results.put((i, *self._render_tile(self.items[i])))
            except Exception:
                self.attempts[i] = self.attempts.get(i, 0) + 1
                if self.attempts[i] < 5:
                    time.sleep(1.5)
                    with self.cv:
                        self.tried.discard(i)
                        self.queue.append(i)
                        self.cv.notify()

    def _render_tile(self, it: Item) -> Image.Image:
        t = self.tile
        try:
            raw = self.phone.read_thumbnail(it.file)
        except AfcFileNotFoundError:
            raw = None
        try:
            img = ImageOps.fit(ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB"),
                               (t, t), Image.LANCZOS) if raw else self._fallback(it)
        except (OSError, ValueError):
            img = self._fallback(it)
        return self._badges(img, it), img

    def _fallback(self, it: Item) -> Image.Image:
        t = self.tile
        if not it.video and it.file.size < 25 * 1024 * 1024:
            raw = self.phone.read_file(it.file.path)
            try:
                return ImageOps.fit(ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB"),
                                    (t, t), Image.LANCZOS)
            except (OSError, ValueError):
                pass
        img = Image.new("RGB", (t, t), pick(SEPARATOR))
        d = ImageDraw.Draw(img)
        d.text((t / 2, t / 2), it.file.ext.upper().lstrip("."), fill=pick(SECONDARY),
               font=_font(round(14 * self.sc), True), anchor="mm")
        return img

    def _badges(self, img: Image.Image, it: Item) -> Image.Image:
        img = img.convert("RGBA")
        d = ImageDraw.Draw(img)
        s = self.sc
        f = _font(round(11 * s), True)
        if it.video:
            grad = Image.new("RGBA", img.size, (0, 0, 0, 0))
            gd = ImageDraw.Draw(grad)
            h = round(26 * s)
            for k in range(h):
                gd.line([(0, img.height - h + k), (img.width, img.height - h + k)], fill=(0, 0, 0, round(110 * k / h)))
            img = Image.alpha_composite(img, grad)
            d = ImageDraw.Draw(img)
            x, y = round(7 * s), img.height - round(7 * s)
            a = round(5 * s)
            d.polygon([(x, y - 2 * a), (x, y), (x + round(1.7 * a), y - a)], fill="white")
        if it.live:
            d.text((round(6 * s), round(5 * s)), "LIVE", fill="white", font=f, stroke_width=1,
                   stroke_fill=(0, 0, 0, 90))
        if it.done:
            label = tr("gal_transferred")
            w = d.textlength(label, font=f)
            px, py = round(6 * s), round(3 * s)
            x0 = round((22 if it.video else 5) * s)
            x1 = x0 + w + 2 * px
            y1 = img.height - round(5 * s)
            y0 = y1 - round(11 * s) - 2 * py
            d.rounded_rectangle((x0, y0, x1, y1), radius=(y1 - y0) // 2, fill=(0, 0, 0, 140))
            d.text(((x0 + x1) / 2, (y0 + y1) / 2), label, fill="white", font=f, anchor="mm")
        return img

    def _poll_results(self) -> None:
        if not self.alive:
            return
        try:
            for _ in range(40):
                i, pil, raw = self.results.get_nowait()
                self.pil[i] = raw
                self.photos[i] = ImageTk.PhotoImage(pil)
                if i in self.canvas_img:
                    self.canvas.delete(self.canvas_img[i])
                    x0, y0 = self.pos[i]
                    self.canvas_img[i] = self.canvas.create_image(x0, y0, anchor="nw", image=self.photos[i],
                                                                  tags=(f"t{i}",))
                    self.canvas.tag_raise(self.canvas_ovl[i])
                    self.canvas.tag_raise(self.view_item)
        except queue.Empty:
            pass
        self.after(50, self._poll_results)

    def _close(self) -> None:
        if self.preview:
            self.preview.close()
        self.alive = False
        self.media.close()
        with self.cv:
            self.cv.notify_all()
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()

    def _cancel(self) -> None:
        self._close()

    def _done(self) -> None:
        chosen = {p for i in self.sel for p in self.items[i].paths}
        self._close()
        self.on_done(chosen or None)
