from __future__ import annotations

import re
import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

ICLOUD_DIR = "/PhotoData/CPLAssets"
_EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc)
_QUERY = """
SELECT a.ZDIRECTORY, a.ZFILENAME, a.ZDATECREATED, x.ZORIGINALFILENAME
FROM ZASSET a LEFT JOIN ZADDITIONALASSETATTRIBUTES x ON x.ZASSET = a.Z_PK
WHERE a.ZDIRECTORY IS NOT NULL AND a.ZFILENAME IS NOT NULL
"""


@dataclass
class Asset:
    date: datetime | None
    stem: str


def asset_key(path: str) -> str:
    stem, _, ext = path.rpartition(".")
    if path.startswith(ICLOUD_DIR) and ext.lower() == "mov":
        stem = re.sub(r"_[0-9]+$", "", stem)
    return stem.upper()


def read_library(read_file: Callable[[str], bytes]) -> dict[str, Asset]:
    with tempfile.TemporaryDirectory(prefix="ikapu_lib_", ignore_cleanup_errors=True) as tmp:
        db = Path(tmp) / "Photos.sqlite"
        db.write_bytes(read_file("/PhotoData/Photos.sqlite"))
        try:
            db.with_name("Photos.sqlite-wal").write_bytes(read_file("/PhotoData/Photos.sqlite-wal"))
        except Exception:
            pass
        con = sqlite3.connect(db)
        try:
            rows = con.execute(_QUERY).fetchall()
        finally:
            con.close()
    assets = {}
    for folder, name, created, original in rows:
        key = asset_key(f"/{folder.strip('/')}/{name}")
        assets[key] = Asset(_date(created), _safe_stem(original))
    return assets


def _date(seconds: float | None) -> datetime | None:
    try:
        d = (_EPOCH + timedelta(seconds=seconds)).astimezone().replace(tzinfo=None)
    except (TypeError, OverflowError, OSError, ValueError):
        return None
    return d if d.year >= 1980 else None


def _safe_stem(name: str | None) -> str:
    stem = (name or "").rpartition(".")[0] or (name or "")
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).strip(" .")[:120]
