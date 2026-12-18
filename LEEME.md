# 🎬 Estudio Video IA

Crea videos **hiperrealistas con IA desde un prompt** (Muse Video 2, Veo 3.1, Seedance 2.5), Shorts, Reels y animaciones.
Funciona de 3 formas: **app de escritorio** (Windows, macOS, Linux), **versión web** y **modo local** con Python.

## Instalación (Windows)
1. Instala **Python 3.10 o superior** desde https://python.org (marca *Add Python to PATH*).
2. Instala **FFmpeg**: abre PowerShell y ejecuta `winget install Gyan.FFmpeg` (cierra y abre de nuevo).
3. Doble clic en **`iniciar.bat`**. La primera vez instala todo; luego se abre el navegador en `http://127.0.0.1:8765`.

Mac/Linux: instala `ffmpeg` y ejecuta `./iniciar.sh`.

## ✨ Video hiperrealista (nuevo)
- Pestaña **Video IA Hiperrealista**: escribe tu idea → **🪄 Mejorar prompt** (Claude la convierte en un prompt de director) → elige modelo, formato (16:9, 9:16, 1:1), duración y calidad (hasta 4K) → genera.
- En **Estudio IA**, activa **Escenas hiperrealistas**: cada escena del guion se genera como video real (en paralelo) y encima van la voz, los subtítulos cinéticos, la música y las transiciones.
- Usa **fal.ai** (una sola clave para todos los modelos). Cada video consume créditos de tu cuenta de fal.ai; revisa los precios en fal.ai/models.

## Claves (pestaña Ajustes)
| Función | Clave | Sin clave… |
|---|---|---|
| Videos hiperrealistas | fal.ai (fal.ai/dashboard/keys) | No disponible |
| Guiones con investigación web, visión de clips, ideas | Claude (console.anthropic.com) | Guion de plantilla básica |
| Clonación de tu voz | ElevenLabs | Usa voces neuronales gratis |
| Análisis de tu canal y similares | YouTube Data API v3 (Google Cloud) | No disponible |

Las voces neuronales (Edge TTS) son gratis y necesitan internet. Sin internet se usa la voz del sistema.

## Qué incluye
- **Estudio IA (9:16 y 16:9):** escribes una idea → investiga en la web → guion por escenas editable → voz → subtítulos cinéticos palabra por palabra → animación por escena → MP4 **Full HD a 60 FPS** con música y efectos.
- **6 plantillas:** Clásico Viral, Documental, Misterio, Anime, Minimalista, Motion Graphics (vista previa en vivo).
- **Modo comercial:** anuncio para tu negocio con logo, llamada a la acción y contacto al final.
- **Animación 2D/3D:** 11 animaciones (partículas, ondas, motion graphics, cubo 3D, esfera 3D, túnel, estrellas, texto 3D…) con vista previa en vivo y exportación a 60 FPS.
- **Editor de Reels:** subes tus videos/fotos, la IA los mira, los ordena, escribe la narración y elige transiciones Pro, efectos (zoom, paneo, color) y sonidos (whoosh, pop, impacto). Puedes subir tu propia música.
- **Voz:** 12 voces neuronales + clonación de tu propia voz.
- **Mi Canal:** métricas (promedios, engagement, Shorts vs largos, palabras ganadoras), canales similares e ideas listas para producir en un clic.
- **Biblioteca local:** cada video en `biblioteca/<fecha>_<título>/` con `video.mp4`, `miniatura.jpg`, `youtube.txt` (título, descripción, hashtags), `guion.txt` y `proyecto.json`. Los guiones guardados están en `biblioteca/_guiones/`.

## 🌐 Web pública (GitHub Pages)
- Inicio y descargas: https://jonelpd.github.io/estudio-video-ia/
- Generador online de video hiperrealista: https://jonelpd.github.io/estudio-video-ia/crear.html — cada visitante usa su propia clave de fal.ai (y opcionalmente de Claude), que se guarda solo en su navegador.
- Video largo online (hasta 30 min): https://jonelpd.github.io/estudio-video-ia/largo.html — escenas generadas en paralelo, reanudable, y unión en un MP4 en el navegador con ffmpeg.wasm (hasta ~1,2 GB).
- La carpeta `site/` se publica sola con `.github/workflows/pages.yml` en cada cambio.

## 🎞️ Video largo con IA (hasta 30 minutos)
Los modelos generan como máximo ~30 s por clip, así que **Video IA → Video largo** divide la idea en escenas:
1. **Planificar:** Claude escribe un esquema y luego las escenas en tandas de 20 (prompt en inglés + narración), con una *biblia visual* que se repite en cada prompt para que personajes y estilo no cambien. Todo es editable.
2. **Generar:** 4 escenas a la vez con fal.ai. Se muestra el coste aproximado antes de empezar (p. ej. 30 min con Muse Video 2 ≈ 144 USD). Si algo falla, **Reanudar** solo genera lo que falta.
3. **Unir:** clips a la misma resolución y 60 FPS, unión sin recodificar, narración por escena, música con *ducking* y subtítulos.
Los proyectos sin terminar se guardan en `datos/largos/`. Un proyecto empezado en la web se puede **importar** en la app.

## 🖥️ App de escritorio (Windows / macOS / Linux)
Los instaladores se compilan solos en GitHub (`.github/workflows/build.yml`):
1. Cada vez que se sube código a `main`, GitHub compila las tres apps y publica la versión indicada en `app.py` (`VERSION = "2.0.0"` → release `v2.0.0`). Para una versión nueva, cambia ese número.
2. Descarga directa: https://github.com/jonelpd/estudio-video-ia/releases/latest
3. En ~15 min aparecen en *Releases*: `EstudioVideoIA-Windows.zip`, `EstudioVideoIA-macOS.zip`, `EstudioVideoIA-Linux.tar.gz` (FFmpeg incluido).
Compilar a mano en tu equipo: `pip install pyinstaller pywebview && pyinstaller EstudioVideoIA.spec`.
La app guarda tus videos en `~/EstudioVideoIA` (carpeta de tu usuario).

## 🌐 Versión web + página de descargas
```
docker build -t estudio-video-ia .
docker run -p 8765:8765 -v estudio_datos:/data \
  -e APP_PASSWORD=tu_contraseña -e DOWNLOAD_REPO=jonelpd/estudio-video-ia \
  -e FAL_KEY=... -e ANTHROPIC_API_KEY=... estudio-video-ia
```
Funciona en cualquier servicio que acepte Docker (Render, Railway, Fly.io, un VPS…), con un disco persistente montado en `/data`.
- `APP_PASSWORD`: **obligatorio** en internet; sin él, cualquiera con el enlace gastaría tus créditos de IA.
- `DOWNLOAD_REPO`: tu repositorio de GitHub; la página **/descargar** enlaza automáticamente a la última versión para Windows, Mac y Linux.
- Todos los usuarios con la contraseña comparten la misma biblioteca y las mismas claves (pensado para ti o tu equipo, no para vender cuentas).

## Estructura
```
app.py            servidor local + API
core/aivideo.py   video hiperrealista (fal.ai: Muse, Veo, Seedance)
core/ai.py        guiones, investigación, visión, ideas (Claude)
core/voice.py     voces neuronales, clonación, respaldo offline
core/animation.py motor 2D/3D por fotogramas
core/render.py    producción: escenas, mezcla, transiciones, exportación
core/subtitles.py subtítulos cinéticos (ASS)
core/audio.py     música procedural, efectos y mezcla
core/youtube.py   análisis de canal
static/           interfaz (incluye login y página de descargas)
desktop.py        app de escritorio (ventana propia)
EstudioVideoIA.spec  empaquetado PyInstaller
Dockerfile        versión web
```
