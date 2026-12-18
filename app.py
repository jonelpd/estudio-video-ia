"""Estudio Video IA — servidor local.

Ejecuta:  python app.py   y abre http://127.0.0.1:8765
"""
import hashlib
import hmac
import io
import json
import os
import subprocess
import sys
import threading
import time
import traceback
import uuid
import webbrowser
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from core import ai, aivideo, animation, config, library, longvideo, render, templates, voice, youtube

app = FastAPI(title="Estudio Video IA")
STATIC = config.CODE / "static"
VERSION = "2.0.0"
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/biblioteca", StaticFiles(directory=config.LIBRARY), name="biblioteca")
app.mount("/subidas", StaticFiles(directory=config.UPLOADS), name="subidas")

JOBS: dict[str, dict] = {}


def start_job(fn, *args) -> str:
    jid = uuid.uuid4().hex[:12]
    JOBS[jid] = {"estado": "trabajando", "progreso": 0.0, "mensaje": "Iniciando…", "resultado": None, "error": None}

    def progress(p, m):
        JOBS[jid].update(progreso=round(p, 3), mensaje=m)

    def run():
        try:
            JOBS[jid]["resultado"] = fn(*args, progress)
            JOBS[jid]["estado"] = "listo"
        except Exception as e:
            traceback.print_exc()
            JOBS[jid].update(estado="error", error=str(e))

    threading.Thread(target=run, daemon=True).start()
    return jid


# ------------------------------------------------------------------ modo web: acceso con contraseña
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
OPEN_PATHS = ("/login", "/descargar", "/static/", "/api/downloads", "/favicon")


def _token() -> str:
    return hmac.new(APP_PASSWORD.encode(), b"estudio-video-ia", hashlib.sha256).hexdigest()


@app.middleware("http")
async def auth(request: Request, call_next):
    if APP_PASSWORD and not request.url.path.startswith(OPEN_PATHS):
        if not hmac.compare_digest(request.cookies.get("estudio_auth", ""), _token()):
            if request.url.path.startswith("/api/"):
                return HTMLResponse("No autorizado", status_code=401)
            return RedirectResponse("/login")
    return await call_next(request)


@app.get("/login")
def login_page():
    return FileResponse(STATIC / "login.html")


@app.post("/login")
async def login(request: Request):
    form = await request.form()
    if APP_PASSWORD and hmac.compare_digest(str(form.get("password", "")), APP_PASSWORD):
        r = RedirectResponse("/", status_code=303)
        r.set_cookie("estudio_auth", _token(), httponly=True, samesite="lax", max_age=60 * 60 * 24 * 30)
        return r
    return RedirectResponse("/login?error=1", status_code=303)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


# ------------------------------------------------------------------ descargas de la app de escritorio
@app.get("/descargar")
def download_page():
    return FileResponse(STATIC / "descargar.html")


@app.get("/api/downloads")
def downloads():
    repo = os.environ.get("DOWNLOAD_REPO", "jonelpd/estudio-video-ia").strip()
    base = os.environ.get("DOWNLOAD_BASE_URL", "").rstrip("/") or (
        f"https://github.com/{repo}/releases/latest/download" if repo else "")
    files = {"windows": "EstudioVideoIA-Windows.zip", "mac": "EstudioVideoIA-macOS.zip", "linux": "EstudioVideoIA-Linux.tar.gz"}
    return {"version": VERSION, "disponible": bool(base),
            "enlaces": {k: f"{base}/{v}" for k, v in files.items()} if base else {}}


@app.get("/api/jobs/{jid}")
def job(jid: str):
    if jid not in JOBS:
        raise HTTPException(404)
    return JOBS[jid]


# ------------------------------------------------------------------ ajustes
@app.get("/api/config")
def get_config():
    c = config.public()
    c["ia_activa"] = ai.available()
    c["fal_activo"] = aivideo.available()
    c["web"] = config.WEB_MODE
    c["version"] = VERSION
    try:
        config.ffmpeg_exe()
        c["ffmpeg"] = True
    except RuntimeError:
        c["ffmpeg"] = False
    return c


@app.post("/api/config")
def set_config(values: dict = Body(...)):
    clean = {k: v for k, v in values.items() if not (k.endswith("_key") and v in ("", None))}
    config.save(clean)
    return get_config()


@app.get("/api/templates")
def get_templates():
    return templates.listing()


@app.get("/api/voices")
def get_voices():
    return voice.list_voices()


@app.get("/api/animations")
def get_animations():
    return [{"id": k, "dim": v[0], "nombre": v[1]} for k, v in animation.ANIMATIONS.items()]


# ------------------------------------------------------------------ guiones
@app.post("/api/script")
def make_script(req: dict = Body(...)):
    try:
        return ai.generate_script(
            req.get("idea", ""), req.get("formato", "9:16"), templates.get(req.get("plantilla", "viral"))["nombre"],
            int(req.get("duracion", 45)), req.get("idioma", "es"), bool(req.get("investigar", True)),
            req.get("comercial"))
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, f"No se pudo generar el guion: {e}")


@app.get("/api/scripts")
def scripts():
    return library.list_scripts()


@app.post("/api/scripts")
def save_script(data: dict = Body(...)):
    return library.save_script(data)


@app.delete("/api/scripts/{sid}")
def del_script(sid: str):
    library.delete_script(sid)
    return {"ok": True}


# ------------------------------------------------------------------ subidas
@app.post("/api/upload")
async def upload(files: list[UploadFile] = File(...)):
    out = []
    for f in files:
        ext = Path(f.filename or "").suffix.lower() or ".bin"
        fid = uuid.uuid4().hex[:12] + ext
        dest = config.UPLOADS / fid
        dest.write_bytes(await f.read())
        tipo = "video" if ext in render.VIDEO_EXT else ("audio" if ext in {".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac"} else "foto")
        item = {"id": fid, "nombre": f.filename, "tipo": tipo, "url": f"/subidas/{fid}", "path": str(dest), "duracion": 0}
        try:
            if tipo == "video":
                item["duracion"] = render.media_duration(dest)
                th = config.UPLOADS / (fid + ".jpg")
                render.thumbnail_from(dest, th, min(1.0, item["duracion"] / 2))
                item["miniatura"] = f"/subidas/{th.name}"
            elif tipo == "foto":
                from PIL import Image, ImageOps
                th = config.UPLOADS / (fid + ".jpg")
                im = ImageOps.exif_transpose(Image.open(dest)).convert("RGB")
                im.thumbnail((512, 512))
                im.save(th, quality=85)
                item["miniatura"] = f"/subidas/{th.name}"
                item["duracion"] = 3.0
        except Exception as e:
            item["error"] = str(e)
        out.append(item)
    return out


def _upload_path(fid: str | None) -> str | None:
    if not fid:
        return None
    p = (config.UPLOADS / Path(fid).name)
    return str(p) if p.exists() else None


# ------------------------------------------------------------------ estudio IA / comercial
@app.post("/api/render/studio")
def render_studio(project: dict = Body(...)):
    for s in project.get("escenas", []):
        s["imagen"] = _upload_path(s.get("imagen_id"))
    if project.get("comercial"):
        project["comercial"]["logo"] = _upload_path(project["comercial"].get("logo_id"))
    project["musica_archivo"] = _upload_path(project.get("musica_id"))
    return {"job": start_job(render.make_studio_video, project)}


def _mjpeg(make_frame, dur: float, fps: int = 20, loops: int = 6):
    def gen():
        t0 = time.time()
        while time.time() - t0 < dur * loops:
            t = (time.time() - t0) % dur
            buf = io.BytesIO()
            make_frame(t).convert("RGB").save(buf, "JPEG", quality=70)
            yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.getvalue() + b"\r\n"
            time.sleep(1 / fps)
    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.get("/api/preview/template/{tid}")
def preview_template(tid: str, formato: str = "9:16", titular: str = "Así se ve tu video", icono: str = "🔥"):
    W, H = render.dims(formato)
    W, H = W // 4, H // 4
    sc = render.StudioScene({"titular": titular, "icono": icono}, templates.get(tid), W, H, 0, 1)
    sc.dur = 4
    return _mjpeg(sc.frame, 4.0)


# ------------------------------------------------------------------ animación 2D / 3D
@app.get("/api/preview/anim")
def preview_anim(p: str):
    params = json.loads(p)
    params["logo"] = _upload_path(params.get("logo_id"))
    W, H = render.dims(params.get("formato", "16:9"))
    sc = animation.AnimationScene(params, W // 4, H // 4)
    return _mjpeg(sc.frame, float(params.get("duracion", 6)))


def _render_anim(params, progress):
    W, H = render.dims(params.get("formato", "16:9"))
    folder = library.new_folder(params.get("texto") or "animacion")
    tmp = folder / "sin_audio.mp4"
    animation.render_animation(params, tmp, W, H, 60, lambda p: progress(p * 0.9, "Renderizando fotogramas a 60 FPS"))
    progress(0.92, "Añadiendo música")
    from core import audio as au
    dur = float(params.get("duracion", 6))
    wav = folder / "audio.wav"
    tpl = templates.get(params.get("musica_estilo", "motion"))
    track = au.music(dur, tpl["musica"]) * 0.5 if params.get("musica", True) else au.np.zeros(int(dur * voice.SR), "float32")
    voice.write_wav(wav, au.mix(track, None, [(0.05, "whoosh")]))
    subprocess.run([config.ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(tmp), "-i", str(wav), "-c:v", "copy",
                    "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(folder / "video.mp4")], check=True)
    tmp.unlink(missing_ok=True)
    wav.unlink(missing_ok=True)
    render.thumbnail_from(folder / "video.mp4", folder / "miniatura.jpg", min(dur - 0.1, 2.0))
    title = params.get("texto") or "Animación"
    library.save_metadata(folder, {"titulo": title, "descripcion": params.get("subtexto", ""), "hashtags": ["#animacion", "#motiongraphics"],
                                   "tipo": "animacion", "formato": params.get("formato"), "plantilla": params.get("tipo")})
    progress(1, "¡Listo!")
    return {"carpeta": folder.name, "video": f"/biblioteca/{folder.name}/video.mp4"}


@app.post("/api/render/anim")
def render_anim(params: dict = Body(...)):
    params["logo"] = _upload_path(params.get("logo_id"))
    return {"job": start_job(_render_anim, params)}


# ------------------------------------------------------------------ video hiperrealista (prompt)
@app.get("/api/ai/models")
def ai_models():
    return aivideo.listing()


@app.post("/api/ai/prompt")
def ai_prompt(req: dict = Body(...)):
    try:
        return ai.enhance_video_prompt(req.get("idea", ""), req.get("formato", "16:9"), int(req.get("duracion", 8)))
    except Exception as e:
        raise HTTPException(500, str(e))


@app.post("/api/render/ai")
def render_ai(params: dict = Body(...)):
    return {"job": start_job(render.make_ai_video, params)}


# ------------------------------------------------------------------ video largo (hasta 30 min)
@app.post("/api/long/plan")
def long_plan(req: dict = Body(...)):
    total = int(min(max(float(req.get("segundos", 60)), 8), longvideo.MAX_SECONDS))
    scene = int(req.get("duracion_escena", 10))

    def run(progress):
        return ai.plan_long_video(req.get("idea", "").strip() or "Un video cinematográfico", total, scene,
                                  req.get("formato", "16:9"), bool(req.get("narracion", True)),
                                  req.get("idioma", "español"), progress)
    return {"job": start_job(run)}


@app.post("/api/render/long")
def render_long(params: dict = Body(...)):
    return {"job": start_job(longvideo.make_long_video, params)}


@app.get("/api/long/pending")
def long_pending():
    return longvideo.pending_jobs()


@app.post("/api/long/resume/{job_id}")
def long_resume(job_id: str, req: dict = Body(default={})):
    f = longvideo.jobs_dir() / Path(job_id).name / "proyecto.json"
    if not f.exists():
        raise HTTPException(404, "Proyecto no encontrado")
    p = json.loads(f.read_text(encoding="utf-8"))
    p["omitir_fallidas"] = bool(req.get("omitir_fallidas"))
    return {"job": start_job(longvideo.make_long_video, p)}


@app.post("/api/long/import")
def long_import(data: dict = Body(...)):
    return {"job": start_job(longvideo.import_web_project, data)}


@app.delete("/api/long/{job_id}")
def long_delete(job_id: str):
    longvideo.delete_job(job_id)
    return {"ok": True}


# ------------------------------------------------------------------ editor de reels
@app.post("/api/reels/analyze")
def reels_analyze(req: dict = Body(...)):
    items = []
    for c in req.get("clips", []):
        p = _upload_path(c["id"])
        th = _upload_path(c["id"] + ".jpg")
        if p and th:
            items.append({"id": c["id"], "tipo": c.get("tipo", "foto"), "duracion": float(c.get("duracion") or 3), "miniatura": th})
    try:
        return ai.analyze_media(items, req.get("contexto", ""), req.get("idioma", "es"))
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(500, f"La IA no pudo analizar los clips: {e}")


@app.post("/api/render/reel")
def render_reel(project: dict = Body(...)):
    for c in project.get("clips", []):
        c["path"] = _upload_path(c.get("id"))
    project["clips"] = [c for c in project.get("clips", []) if c.get("path")]
    project["musica_archivo"] = _upload_path(project.get("musica_id"))
    return {"job": start_job(render.make_reel, project)}


# ------------------------------------------------------------------ voz
@app.post("/api/voice/test")
def voice_test(req: dict = Body(...)):
    out = config.UPLOADS / "pruebas"
    name = uuid.uuid4().hex[:8]
    wav, dur, _, engine = voice.synthesize(req.get("texto", "Hola, esta es mi voz."), req.get("voz", config.load()["default_voice"]),
                                           out, name, int(req.get("velocidad", 0)))
    return {"audio": f"/subidas/pruebas/{wav.name}", "duracion": round(dur, 2), "motor": engine}


@app.post("/api/voice/clone")
async def voice_clone(nombre: str = Form(...), files: list[UploadFile] = File(...)):
    paths = []
    for f in files:
        dest = config.VOICES / (uuid.uuid4().hex[:8] + Path(f.filename or "a.mp3").suffix)
        dest.write_bytes(await f.read())
        paths.append(dest)
    try:
        return voice.clone_voice(nombre, paths)
    except Exception as e:
        raise HTTPException(400, str(e))


# ------------------------------------------------------------------ canal
@app.post("/api/channel/analyze")
def channel_analyze(req: dict = Body(...)):
    ref = req.get("canal") or config.load().get("youtube_channel")
    if not ref:
        raise HTTPException(400, "Escribe tu canal (@usuario o enlace)")
    try:
        config.save({"youtube_channel": ref})
        return youtube.analyze(ref)
    except Exception as e:
        raise HTTPException(400, str(e))


@app.post("/api/channel/ideas")
def channel_ideas(report: dict = Body(...)):
    slim = {k: v for k, v in report.items() if k != "videos"}
    try:
        return {"ideas": ai.channel_ideas(slim)}
    except Exception as e:
        raise HTTPException(500, str(e))


# ------------------------------------------------------------------ biblioteca
@app.get("/api/library")
def lib():
    return library.list_videos()


@app.delete("/api/library/{vid}")
def lib_delete(vid: str):
    try:
        library.delete_video(vid)
    except FileNotFoundError:
        raise HTTPException(404)
    return {"ok": True}


@app.post("/api/library/{vid}/open")
def lib_open(vid: str):
    if config.WEB_MODE:
        raise HTTPException(403, "No disponible en la versión web")
    d = (config.LIBRARY / vid).resolve()
    if d.parent != config.LIBRARY.resolve() or not d.exists():
        raise HTTPException(404)
    if sys.platform.startswith("win"):
        subprocess.Popen(["explorer", str(d)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(d)])
    else:
        subprocess.Popen(["xdg-open", str(d)])
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8765))
    host = "0.0.0.0" if config.WEB_MODE else "127.0.0.1"
    if config.WEB_MODE and not APP_PASSWORD:
        print("AVISO: modo web sin APP_PASSWORD: cualquiera con el enlace podrá usar tus claves de API.")
    if "--no-browser" not in sys.argv and not config.WEB_MODE:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    uvicorn.run(app, host=host, port=port)
