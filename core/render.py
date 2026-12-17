"""Producción de videos: Estudio IA, modo comercial y editor de Reels.

Flujo: voz por escena -> clips animados a 60 FPS -> mezcla de audio ->
unión con transiciones Pro + subtítulos cinéticos -> MP4 Full HD.
"""
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageOps

from concurrent.futures import ThreadPoolExecutor

from . import aivideo, audio, config, library, subtitles, templates, voice
from .animation import Background, FrameWriter, emoji_image, ken_burns, place_animated, text_layer

FPS = 60
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}


def dims(fmt: str) -> tuple[int, int]:
    return (1080, 1920) if fmt == "9:16" else (1920, 1080)


def media_duration(path: Path) -> float:
    r = subprocess.run([config.ffmpeg_exe(), "-i", str(path)], capture_output=True, text=True, errors="ignore")
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    if not m:
        return 0.0
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def has_audio(path: Path) -> bool:
    r = subprocess.run([config.ffmpeg_exe(), "-i", str(path)], capture_output=True, text=True, errors="ignore")
    return "Audio:" in r.stderr


def thumbnail_from(path: Path, out: Path, at: float = 0.5):
    subprocess.run([config.ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", str(at), "-i", str(path),
                    "-frames:v", "1", "-vf", "scale=512:-2", str(out)], check=True)
    return out


def _load_image(path: str | None):
    if not path or not Path(path).exists():
        return None
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    return img


# ------------------------------------------------------------------ escena del Estudio
class StudioScene:
    def __init__(self, scene: dict, tpl: dict, W, H, index, total, commercial=None):
        self.W, self.H, self.tpl, self.i = W, H, tpl, index
        self.bg = Background(tpl["fondo"], W, H, tpl["bg"][0], tpl["bg"][1], tpl["accent"], seed=index)
        self.photo = _load_image(scene.get("imagen"))
        if self.photo is not None:
            self.photo = ImageEnhance.Brightness(self.photo).enhance(0.62)
        tt = tpl["titular"]
        head = scene.get("titular") or ""
        if tt.get("mayus"):
            head = head.upper()
        self.head = text_layer(head, W, H, tt["color"], box=tt.get("caja"), serif=tt.get("serif", False),
                               outline=tt.get("borde", True)) if head else None
        u = min(W, H)
        self.icon = emoji_image(scene.get("icono", ""), int(u * 0.2))
        self.entry = tt.get("entrada", "pop")
        self.logo = None
        self.contact = None
        if commercial and index == total - 1:
            logo = _load_image(commercial.get("logo"))
            if commercial.get("logo") and Path(commercial["logo"]).exists():
                lg = Image.open(commercial["logo"]).convert("RGBA")
                s = u * 0.28 / max(lg.size)
                self.logo = lg.resize((int(lg.width * s), int(lg.height * s)), Image.LANCZOS)
                self.icon = None
            _ = logo
            if commercial.get("contacto"):
                self.contact = text_layer(commercial["contacto"], W, H, tpl["accent"], size=0.05)
        self.dur = 3.0

    def frame(self, t):
        W, H = self.W, self.H
        if self.photo is not None:
            img = ken_burns(self.photo, W, H, t, self.dur, "zoom", self.i)
            v = self.bg.vig
            img.paste(v, (0, 0), v)
        else:
            img = self.bg.frame(t + self.i * 3.1)
        top = self.logo or self.icon
        cy = H * (0.36 if H > W else 0.40)
        if top is not None:
            place_animated(img, top, t, W / 2, cy - (self.head.height / 2 if self.head else 0) - top.height * 0.7, "pop")
        place_animated(img, self.head, t - 0.08, W / 2, cy, self.entry)
        if self.contact is not None:
            place_animated(img, self.contact, t - 0.5, W / 2, cy + (self.head.height if self.head else 0) * 0.9 + H * 0.04, "slide")
        return img


def normalize_video(src: Path, L: float, W: int, H: int, out: Path, zoom: bool = False, grade: bool = True):
    """Ajusta cualquier clip a W×H, 60 FPS y duración L (repite si es más corto)."""
    vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
    if zoom:
        vf += f"scale={int(W * 1.08)}:{int(H * 1.08)},crop={W}:{H}:'(iw-ow)/2+(iw-ow)/2*sin(t/2)':'(ih-oh)/2',"
    vf += f"fps={FPS}," + ("eq=contrast=1.06:saturation=1.18:brightness=0.01,unsharp=5:5:0.6," if grade else "") + "setsar=1"
    subprocess.run([config.ffmpeg_exe(), "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", str(src),
                    "-t", f"{L:.3f}", "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                    "-pix_fmt", "yuv420p", str(out)], check=True)


def render_frames(scene, dur, out: Path, W, H):
    scene.dur = dur
    fw = FrameWriter(out, W, H, FPS)
    for i in range(int(round(dur * FPS))):
        fw.write(scene.frame(i / FPS))
    fw.close()


# ------------------------------------------------------------------ unión final
def compose(clips: list[Path], durs: list[float], transitions: list[str], T: float,
            ass_text: str | None, audio_wav: Path, out: Path, work: Path):
    """clips[i] dura durs[i] + T (menos el último). Une con xfade y quema subtítulos."""
    if ass_text:
        (work / "subs.ass").write_text(ass_text, encoding="utf-8")

    def run(trans):
        cmd = [config.ffmpeg_exe(), "-y", "-loglevel", "error"]
        for c in clips:
            cmd += ["-i", str(c)]
        cmd += ["-i", str(audio_wav)]
        parts = [f"[{i}:v]settb=AVTB,fps={FPS},format=yuv420p,setsar=1[v{i}]" for i in range(len(clips))]
        last = "v0"
        offset = 0.0
        for i in range(1, len(clips)):
            offset += durs[i - 1]
            parts.append(f"[{last}][v{i}]xfade=transition={trans[i - 1]}:duration={T}:offset={offset:.3f}[x{i}]")
            last = f"x{i}"
        if ass_text:
            parts.append(f"[{last}]ass=subs.ass[vout]")
        else:
            parts.append(f"[{last}]null[vout]")
        cmd += ["-filter_complex", ";".join(parts), "-map", "[vout]", "-map", f"{len(clips)}:a",
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high", "-pix_fmt", "yuv420p",
                "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)]
        return subprocess.run(cmd, cwd=str(work), capture_output=True, text=True, errors="ignore")

    r = run(transitions)
    if r.returncode != 0:
        print("[render] reintento con transiciones simples:", r.stderr[-500:])
        r = run(["fade"] * len(transitions))
    if r.returncode != 0:
        raise RuntimeError("FFmpeg no pudo crear el video: " + r.stderr[-800:])


def make_thumbnail(title: str, tpl: dict, out: Path, icon: str = "", photo: str | None = None):
    W, H = 1280, 720
    bg = Background(tpl["fondo"], W, H, tpl["bg"][0], tpl["bg"][1], tpl["accent"], seed=3)
    img = bg.frame(1.0)
    ph = _load_image(photo)
    if ph is not None:
        img = ken_burns(ImageEnhance.Brightness(ph).enhance(0.6), W, H, 0, 1, "ninguno")
    tt = tpl["titular"]
    layer = text_layer(title.upper(), W, H, tt["color"] if not tt.get("caja") else tt["color"], box=tt.get("caja"),
                       max_w=0.9, size=0.16, serif=tt.get("serif", False), outline=tt.get("borde", True))
    place_animated(img, layer, 5, W / 2, H * 0.55, "fade")
    em = emoji_image(icon, 150)
    if em:
        img.paste(em, (int(W / 2 - em.width / 2), int(H * 0.55 - layer.height / 2 - em.height - 10)), em)
    ImageDraw.Draw(img).rectangle((0, H - 14, W, H), fill=templates.hex_rgb(tpl["accent"]))
    img.convert("RGB").save(out, quality=92)


def _work_dir() -> Path:
    w = config.WORK / uuid.uuid4().hex[:10]
    w.mkdir(parents=True)
    return w


def _place(track: np.ndarray, clip: np.ndarray, start: float):
    i = int(start * voice.SR)
    j = min(len(track), i + len(clip))
    if j > i:
        track[i:j] += clip[: j - i]


# ------------------------------------------------------------------ ESTUDIO IA / COMERCIAL
def make_studio_video(project: dict, progress=lambda p, m: None) -> dict:
    tpl = templates.get(project.get("plantilla", "viral"))
    W, H = dims(project.get("formato", "9:16"))
    scenes = [s for s in project["escenas"] if s.get("narracion", "").strip() or s.get("titular")]
    if not scenes:
        raise ValueError("El guion no tiene escenas")
    work = _work_dir()
    T = 0.35 if tpl["musica"]["energia"] >= 0.7 else 0.6
    voice_id = project.get("voz") or config.load()["default_voice"]
    speed = int(project.get("velocidad", 0))
    commercial = project.get("comercial")

    # 1) voces
    lead = 0.15
    durs, words_all, wavs, engines = [], [], [], set()
    for i, s in enumerate(scenes):
        progress(0.02 + 0.25 * i / len(scenes), f"Generando voz {i + 1}/{len(scenes)}")
        text = voice.clean_text_for_tts(s.get("narracion", ""))
        if text:
            wav, d, words, eng = voice.synthesize(text, voice_id, work, f"voz{i}", speed)
            engines.add(eng)
        else:
            wav, d, words = None, 2.0, []
        durs.append(max(d + lead + 0.3, 1.6))
        wavs.append(wav)
        words_all.append(words)

    starts = np.concatenate([[0], np.cumsum(durs)[:-1]])
    total = float(sum(durs))

    # 2) clips animados
    # 2a) escenas hiperrealistas con IA (en paralelo)
    ai_clips = {}
    if project.get("hiperrealista"):
        model = project.get("modelo_ia", "muse2")
        mdl = aivideo.MODELS.get(model, aivideo.MODELS["muse2"])
        done = [0]

        def gen(i):
            s = scenes[i]
            need = durs[i] + T
            longer = [d for d in mdl["duraciones"] if d >= need]
            dur = longer[0] if longer else mdl["duraciones"][-1]
            prompt = s.get("prompt_video") or s.get("visual") or s.get("narracion")
            out = work / f"ia{i}.mp4"
            try:
                aivideo.generate(model, prompt, project.get("formato", "9:16"), dur, project.get("calidad_ia", "1080p"),
                                 False, out, endpoint=project.get("endpoint_ia", ""))
                ai_clips[i] = out
            except Exception as e:
                print(f"[ia] escena {i + 1} falló: {e}")
                ai_clips[i] = e
            done[0] += 1
            progress(0.28 + 0.4 * done[0] / len(scenes), f"Video hiperrealista {done[0]}/{len(scenes)} listo")

        progress(0.28, f"Generando {len(scenes)} escenas hiperrealistas con {mdl['nombre']} (varios minutos)…")
        with ThreadPoolExecutor(max_workers=4) as ex:
            list(ex.map(gen, range(len(scenes))))
        if all(isinstance(v, Exception) for v in ai_clips.values()):
            raise RuntimeError(f"No se pudo generar ninguna escena con IA: {next(iter(ai_clips.values()))}")

    # 2b) clips finales a 60 FPS
    clips = []
    for i, s in enumerate(scenes):
        progress(0.7 + 0.1 * i / len(scenes), f"Preparando escena {i + 1}/{len(scenes)} (60 FPS)")
        clip_d = durs[i] + (T if i < len(scenes) - 1 else 0)
        out = work / f"escena{i}.mp4"
        src = ai_clips.get(i)
        if isinstance(src, Path) and src.exists():
            normalize_video(src, clip_d, W, H, out, grade=False)
        else:
            sc = StudioScene(s, tpl, W, H, i, len(scenes), commercial)
            render_frames(sc, clip_d, out, W, H)
        clips.append(out)

    # 3) audio
    progress(0.8, "Mezclando voz, música y efectos")
    narr = np.zeros(int(total * voice.SR) + voice.SR // 2, np.float32)
    words_abs = []
    for i, wav in enumerate(wavs):
        if wav is not None:
            _place(narr, voice.read_wav(wav), starts[i] + lead)
        for w in words_all[i]:
            words_abs.append({"w": w["w"], "start": w["start"] + starts[i] + lead, "end": w["end"] + starts[i] + lead})
    mus = None
    if project.get("musica", True):
        if project.get("musica_archivo") and Path(project["musica_archivo"]).exists():
            mus = voice.read_wav(voice.to_wav(Path(project["musica_archivo"]), work / "musica.wav"))
        else:
            mus = audio.music(total + 1, tpl["musica"])
    sfx_name = tpl["sfx"]
    events = [(max(0, starts[i] - 0.2), sfx_name) for i in range(1, len(scenes))] if sfx_name != "ninguno" else []
    if tpl["sfx"] == "impacto" or commercial:
        events.append((0.05, "impacto" if not commercial else "whoosh"))
    final = audio.mix(narr, mus, events, music_volume=float(project.get("volumen_musica", 0.18)))
    awav = work / "audio.wav"
    voice.write_wav(awav, final)

    # 4) unión final
    progress(0.86, "Uniendo con transiciones y subtítulos cinéticos")
    trans = [tpl["transiciones"][i % len(tpl["transiciones"])] for i in range(len(scenes) - 1)]
    ass = subtitles.build_ass(words_abs, W, H, tpl["subs"]) if project.get("subtitulos", True) else None
    folder = library.new_folder(project.get("titulo", "video"))
    compose(clips, durs, trans, T, ass, awav, folder / "video.mp4", work)

    progress(0.97, "Creando miniatura y guardando en biblioteca")
    make_thumbnail(project.get("titulo", ""), tpl, folder / "miniatura.jpg", scenes[0].get("icono", ""), scenes[0].get("imagen"))
    project = dict(project, tipo="comercial" if commercial else "estudio", duracion=round(total, 1),
                   creado=time.strftime("%Y-%m-%d %H:%M"), motor_voz=sorted(engines))
    library.save_metadata(folder, project)
    shutil.rmtree(work, ignore_errors=True)
    progress(1.0, "¡Listo!")
    return {"carpeta": folder.name, "video": f"/biblioteca/{folder.name}/video.mp4",
            "miniatura": f"/biblioteca/{folder.name}/miniatura.jpg", "duracion": round(total, 1),
            "motor_voz": sorted(engines)}


# ------------------------------------------------------------------ EDITOR DE REELS
def make_reel(project: dict, progress=lambda p, m: None) -> dict:
    """project["clips"]: [{path, tipo, narracion, transicion, sonido, efecto, duracion}]"""
    tpl = templates.get(project.get("plantilla", "viral"))
    W, H = dims(project.get("formato", "9:16"))
    items = project["clips"]
    if not items:
        raise ValueError("Sube al menos un video o foto")
    work = _work_dir()
    T = 0.45
    voice_id = project.get("voz") or config.load()["default_voice"]
    keep_orig = float(project.get("audio_original", 0.35))
    lead = 0.15

    durs, wavs, words_all, engines = [], [], [], set()
    for i, it in enumerate(items):
        progress(0.02 + 0.25 * i / len(items), f"Voz del clip {i + 1}/{len(items)}")
        text = voice.clean_text_for_tts(it.get("narracion", ""))
        nd = 0.0
        if text:
            wav, nd, words, eng = voice.synthesize(text, voice_id, work, f"voz{i}", int(project.get("velocidad", 0)))
            engines.add(eng)
        else:
            wav, words = None, []
        src = Path(it["path"])
        if src.suffix.lower() in VIDEO_EXT:
            cd = media_duration(src) or 3
            want = float(it.get("duracion") or min(cd, 8))
            d = max(want, nd + lead + 0.3, 1.5)
        else:
            d = max(float(it.get("duracion") or 3.0), nd + lead + 0.3, 1.5)
        durs.append(d)
        wavs.append(wav)
        words_all.append(words)

    starts = np.concatenate([[0], np.cumsum(durs)[:-1]])
    total = float(sum(durs))
    clips = []
    orig = np.zeros(int(total * voice.SR) + voice.SR, np.float32)
    for i, it in enumerate(items):
        progress(0.28 + 0.5 * i / len(items), f"Procesando clip {i + 1}/{len(items)}")
        src = Path(it["path"])
        L = durs[i] + (T if i < len(items) - 1 else 0)
        out = work / f"clip{i}.mp4"
        if src.suffix.lower() in VIDEO_EXT:
            normalize_video(src, L, W, H, out, zoom=it.get("efecto") == "zoom")
            if keep_orig > 0 and has_audio(src):
                aw = work / f"orig{i}.wav"
                subprocess.run([config.ffmpeg_exe(), "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", str(src),
                                "-t", f"{durs[i]:.3f}", "-vn", "-ac", "1", "-ar", str(voice.SR), str(aw)], check=False)
                if aw.exists():
                    a = voice.read_wav(aw) * keep_orig
                    if wavs[i] is not None:
                        a *= 0.45  # bajar el audio original bajo la narración
                    _place(orig, a, starts[i])
        else:
            photo = _load_image(str(src))
            photo = ImageEnhance.Color(photo).enhance(1.15)
            mode = it.get("efecto") or "zoom"

            class _P:
                def frame(self_, t):
                    return ken_burns(photo, W, H, t, L, mode, i)

            render_frames(_P(), L, out, W, H)
        clips.append(out)

    progress(0.8, "Mezclando audio, sonidos y música")
    narr = np.zeros(len(orig), np.float32)
    words_abs = []
    for i, wav in enumerate(wavs):
        if wav is not None:
            _place(narr, voice.read_wav(wav), starts[i] + lead)
        for w in words_all[i]:
            words_abs.append({"w": w["w"], "start": w["start"] + starts[i] + lead, "end": w["end"] + starts[i] + lead})
    mus = None
    if project.get("musica_archivo") and Path(project["musica_archivo"]).exists():
        mus = voice.read_wav(voice.to_wav(Path(project["musica_archivo"]), work / "musica.wav"))
    elif project.get("musica", True):
        mus = audio.music(total + 1, tpl["musica"])
    events = []
    for i in range(1, len(items)):
        s = items[i].get("sonido", "whoosh")
        if s and s != "ninguno":
            events.append((max(0, starts[i] - 0.25), s))
    final = audio.mix(narr, mus, events, music_volume=float(project.get("volumen_musica", 0.22)), extra=orig)
    awav = work / "audio.wav"
    voice.write_wav(awav, final)

    progress(0.86, "Aplicando transiciones Pro y subtítulos")
    trans = [items[i].get("transicion") or "fade" for i in range(1, len(items))]
    ass = subtitles.build_ass(words_abs, W, H, tpl["subs"]) if words_abs and project.get("subtitulos", True) else None
    folder = library.new_folder(project.get("titulo", "reel"))
    compose(clips, durs, trans, T, ass, awav, folder / "video.mp4", work)
    thumbnail_from(folder / "video.mp4", folder / "miniatura.jpg", min(1.0, total / 2))
    meta = dict(project, tipo="reel", duracion=round(total, 1), creado=time.strftime("%Y-%m-%d %H:%M"),
                escenas=[{"narracion": it.get("narracion", "")} for it in items])
    library.save_metadata(folder, meta)
    shutil.rmtree(work, ignore_errors=True)
    progress(1.0, "¡Listo!")
    return {"carpeta": folder.name, "video": f"/biblioteca/{folder.name}/video.mp4",
            "miniatura": f"/biblioteca/{folder.name}/miniatura.jpg", "duracion": round(total, 1),
            "motor_voz": sorted(engines)}


# ------------------------------------------------------------------ VIDEO HIPERREALISTA DESDE PROMPT
def make_ai_video(p: dict, progress=lambda p, m: None) -> dict:
    prompt = (p.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("Escribe un prompt")
    title = p.get("titulo") or prompt[:60]
    folder = library.new_folder(title)
    out = folder / "video.mp4"
    aivideo.generate(p.get("modelo", "muse2"), prompt, p.get("formato", "16:9"), int(p.get("duracion", 8)),
                     p.get("calidad", "1080p"), bool(p.get("audio", True)), out, endpoint=p.get("endpoint", ""),
                     negative=p.get("negativo", ""), progress=lambda x, m: progress(x * 0.95, m))
    progress(0.96, "Creando miniatura y guardando")
    try:
        thumbnail_from(out, folder / "miniatura.jpg", 1.0)
    except Exception:
        pass
    library.save_metadata(folder, {"titulo": title, "descripcion": p.get("descripcion") or prompt,
                                   "hashtags": p.get("hashtags") or ["#IA", "#videoIA", "#shorts"],
                                   "tipo": "ia", "formato": p.get("formato"), "plantilla": p.get("modelo"),
                                   "prompt": prompt, "creado": time.strftime("%Y-%m-%d %H:%M")})
    progress(1.0, "¡Listo!")
    return {"carpeta": folder.name, "video": f"/biblioteca/{folder.name}/video.mp4",
            "miniatura": f"/biblioteca/{folder.name}/miniatura.jpg", "duracion": round(media_duration(out), 1), "motor_voz": []}
