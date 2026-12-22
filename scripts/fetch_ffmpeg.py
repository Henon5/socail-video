"""Download a static FFmpeg build into vendor/ffmpeg/ for bundling."""
from __future__ import annotations

import platform
import shutil
import tarfile
import urllib.request
import zipfile
from pathlib import Path

VENDOR = Path(__file__).resolve().parent.parent / "vendor" / "ffmpeg"
VENDOR.mkdir(parents=True, exist_ok=True)


def fetch_windows() -> None:
    url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
    tmp = VENDOR / "_download.zip"
    print(f"Downloading {url}")
    urllib.request.urlretrieve(url, tmp)
    print("Extracting…")
    with zipfile.ZipFile(tmp) as z:
        for name in z.namelist():
            base = Path(name).name
            if base in ("ffmpeg.exe", "ffprobe.exe"):
                out = VENDOR / base
                out.write_bytes(z.read(name))
                print(f"  → {out}")
    tmp.unlink()


def fetch_linux() -> None:
    url = "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz"
    tmp = VENDOR / "_download.tar.xz"
    print(f"Downloading {url}")
    urllib.request.urlretrieve(url, tmp)
    print("Extracting…")
    with tarfile.open(tmp, "r:xz") as t:
        for m in t.getmembers():
            base = Path(m.name).name
            if base in ("ffmpeg", "ffprobe") and m.isfile():
                out = VENDOR / base
                out.write_bytes(t.extractfile(m).read())
                out.chmod(0o755)
                print(f"  → {out}")
    tmp.unlink()


def fetch_macos() -> None:
    print("On macOS: brew install ffmpeg, then copy binaries to vendor/ffmpeg/:")
    print(f"  cp $(which ffmpeg) $(which ffprobe) {VENDOR}/")
    shutil.which("ffmpeg") or print("  ⚠ ffmpeg not found on PATH")


def main() -> None:
    system = platform.system()
    if system == "Windows":
        fetch_windows()
    elif system == "Linux":
        fetch_linux()
    elif system == "Darwin":
        fetch_macos()
    else:
        raise SystemExit(f"Unsupported platform: {system}")
    print("Done.")


if __name__ == "__main__":
    main()
