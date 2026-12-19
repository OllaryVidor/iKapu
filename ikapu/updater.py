from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import winreg
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import __version__

API_URL = "https://api.github.com/repos/OllaryVidor/iKapu/releases/latest"
ASSET_SUFFIX = "-windows.zip"
SWAP_ARG = "--finish-update"
FAILED_ARG = "--update-failed"
TMP_PREFIX = "ikapu_update_"
EXE = "iKapu.exe"
PARTS = ("_internal", EXE)
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\iKapu_is1"


class UpdateError(Exception):
    pass


class UpdateCancelled(Exception):
    pass


@dataclass
class Update:
    version: str
    url: str
    size: int
    sha256: str


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    return Path(sys.executable).resolve().parent


def _version_key(text: str) -> tuple[int, ...]:
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip())
    if not m:
        return ()
    parts = [int(x) for x in m[1].split(".")]
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _open(url: str, timeout: float):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "iKapu"}), timeout=timeout)


def check() -> Update | None:
    try:
        with _open(API_URL, 8) as r:
            data = json.load(r)
        tag = data["tag_name"]
        if _version_key(tag) <= _version_key(__version__):
            return None
        for a in data["assets"]:
            digest = a.get("digest") or ""
            if a["name"].endswith(ASSET_SUFFIX) and digest.startswith("sha256:"):
                return Update(tag.lstrip("v"), a["browser_download_url"], int(a["size"]), digest[7:].lower())
    except Exception:
        pass
    return None


def can_self_update() -> bool:
    try:
        with tempfile.TemporaryFile(dir=app_dir()):
            return True
    except OSError:
        return False


def download(up: Update, on_progress: Callable[[float], None], cancel: threading.Event) -> Path:
    if shutil.disk_usage(tempfile.gettempdir()).free < up.size * 5:
        raise UpdateError("disk space")
    stage = Path(tempfile.mkdtemp(prefix=TMP_PREFIX))
    try:
        archive = stage / "update.zip"
        h = hashlib.sha256()
        done = 0
        with _open(up.url, 30) as r, open(archive, "wb") as out:
            while chunk := r.read(256 * 1024):
                if cancel.is_set():
                    raise UpdateCancelled()
                out.write(chunk)
                h.update(chunk)
                done += len(chunk)
                on_progress(done / up.size * 0.8)
        if done != up.size or h.hexdigest() != up.sha256:
            raise UpdateError("checksum")
        with zipfile.ZipFile(archive) as z:
            names = z.namelist()
            for i, name in enumerate(names):
                if cancel.is_set():
                    raise UpdateCancelled()
                z.extract(name, stage)
                if i % 50 == 0:
                    on_progress(0.8 + 0.2 * i / len(names))
        archive.unlink()
        if not all((stage / "iKapu" / p).exists() for p in PARTS):
            raise UpdateError("content")
        on_progress(1.0)
        return stage
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def _launch(exe: Path, *args: str) -> None:
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    subprocess.Popen([str(exe), *args], cwd=tempfile.gettempdir(), env=env, close_fds=True)


def start_swap(stage: Path) -> None:
    _launch(stage / "iKapu" / EXE, SWAP_ARG, str(app_dir()), str(os.getpid()))


def _wait_for_exit(pid: int) -> None:
    k32 = ctypes.WinDLL("kernel32")
    k32.OpenProcess.restype = ctypes.c_void_p
    handle = k32.OpenProcess(0x00100000, False, pid)
    if handle:
        k32.WaitForSingleObject(ctypes.c_void_p(handle), 60_000)
        k32.CloseHandle(ctypes.c_void_p(handle))


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)
    else:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _rename(src: Path, dst: Path) -> None:
    for attempt in range(40):
        try:
            src.rename(dst)
            return
        except OSError:
            if attempt == 39:
                raise
            time.sleep(0.5)


def swap(source: Path, target: Path) -> None:
    moved: list[tuple[Path, Path]] = []
    try:
        for p in PARTS:
            new = target / f"{p}.new"
            _remove(new)
            _remove(target / f"{p}.old")
            if (source / p).is_dir():
                shutil.copytree(source / p, new)
            else:
                shutil.copy2(source / p, new)
        for p in PARTS:
            for src, dst in ((target / p, target / f"{p}.old"), (target / f"{p}.new", target / p)):
                _rename(src, dst)
                moved.append((src, dst))
    except Exception:
        for src, dst in reversed(moved):
            _rename(dst, src)
        for p in PARTS:
            _remove(target / f"{p}.new")
        raise


def finish_update(target: Path, pid: int) -> None:
    _wait_for_exit(pid)
    try:
        swap(app_dir(), target)
    except Exception:
        _launch(target / EXE, FAILED_ARG)
    else:
        _launch(target / EXE)


def _sync_installed_version() -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0,
                            winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            location = winreg.QueryValueEx(key, "InstallLocation")[0]
            if (Path(location).resolve() == app_dir()
                    and winreg.QueryValueEx(key, "DisplayVersion")[0] != __version__):
                winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, __version__)
    except OSError:
        pass


def cleanup() -> None:
    if not is_frozen():
        return
    _sync_installed_version()
    leftovers = [app_dir() / f"{p}{end}" for p in PARTS for end in (".old", ".new")]
    leftovers += Path(tempfile.gettempdir()).glob(TMP_PREFIX + "*")

    def run() -> None:
        for _ in range(15):
            for path in leftovers:
                _remove(path)
            if not any(p.exists() for p in leftovers):
                return
            time.sleep(2)
    if any(p.exists() for p in leftovers):
        threading.Thread(target=run, daemon=True).start()
