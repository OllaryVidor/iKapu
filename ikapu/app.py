from __future__ import annotations

import ctypes
import json
import os
import queue
import re
import sys
import threading
import time
import tkinter.font as tkfont
import webbrowser
from pathlib import Path
from tkinter import filedialog
from urllib.parse import urlencode

import customtkinter as ctk

from . import __version__, updater
from .alert import Alert
from .crossfade import crossfade
from .device import DeviceError, IPhone, apple_service_running, find_apple_app, is_connected, is_plugged_in
from .gallery import Gallery, build_items
from .texts import t as tr
from .preview import cleanup_stale
from .widgets import ChildWindow, IOSSwitch, paint_titlebar, set_icon, theme_icon
from .theme import *  # noqa: F403
from .transfer import Options, Progress, Summary, Transfer, _fmt_size, load_state

APP_NAME = "iKapu"
SETTINGS = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME / "settings.json"
REPO_URL = "https://github.com/OllaryVidor/iKapu"
UPDATE_HELP_URL = f"{REPO_URL}#how-do-i-update-ikapu"
REPLUG_AFTER = 20
APPLE_STORE_URL = "ms-windows-store://pdp/?ProductId=9NP83LWLPZ9K"


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS.read_text("utf-8"))
    except Exception:
        return {}


def saved_theme(cfg: dict) -> str:
    return cfg.get("theme") if cfg.get("theme") in ("light", "dark") else "system"


def save_settings(data: dict) -> None:
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")


class App(ctk.CTk):
    def __init__(self, update_failed: bool = False) -> None:
        super().__init__()
        cfg = load_settings()
        self.theme = saved_theme(cfg)
        ctk.set_appearance_mode(self.theme)
        self.title(APP_NAME)
        h = min(760, self.winfo_screenheight() - 90)
        self.geometry(f"600x{h}+{max(0, (self.winfo_screenwidth() - 600) // 2)}+20")
        self.minsize(520, 600)
        self.configure(fg_color=BG)
        set_icon(self)

        families = set(tkfont.families())
        self.family = next((f for f in ("SF Pro Display", "Segoe UI Variable Display", "Segoe UI")
                            if f in families), "Arial")

        self.phone = IPhone()
        self.events: queue.Queue = queue.Queue()
        self.transfer: Transfer | None = None
        self.connecting = False
        self.scanned = False
        self.ready = False
        self.result_shown = False
        self.speed_ref: tuple[float, int] | None = None
        self.speed = 0.0
        self.files: list = []
        self.selection: set[str] | None = None
        self.gallery: Gallery | None = None

        self.log_lines: list[tuple[str, str]] = []
        self.log_win = None

        self.dest = ctk.StringVar(value=cfg.get("dest", str(Path.home() / "Pictures" / "iPhone")))
        self.convert = ctk.BooleanVar(value=cfg.get("convert", True))
        self.keep = ctk.BooleanVar(value=cfg.get("keep_originals", True))
        self.sort = ctk.BooleanVar(value=cfg.get("sort_by_month", True))

        self.last_phone = None
        self.fit_job = None
        self.msg_job = None
        self.fading = False
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._pump)
        self.unseen_since: float | None = None
        threading.Thread(target=self._watch_device, daemon=True).start()

        self.alert: Alert | None = None
        self.update_cancel = threading.Event()
        if update_failed:
            self.after(400, self._update_failed)
        elif updater.is_frozen():
            threading.Thread(target=self._check_update, daemon=True).start()

    def font(self, size: int, weight: str = "normal") -> ctk.CTkFont:
        return ctk.CTkFont(family=self.family, size=size, weight=weight)

    def _section(self, parent, title: str) -> ctk.CTkFrame:
        ctk.CTkLabel(parent, text=title.upper(), font=self.font(12), height=18, text_color=SECONDARY,
                     anchor="w").pack(fill="x", padx=16, pady=(11, 4))
        card = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=12)
        card.pack(fill="x")
        return card

    def _separator(self, card) -> None:
        ctk.CTkFrame(card, height=1, fg_color=SEPARATOR, corner_radius=0).pack(fill="x", padx=(16, 0))

    def _switch_row(self, card, text: str, hint: str, var: ctk.BooleanVar, command=None) -> IOSSwitch:
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=7)
        sw = IOSSwitch(row, variable=var, command=command or self._on_opt, bg=CARD, on=GREEN, off=SWITCH_OFF)
        sw.pack(side="right", padx=(12, 0))
        txt = ctk.CTkFrame(row, fg_color="transparent")
        txt.pack(side="left", fill="x", expand=True)
        sw.title = ctk.CTkLabel(txt, text=text, font=self.font(15), text_color=LABEL, anchor="w", height=24)
        sw.title.pack(fill="x")
        sw.hint = ctk.CTkLabel(txt, text=hint, font=self.font(12), height=18, text_color=SECONDARY, anchor="w",
                               justify="left", wraplength=400)
        sw.hint.pack(fill="x")
        return sw

    def _link(self, parent, text: str, command) -> ctk.CTkButton:
        return ctk.CTkButton(parent, text=text, command=command, font=self.font(15), width=10,
                             fg_color="transparent", hover_color=CARD, text_color=BLUE,
                             text_color_disabled=SECONDARY)

    def _build(self) -> None:
        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0,
                                             scrollbar_button_color=GRAY_DOT,
                                             scrollbar_button_hover_color=SECONDARY)
        self.scroll._scrollbar.configure(width=10)
        self.scroll.pack(fill="both", expand=True)
        wrap = ctk.CTkFrame(self.scroll, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=22, pady=(0, 10))
        wrap.bind("<Configure>", self._queue_fit)
        self.scroll._parent_canvas.bind("<Configure>", self._queue_fit, add="+")

        head = ctk.CTkFrame(wrap, fg_color="transparent")
        head.pack(fill="x", padx=16, pady=(12, 0))
        ctk.CTkLabel(head, text=tr("tagline"), font=self.font(14), height=20, text_color=LABEL).pack(side="left")
        theme_btn = ctk.CTkLabel(head, text="", image=theme_icon(*BLUE), width=24, height=20, cursor="hand2")
        theme_btn.pack(side="right")
        theme_btn.bind("<Button-1>", self._toggle_theme)
        card = self._section(wrap, tr("sec_device"))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=12)
        self.dot = ctk.CTkLabel(row, text="●", font=self.font(16), text_color=GRAY_DOT, width=18)
        self.dot.pack(side="left", anchor="n", pady=(1, 0))
        self.install_btn = self._link(row, tr("install"), self._apple_action)
        txt = ctk.CTkFrame(row, fg_color="transparent")
        txt.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.dev_title = ctk.CTkLabel(txt, text=tr("dev_none"), font=self.font(15, "bold"),
                                      text_color=LABEL, anchor="w", height=24)
        self.dev_title.pack(fill="x")
        self.dev_sub = ctk.CTkLabel(txt, text=tr("dev_none_sub"), font=self.font(13), height=18,
                                    text_color=SECONDARY, anchor="w", justify="left", wraplength=480)
        self.dev_sub.pack(fill="x")

        card = self._section(wrap, tr("sec_what"))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=10)
        row.pack_configure(pady=10)
        self.pick_btn = self._link(row, tr("choose"), self._open_gallery)
        self.pick_btn.pack(side="right")
        self.reset_btn = self._link(row, tr("reset_new"), self._reset_selection)
        txt = ctk.CTkFrame(row, fg_color="transparent")
        txt.pack(side="left", fill="x", expand=True)
        self.sel_title = ctk.CTkLabel(txt, text="", font=self.font(15), text_color=LABEL, anchor="w", height=24)
        self.sel_title.pack(fill="x")
        self.sel_hint = ctk.CTkLabel(txt, text=tr("all_new_hint"), font=self.font(12), height=18,
                                     text_color=SECONDARY, anchor="w")
        self.sel_hint.pack(fill="x")
        self.sel_sub = ctk.CTkLabel(txt, text="", font=self.font(12), height=18, text_color=SECONDARY, anchor="w")
        self.sel_sub.pack(fill="x")

        card = self._section(wrap, tr("sec_dest"))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=12)
        self.browse_btn = self._link(row, tr("change"), self._browse)
        self.browse_btn.pack(side="right")
        self._link(row, tr("open"), self._open_dest).pack(side="right", padx=(0, 4))
        txt = ctk.CTkFrame(row, fg_color="transparent")
        txt.pack(side="left", fill="x", expand=True)
        self.dest_label = ctk.CTkLabel(txt, text="", font=self.font(15), text_color=LABEL, anchor="w", height=24)
        self.dest_label.pack(fill="x")

        card = self._section(wrap, tr("sec_settings"))
        self.orig_only = ctk.BooleanVar(value=not self.convert.get())
        self.sw_convert = self._switch_row(
            card, tr("opt_win"), tr("opt_win_hint"),
            self.convert, lambda: self._on_mode(self.convert.get()))
        self._separator(card)
        self.sw_keep = self._switch_row(
            card, tr("opt_keep"), "", self.keep)
        self._separator(card)
        self.sw_orig = self._switch_row(
            card, tr("opt_orig"), tr("opt_orig_hint"),
            self.orig_only, lambda: self._on_mode(not self.orig_only.get()))
        self._separator(card)
        self.sw_sort = self._switch_row(card, tr("opt_sort"), tr("opt_sort_hint"), self.sort)
        self._show_dest()

        self.start_btn = ctk.CTkButton(wrap, text=tr("start"), height=46, corner_radius=23,
                                       font=self.font(17, "bold"), fg_color=BLUE, hover_color=BLUE_HOVER,
                                       text_color="#FFFFFF", text_color_disabled=("#FFFFFF", "#8D8D93"),
                                       command=self._start_or_stop)
        self.start_btn.pack(fill="x", pady=(14, 0))

        card = self._section(wrap, tr("sec_status"))
        self.status_top = top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=9)
        self.stage = ctk.CTkLabel(top, text=tr("waiting"), font=self.font(15),
                                  text_color=LABEL, anchor="w", height=36)
        self.stage.pack(side="left", fill="x", expand=True)

        self.prog_box = ctk.CTkFrame(card, fg_color="transparent")
        self.bar = ctk.CTkProgressBar(self.prog_box, height=6, corner_radius=3,
                                      progress_color=BLUE, fg_color=SEPARATOR)
        self.bar.set(0)
        self.bar.pack(fill="x")
        self.stats = ctk.CTkLabel(self.prog_box, text="", font=self.font(12), height=18, text_color=SECONDARY, anchor="w")
        self.stats.pack(fill="x", pady=(4, 0))

        self.msg_row = ctk.CTkFrame(card, fg_color="transparent")
        self.log_btn = self._link(top, tr("log"), self._open_log)
        self.last_msg = ctk.CTkLabel(self.msg_row, text="", font=self.font(12), height=18, anchor="w")
        self.last_msg.pack(side="left", fill="x", expand=True)

        foot = ctk.CTkFrame(wrap, fg_color="transparent")
        foot.pack(fill="x", padx=16, pady=(8, 0))
        for key, command in (("readme", self._open_readme), ("feedback", self._open_feedback),
                             ("support", self._open_support)):
            link = ctk.CTkLabel(foot, text=tr(key), font=self.font(12), height=18, text_color=BLUE, cursor="hand2")
            link.pack(side="left", padx=(0, 16))
            link.bind("<Button-1>", command)
        ctk.CTkLabel(foot, text=f"v{__version__}", font=self.font(12), height=18,
                     text_color=SECONDARY).pack(side="right")

        self._set_start_enabled(False)
        self._on_opt()
        self._update_selection_ui()

    def _toggle_theme(self, _e=None) -> None:
        if self.fading:
            return
        self.fading = True
        mode = "light" if ctk.get_appearance_mode() == "Dark" else "dark"
        system = "dark" if ctk.AppearanceModeTracker.detect_appearance_mode() == 1 else "light"
        self.theme = "system" if mode == system else mode
        self._persist()
        crossfade(self, lambda: ctk.set_appearance_mode(self.theme), self._theme_done)

    def _theme_done(self) -> None:
        self.fading = False

    def _windows_set_titlebar_color(self, color_mode: str) -> None:
        if not self._window_exists:
            super()._windows_set_titlebar_color(color_mode)
            return
        paint_titlebar(self, color_mode)

    def _open_readme(self, _e=None) -> None:
        webbrowser.open(f"{REPO_URL}#readme")

    def _open_support(self, _e=None) -> None:
        webbrowser.open(f"{REPO_URL}#support-ikapu")

    def _open_feedback(self, _e=None) -> None:
        build = sys.getwindowsversion().build
        info = [f"{APP_NAME} {__version__}", f"Windows {11 if build >= 22000 else 10} ({build})"]
        if self.last_phone:
            info += [self.last_phone.model, f"iOS {self.last_phone.ios}"]
        body = tr("feedback_body", info=" · ".join(info))
        webbrowser.open(f"{REPO_URL}/issues/new?{urlencode({'body': body})}")

    def _show_dest(self) -> None:
        path = self.dest.get()
        self.dest_label.configure(text=path if len(path) <= 40 else "…" + path[-39:])
        self.sw_keep.hint.configure(text=tr("opt_keep_hint", folder=tr("originals_folder")))

    def _on_opt(self) -> None:
        self._sync_format()
        self._persist()

    def _on_mode(self, convert: bool) -> None:
        self.convert.set(convert)
        self.orig_only.set(not convert)
        if not convert:
            self.keep.set(False)
        for sw in (self.sw_convert, self.sw_orig, self.sw_keep):
            sw.refresh()
        self._on_opt()

    def _sync_format(self, busy: bool | None = None) -> None:
        busy = bool(self.transfer) if busy is None else busy
        conv = self.convert.get()
        self.sw_keep.configure(state="normal" if conv and not busy else "disabled")
        self.sw_keep.title.configure(text_color=LABEL if conv else SECONDARY)

    def _persist(self) -> None:
        data = {"dest": self.dest.get(), "convert": self.convert.get(), "keep_originals": self.keep.get(),
                "sort_by_month": self.sort.get(), "theme": self.theme}
        save_settings(data)

    def _browse(self) -> None:
        path = filedialog.askdirectory(initialdir=self.dest.get(), title=tr("dest_dialog"))
        if path:
            self.dest.set(str(Path(path)))
            self._show_dest()
            self._persist()
            self._update_selection_ui()

    def _open_dest(self) -> None:
        p = Path(self.dest.get())
        p.mkdir(parents=True, exist_ok=True)
        os.startfile(p)

    def _log(self, msg: str, level: str = "info") -> None:
        line = f"{time.strftime('%H:%M')}  {msg}"
        self.log_lines.append((line, level))
        self._show_message(line, level)
        if self.log_win and self.log_win.winfo_exists():
            self._append_log(line, level)

    def _show_message(self, line: str, level: str) -> None:
        msg = line.split("  ", 1)[1]
        if not self.msg_row.winfo_manager():
            self.msg_row.pack(fill="x", padx=16, pady=(0, 10))
            self.log_btn.pack(side="right")
        if self.msg_job:
            self.after_cancel(self.msg_job)
            self.msg_job = None
        if self.transfer and level in ("ok", "info"):
            self.msg_job = self.after(6000, self._clear_message)
        short = self._shorten(re.sub(r" \([^()]*\)", "", msg))
        self.last_msg.configure(text=short, text_color=LOG_COLORS[level] if level != "info" else SECONDARY)

    def _shorten(self, text: str) -> str:
        font = self.last_msg.cget("font")
        room = 600 - 2 * 22 - 2 * 16 - 20
        if font.measure(text) <= room:
            return text
        while text and font.measure(text + "…") > room:
            text = text[:-1]
        return text.rstrip() + "…"

    def _clear_message(self) -> None:
        self.msg_job = None
        self.last_msg.configure(text="")

    def _open_log(self) -> None:
        if self.log_win and self.log_win.winfo_exists():
            self.log_win.lift()
            return
        self.log_win = ChildWindow(self)
        self.log_win.title(tr("log"))
        set_icon(self.log_win)
        self.log_win.geometry("560x380")
        self.log_win.configure(fg_color=BG)
        self.log_box = ctk.CTkTextbox(self.log_win, font=ctk.CTkFont(family="Consolas", size=12),
                                      fg_color=CARD, text_color=LABEL, wrap="word", corner_radius=12)
        self.log_box.pack(fill="both", expand=True, padx=16, pady=16)
        for level, color in LOG_COLORS.items():
            self.log_box.tag_config(level, foreground=color)
        for line, level in self.log_lines:
            self._append_log(line, level)

    def _append_log(self, line: str, level: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", line + "\n", level if level != "info" else "")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _set_device(self, state: str, detail=None) -> None:
        ready = state == "ok"
        if state == "open":
            self.apple_target = detail[1]
            detail = tr("dev_open_sub", app=detail[0])
        elif state == "apple":
            self.apple_target = APPLE_STORE_URL
        if ready:
            title = detail.name
            sub = "  ·  ".join(x for x in (detail.model, f"iOS {detail.ios}", tr("dev_connected")) if x)
        else:
            title = tr(f"dev_{state}")
            sub = detail or tr(f"dev_{state}_sub")
        color = GREEN if ready else GRAY_DOT if state == "none" else ORANGE
        self.dev_title.configure(text=title)
        self.dev_sub.configure(text=sub)
        self.dot.configure(text_color=color)
        if state in ("apple", "open"):
            self.install_btn.configure(text=tr("install" if state == "apple" else "open_app"))
            self.install_btn.pack(side="right")
        else:
            self.install_btn.pack_forget()
        if not self.transfer:
            self._set_start_enabled(ready)
            if ready != self.ready or not self.result_shown:
                self.result_shown = False
                self.stage.configure(text=tr("ready") if ready else tr("waiting"))
        self.ready = ready

    def _update_selection_ui(self) -> None:
        self.pick_btn.configure(state="normal" if self.files and not self.transfer else "disabled")
        if not self.files:
            self.reset_btn.pack_forget()
            self.sel_sub.pack_forget()
            self.sel_hint.pack(fill="x")
            self.sel_title.configure(text=tr("all_new"))
            return
        self.sel_sub.pack(fill="x")
        items = build_items(self.files, load_state(self.phone.info.udid))
        if self.selection is None:
            self.reset_btn.pack_forget()
            self.sel_hint.pack(fill="x", before=self.sel_sub)
            new = [it for it in items if not it.done]
            self.sel_title.configure(text=tr("all_new"))
            self.sel_sub.configure(
                text=f"{tr('items', n=len(new))}  ·  {_fmt_size(sum(it.size for it in new))}" if new
                else tr("no_new"))
        else:
            self.sel_hint.pack_forget()
            chosen = [it for it in items if it.file.path in self.selection]
            self.reset_btn.pack(side="right", padx=(0, 4))
            self.sel_title.configure(text=tr("chosen_items", n=len(chosen)))
            self.sel_sub.configure(text=_fmt_size(sum(it.size for it in chosen)))

    def _open_gallery(self) -> None:
        if self.gallery or not self.files:
            return
        items = build_items(self.files, load_state(self.phone.info.udid))
        self.gallery = Gallery(self, self.phone, items, self.selection or set(), self.family,
                               on_done=self._gallery_done)
        self.gallery.bind("<Destroy>", self._gallery_closed, add="+")

    def _gallery_closed(self, e) -> None:
        if e.widget is self.gallery:
            self.gallery = None

    def _gallery_done(self, chosen: set[str] | None) -> None:
        self.selection = chosen
        self._update_selection_ui()

    def _reset_selection(self) -> None:
        self.selection = None
        self._update_selection_ui()

    def _set_start_enabled(self, on: bool) -> None:
        self.start_btn.configure(state="normal" if on else "disabled",
                                 fg_color=BLUE if on else BLUE_DISABLED)

    def _watch_device(self) -> None:
        while True:
            if not self.transfer and not self.connecting:
                present = is_connected()
                if present:
                    self.unseen_since = None
                if present and (self.phone.info is None or not self.scanned):
                    self.connecting = True
                    try:
                        if self.phone.info is None:
                            self.events.put(("device", "connecting"))
                            self.phone.connect()
                        files = self.phone.scan_media()
                        self.last_phone = self.phone.info
                        self.events.put(("device", "ok", self.phone.info))
                        self.events.put(("files", files))
                        self.scanned = True
                    except DeviceError as e:
                        self.events.put(("device", "error", str(e)))
                    except Exception:
                        self.phone.close()
                        self.phone.info = None
                    finally:
                        self.connecting = False
                elif not present:
                    self.scanned = False
                    if self.phone.info is not None:
                        self.phone.close()
                        self.phone.info = None
                        self.events.put(("files", []))
                    self.events.put(self._apple_state())
            time.sleep(2)

    def _apple_state(self) -> tuple:
        if apple_service_running():
            if not is_plugged_in():
                self.unseen_since = None
                return "device", "none"
            self.unseen_since = self.unseen_since or time.monotonic()
            waited = time.monotonic() - self.unseen_since
            return "device", "detecting" if waited < REPLUG_AFTER else "replug"
        self.unseen_since = None
        app = find_apple_app()
        return ("device", "open", app) if app else ("device", "apple")

    def _apple_action(self) -> None:
        try:
            os.startfile(self.apple_target)
        except OSError:
            os.startfile(APPLE_STORE_URL)

    def _start_or_stop(self) -> None:
        if self.transfer:
            self.transfer.cancel()
            self.start_btn.configure(text=tr("stopping"), state="disabled")
            return
        opts = Options(dest=Path(self.dest.get()), convert=self.convert.get(),
                       keep_originals=self.keep.get(), sort_by_month=self.sort.get(),
                       only=self.selection)
        self.transfer = Transfer(
            self.phone, opts,
            on_progress=lambda p: self.events.put(("progress", Progress(**vars(p)))),
            on_log=lambda m, lvl: self.events.put(("log", m, lvl)),
        )
        self._lock_ui(True)
        self.speed_ref = None
        self.speed = 0.0
        self.bar.set(0)
        self.stats.configure(text="")
        self.prog_box.pack(fill="x", padx=16, pady=(0, 8), after=self.status_top)
        self._log(tr("log_start"))
        self.after(50, lambda: self.scroll._parent_canvas.yview_moveto(1))
        threading.Thread(target=self._run_transfer, daemon=True).start()

    def _run_transfer(self) -> None:
        try:
            self.events.put(("done", self.transfer.run(), None))
        except Exception as e:
            self.events.put(("done", None, str(e)))

    def _lock_ui(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        self.browse_btn.configure(state=state)
        self.pick_btn.configure(state="disabled" if busy or not self.files else "normal")
        self.reset_btn.configure(state=state)
        self.sw_convert.configure(state=state)
        self.sw_orig.configure(state=state)
        self.sw_sort.configure(state=state)
        self._sync_format(busy)
        if busy:
            self.start_btn.configure(text=tr("stop"), fg_color=RED, hover_color=RED)
        else:
            self.start_btn.configure(text=tr("start"), hover_color=BLUE_HOVER)
            self._set_start_enabled(self.phone.info is not None)

    def _queue_fit(self, _e=None) -> None:
        if self.fit_job:
            self.after_cancel(self.fit_job)
        self.fit_job = self.after(60, self._fit_scrollbar)

    def _fit_scrollbar(self) -> None:
        self.fit_job = None
        canvas = self.scroll._parent_canvas
        bbox = canvas.bbox("all")
        fits = not bbox or bbox[3] - bbox[1] <= canvas.winfo_height()
        if fits:
            self.scroll._scrollbar.grid_remove()
            canvas.yview_moveto(0)
        else:
            self.scroll._scrollbar.grid()

    def _show_progress(self, p: Progress) -> None:
        self.last_progress = p
        self.stage.configure(text=p.stage)
        if not p.total_bytes:
            return
        self.bar.set(p.done_bytes / p.total_bytes)
        now = time.monotonic()
        if self.speed_ref is None:
            self.speed_ref = (now, p.done_bytes)
        elif now - self.speed_ref[0] >= 1:
            inst = (p.done_bytes - self.speed_ref[1]) / (now - self.speed_ref[0])
            self.speed = inst if not self.speed else 0.7 * self.speed + 0.3 * inst
            self.speed_ref = (now, p.done_bytes)
        parts = [tr("files_progress", done=p.done_files, total=p.total_files),
                 f"{_fmt_size(p.done_bytes)} / {_fmt_size(p.total_bytes)}"]
        if self.speed > 0:
            parts.append(f"{_fmt_size(self.speed)}/s")
            parts.append(tr("eta", time=_fmt_eta((p.total_bytes - p.done_bytes) / self.speed)))
        self.stats.configure(text="  ·  ".join(parts))

    def _finish(self, s: Summary | None, err: str | None) -> None:
        self.transfer = None
        if s and not s.cancelled and not s.failed:
            self.selection = None
        self._lock_ui(False)
        self._update_selection_ui()
        if err:
            self.stage.configure(text=tr("failed_title"))
            self.result_shown = True
            self._log(err, "error")
            return
        if not s.cancelled:
            self.bar.set(1)
        p = getattr(self, "last_progress", None)
        if p and p.total_files:
            self.stats.configure(text=f"{tr('files_progress', done=p.done_files, total=p.total_files)}  ·  {_fmt_size(p.done_bytes)}")
        if s.cancelled:
            text = tr("done_cancelled", n=s.copied)
        elif s.copied or s.failed:
            text = tr("done_copied", n=s.copied)
        else:
            text = tr("done_nothing")
        self.stage.configure(text=text)
        self.result_shown = True
        msg = tr("sum_copied", copied=s.copied, converted=s.converted)
        if s.failed:
            msg += tr("sum_failed", n=s.failed)
        self._log(msg, "error" if s.failed else "ok")
        if s.hdr_kept:
            self._log(tr("sum_hdr", n=s.hdr_kept, folder=tr("originals_folder")), "info")

    def _pump(self) -> None:
        last_progress = None
        try:
            while True:
                ev = self.events.get_nowait()
                kind = ev[0]
                if kind == "progress":
                    last_progress = ev[1]
                elif kind == "log":
                    self._log(ev[1], ev[2])
                elif kind == "update":
                    self._offer_update(ev[1])
                elif kind == "update_progress":
                    if self.alert and self.alert.progress is not None:
                        self.alert.set_progress(ev[1])
                elif kind == "update_failed":
                    self._update_failed()
                elif kind == "update_ready":
                    updater.start_swap(ev[1])
                    self._on_close()
                    return
                elif kind == "device":
                    self._set_device(*ev[1:])
                elif kind == "files":
                    self.files = ev[1]
                    if not self.files:
                        self.selection = None
                        if self.gallery:
                            self.gallery._close()
                    self._update_selection_ui()
                elif kind == "done":
                    if last_progress:
                        self._show_progress(last_progress)
                        last_progress = None
                    self._finish(ev[1], ev[2])
        except queue.Empty:
            pass
        if last_progress:
            self._show_progress(last_progress)
        self.after(100, self._pump)

    def _check_update(self) -> None:
        up = updater.check()
        if up:
            self.events.put(("update", up))

    def _offer_update(self, up: updater.Update) -> None:
        if self.transfer or self.gallery or self.alert:
            return
        self.alert = Alert(self, self.family)
        self.alert.show(tr("upd_title", v=up.version), tr("upd_text", size=_fmt_size(up.size)),
                        [(tr("upd_later"), False, self._close_alert), (tr("upd_now"), True, lambda: self._update(up))])

    def _close_alert(self) -> None:
        if self.alert:
            self.alert.destroy()
            self.alert = None

    def _update(self, up: updater.Update) -> None:
        if not updater.can_self_update():
            self._download_page()
            return
        self.update_cancel.clear()
        self.alert.show(tr("upd_downloading"), "", [(tr("upd_cancel"), False, self._cancel_update)], progress=0.0)
        threading.Thread(target=self._run_update, args=(up,), daemon=True).start()

    def _run_update(self, up: updater.Update) -> None:
        try:
            stage = updater.download(up, lambda v: self.events.put(("update_progress", v)), self.update_cancel)
            self.events.put(("update_ready", stage))
        except updater.UpdateCancelled:
            pass
        except Exception:
            if not self.update_cancel.is_set():
                self.events.put(("update_failed",))

    def _cancel_update(self) -> None:
        self.update_cancel.set()
        self._close_alert()

    def _update_failed(self) -> None:
        if not self.alert:
            self.alert = Alert(self, self.family)
        self.alert.show(tr("upd_failed"), tr("upd_failed_text", v=__version__),
                        [(tr("upd_close"), False, self._close_alert), (tr("upd_download"), True, self._download_page)],
                        link=(tr("upd_help"), tr("readme"), lambda: webbrowser.open(UPDATE_HELP_URL)))

    def _download_page(self) -> None:
        webbrowser.open(f"{REPO_URL}/releases/latest")
        self._close_alert()

    def _on_close(self) -> None:
        self.update_cancel.set()
        if self.transfer:
            self.transfer.cancel()
        self.phone.close()
        self.destroy()


def _fmt_eta(sec: float) -> str:
    if sec < 60:
        return tr("eta_s", s=int(sec))
    if sec < 3600:
        return tr("eta_m", m=int(sec // 60))
    return tr("eta_h", h=int(sec // 3600), m=int(sec % 3600 // 60))


def _already_running() -> bool:
    k32, u32 = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.windll.user32
    global _instance_mutex
    _instance_mutex = k32.CreateMutexW(None, False, "Local\\iKapu.single_instance")
    if ctypes.get_last_error() != 183:
        return False
    hwnd = u32.FindWindowW(None, APP_NAME)
    if hwnd:
        u32.ShowWindow(hwnd, 9)
        u32.SetForegroundWindow(hwnd)
    return True


def _finish_update(target: str, pid: str) -> None:
    ctk.set_appearance_mode(saved_theme(load_settings()))
    win = ctk.CTk()
    win.title(tr("upd_installing"))
    win.geometry(f"340x130+{(win.winfo_screenwidth() - 340) // 2}+{(win.winfo_screenheight() - 130) // 3}")
    win.resizable(False, False)
    win.configure(fg_color=BG)
    win.protocol("WM_DELETE_WINDOW", lambda: None)
    set_icon(win)
    ctk.CTkLabel(win, text=tr("upd_installing"), font=("Segoe UI", 16, "bold"), text_color=LABEL).pack(pady=(24, 0))
    ctk.CTkLabel(win, text=tr("upd_installing_text"), font=("Segoe UI", 13), text_color=SECONDARY).pack()
    bar = ctk.CTkProgressBar(win, height=6, width=280, progress_color=BLUE, fg_color=SEPARATOR, mode="indeterminate")
    bar.pack(pady=12)
    bar.start()
    worker = threading.Thread(target=updater.finish_update, args=(Path(target), int(pid)))
    worker.start()

    def poll() -> None:
        if worker.is_alive():
            win.after(100, poll)
        else:
            win.destroy()
    poll()
    win.mainloop()


def main() -> None:
    if len(sys.argv) == 4 and sys.argv[1] == updater.SWAP_ARG:
        _finish_update(sys.argv[2], sys.argv[3])
        return
    if _already_running():
        return
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("iKapu")
    cleanup_stale()
    updater.cleanup()
    App(update_failed=updater.FAILED_ARG in sys.argv).mainloop()
