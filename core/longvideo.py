"""Video largo con IA (hasta 30 minutos).

Ningún modelo genera más de ~30 s seguidos, así que el video se divide en escenas:
plan (Claude) -> un clip de IA por escena (en paralelo, reanudable) -> clips a W×H/60 FPS ->
unión sin recodificar -> narración + música + subtítulos -> MP4 en la biblioteca.

Todo se guarda en datos/largos/<id>/: si algo falla, "Reanudar" solo genera las escenas que faltan
(las ya hechas no se vuelven a pagar).
"""
import json
import shutil
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import aivideo, audio, config, library, subtitles, templates, voice
from .render import FPS, dims, has_audio, thumbnail_from

MAX_SECONDS = 30 * 60
WORKERS = 4


def jobs_dir() -> Path:
    d = config.DATA / "largos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def estimate(model: str, quality: str, audio_on: bool, seconds: float) -> dict:
    pps = aivideo.price_per_second(model, quality, audio_on)
    return {"segundos": seconds, "usd_por_segundo": pps, "usd": round(pps * seconds, 2) if pps else None}


def pending_jobs() -> list[dict]:
    """Proyectos largos sin terminar (para reanudarlos)."""
    out = []
    for d in sorted(jobs_dir().iterdir(), reverse=True):
        f = d / "proyecto.json"
        if not f.exists():
            continue
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        n = len(p.get("escenas", []))
        done = sum(1 for i in range(n) if (d / f"clip{i:04d}.mp4").exists())
        out.append({"id": d.name, "titulo": p.get("titulo", ""), "escenas": n, "hechas": done,
                    "modelo": p.get("modelo"), "creado": p.get("creado", "")})
    return out


def delete_job(job_id: str):
    d = jobs_dir() / Path(job_id).name
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)


def _ff(*args, cwd=None):
    r = subprocess.run([config.ffmpeg_exe(), "-y", "-loglevel", "error", *map(str, args)],
                       capture_output=True, text=True, errors="ignore", cwd=cwd)
    if r.returncode != 0:
        raise RuntimeError("FFmpeg: " + r.stderr[-600:])


def _normalize(src: Path, L: float, W: int, H: int, out: Path, keep_audio: bool):
    """Clip a W×H, FPS fijos, duración exacta L y pista de audio estéreo (silencio si no tiene)."""
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1,"
          f"fade=t=in:st=0:d=0.12,fade=t=out:st={max(0.0, L - 0.12):.3f}:d=0.12")
    use_a = keep_audio and has_audio(src)
    args = ["-stream_loop", "-1", "-i", src, "-f", "lavfi", "-i", f"anullsrc=r={voice.SR}:cl=stereo",
            "-filter_complex", f"[0:v]{vf}[v];" + (f"[0:a]aresample={voice.SR},aformat=channel_layouts=stereo,"
                                                    f"afade=t=out:st={max(0.0, L - 0.15):.3f}:d=0.15[a]" if use_a else "[1:a]anull[a]"),
            "-map", "[v]", "-map", "[a]", "-t", f"{L:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", FPS,
            "-c:a", "aac", "-b:a", "192k", "-ar", voice.SR, "-ac", "2", out]
    _ff(*args)


def make_long_video(p: dict, progress=lambda x, m: None) -> dict:
    """p: {id?, titulo, descripcion, hashtags, biblia, escenas:[{prompt, narracion}], modelo, endpoint,
    formato, calidad, duracion_escena, audio, voz, velocidad, musica, subtitulos, omitir_fallidas}"""
    scenes = [s for s in p.get("escenas", []) if (s.get("prompt") or "").strip()]
    if not scenes:
        raise ValueError("El plan no tiene escenas")
    L = float(p.get("duracion_escena", 10))
    if len(scenes) * L > MAX_SECONDS + 1:
        raise ValueError("El máximo es 30 minutos")
    model = p.get("modelo", "muse2")
    mdl = aivideo.MODELS.get(model, aivideo.MODELS["muse2"])
    gen_len = min([d for d in mdl["duraciones"] if d >= L] or [mdl["duraciones"][-1]])
    fmt = p.get("formato", "16:9")
    W, H = dims(fmt)
    native = bool(p.get("audio", True)) and mdl["audio"]  # pedir audio al modelo (si tiene esa opción)
    keep_audio = bool(p.get("audio", True))  # conservar el sonido que traiga el clip (Muse lo trae siempre)

    job_id = Path(p.get("id") or time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]).name
    work = jobs_dir() / job_id
    work.mkdir(parents=True, exist_ok=True)
    p = dict(p, id=job_id, escenas=scenes, creado=p.get("creado") or time.strftime("%Y-%m-%d %H:%M"))
    (work / "proyecto.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    bible = (p.get("biblia") or "").strip()

    # 1) clips de IA (en paralelo y reanudable)
    todo = [i for i in range(len(scenes)) if not (work / f"clip{i:04d}.mp4").exists()]
    errors = {}
    done = [len(scenes) - len(todo)]

    def gen(i):
        prompt = scenes[i]["prompt"].strip()
        if bible and bible[:40].lower() not in prompt.lower():
            prompt = f"{prompt}\nConsistent visual reference: {bible}"
        out = work / f"clip{i:04d}.mp4"
        tmp = work / f"tmp{i:04d}.mp4"
        last = None
        for _ in range(2):
            try:
                aivideo.generate(model, prompt, fmt, gen_len, p.get("calidad", "720p"), native, tmp,
                                 endpoint=p.get("endpoint", ""), negative=p.get("negativo", ""))
                tmp.replace(out)
                errors.pop(i, None)
                break
            except Exception as e:  # reintenta una vez
                last = e
                errors[i] = str(e)
        done[0] += 1
        progress(0.02 + 0.68 * done[0] / len(scenes),
                 f"Escenas listas: {done[0]}/{len(scenes)}" + (f" · {len(errors)} con error" if errors else ""))
        return last

    if todo:
        cost = estimate(model, p.get("calidad", "720p"), native, len(todo) * gen_len)
        progress(0.02, f"Generando {len(todo)} escenas con {mdl['nombre']}"
                       + (f" (≈ {cost['usd']} USD)" if cost["usd"] else "") + ". Puede tardar bastante…")
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            list(ex.map(gen, todo))
    ok = [i for i in range(len(scenes)) if (work / f"clip{i:04d}.mp4").exists()]
    if not ok:
        raise RuntimeError(f"No se pudo generar ninguna escena: {next(iter(errors.values()), '')}")
    if len(ok) < len(scenes) and not p.get("omitir_fallidas"):
        first = next(iter(errors.values()), "")
        raise RuntimeError(f"{len(scenes) - len(ok)} de {len(scenes)} escenas fallaron ({first[:200]}). "
                           f"Pulsa «Reanudar» para reintentarlas: las {len(ok)} ya hechas no se vuelven a generar. "
                           f"Proyecto: {job_id}")

    # 2) clips normalizados (audio propio más bajo si hay narración)
    narrate = any((scenes[i].get("narracion") or "").strip() for i in ok)
    parts = []
    for k, i in enumerate(ok):
        progress(0.7 + 0.12 * k / len(ok), f"Preparando escena {k + 1}/{len(ok)} a {W}×{H} {FPS} FPS")
        n = work / f"n{i:04d}.mp4"
        if not n.exists():
            _normalize(work / f"clip{i:04d}.mp4", L, W, H, n, keep_audio)
        parts.append(n)
    lst = work / "lista.txt"
    lst.write_text("".join(f"file '{x.name}'\n" for x in parts), encoding="utf-8")
    joined = work / "unido.mp4"
    _ff("-f", "concat", "-safe", "0", "-i", lst.name, "-c", "copy", joined.name, cwd=work)
    total = L * len(ok)

    # 3) narración por escena (ajustada a la duración de la escena) + palabras para subtítulos
    words_abs, engines = [], set()
    narr = None
    if narrate:
        voice_id = p.get("voz") or config.load()["default_voice"]
        speed = int(p.get("velocidad", 0))
        segs = []
        for k, i in enumerate(ok):
            progress(0.82 + 0.08 * k / len(ok), f"Narración {k + 1}/{len(ok)}")
            seg = np.zeros(int(L * voice.SR), np.float32)
            text = voice.clean_text_for_tts(scenes[i].get("narracion", ""))
            if text:
                wav, d, words, eng = voice.synthesize(text, voice_id, work, f"voz{i}", speed)
                if d > L - 0.3:  # demasiado larga: más rápida
                    wav, d, words, eng = voice.synthesize(text, voice_id, work, f"voz{i}", speed + 25)
                engines.add(eng)
                data = voice.read_wav(wav)[: len(seg) - int(0.1 * voice.SR)]
                off = int(0.15 * voice.SR)
                seg[off:off + len(data)] = data[: len(seg) - off]
                for w in words:
                    if w["start"] + 0.15 < L:
                        words_abs.append({"w": w["w"], "start": w["start"] + 0.15 + k * L,
                                          "end": min(w["end"] + 0.15, L - 0.05) + k * L})
            segs.append(seg)
        narr = work / "narracion.wav"
        voice.write_wav(narr, np.concatenate(segs))

    # 4) música (un tramo que se repite) y mezcla final con ffmpeg (no carga 30 min en memoria)
    progress(0.9, "Mezclando audio" + (" y subtítulos" if words_abs and p.get("subtitulos", True) else ""))
    inputs, filt, mixes = ["-i", joined.name], [], []
    filt.append(f"[0:a]volume={0.35 if narrate else 1.0}[na]")
    mixes.append("[na]")
    idx = 1
    music_on = bool(p.get("musica", True))
    if narr:
        inputs += ["-i", narr.name]
        filt.append(f"[{idx}:a]aformat=channel_layouts=stereo" + (",asplit=2[nv][sc]" if music_on else "[nv]"))
        mixes.append("[nv]")
        idx += 1
    if music_on:
        cfg = dict(templates.get(p.get("plantilla_musica", "documental"))["musica"])
        voice.write_wav(work / "musica.wav", audio.music(min(total, 96), cfg))
        inputs += ["-stream_loop", "-1", "-i", "musica.wav"]
        vol = 0.16 if narrate else 0.12 if keep_audio else 0.3
        filt.append(f"[{idx}:a]aformat=channel_layouts=stereo,volume={vol}[m0]")
        if narr:
            filt.append("[m0][sc]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=500[m]")
        else:
            filt.append("[m0]anull[m]")
        mixes.append("[m]")
        idx += 1
    filt.append("".join(mixes) + f"amix=inputs={len(mixes)}:normalize=0:duration=first,alimiter=limit=0.95[aout]")
    vargs = ["-c:v", "copy"]
    if words_abs and p.get("subtitulos", True):
        style = dict(templates.get(p.get("plantilla_subs", "documental"))["subs"])
        (work / "subs.ass").write_text(subtitles.build_ass(words_abs, W, H, style), encoding="utf-8")
        filt.append("[0:v]ass=subs.ass[vout]")
        vmap = "[vout]"
        vargs = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS)]
    else:
        vmap = "0:v"
    folder = library.new_folder(p.get("titulo") or "video largo")
    out = folder / "video.mp4"
    _ff(*inputs, "-filter_complex", ";".join(filt), "-map", vmap, "-map", "[aout]", *vargs,
        "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", "-movflags", "+faststart", out.resolve(), cwd=work)

    progress(0.97, "Miniatura y biblioteca")
    try:
        thumbnail_from(out, folder / "miniatura.jpg", min(3.0, total / 2))
    except Exception:
        pass
    meta = {k: p.get(k) or "" for k in ("titulo", "descripcion", "formato", "modelo", "biblia")}
    meta["hashtags"] = list(p.get("hashtags") or ["#IA", "#videoIA"])
    meta.update(tipo="largo", duracion=round(total, 1), creado=time.strftime("%Y-%m-%d %H:%M"),
                escenas=[scenes[i] for i in ok], motor_voz=sorted(engines))
    library.save_metadata(folder, meta)
    shutil.rmtree(work, ignore_errors=True)
    progress(1.0, "¡Listo!")
    return {"carpeta": folder.name, "video": f"/biblioteca/{folder.name}/video.mp4",
            "miniatura": f"/biblioteca/{folder.name}/miniatura.jpg", "duracion": round(total, 1),
            "motor_voz": sorted(engines), "omitidas": len(scenes) - len(ok)}


def import_web_project(data: dict, progress=lambda x, m: None) -> dict:
    """Importa un proyecto exportado desde la web (escenas con la URL de su clip ya generado),
    descarga los clips y termina el video aquí (narración, música, subtítulos, unión)."""
    import httpx
    scenes = data.get("escenas") or []
    if not scenes:
        raise ValueError("El archivo no tiene escenas")
    job_id = time.strftime("%Y%m%d-%H%M%S-web-") + uuid.uuid4().hex[:4]
    work = jobs_dir() / job_id
    work.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=300, follow_redirects=True) as c:
        for i, s in enumerate(scenes):
            url = (s.get("url") or "").strip()
            if not url.startswith("https://"):
                continue
            progress(0.25 * i / len(scenes), f"Descargando clip {i + 1}/{len(scenes)}")
            try:
                with c.stream("GET", url) as r:
                    r.raise_for_status()
                    with open(work / f"tmp{i:04d}.mp4", "wb") as f:
                        for chunk in r.iter_bytes():
                            f.write(chunk)
                (work / f"tmp{i:04d}.mp4").replace(work / f"clip{i:04d}.mp4")
            except Exception as e:  # caducado: se volverá a generar
                print(f"[importar] clip {i + 1} no disponible: {e}")
    p = {k: v for k, v in data.items() if k != "escenas"}
    p.update(id=job_id, escenas=[{"prompt": s.get("prompt", ""), "narracion": s.get("narracion", "")} for s in scenes])
    return make_long_video(p, lambda x, m: progress(0.25 + 0.75 * x, m))
