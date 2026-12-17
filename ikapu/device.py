from __future__ import annotations

import asyncio
import posixpath
import threading
import winreg
from dataclasses import dataclass
from datetime import datetime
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


def apple_support_installed() -> bool:
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                       r"SYSTEM\CurrentControlSet\Services\Apple Mobile Device Service"))
        return True
    except OSError:
        pass
    packages = (r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion"
                r"\AppModel\Repository\Packages")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, packages) as key:
            names = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return True
    return any(n.startswith(("AppleInc.AppleDevices_", "AppleInc.iTunes_")) for n in names)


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
        lockdown = await create_using_usbmux(autopair=True, pair_timeout=60)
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
