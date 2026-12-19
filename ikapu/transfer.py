from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import convert
from .device import IPhone, RemoteFile, is_connected
from .texts import t as tr

RETRIES = 3


@dataclass
class Options:
    dest: Path
    convert: bool = True
    keep_originals: bool = True
    sort_by_month: bool = True
    only: set[str] | None = None


@dataclass
class Progress:
    done_bytes: int = 0
    total_bytes: int = 0
    done_files: int = 0
    total_files: int = 0
    stage: str = ""


@dataclass
class Summary:
    copied: int = 0
    converted: int = 0
    skipped: int = 0
    failed: int = 0
    cancelled: bool = False
    hdr_kept: int = 0


class Cancelled(Exception):
    pass


class Transfer:
    def __init__(self, phone: IPhone, opts: Options,
                 on_progress: Callable[[Progress], None],
                 on_log: Callable[[str, str], None]) -> None:
        self.phone = phone
        self.opts = opts
        self.on_progress = on_progress
        self.log = on_log
        self.cancel_event = threading.Event()
        self.hdr_kept = 0
        self.p = Progress()
        self.meta_dir = opts.dest / ".ikapu"
        self.tmp_dir = self.meta_dir / "tmp"
        self.udid = phone.info.udid
        self.state_file = state_path(self.udid)
        self.state: dict[str, str] = {}

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> Summary:
        s = Summary()
        try:
            self._prepare()
            self.p.stage = tr("tr_scan")
            self.on_progress(self.p)
            files = self.phone.scan_media()
            if self.opts.only is not None:
                new = [f for f in files if f.path in self.opts.only]
            else:
                new = [f for f in files if file_key(f) not in self.state]
            s.skipped = len(files) - len(new) if self.opts.only is None else 0
            if s.skipped:
                self.log(tr("tr_skipped", n=s.skipped), "info")
            if not new:
                self.log(tr("tr_none"), "ok")
                return s

            self.p.total_files = len(new)
            self.p.total_bytes = sum(f.size for f in new)
            self._check_space(self.p.total_bytes)
            self.log(tr("tr_new", n=len(new), size=_fmt_size(self.p.total_bytes)), "info")

            for group in self._groups(new):
                self._check_cancel()
                self._process_group(group, s)
                self._save_state()
        except Cancelled:
            s.cancelled = True
            self.log(tr("tr_cancelled"), "warn")
        finally:
            self._save_state()
            shutil.rmtree(self.tmp_dir, ignore_errors=True)
        s.hdr_kept = self.hdr_kept
        return s

    def _groups(self, files: list[RemoteFile]) -> list[list[RemoteFile]]:
        groups: OrderedDict[str, list[RemoteFile]] = OrderedDict()
        for f in files:
            groups.setdefault(f.group, []).append(f)
        images_first = lambda f: 0 if f.ext not in convert.VIDEO_EXT else 1
        return [sorted(g, key=images_first) for g in groups.values()]

    def _process_group(self, group: list[RemoteFile], s: Summary) -> None:
        local: list[tuple[RemoteFile, Path]] = []
        for f in group:
            path = self._download(f)
            if path is None:
                s.failed += 1
                self.p.done_files += 1
            else:
                local.append((f, path))
        if not local:
            return

        sub = self._subfolder(local) if self.opts.sort_by_month else Path()
        stem = self._free_stem([f for f, _ in local], sub)

        for f, path in local:
            try:
                did_convert = self._place(f, path, sub, stem)
                s.copied += 1
                s.converted += did_convert
                self.state[file_key(f)] = str(self.opts.dest / sub)
            except Exception as e:
                s.failed += 1
                self.log(f"{f.name}: {e}", "error")
            finally:
                path.unlink(missing_ok=True)
            self.p.done_files += 1
            self.on_progress(self.p)

    def _subfolder(self, local: list[tuple[RemoteFile, Path]]) -> Path:
        ym = None
        for f, path in local:
            if f.ext not in convert.VIDEO_EXT:
                ym = convert.photo_date(path)
                break
        if ym is None:
            m = local[0][0].mtime
            ym = (m.year, m.month)
        return Path(f"{ym[0]:04d}") / f"{ym[1]:02d}"

    def _free_stem(self, files: list[RemoteFile], sub: Path) -> str:
        exts = {f.ext for f in files}
        if exts & convert.HEIC_EXT:
            exts.add(".jpg")
        if exts & convert.VIDEO_EXT:
            exts.add(".mp4")
        dirs = (self.opts.dest / sub, self.opts.dest / tr("originals_folder") / sub)
        base = stem = files[0].stem
        i = 0
        while any((d / (stem + ext)).exists() for d in dirs for ext in exts):
            i += 1
            stem = f"{base}_{i}"
        return stem

    def _place(self, f: RemoteFile, path: Path, sub: Path, stem: str) -> bool:
        name = stem + Path(f.name).suffix
        main_dir = self.opts.dest / sub
        orig_dir = self.opts.dest / tr("originals_folder") / sub
        main_dir.mkdir(parents=True, exist_ok=True)
        ts = f.mtime.timestamp()

        target_ext = None
        if self.opts.convert:
            if f.ext in convert.HEIC_EXT:
                target_ext = ".jpg"
            elif f.ext in convert.VIDEO_EXT and convert.is_hevc(path):
                target_ext = ".mp4"

        if target_ext is None:
            _move(path, _unique(main_dir / name), ts)
            return False

        hdr = convert.photo_is_hdr(path) if target_ext == ".jpg" else convert.video_is_hdr(path)

        out = _unique(main_dir / (stem + target_ext))
        self.p.stage = tr("tr_converting", name=f.name)
        self.on_progress(self.p)
        try:
            if target_ext == ".jpg":
                convert.heic_to_jpg(path, out)
            else:
                convert.hevc_to_h264(path, out)
            os.utime(out, (ts, ts))
        except Exception as e:
            out.unlink(missing_ok=True)
            self.log(tr("tr_convert_failed", name=f.name, err=e), "warn")
            _move(path, _unique(main_dir / name), ts)
            return False

        if self.opts.keep_originals or hdr:
            self.hdr_kept += hdr and not self.opts.keep_originals
            orig_dir.mkdir(parents=True, exist_ok=True)
            _move(path, _unique(orig_dir / name), ts)
        return True

    def _download(self, f: RemoteFile) -> Path | None:
        self.p.stage = tr("tr_copying", name=f.name)
        self.on_progress(self.p)
        dst = self.tmp_dir / f.name
        part = dst.with_name(dst.name + ".part")
        start_bytes = self.p.done_bytes

        attempt = 0
        retried = False
        while attempt < RETRIES:
            attempt += 1
            self._check_cancel()
            self.p.done_bytes = start_bytes
            try:
                h = hashlib.sha256()
                size = 0
                last = 0.0
                with open(part, "wb") as out:
                    for chunk in self.phone.read_chunks(f.path):
                        self._check_cancel()
                        out.write(chunk)
                        h.update(chunk)
                        size += len(chunk)
                        self.p.done_bytes += len(chunk)
                        if time.monotonic() - last > 0.15:
                            self.on_progress(self.p)
                            last = time.monotonic()
                    out.flush()
                    os.fsync(out.fileno())

                if size != f.size:
                    raise IOError(tr("tr_incomplete", got=size, want=f.size))
                if _sha256(part) != h.hexdigest():
                    raise IOError(tr("tr_checksum"))
                part.replace(dst)
                if retried:
                    self.log(tr("tr_recovered", name=f.name), "ok")
                return dst
            except Cancelled:
                part.unlink(missing_ok=True)
                raise
            except Exception as e:
                part.unlink(missing_ok=True)
                if self._wait_for_phone():
                    attempt = 0
                    retried = False
                    self.p.stage = tr("tr_copying", name=f.name)
                    continue
                if attempt == RETRIES:
                    self.log(tr("tr_gave_up", name=f.name, n=RETRIES, err=e), "error")
                    self.p.done_bytes = start_bytes + f.size
                    return None
                self.log(tr("tr_retry", name=f.name, err=e), "warn")
                retried = True
        return None

    def _reconnect(self) -> bool:
        try:
            self.phone.reconnect()
        except Exception:
            return False
        return self.phone.info.udid == self.udid

    def _wait_for_phone(self) -> bool:
        time.sleep(1.5)
        if is_connected() and self._reconnect():
            return False
        self.p.stage = tr("tr_waiting")
        self.on_progress(self.p)
        self.log(tr("tr_waiting"), "warn")
        while not (is_connected() and self._reconnect()):
            for _ in range(10):
                self._check_cancel()
                time.sleep(0.2)
        self.log(tr("tr_resumed"), "ok")
        return True

    def _prepare(self) -> None:
        self.opts.dest.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(self.tmp_dir, ignore_errors=True)
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(self.meta_dir), 0x02)
        self.state = load_state(self.phone.info.udid)

    def _save_state(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state), "utf-8")
        tmp.replace(self.state_file)

    def _check_space(self, need: int) -> None:
        factor = 2.2 if (self.opts.convert and self.opts.keep_originals) else 1.3
        free = shutil.disk_usage(self.opts.dest).free
        if free < need * factor:
            raise IOError(tr("tr_space", need=_fmt_size(int(need * factor)), free=_fmt_size(free)))

    def _check_cancel(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled()


def file_key(f: RemoteFile) -> str:
    return f"{f.path}|{f.size}"


def state_path(udid: str) -> Path:
    return Path(os.environ.get("APPDATA", Path.home())) / "iKapu" / "atvitt" / f"{udid}.json"


def load_state(udid: str) -> dict[str, str]:
    try:
        return json.loads(state_path(udid).read_text("utf-8"))
    except Exception:
        return {}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    i = 1
    while (cand := path.with_name(f"{path.stem}_{i}{path.suffix}")).exists():
        i += 1
    return cand


def _move(src: Path, dst: Path, ts: float) -> None:
    shutil.move(str(src), str(dst))
    os.utime(dst, (ts, ts))


def _fmt_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"
