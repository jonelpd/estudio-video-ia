"""Biblioteca local: cada video en su carpeta con metadatos listos para YouTube."""
import json
import re
import shutil
import time
import unicodedata
from pathlib import Path

from .config import LIBRARY, SCRIPTS


def slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-zA-Z0-9]+", "-", t).strip("-").lower()
    return t[:50] or "video"


def new_folder(title: str) -> Path:
    folder = LIBRARY / f"{time.strftime('%Y-%m-%d_%H%M%S')}_{slug(title)}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def save_metadata(folder: Path, project: dict):
    (folder / "proyecto.json").write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
    tags = " ".join(project.get("hashtags") or [])
    txt = (f"TÍTULO:\n{project.get('titulo', '')}\n\nDESCRIPCIÓN:\n{project.get('descripcion', '')}\n\n{tags}\n\n"
           f"HASHTAGS:\n{tags}\n")
    (folder / "youtube.txt").write_text(txt, encoding="utf-8")
    guion = "\n\n".join(f"[{i + 1}] {s.get('narracion', '')}" for i, s in enumerate(project.get("escenas", [])))
    if guion.strip():
        (folder / "guion.txt").write_text(guion, encoding="utf-8")


def list_videos() -> list[dict]:
    out = []
    for d in sorted(LIBRARY.iterdir(), reverse=True):
        if not d.is_dir() or d.name.startswith("_"):
            continue
        meta = {}
        if (d / "proyecto.json").exists():
            try:
                meta = json.loads((d / "proyecto.json").read_text(encoding="utf-8"))
            except Exception:
                pass
        out.append({
            "id": d.name,
            "titulo": meta.get("titulo", d.name),
            "descripcion": meta.get("descripcion", ""),
            "hashtags": meta.get("hashtags", []),
            "tipo": meta.get("tipo", "estudio"),
            "formato": meta.get("formato", ""),
            "plantilla": meta.get("plantilla", ""),
            "video": f"/biblioteca/{d.name}/video.mp4" if (d / "video.mp4").exists() else None,
            "miniatura": f"/biblioteca/{d.name}/miniatura.jpg" if (d / "miniatura.jpg").exists() else None,
            "carpeta": str(d),
        })
    return out


def delete_video(vid: str):
    d = (LIBRARY / vid).resolve()
    if d.parent != LIBRARY.resolve() or not d.exists():
        raise FileNotFoundError(vid)
    shutil.rmtree(d)


# ------------------------------------------------------------------ guiones guardados
def save_script(data: dict) -> dict:
    sid = data.get("id") or f"{time.strftime('%Y%m%d%H%M%S')}_{slug(data.get('titulo', 'guion'))}"
    data["id"] = sid
    data["guardado"] = time.strftime("%Y-%m-%d %H:%M")
    (SCRIPTS / f"{sid}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def list_scripts() -> list[dict]:
    out = []
    for f in sorted(SCRIPTS.glob("*.json"), reverse=True):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            pass
    return out


def delete_script(sid: str):
    f = (SCRIPTS / f"{sid}.json").resolve()
    if f.parent == SCRIPTS.resolve() and f.exists():
        f.unlink()
