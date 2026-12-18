"""Video hiperrealista por IA a partir de un prompt (vía fal.ai).

Una sola clave de fal.ai da acceso a varios modelos de primer nivel:
Muse Video 2 (Meta), Veo 3.1 (Google) y Seedance 2.5 (ByteDance).
Flujo de la cola de fal: POST queue.fal.run/<modelo> -> status_url -> response_url.
"""
import time
from pathlib import Path

import httpx

from . import config

QUEUE = "https://queue.fal.run"

MODELS = {
    "muse2": {
        "nombre": "Muse Video 2 (Meta)",
        "endpoint": "meta/muse-video-2/text-to-video",
        "desc": "Hiperrealista, 4–30 s, 720p. Ideal para escenas con personas y diálogos.",
        "duraciones": list(range(4, 31)),
        "calidades": ["720p"],
        "audio": False,
    },
    "veo31": {
        "nombre": "Veo 3.1 (Google)",
        "endpoint": "fal-ai/veo3.1",
        "desc": "Calidad cinematográfica con sonido nativo, 4/6/8 s, hasta 4K.",
        "duraciones": [4, 6, 8],
        "calidades": ["720p", "1080p", "4k"],
        "audio": True,
    },
    "seedance25": {
        "nombre": "Seedance 2.5 (ByteDance)",
        "endpoint": "bytedance/seedance-2.5/us/text-to-video",
        "desc": "Cinematográfico con audio sincronizado, 4–30 s, hasta 4K.",
        "duraciones": list(range(4, 31)),
        "calidades": ["480p", "720p", "1080p", "4k"],
        "audio": True,
    },
    "personalizado": {
        "nombre": "Otro modelo de fal.ai (escribe su ID)",
        "endpoint": "",
        "desc": "Cualquier modelo text-to-video de fal.ai. Se envían prompt, aspect_ratio y duration.",
        "duraciones": list(range(3, 31)),
        "calidades": ["720p", "1080p"],
        "audio": False,
    },
}


# Precio aproximado en USD por segundo de video (fal.ai, diciembre 2026). Puede cambiar: es solo una estimación.
PRICES = {
    "muse2": {"*": 0.08},
    "veo31": {"720p": (0.20, 0.40), "1080p": (0.20, 0.40)},  # (sin audio, con audio); 4K cuesta más
    "seedance25": {"480p": 0.2205, "720p": 0.473, "1080p": 1.164, "4k": 1.84},
}


def price_per_second(model: str, quality: str, audio: bool) -> float | None:
    t = PRICES.get(model)
    if not t:
        return None
    v = t.get(quality, t.get("*"))
    if isinstance(v, tuple):
        v = v[1] if audio else v[0]
    return v


def listing() -> list[dict]:
    return [{"id": k, **{x: v[x] for x in ("nombre", "desc", "duraciones", "calidades", "audio")},
             "precios": PRICES.get(k, {})} for k, v in MODELS.items()]


def available() -> bool:
    return bool(config.get_key("fal_api_key"))


def _nearest(value: int, options: list[int]) -> int:
    return min(options, key=lambda o: abs(o - value))


def build_input(model: str, prompt: str, fmt: str, duration: int, quality: str, audio: bool, negative: str = "") -> dict:
    m = MODELS[model]
    d = _nearest(int(duration), m["duraciones"])
    q = quality if quality in m["calidades"] else m["calidades"][0]
    if model == "muse2":
        return {"prompt": prompt, "duration": d, "aspect_ratio": fmt, "resolution": q}
    if model == "veo31":
        body = {"prompt": prompt, "duration": f"{d}s", "aspect_ratio": fmt, "resolution": q, "generate_audio": bool(audio)}
        if negative:
            body["negative_prompt"] = negative
        return body
    if model == "seedance25":
        return {"prompt": prompt, "duration": str(d), "aspect_ratio": fmt, "resolution": q, "generate_audio": bool(audio)}
    return {"prompt": prompt, "aspect_ratio": fmt, "duration": d}


def _headers():
    key = config.get_key("fal_api_key")
    if not key:
        raise RuntimeError("Añade tu clave de fal.ai en Ajustes para crear videos hiperrealistas (fal.ai/dashboard/keys).")
    return {"Authorization": f"Key {key}", "Content-Type": "application/json"}


def generate(model: str, prompt: str, fmt: str, duration: int, quality: str, audio: bool, out: Path,
             endpoint: str = "", negative: str = "", progress=lambda p, m: None, timeout: int = 1800) -> Path:
    """Genera el clip y lo descarga en `out`. Bloquea hasta terminar."""
    m = MODELS.get(model) or MODELS["muse2"]
    ep = (endpoint.strip().strip("/") if model == "personalizado" else m["endpoint"])
    if not ep:
        raise RuntimeError("Escribe el ID del modelo de fal.ai (ej: kling/v4/text-to-video)")
    body = build_input(model if model in MODELS else "muse2", prompt, fmt, duration, quality, audio, negative)
    with httpx.Client(timeout=60) as c:
        r = c.post(f"{QUEUE}/{ep}", headers=_headers(), json=body)
        if r.status_code >= 400:
            raise RuntimeError(f"fal.ai rechazó la petición ({r.status_code}): {r.text[:400]}")
        sub = r.json()
        status_url, response_url = sub["status_url"], sub["response_url"]
        t0 = time.time()
        while True:
            st = c.get(status_url, headers=_headers()).json()
            s = st.get("status")
            elapsed = time.time() - t0
            if s == "COMPLETED":
                break
            if s == "IN_QUEUE":
                progress(min(0.1, elapsed / 600), f"En cola en {m['nombre']} (posición {st.get('queue_position', '?')})")
            else:
                progress(min(0.9, 0.1 + elapsed / 300), f"Generando con {m['nombre']}… {int(elapsed)} s")
            if elapsed > timeout:
                raise RuntimeError("La generación tardó demasiado. Inténtalo de nuevo.")
            time.sleep(4)
        res = c.get(response_url, headers=_headers())
        if res.status_code >= 400:
            raise RuntimeError(f"fal.ai no pudo generar el video: {res.text[:400]}")
        data = res.json()
        video = data.get("video") or (data.get("videos") or [{}])[0]
        url = video.get("url") if isinstance(video, dict) else None
        if not url:
            raise RuntimeError(f"Respuesta inesperada de fal.ai: {str(data)[:300]}")
        progress(0.93, "Descargando video")
        out.parent.mkdir(parents=True, exist_ok=True)
        with c.stream("GET", url, timeout=300) as dl:
            dl.raise_for_status()
            with open(out, "wb") as f:
                for chunk in dl.iter_bytes():
                    f.write(chunk)
    return out
