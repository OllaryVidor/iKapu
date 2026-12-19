from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import imageio_ffmpeg
import pillow_heif
from PIL import Image

from .texts import t as tr

pillow_heif.register_heif_opener()

HEIC_EXT = {".heic", ".heif"}
VIDEO_EXT = {".mov", ".mp4", ".m4v"}
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_DATE_RE = re.compile(r"(\d{4}):(\d{2}):(\d{2})")


def heic_to_jpg(src: Path, dst: Path) -> None:
    with Image.open(src) as img:
        exif = img.info.get("exif")
        icc = img.info.get("icc_profile")
        img.convert("RGB").save(dst, "JPEG", quality=95, subsampling=0,
                                exif=exif or b"", icc_profile=icc)


def photo_is_hdr(path: Path) -> bool:
    try:
        h = pillow_heif.open_heif(path, convert_hdr_to_8bit=False)
        return h.info.get("bit_depth", 8) > 8 or "hdrgainmap" in str(h.info.get("aux", "")).lower()
    except Exception:
        return False


def photo_date(path: Path) -> tuple[int, int] | None:
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            value = exif.get_ifd(0x8769).get(36867) or exif.get(306)
        m = _DATE_RE.match(str(value or ""))
        return (int(m[1]), int(m[2])) if m else None
    except Exception:
        return None


def _ffmpeg() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def _probe(path: Path) -> str:
    r = subprocess.run([_ffmpeg(), "-hide_banner", "-i", str(path)],
                       capture_output=True, text=True, errors="ignore", creationflags=_NO_WINDOW)
    return r.stderr


def _main_video(info: str) -> str:
    return next((line for line in info.splitlines() if "Video: " in line), "")


def is_hevc(path: Path) -> bool:
    return bool(re.search(r"Video: (hevc|h265)", _main_video(_probe(path))))


def hdr_transfer(info: str) -> str | None:
    line = _main_video(info)
    for name in ("arib-std-b67", "smpte2084"):
        if name in line:
            return name
    return None


def video_is_hdr(path: Path) -> bool:
    info = _probe(path)
    return hdr_transfer(info) is not None or "p10" in _main_video(info)


def hdr_filter(transfer: str) -> str:
    return (f"zscale=tin={transfer}:pin=bt2020:min=bt2020nc:t=linear:npl=203,format=gbrpf32le,"
            "zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")


def hevc_to_h264(src: Path, dst: Path) -> None:
    tmp = dst.with_suffix(".part.mp4")
    video = ["-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
    hdr = hdr_transfer(_probe(src))
    if hdr:
        video = ["-vf", hdr_filter(hdr)] + video + ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    cmd = [
        _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
        "-map", "0:v:0", "-map", "0:a:0?", "-fps_mode", "passthrough", *video,
        "-c:a", "aac", "-b:a", "192k",
        "-map_metadata", "0", "-movflags", "+faststart+use_metadata_tags",
        str(tmp),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, errors="ignore", creationflags=_NO_WINDOW)
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else tr("ffmpeg_error"))
    tmp.replace(dst)
