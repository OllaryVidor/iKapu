import subprocess
import sys
from importlib.metadata import distributions
from pathlib import Path

import imageio_ffmpeg

SKIP = {"altgraph", "enum-compat", "pefile", "pip", "pyinstaller-hooks-contrib", "pywin32-ctypes", "symbolicator-server"}
NAMES = ("licen", "copying", "notice", "authors")
FFMPEG = """This package contains an unmodified FFmpeg build from https://www.gyan.dev/ffmpeg/builds/,
distributed with imageio-ffmpeg. It is licensed under the GNU General Public License version 3 (see LICENSE).
Source code: https://ffmpeg.org/download.html and https://github.com/FFmpeg/FFmpeg

"""


def license_name(meta) -> str:
    if meta.get("License-Expression"):
        return meta["License-Expression"]
    for c in meta.get_all("Classifier") or []:
        if c.startswith("License ::") and not c.endswith("OSI Approved"):
            return c.split(" :: ")[-1]
    return (meta.get("License") or "see the text below").strip().splitlines()[0][:80]


def main(out: Path) -> None:
    parts = ["iKapu uses the following third-party software. Each component keeps its own license.\n"]
    missing = []
    for d in sorted(distributions(), key=lambda d: d.metadata["Name"].lower()):
        name = d.metadata["Name"]
        if name.lower() in SKIP:
            continue
        texts = [Path(d.locate_file(f)).read_text("utf-8", "replace").strip() for f in d.files or []
                 if "dist-info" in str(f) and f.name.lower().startswith(NAMES)]
        if not texts:
            missing.append(name)
        parts.append("\n".join(["=" * 78, f"{name} {d.version}", f"License: {license_name(d.metadata)}",
                                f"https://pypi.org/project/{name}/{d.version}/", "=" * 78, "", *texts, ""]))
    version = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-version"], capture_output=True, text=True).stdout
    parts.append("\n".join(["=" * 78, "FFmpeg", "=" * 78, "", FFMPEG + "\n".join(version.splitlines()[:3]), ""]))
    for title, path in (("Python", Path(sys.base_prefix) / "LICENSE.txt"),):
        parts.append("\n".join(["=" * 78, title, "=" * 78, "", path.read_text("utf-8", "replace"), ""]))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts), "utf-8")
    print(f"{out}: {len(parts) - 1} components, without license text: {', '.join(missing) or 'none'}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "build/THIRD_PARTY_LICENSES.txt"))
