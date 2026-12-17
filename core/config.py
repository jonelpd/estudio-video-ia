"""Configuración y rutas locales. Todo se guarda en la carpeta del programa."""
import json
import os
import shutil
from pathlib import Path

import sys

# Código (lectura) y datos del usuario (escritura) pueden estar en sitios distintos:
#  - app instalada (PyInstaller): datos en ~/EstudioVideoIA
#  - servidor web: ESTUDIO_DATA (p. ej. un disco persistente)
FROZEN = getattr(sys, "frozen", False)
CODE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
BASE = Path(os.environ.get("ESTUDIO_DATA") or (Path.home() / "EstudioVideoIA" if FROZEN else CODE))
WEB_MODE = os.environ.get("APP_MODE", "").lower() == "web"
DATA = BASE / "datos"
LIBRARY = BASE / "biblioteca"
SCRIPTS = LIBRARY / "_guiones"
WORK = DATA / "trabajo"
UPLOADS = DATA / "subidas"
VOICES = DATA / "voces"
for p in (DATA, LIBRARY, SCRIPTS, WORK, UPLOADS, VOICES):
    p.mkdir(parents=True, exist_ok=True)

CONFIG_FILE = DATA / "config.json"
DEFAULTS = {
    "anthropic_api_key": "",
    "fal_api_key": "",
    "elevenlabs_api_key": "",
    "youtube_api_key": "",
    "youtube_channel": "",
    "default_voice": "es-MX-JorgeNeural",
    "language": "es",
    "fps": 60,
}


def load() -> dict:
    cfg = dict(DEFAULTS)
    if CONFIG_FILE.exists():
        try:
            cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    return cfg


def save(values: dict) -> dict:
    cfg = load()
    for k, v in values.items():
        if k in DEFAULTS and v is not None:
            cfg[k] = v
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    return cfg


def public() -> dict:
    """Configuración sin exponer las claves completas."""
    cfg = load()
    out = {}
    for k, v in cfg.items():
        if k.endswith("_key"):
            out[k] = bool(v)
        else:
            out[k] = v
    return out


def ffmpeg_exe() -> str:
    bundled = CODE / "bin" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if bundled.exists():
        return str(bundled)
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise RuntimeError("No se encontró FFmpeg. Instálalo (Windows: winget install Gyan.FFmpeg) y reinicia.")


def get_key(name: str) -> str:
    env = {"anthropic_api_key": "ANTHROPIC_API_KEY", "elevenlabs_api_key": "ELEVENLABS_API_KEY",
           "youtube_api_key": "YOUTUBE_API_KEY", "fal_api_key": "FAL_KEY"}.get(name)
    return load().get(name) or (os.environ.get(env, "") if env else "")
