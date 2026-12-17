"""Descarga un FFmpeg estático en bin/ para empaquetarlo con la app (lo usa GitHub Actions).

Prueba varias fuentes por sistema; si todas fallan usa el binario que trae imageio-ffmpeg.
"""
import io
import os
import platform
import shutil
import stat
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin"
SYSTEM = platform.system()
EXE = "ffmpeg.exe" if SYSTEM == "Windows" else "ffmpeg"
ARCH = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "amd64"

SOURCES = {
    "Windows": ["https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"],
    "Linux": ["https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz"],
    "Darwin": [f"https://ffmpeg.martin-riedl.de/redirect/latest/macos/{ARCH}/release/ffmpeg.zip",
               "https://evermeet.cx/ffmpeg/getrelease/zip"],
}


def fetch(url):
    import ssl
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (build script)"})
    with urllib.request.urlopen(req, timeout=300, context=ctx) as r:
        return r.read()


def extract(data, url):
    if url.endswith(".tar.xz"):
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as t:
            for m in t.getmembers():
                if m.isfile() and Path(m.name).name == EXE:
                    return t.extractfile(m).read()
    else:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():
                if Path(n).name == EXE:
                    return z.read(n)
    raise RuntimeError("ffmpeg no encontrado dentro del archivo")


def main():
    BIN.mkdir(exist_ok=True)
    dest = BIN / EXE
    for url in SOURCES.get(SYSTEM, []):
        try:
            print("Descargando", url, flush=True)
            dest.write_bytes(extract(fetch(url), url))
            break
        except Exception as e:  # probamos la siguiente fuente
            print("  falló:", e, flush=True)
    else:
        import imageio_ffmpeg
        print("Usando el FFmpeg de imageio-ffmpeg", flush=True)
        shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), dest)
    dest.chmod(dest.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    os.system(f'"{dest}" -hide_banner -version')
    print("OK ->", dest)


if __name__ == "__main__":
    sys.exit(main())
