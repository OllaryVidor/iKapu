from __future__ import annotations

import asyncio
import ctypes
import posixpath
import re
import socket
import threading
import winreg
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional

from pymobiledevice3 import usbmux
from pymobiledevice3.exceptions import (
    AfcFileNotFoundError,
    ConnectionFailedError,
    NoDeviceConnectedError,
    PairingDialogResponsePendingError,
    PasswordRequiredError,
    UserDeniedPairingError,
)
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.afc import AfcService

from .texts import t as tr
from .library import ICLOUD_DIR, asset_key, read_library

CHUNK = 1024 * 1024
SKIP_EXT = {".aae", ".plist", ".db", ".sqlite"}
ICLOUD_EXT = {".jpg", ".jpeg", ".heic", ".heif", ".png", ".gif", ".webp", ".tif", ".tiff", ".dng",
              ".mov", ".mp4", ".m4v"}
USB_PRESENT = 0x101
PACKAGES_KEY = (r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion"
                r"\AppModel\Repository\Packages")

_loop = asyncio.new_event_loop()
threading.Thread(target=_loop.run_forever, daemon=True, name="ikapu-device").start()


def _run(coro, timeout: float | None = 60):
    return asyncio.run_coroutine_threadsafe(coro, _loop).result(timeout)


class DeviceError(Exception):
    pass


@dataclass
class RemoteFile:
    path: str
    size: int
    mtime: datetime
    title: str = ""

    @property
    def name(self) -> str:
        base = posixpath.basename(self.path)
        return self.title + posixpath.splitext(base)[1] if self.title else base

    @property
    def group(self) -> str:
        return asset_key(self.path)

    @property
    def folder(self) -> str:
        return posixpath.dirname(self.path)

    @property
    def stem(self) -> str:
        return posixpath.splitext(self.name)[0]

    @property
    def ext(self) -> str:
        return posixpath.splitext(self.path)[1].lower()


@dataclass
class DeviceInfo:
    name: str
    model: str
    ios: str
    udid: str


def is_connected() -> bool:
    try:
        return any(d.is_usb for d in _run(usbmux.list_devices(), 10))
    except Exception:
        return False


def is_plugged_in() -> bool:
    cfg = ctypes.WinDLL("cfgmgr32")
    size = ctypes.c_ulong()
    if cfg.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), "USB", USB_PRESENT):
        return False
    buf = ctypes.create_unicode_buffer(size.value)
    if cfg.CM_Get_Device_ID_ListW("USB", buf, size, USB_PRESENT):
        return False
    return re.search(r"VID_05AC&PID_12[9A]", buf[:], re.I) is not None


def apple_service_running() -> bool:
    try:
        with socket.create_connection(usbmux.MuxConnection.ITUNES_HOST, timeout=1):
            return True
    except OSError:
        return False


def _store_app(package: str) -> Optional[str]:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PACKAGES_KEY) as key:
            names = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
            for name in names:
                if not name.startswith(package + "_"):
                    continue
                with winreg.OpenKey(key, name) as entry:
                    root = winreg.QueryValueEx(entry, "PackageRootFolder")[0]
                manifest = Path(root, "AppxManifest.xml").read_text("utf-8-sig")
                app = re.search(r"<Application\s[^>]*?\bId=\"([^\"]+)\"", manifest)
                if app:
                    return f"shell:AppsFolder\\{package}_{name.rsplit('_', 1)[1]}!{app[1]}"
    except OSError:
        pass
    return None


def _desktop_itunes() -> Optional[str]:
    try:
        path = winreg.QueryValue(winreg.HKEY_LOCAL_MACHINE,
                                 r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\iTunes.exe").strip('"')
    except OSError:
        return None
    return path if Path(path).is_file() else None


def find_apple_app() -> Optional[tuple[str, str]]:
    for name, target in (("Apple Devices", _store_app("AppleInc.AppleDevices")),
                         ("iTunes", _store_app("AppleInc.iTunes") or _desktop_itunes())):
        if target:
            return name, target
    return None


class IPhone:
    def __init__(self) -> None:
        self.lockdown = None
        self.afc: Optional[AfcService] = None
        self.info: Optional[DeviceInfo] = None

    def connect(self) -> DeviceInfo:
        try:
            self.lockdown, self.afc = _run(self._aconnect(), 120)
        except NoDeviceConnectedError:
            raise DeviceError(tr("err_no_device"))
        except PairingDialogResponsePendingError:
            raise DeviceError(tr("err_trust"))
        except UserDeniedPairingError:
            raise DeviceError(tr("err_denied"))
        except PasswordRequiredError:
            raise DeviceError(tr("err_password"))
        except ConnectionFailedError:
            raise DeviceError(tr("err_unreachable"))
        except Exception as e:
            raise DeviceError(tr("err_connect", err=e))

        v = self.lockdown.all_values
        model = self.lockdown.display_name or v.get("ProductType", "")
        self.info = DeviceInfo(name=v.get("DeviceName", "iPhone"), model=model, ios=v.get("ProductVersion", ""),
                               udid=v.get("UniqueDeviceID", "unknown"))
        return self.info

    @staticmethod
    async def _aconnect():
        lockdown = await create_using_usbmux(autopair=True, pair_timeout=60, connection_type="USB")
        afc = AfcService(lockdown)
        await afc.__aenter__()
        return lockdown, afc

    def reconnect(self) -> None:
        self.close()
        self.connect()

    def close(self) -> None:
        async def _aclose(afc, lockdown):
            for coro in (afc and afc.aclose(), lockdown and lockdown.close()):
                if coro:
                    try:
                        await coro
                    except Exception:
                        pass
        try:
            _run(_aclose(self.afc, self.lockdown), 10)
        except Exception:
            pass
        self.afc = None
        self.lockdown = None

    def scan_media(self) -> list[RemoteFile]:
        files = [f for f in _run(self._awalk("/DCIM"), None) if f.ext not in SKIP_EXT]
        files += self._scan_icloud()
        files.sort(key=lambda f: f.path)
        return files

    def _scan_icloud(self) -> list[RemoteFile]:
        try:
            _run(self.afc.stat(ICLOUD_DIR))
        except AfcFileNotFoundError:
            return []
        except Exception as e:
            raise DeviceError(tr("err_locked_scan")) from e
        files = [f for f in _run(self._awalk(ICLOUD_DIR), None) if f.ext in ICLOUD_EXT]
        try:
            assets = read_library(self.read_file)
        except Exception:
            return files
        for f in files:
            if a := assets.get(f.group):
                f.title = a.stem
                f.mtime = a.date or f.mtime
        return files

    async def _awalk(self, root: str) -> list[RemoteFile]:
        out: list[RemoteFile] = []
        try:
            names = await self.afc.listdir(root)
        except Exception as e:
            raise DeviceError(tr("err_locked_scan")) from e
        for name in names:
            if name.startswith("."):
                continue
            path = posixpath.join(root, name)
            try:
                st = await self.afc.stat(path)
            except AfcFileNotFoundError:
                continue
            except Exception as e:
                raise DeviceError(tr("err_locked_scan")) from e
            if st.get("st_ifmt") == "S_IFDIR":
                out += await self._awalk(path)
            else:
                mtime = st.get("st_birthtime") or st.get("st_mtime") or datetime.now()
                if not isinstance(mtime, datetime):
                    mtime = datetime.fromtimestamp(mtime / 1e9 if mtime > 1e12 else mtime)
                out.append(RemoteFile(path, int(st.get("st_size", 0)), mtime))
        return out

    def read_file(self, path: str) -> bytes:
        return b"".join(self.read_chunks(path))

    def read_thumbnail(self, f: RemoteFile) -> bytes:
        return self.read_file(f"/PhotoData/Thumbnails/V2{f.path}/5005.JPG")

    def read_chunks(self, path: str) -> Iterator[bytes]:
        handle = _run(self.afc.fopen(path, "r"))
        try:
            while data := _run(self.afc.fread(handle, CHUNK)):
                yield data
        finally:
            try:
                _run(self.afc.fclose(handle), 10)
            except Exception:
                pass
