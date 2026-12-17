"""Voces: neuronales (Edge TTS, gratis), clonación (ElevenLabs) y respaldo offline.

Cada síntesis devuelve (ruta_wav, duración, palabras) donde palabras es una
lista [{"w": "hola", "start": 0.1, "end": 0.4}] para los subtítulos cinéticos.
"""
import asyncio
import base64
import json
import re
import subprocess
import wave
from pathlib import Path

import numpy as np

from . import config

NEURAL_VOICES = [
    ("es-MX-JorgeNeural", "Jorge (México, hombre)"),
    ("es-MX-DaliaNeural", "Dalia (México, mujer)"),
    ("es-ES-AlvaroNeural", "Álvaro (España, hombre)"),
    ("es-ES-ElviraNeural", "Elvira (España, mujer)"),
    ("es-AR-TomasNeural", "Tomás (Argentina, hombre)"),
    ("es-AR-ElenaNeural", "Elena (Argentina, mujer)"),
    ("es-CO-GonzaloNeural", "Gonzalo (Colombia, hombre)"),
    ("es-CO-SalomeNeural", "Salomé (Colombia, mujer)"),
    ("es-US-AlonsoNeural", "Alonso (EE.UU., hombre)"),
    ("es-US-PalomaNeural", "Paloma (EE.UU., mujer)"),
    ("en-US-AndrewMultilingualNeural", "Andrew (inglés, hombre)"),
    ("en-US-AvaMultilingualNeural", "Ava (inglés, mujer)"),
]
CLONES_FILE = config.VOICES / "clones.json"
SR = 44100


def list_voices() -> list[dict]:
    out = [{"id": v, "nombre": n, "tipo": "neuronal"} for v, n in NEURAL_VOICES]
    for c in _clones():
        out.insert(0, {"id": "clone:" + c["voice_id"], "nombre": f"🎙️ {c['nombre']} (clonada)", "tipo": "clonada"})
    return out


def _clones() -> list[dict]:
    if CLONES_FILE.exists():
        return json.loads(CLONES_FILE.read_text(encoding="utf-8"))
    return []


# ------------------------------------------------------------------ utilidades
def to_wav(src: Path, dst: Path) -> Path:
    subprocess.run([config.ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(src),
                    "-ac", "1", "-ar", str(SR), str(dst)], check=True)
    return dst


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        if w.getnchannels() == 2:
            data = data.reshape(-1, 2).mean(axis=1)
    return data


def write_wav(path: Path, data: np.ndarray, channels: int = 1):
    data = np.clip(data, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((data * 32767).astype(np.int16).tobytes())


def _estimate_words(text: str, duration: float, offset: float = 0.0) -> list[dict]:
    """Reparte tiempos por palabra según su longitud (cuando el motor no da tiempos)."""
    words = text.split()
    if not words:
        return []
    weights = np.array([len(w) + 2 for w in words], dtype=float)
    span = max(duration - offset - 0.1, 0.3)
    times = np.concatenate([[0], np.cumsum(weights / weights.sum() * span)]) + offset
    return [{"w": w, "start": float(times[i]), "end": float(times[i + 1])} for i, w in enumerate(words)]


# ------------------------------------------------------------------ motores
async def _edge(text: str, voice: str, mp3: Path, rate: str):
    import edge_tts
    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    words = []
    with open(mp3, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 1e7
                words.append({"w": chunk["text"], "start": start, "end": start + chunk["duration"] / 1e7})
    return words


def _elevenlabs(text: str, voice_id: str, mp3: Path):
    import httpx
    key = config.get_key("elevenlabs_api_key")
    r = httpx.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps",
        headers={"xi-api-key": key},
        json={"text": text, "model_id": "eleven_multilingual_v2"},
        timeout=120,
    )
    r.raise_for_status()
    data = r.json()
    mp3.write_bytes(base64.b64decode(data["audio_base64"]))
    al = data.get("alignment") or {}
    chars, starts, ends = al.get("characters", []), al.get("character_start_times_seconds", []), al.get("character_end_times_seconds", [])
    words, cur, cs = [], "", None
    for ch, s, e in zip(chars, starts, ends):
        if ch.isspace():
            if cur:
                words.append({"w": cur, "start": cs, "end": e})
            cur, cs = "", None
        else:
            cs = s if cs is None else cs
            cur += ch
            last_e = e
    if cur:
        words.append({"w": cur, "start": cs, "end": last_e})
    return words


def _offline(text: str, out_wav: Path) -> bool:
    """Voz del sistema (Windows SAPI vía pyttsx3, o espeak en Linux)."""
    try:
        import pyttsx3
        eng = pyttsx3.init()
        for v in eng.getProperty("voices"):
            if "spanish" in (v.name or "").lower() or "es" in str(getattr(v, "languages", "")).lower():
                eng.setProperty("voice", v.id)
                break
        tmp = out_wav.with_suffix(".sys.wav")
        eng.save_to_file(text, str(tmp))
        eng.runAndWait()
        if tmp.exists() and tmp.stat().st_size > 1000:
            to_wav(tmp, out_wav)
            return True
    except Exception:
        pass
    try:
        tmp = out_wav.with_suffix(".esp.wav")
        subprocess.run(["espeak-ng", "-v", "es", "-w", str(tmp), text], check=True, capture_output=True)
        to_wav(tmp, out_wav)
        return True
    except Exception:
        return False


def synthesize(text: str, voice: str, out_dir: Path, name: str, speed: int = 0) -> tuple[Path, float, list[dict], str]:
    """Devuelve (wav, duración, palabras, motor_usado)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    mp3 = out_dir / f"{name}.mp3"
    wav = out_dir / f"{name}.wav"
    rate = f"{speed:+d}%"
    words, engine = None, ""
    try:
        if voice.startswith("clone:"):
            words = _elevenlabs(text, voice.split(":", 1)[1], mp3)
            engine = "clonada"
        else:
            words = asyncio.run(_edge(text, voice, mp3, rate))
            engine = "neuronal"
        to_wav(mp3, wav)
    except Exception as e:  # sin internet o clave inválida
        print(f"[voz] {voice} falló ({e}); uso respaldo")
        words = None
        if _offline(text, wav):
            engine = "sistema"
        else:
            dur = max(1.5, len(text.split()) / 2.6)
            write_wav(wav, np.zeros(int(dur * SR), dtype=np.float32))
            engine = "silencio"
    audio = read_wav(wav)
    duration = len(audio) / SR
    if not words:
        words = _estimate_words(text, duration, 0.05)
    # asegurar que el texto mostrado conserve la puntuación original
    words = _align_punctuation(text, words)
    return wav, duration, words, engine


def _align_punctuation(text: str, words: list[dict]) -> list[dict]:
    tokens = text.split()
    if len(tokens) == len(words):
        for w, t in zip(words, tokens):
            w["w"] = t
    return words


# ------------------------------------------------------------------ clonación
def clone_voice(name: str, sample_paths: list[Path]) -> dict:
    """Crea una voz clonada en ElevenLabs con tus muestras de audio (1-3 min recomendado)."""
    import httpx
    key = config.get_key("elevenlabs_api_key")
    if not key:
        raise RuntimeError("Para clonar tu voz añade tu clave de ElevenLabs en Ajustes.")
    files = [("files", (p.name, open(p, "rb"), "audio/mpeg")) for p in sample_paths]
    r = httpx.post("https://api.elevenlabs.io/v1/voices/add", headers={"xi-api-key": key},
                   data={"name": name, "description": "Voz clonada desde Estudio Video IA"}, files=files, timeout=300)
    r.raise_for_status()
    voice_id = r.json()["voice_id"]
    clones = _clones()
    clones.append({"nombre": name, "voice_id": voice_id})
    CLONES_FILE.write_text(json.dumps(clones, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"id": "clone:" + voice_id, "nombre": name}


def clean_text_for_tts(text: str) -> str:
    return re.sub(r"[*_#`]", "", text).strip()
