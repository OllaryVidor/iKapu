from __future__ import annotations

import io
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import tkinter as tk
import winsound
from collections import OrderedDict
from pathlib import Path

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk

from . import convert
from .info import InfoPanel, MediaInfo, info_icons, read_photo, read_video
from .texts import format_datetime, t as tr
from .transfer import _fmt_size
from .volume import VolumeControl, set_system_volume
from .widgets import SS, ChevronButton

DARK = "#0B0B0C"
FPS = 30
_NO_WINDOW = 0x08000000


def _fmt_time(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


TMP_PREFIX = "ikapu_nezet_"


def cleanup_stale() -> None:
    for d in Path(tempfile.gettempdir()).glob(TMP_PREFIX + "*"):
        shutil.rmtree(d, ignore_errors=True)


def _unlink(path: Path | None) -> bool:
    try:
        if path:
            path.unlink(missing_ok=True)
        return True
    except OSError:
        return False


class MediaCache:
    MAX_IMAGES = 8
    MAX_PREFETCH_VIDEO = 400 * 1024 * 1024
    MAX_VIDEO_BYTES = 1024 ** 3

    def __init__(self, phone) -> None:
        self.phone = phone
        self.tmp = Path(tempfile.mkdtemp(prefix=TMP_PREFIX))
        self.images: OrderedDict[str, Image.Image] = OrderedDict()
        self.files: OrderedDict[str, Path] = OrderedDict()
        self.wavs: dict[str, Path | None] = {}
        self.probes: dict[str, str] = {}
        self.infos: dict[str, MediaInfo] = {}
        self.progress: dict[str, float] = {}
        self._lock = threading.Lock()
        self._keys: dict[str, threading.Lock] = {}
        self._want = None
        self._wake = threading.Event()
        self.alive = True
        threading.Thread(target=self._worker, daemon=True).start()

    def _key_lock(self, key: str) -> threading.Lock:
        with self._lock:
            return self._keys.setdefault(key, threading.Lock())

    def cached_image(self, path: str) -> Image.Image | None:
        with self._lock:
            if path in self.images:
                self.images.move_to_end(path)
                return self.images[path]
        return None

    def image(self, f) -> Image.Image:
        with self._key_lock("img:" + f.path):
            img = self.cached_image(f.path)
            if img is not None:
                return img
            raw = Image.open(io.BytesIO(self.phone.read_file(f.path)))
            self._remember(f.path, read_photo, raw)
            img = ImageOps.exif_transpose(raw)
            img.load()
            img = img.convert("RGB")
            img.thumbnail((2560, 2560), Image.LANCZOS)
            with self._lock:
                self.images[f.path] = img
                while len(self.images) > self.MAX_IMAGES:
                    self.images.popitem(last=False)
            return img

    def _remember(self, path: str, read, *args) -> None:
        try:
            self.infos[path] = read(*args)
        except Exception:
            pass

    def video(self, f) -> tuple[Path, str, Path | None]:
        with self._key_lock("file:" + f.path):
            if f.path not in self.files:
                dst = self.tmp / f.name
                part = dst.with_name(dst.name + ".part")
                done = 0
                with open(part, "wb") as out:
                    for chunk in self.phone.read_chunks(f.path):
                        out.write(chunk)
                        done += len(chunk)
                        self.progress[f.path] = done / max(1, f.size)
                part.replace(dst)
                self.files[f.path] = dst
            with self._lock:
                self.files.move_to_end(f.path)
            path = self.files[f.path]
            if f.path not in self.probes:
                self.probes[f.path] = convert._probe(path)
                self._remember(f.path, read_video, path, self.probes[f.path])
            if f.path not in self.wavs:
                wav = None
                if "Audio:" in self.probes[f.path]:
                    wav = path.with_name(path.name + ".wav")
                    subprocess.run([convert._ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(path),
                                    "-map", "0:a:0", "-ac", "2", "-ar", "44100", str(wav)], creationflags=_NO_WINDOW)
                    wav = wav if wav.exists() else None
                self.wavs[f.path] = wav
            self._trim()
            return path, self.probes[f.path], self.wavs[f.path]

    def _trim(self) -> None:
        def size(p):
            return p.stat().st_size if p and p.exists() else 0
        with self._lock:
            keys = list(self.files)
        total = sum(size(self.files[k]) + size(self.wavs.get(k)) for k in keys)
        for k in keys[:-1]:
            if total <= self.MAX_VIDEO_BYTES:
                break
            video, wav = self.files[k], self.wavs.get(k)
            freed = size(video) + size(wav)
            if _unlink(video) and _unlink(wav):
                with self._lock:
                    self.files.pop(k, None)
                self.wavs.pop(k, None)
                self.probes.pop(k, None)
                total -= freed

    def want(self, item) -> None:
        self._want = item
        self._wake.set()

    def _worker(self) -> None:
        while self.alive:
            self._wake.wait()
            self._wake.clear()
            item, self._want = self._want, None
            if item is None or not self.alive:
                continue
            try:
                if item.video:
                    if item.file.size <= self.MAX_PREFETCH_VIDEO:
                        self.video(item.file)
                else:
                    self.image(item.file)
                    if item.live:
                        self.video(item.companions[0])
            except Exception:
                pass

    def close(self) -> None:
        self.alive = False
        self._wake.set()
        shutil.rmtree(self.tmp, ignore_errors=True)


class VideoPlayer:
    def __init__(self, canvas: tk.Canvas, image_item: int, tmp: Path, on_tick, on_end) -> None:
        self.canvas, self.item, self.tmp = canvas, image_item, tmp
        self.on_tick, self.on_end = on_tick, on_end
        self.path: Path | None = None
        self.duration = 0.0
        self.has_audio = False
        self.hdr: str | None = None
        self.proc = None
        self.frames: queue.Queue = queue.Queue(maxsize=FPS)
        self.playing = False
        self.pos = 0.0
        self._t0 = 0.0
        self._offset = 0.0
        self._job = None
        self._photo = None
        self._gen = 0
        self.wav: Path | None = None
        self._seek_wav: Path | None = None

    def load(self, path: Path, info: str, wav: Path | None) -> None:
        self.stop()
        self.path, self.wav = path, wav
        m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
        self.duration = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0
        self.has_audio = "Audio:" in info
        self.hdr = convert.hdr_transfer(info)
        m = re.search(r"Video: .*?, (\d{2,5})x(\d{2,5})", info)
        self.size = (int(m[1]), int(m[2])) if m else (16, 9)
        rot = re.search(r"rotation of (-?[\d.]+)", info)
        if rot and round(abs(float(rot[1]))) % 180 == 90:
            self.size = self.size[::-1]
        self.pos = 0.0

    def play(self) -> None:
        if not self.path or self.playing:
            return
        if self.pos >= self.duration - 0.05:
            self.pos = 0.0
        self._gen += 1
        gen = self._gen
        w, h = max(2, self.canvas.winfo_width() // 2 * 2), max(2, self.canvas.winfo_height() // 2 * 2)
        vf = self._filter(w, h)
        cmd = [convert._ffmpeg(), "-hide_banner", "-loglevel", "error", "-ss", f"{self.pos:.3f}",
               "-i", str(self.path), "-an", "-vf", vf, "-r", str(FPS), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW)
        self.frames = queue.Queue(maxsize=FPS)
        threading.Thread(target=self._reader, args=(self.proc, self.frames, w, h), daemon=True).start()

        if self.has_audio and self.wav and self.pos < 0.05:
            winsound.PlaySound(str(self.wav), winsound.SND_FILENAME | winsound.SND_ASYNC)
        elif self.has_audio:
            winsound.PlaySound(None, 0)
            _unlink(self._seek_wav)
            wav = self._seek_wav = self.tmp / f"audio_{gen}.wav"
            subprocess.run([convert._ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{self.pos:.3f}",
                            "-i", str(self.path), "-map", "0:a:0", "-ac", "2", "-ar", "44100", str(wav)],
                           creationflags=_NO_WINDOW)
            if wav.exists():
                winsound.PlaySound(str(wav), winsound.SND_FILENAME | winsound.SND_ASYNC)
        self._offset = self.pos
        self._t0 = time.monotonic()
        self.playing = True
        self._tick()

    def _filter(self, w: int, h: int) -> str:
        pad = f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={DARK.lstrip('#')}"
        if not self.hdr:
            return f"scale={w}:{h}:force_original_aspect_ratio=decrease,{pad}"
        return (f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                f"{convert.hdr_filter(self.hdr)},scale=in_color_matrix=bt709,format=rgb24,{pad}")

    @staticmethod
    def _reader(proc, frames: queue.Queue, w: int, h: int) -> None:
        size = w * h * 3
        n = 0
        while True:
            data = proc.stdout.read(size)
            if len(data) < size:
                break
            frames.put((n, Image.frombuffer("RGB", (w, h), data, "raw", "RGB", 0, 1)))
            n += 1
        frames.put(None)

    def _tick(self) -> None:
        if not self.playing:
            return
        self.pos = self._offset + time.monotonic() - self._t0
        frame = None
        ended = False
        try:
            while True:
                head = self.frames.queue[0] if self.frames.queue else None
                if head is None and self.frames.queue:
                    ended = True
                    break
                if head is None or self._offset + head[0] / FPS > self.pos:
                    break
                frame = self.frames.get_nowait()[1]
        except (IndexError, queue.Empty):
            pass
        if frame is not None:
            self._photo = ImageTk.PhotoImage(frame)
            self.canvas.itemconfigure(self.item, image=self._photo)
        self.on_tick(min(self.pos, self.duration), self.duration)
        if ended or self.pos >= self.duration + 0.5:
            self.pause()
            self.pos = self.duration
            self.on_end()
            return
        self._job = self.canvas.after(10, self._tick)

    def show_frame(self, pos: float) -> None:
        if not self.path:
            return
        w, h = max(2, self.canvas.winfo_width() // 2 * 2), max(2, self.canvas.winfo_height() // 2 * 2)
        vf = self._filter(w, h)
        r = subprocess.run([convert._ffmpeg(), "-hide_banner", "-loglevel", "error", "-ss", f"{pos:.3f}",
                            "-i", str(self.path), "-an", "-vf", vf, "-frames:v", "1", "-f", "rawvideo",
                            "-pix_fmt", "rgb24", "-"], capture_output=True, creationflags=_NO_WINDOW)
        if len(r.stdout) >= w * h * 3:
            self._photo = ImageTk.PhotoImage(Image.frombuffer("RGB", (w, h), r.stdout[:w * h * 3], "raw", "RGB", 0, 1))
            self.canvas.itemconfigure(self.item, image=self._photo)

    def pause(self) -> None:
        self.playing = False
        if self._job:
            self.canvas.after_cancel(self._job)
            self._job = None
        if self.proc:
            self.proc.kill()
            self.proc = None
        winsound.PlaySound(None, 0)

    def stop(self) -> None:
        self.pause()
        self.path = None


def _render(size: tuple[int, int], draw) -> ImageTk.PhotoImage:
    img = Image.new("RGBA", (size[0] * SS, size[1] * SS), (0, 0, 0, 0))
    draw(ImageDraw.Draw(img), img.width, img.height)
    return ImageTk.PhotoImage(img.resize(size, Image.LANCZOS))


def _play_shape(d, x0, y0, w, h, color) -> None:
    d.polygon([(x0 + w * 0.12, y0), (x0 + w * 0.12, y0 + h), (x0 + w, y0 + h / 2)], fill=color)


def _pause_shape(d, x0, y0, w, h, color) -> None:
    bw = w * 0.32
    r = bw * 0.3
    d.rounded_rectangle((x0 + w * 0.08, y0, x0 + w * 0.08 + bw, y0 + h), radius=r, fill=color)
    d.rounded_rectangle((x0 + w * 0.92 - bw, y0, x0 + w * 0.92, y0 + h), radius=r, fill=color)


class IconButton(tk.Canvas):
    def __init__(self, master, images: dict, command, bg: str = DARK):
        w, h = images["play"][0].width(), images["play"][0].height()
        super().__init__(master, width=w, height=h, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.images, self.kind, self.hover = images, "play", False
        self.item = self.create_image(0, 0, anchor="nw")
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False))
        self.bind("<Button-1>", lambda e: command())
        self._set()

    def _set(self, kind: str | None = None, hover: bool | None = None) -> None:
        self.kind = kind or self.kind
        self.hover = self.hover if hover is None else hover
        self.itemconfigure(self.item, image=self.images[self.kind][1 if self.hover else 0])

    def set_kind(self, kind: str) -> None:
        self._set(kind=kind)


class Preview(ctk.CTkFrame):
    def __init__(self, gallery, start: int) -> None:
        self.cover = tk.Frame(gallery, bg=DARK)
        self.cover.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.cover.lift()
        gallery.update_idletasks()
        super().__init__(gallery, fg_color=DARK, bg_color=DARK, corner_radius=0)
        self.g = gallery
        self.sc = ctk.ScalingTracker.get_widget_scaling(gallery)
        self.order = list(gallery.visible)
        self.idx = start
        self.mc: MediaCache = gallery.media
        self.full: Image.Image | None = None
        self.media: tuple[int, int, bool] | None = None
        self._photo = None
        self._token = 0
        self._results: queue.Queue = queue.Queue()
        self._resize_job = None
        self.live_mode = False
        self.broken = False
        self._rings: dict[int, ImageTk.PhotoImage] = {}
        self._make_icons()

        f = lambda size, w="normal": ctk.CTkFont(family=gallery.family, size=size, weight=w)
        top = ctk.CTkFrame(self, fg_color=DARK, bg_color=DARK, corner_radius=0, height=round(56 * self.sc))
        top.pack(fill="x")
        top.pack_propagate(False)
        ctk.CTkButton(top, text=tr("close"), command=self.close, width=10, font=f(15), fg_color="transparent",
                      hover_color=DARK, text_color="#0A84FF").place(relx=0, rely=0.5, x=12, anchor="w")
        self.sel_btn = ctk.CTkButton(top, text="", command=self._toggle_select, width=10, font=f(15),
                                     fg_color="transparent", hover_color=DARK, text_color="#0A84FF")
        self.sel_btn.place(relx=1, rely=0.5, x=-12, anchor="e")
        self.info_icons = info_icons("#0A84FF")
        self.info_btn = ctk.CTkLabel(top, text="", image=self.info_icons[False], width=30, height=30,
                                     fg_color=DARK, cursor="hand2")
        self.info_btn.place(relx=1, rely=0.5, x=-100, anchor="e")
        self.info_btn.bind("<Button-1>", lambda e: self._toggle_info())
        self.info_panel: InfoPanel | None = None
        self._info_shown = None
        mid = ctk.CTkFrame(top, fg_color="transparent")
        mid.place(relx=0.5, rely=0.5, anchor="center")
        self.title = ctk.CTkLabel(mid, text="", font=f(15, "bold"), text_color="#FFFFFF", height=20)
        self.title.pack()
        self.subtitle = ctk.CTkLabel(mid, text="", font=f(12), text_color="#8D8D93", height=16)
        self.subtitle.pack()

        self.bottom = ctk.CTkFrame(self, fg_color=DARK, bg_color=DARK, corner_radius=0, height=round(52 * self.sc))
        self.bottom.pack_propagate(False)
        self.play_btn = IconButton(self.bottom, self.ctrl_icons, self._play_pause)
        self.play_btn.pack(side="left", padx=(20, 12))
        self.volume = VolumeControl(self, self.bottom, DARK, self.sc)
        self.elapsed = ctk.CTkLabel(self.bottom, text="0:00", font=f(12), text_color="#8D8D93", width=40, anchor="e")
        self.elapsed.pack(side="left")
        self.remaining = ctk.CTkLabel(self.bottom, text="", font=f(12), text_color="#8D8D93", width=44, anchor="w")
        self.remaining.pack(side="right", padx=(0, 20))
        self.bar = ctk.CTkProgressBar(self.bottom, height=5, corner_radius=3, progress_color="#FFFFFF",
                                      fg_color="#3A3A3C", cursor="hand2")
        self.bar.pack(side="left", fill="x", expand=True, padx=12)
        self.bar.bind("<Button-1>", self._seek)

        self.canvas = tk.Canvas(self, bg=DARK, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True, padx=76)
        self.img_item = self.canvas.create_image(0, 0, anchor="center")
        self.msg_item = self.canvas.create_text(0, 0, text="", fill="#8D8D93", font=(gallery.family, 14))
        self.check_item = self.canvas.create_image(0, 0, anchor="ne", image=self.check_img, state="hidden")
        self.live_item = self.canvas.create_image(0, 0, anchor="nw", image=self.live_img, state="hidden",
                                                  tags=("live",))
        self.big_item = self.canvas.create_image(0, 0, anchor="center", image=self.big_play, state="hidden",
                                                 tags=("big",))
        self.ring_item = self.canvas.create_image(0, 0, anchor="center", state="hidden")
        for tag in ("live", "big"):
            self.canvas.tag_bind(tag, "<Enter>", lambda e: self.canvas.config(cursor="hand2"))
            self.canvas.tag_bind(tag, "<Leave>", lambda e: self.canvas.config(cursor=""))
        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<Button-1>", lambda e: self._play_pause())

        self.prev_btn = ChevronButton(self, "left", lambda: self.step(-1), bg=DARK)
        self.next_btn = ChevronButton(self, "right", lambda: self.step(1), bg=DARK)
        self.prev_btn.place(relx=0, rely=0.5, x=16, anchor="w")
        self.next_btn.place(relx=1, rely=0.5, x=-16, anchor="e")

        self.player = VideoPlayer(self.canvas, self.img_item, self.mc.tmp, self._on_tick, self._on_end)

        self.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.lift(self.cover)
        for key, fn in (("<Escape>", lambda e: self._toggle_info() if self.info_panel else self.close()), ("<Left>", lambda e: self.step(-1)),
                        ("<Right>", lambda e: self.step(1)), ("<space>", lambda e: self._play_pause())):
            gallery.bind(key, fn)
        self.after(30, self._poll)
        self.after(10, self.show)

    def _make_icons(self) -> None:
        sc = self.sc
        n = round(22 * sc)

        def ctrl(shape, color):
            return _render((n, n), lambda d, w, h: shape(d, w * 0.14, h * 0.12, w * 0.72, h * 0.76, color))
        self.ctrl_icons = {"play": (ctrl(_play_shape, "white"), ctrl(_play_shape, "#AEAEB2")),
                           "pause": (ctrl(_pause_shape, "white"), ctrl(_pause_shape, "#AEAEB2"))}

        big = round(72 * sc)

        def draw_big(d, w, h):
            d.ellipse((0, 0, w - 1, h - 1), fill=(28, 28, 30, 170))
            _play_shape(d, w * 0.38, h * 0.3, w * 0.32, h * 0.4, "white")
        self.big_play = _render((big, big), draw_big)

        c = round(30 * sc)

        def draw_check(d, w, h):
            b = w * 0.07
            d.ellipse((0, 0, w - 1, h - 1), fill="white")
            d.ellipse((b, b, w - b, h - b), fill="#0A84FF")
            cx, cy, r = w / 2, h / 2, w / 2 - b
            d.line([(cx - r * 0.45, cy + r * 0.02), (cx - r * 0.1, cy + r * 0.38), (cx + r * 0.48, cy - r * 0.32)],
                   fill="white", width=round(w * 0.09), joint="curve")
        self.check_img = _render((c, c), draw_check)

        lw, lh = round(62 * sc), round(24 * sc)

        def draw_live(d, w, h):
            d.rounded_rectangle((0, 0, w - 1, h - 1), radius=h * 0.3, fill=(28, 28, 30, 170))
            cx, cy, r = h * 0.55, h / 2, h * 0.3
            d.ellipse((cx - r, cy - r, cx + r, cy + r), outline="white", width=round(h * 0.05))
            r2 = r * 0.45
            d.ellipse((cx - r2, cy - r2, cx + r2, cy + r2), fill="white")
            font = ImageFont.truetype("segoeuib.ttf", round(h * 0.48))
            d.text((h * 1.05, cy), "LIVE", fill="white", font=font, anchor="lm")
        self.live_img = _render((lw, lh), draw_live)

    @property
    def item(self):
        return self.g.items[self.order[self.idx]]

    def show(self) -> None:
        self.player.stop()
        self.live_mode = False
        self.broken = False
        self._token += 1
        it = self.item
        d = it.file.mtime
        self.title.configure(text=format_datetime(d))
        kind = tr("video") if it.video else ("Live Photo" if it.live else tr("photo"))
        self.subtitle.configure(text=f"{it.file.name}  ·  {kind}  ·  {self.idx + 1} / {len(self.order)}")
        self.prev_btn.set_enabled(self.idx > 0)
        self.next_btn.set_enabled(self.idx < len(self.order) - 1)

        if it.video:
            self.bottom.pack(fill="x", side="bottom", before=self.canvas)
            self.play_btn.set_kind("play")
            self.bar.set(0)
            self.elapsed.configure(text="0:00")
            self.remaining.configure(text="")
            self.volume.hide()
            self.volume.button.pack_forget()
        else:
            self.volume.hide()
            self.bottom.pack_forget()

        self.full = None
        cached = None if it.video else self.mc.cached_image(it.file.path)
        token = self._token
        if cached is not None:
            self.full = cached
            self._show_image(cached)
            self.canvas.itemconfigure(self.msg_item, text="")
        elif it.video:
            self._show_thumb()
        else:
            self._show_image(None)
            self.after(250, lambda: token == self._token and self.full is None and self._show_thumb())
        self._update_select()
        threading.Thread(target=self._load, args=(token, it), daemon=True).start()
        threading.Thread(target=self._prefetch, args=(token,), daemon=True).start()

    def _toggle_info(self) -> None:
        if self.info_panel:
            self.info_panel.destroy()
            self.info_panel = None
        else:
            self.info_panel = InfoPanel(self, self.g.family, self._toggle_info)
            self._info_shown = None
            self.info_panel.place(relx=1, x=2000, y=60, anchor="ne")
            self._update_info()
            self.info_panel.place(relx=1, x=-16, y=60, anchor="ne")
        self.info_btn.configure(image=self.info_icons[self.info_panel is not None])

    def _update_info(self) -> None:
        f = self.item.file
        info = self.mc.infos.get(f.path)
        if info and info.taken:
            title = format_datetime(info.taken)
            if self.title.cget("text") != title:
                self.title.configure(text=title)
        if self.info_panel and self._info_shown != (f.path, info is not None):
            self._info_shown = (f.path, info is not None)
            self.info_panel.fill(f.name, _fmt_size(f.size), f.mtime, info)

    def _prefetch(self, token: int) -> None:
        for d in (1, -1, 2, -2):
            if token != self._token:
                return
            n = self.idx + d
            if not 0 <= n < len(self.order):
                continue
            it = self.g.items[self.order[n]]
            if not it.video:
                try:
                    self.mc.image(it.file)
                except Exception:
                    pass

    def _load(self, token: int, it) -> None:
        try:
            if it.video:
                self._results.put((token, "video", self.mc.video(it.file)))
                return
            self._results.put((token, "image", self.mc.image(it.file)))
            if it.live:
                self._results.put((token, "live", self.mc.video(it.companions[0])))
        except Exception as e:
            self._results.put((token, "error", str(e)))

    def _ring(self, frac: float) -> ImageTk.PhotoImage:
        pct = int(frac * 100)
        if pct not in self._rings:
            n = round(56 * self.sc)

            def draw(d, w, h):
                lw = w * 0.07
                d.ellipse((0, 0, w - 1, h - 1), fill=(28, 28, 30, 170))
                box = (w * 0.22, h * 0.22, w * 0.78, h * 0.78)
                d.ellipse(box, outline=(255, 255, 255, 70), width=round(lw))
                if pct:
                    d.arc(box, -90, -90 + 3.6 * pct, fill="white", width=round(lw))
            self._rings[pct] = _render((n, n), draw)
        return self._rings[pct]

    def _update_ring(self) -> None:
        it = self.item
        f = it.file if it.video else None
        frac = self.mc.progress.get(f.path) if f else None
        if f is None or self.player.path is not None or frac is None or self.broken:
            self.canvas.itemconfigure(self.ring_item, state="hidden")
            return
        if self.media:
            x0, y0, x1, y1 = self._media_rect()
            self.canvas.coords(self.ring_item, (x0 + x1) / 2, (y0 + y1) / 2)
        else:
            self.canvas.coords(self.ring_item, self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2)
        if self.canvas.itemcget(self.msg_item, "text") == tr("loading"):
            self.canvas.itemconfigure(self.msg_item, text="")
        self.canvas.itemconfigure(self.ring_item, image=self._ring(frac), state="normal")
        self.canvas.tag_raise(self.ring_item)

    def _poll(self) -> None:
        try:
            while True:
                token, kind, value = self._results.get_nowait()
                if token != self._token:
                    continue
                if kind == "image":
                    self.full = value
                    self._show_image(value)
                    self.canvas.itemconfigure(self.msg_item, text="")
                elif kind == "live":
                    self.player.load(*value)
                    self._place_overlays()
                elif kind == "video" and "Video:" not in value[1]:
                    self.broken = True
                    self.bottom.pack_forget()
                    self.canvas.itemconfigure(self.img_item, image="")
                    self.media = None
                    self._place_overlays()
                    self.canvas.itemconfigure(self.msg_item, text=tr("video_broken"))
                elif kind == "video":
                    self.player.load(*value)
                    self.media = (*self.player.size, False)
                    self.canvas.itemconfigure(self.msg_item, text="")
                    self.remaining.configure(text=f"-{_fmt_time(self.player.duration)}")
                    if self.player.has_audio:
                        self.volume.button.pack(side="left", padx=(0, 4), before=self.elapsed)
                    self.player.play()
                    self._sync_controls()
                elif kind == "error":
                    self.canvas.itemconfigure(self.msg_item, text=tr("load_failed", err=value))
        except queue.Empty:
            pass
        if self.winfo_exists():
            self._update_ring()
            self._update_info()
            self.after(30, self._poll)

    def _show_thumb(self) -> None:
        thumb = self.g.pil.get(self.order[self.idx])
        self._show_image(thumb.convert("RGB") if thumb else None)
        self.canvas.itemconfigure(self.msg_item, text=tr("loading") if thumb is None else "")

    def _show_image(self, img: Image.Image | None) -> None:
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.canvas.coords(self.img_item, cw / 2, ch / 2)
        self.canvas.coords(self.msg_item, cw / 2, ch / 2)
        if img is None or cw < 10 or ch < 10:
            self.canvas.itemconfigure(self.img_item, image="")
            self.media = None
            self._place_overlays()
            return
        self.media = (img.width, img.height, img is not self.full)
        x0, y0, x1, y1 = self._media_rect()
        size = (max(1, int(x1 - x0)), max(1, int(y1 - y0)))
        self._photo = ImageTk.PhotoImage(img.resize(size, Image.LANCZOS))
        self.canvas.itemconfigure(self.img_item, image=self._photo)
        self._place_overlays()

    def _media_rect(self) -> tuple[float, float, float, float]:
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        w, h, capped = self.media
        scale = min(cw / w, ch / h)
        if capped:
            scale = min(scale, 4)
        dw, dh = w * scale, h * scale
        return (cw - dw) / 2, (ch - dh) / 2, (cw + dw) / 2, (ch + dh) / 2

    def _place_overlays(self) -> None:
        c = self.canvas
        if self.media is None:
            for item in (self.check_item, self.live_item, self.big_item):
                c.itemconfigure(item, state="hidden")
            return
        x0, y0, x1, y1 = self._media_rect()
        m = round(12 * self.sc)
        it = self.item
        c.coords(self.check_item, x1 - m, y0 + m)
        c.itemconfigure(self.check_item, state="normal" if self.order[self.idx] in self.g.sel else "hidden")
        c.coords(self.live_item, x0 + m, y0 + m)
        c.itemconfigure(self.live_item, state="normal" if it.live and self.player.path else "hidden")
        c.coords(self.big_item, (x0 + x1) / 2, (y0 + y1) / 2)
        show_big = it.video and self.player.path is not None and not self.player.playing
        c.itemconfigure(self.big_item, state="normal" if show_big else "hidden")
        for item in (self.check_item, self.live_item, self.big_item):
            c.tag_raise(item)

    def _on_resize(self, _e=None) -> None:
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(80, self._redraw)

    def _redraw(self) -> None:
        self._resize_job = None
        if self.broken:
            self.canvas.coords(self.msg_item, self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2)
        elif self.player.playing:
            self.player.pause()
            self.player.play()
            self._place_overlays()
        elif self.item.video and self.player.path:
            self.player.show_frame(self.player.pos)
            self._place_overlays()
        elif not self.live_mode:
            thumb = self.g.pil.get(self.order[self.idx])
            self._show_image(self.full or (thumb.convert("RGB") if thumb else None))

    def _play_pause(self) -> None:
        it = self.item
        if not (it.video or it.live) or self.player.path is None:
            return
        if self.player.playing:
            self.player.pause()
        else:
            self.live_mode = it.live
            self.player.play()
        self._sync_controls()

    def _sync_controls(self) -> None:
        self.play_btn.set_kind("pause" if self.player.playing else "play")
        self._place_overlays()

    def _seek(self, e) -> None:
        if not self.item.video or not self.player.path:
            return
        frac = min(1.0, max(0.0, e.x / max(1, self.bar.winfo_width())))
        was_playing = self.player.playing
        self.player.pause()
        self.player.pos = frac * self.player.duration
        self._on_tick(self.player.pos, self.player.duration)
        if was_playing:
            self.player.play()
        else:
            self.player.show_frame(self.player.pos)
        self._sync_controls()

    def _on_tick(self, pos: float, dur: float) -> None:
        self.bar.set(pos / dur if dur else 0)
        self.elapsed.configure(text=_fmt_time(pos))
        self.remaining.configure(text=f"-{_fmt_time(dur - pos)}")

    def _on_end(self) -> None:
        if self.item.live:
            self.live_mode = False
            self.player.pos = 0
            self._show_image(self.full)
        self._sync_controls()

    def _update_select(self) -> None:
        on = self.order[self.idx] in self.g.sel
        self.sel_btn.configure(text=tr("deselect" if on else "select"))
        self._place_overlays()

    def _toggle_select(self) -> None:
        i = self.order[self.idx]
        self.g._set_many([i], i not in self.g.sel)
        self._update_select()

    def step(self, d: int) -> None:
        n = self.idx + d
        if 0 <= n < len(self.order):
            self.idx = n
            self.show()

    def close(self) -> None:
        self.player.stop()
        self._token += 1
        for key in ("<Escape>", "<Left>", "<Right>", "<space>"):
            self.g.unbind(key)
        self.g.preview = None
        set_system_volume(1.0)
        self.destroy()
        self.cover.destroy()
