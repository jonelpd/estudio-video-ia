"""Cerebro de IA: investigación, guiones, análisis de clips e ideas.

Usa la API de Claude si hay clave configurada. Sin clave, usa generadores
locales sencillos para que el programa siga funcionando.
"""
import base64
import json
import re

from . import config

MODEL = "claude-opus-5-5"


def _client():
    key = config.get_key("anthropic_api_key")
    if not key:
        return None
    import anthropic
    return anthropic.Anthropic(api_key=key)


def available() -> bool:
    return bool(config.get_key("anthropic_api_key"))


def _extract_json(text: str):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=0)
    text = text[start:]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        end = max(text.rfind("}"), text.rfind("]"))
        return json.loads(text[: end + 1])


def _ask(system: str, content, web: bool = False, max_tokens: int = 16000) -> str:
    client = _client()
    if client is None:
        raise RuntimeError("Sin clave de Claude")
    tools = []
    if web:
        tools.append({"type": "web_search_20260318", "name": "web_search", "max_uses": 5})
    messages = [{"role": "user", "content": content}]
    kwargs = dict(
        model=MODEL,
        max_tokens=max_tokens,
        system=system,
        thinking={"type": "adaptive"},
        output_config={"effort": "medium"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if tools:
        kwargs["tools"] = tools
    texts = []
    for _ in range(4):  # reanudar turnos pausados por la búsqueda web
        with client.beta.messages.stream(messages=messages, **kwargs) as stream:
            resp = stream.get_final_message()
        if resp.stop_reason == "refusal":
            raise RuntimeError("La IA rechazó esta petición. Prueba a reformular la idea.")
        texts = [b.text for b in resp.content if b.type == "text"]
        if resp.stop_reason == "pause_turn":
            messages = messages + [{"role": "assistant", "content": resp.content}]
            continue
        break
    return "\n".join(texts)


def ask_json(system: str, content, web: bool = False):
    return _extract_json(_ask(system, content, web=web))


# ---------------------------------------------------------------- Guiones
SCRIPT_SYSTEM = """Eres guionista experto en videos virales de YouTube, Shorts y Reels.
Escribes en el idioma pedido, con frases cortas, ritmo alto y un gancho fuerte
en los primeros 3 segundos. Respondes SOLO con JSON válido, sin texto extra."""

SCRIPT_SHAPE = """Devuelve este JSON:
{
 "titulo": "título atractivo para YouTube (máx 70 caracteres)",
 "descripcion": "descripción para YouTube de 3-5 líneas con llamada a la acción",
 "hashtags": ["#tag1", "... 8 a 12 hashtags"],
 "escenas": [
   {"narracion": "texto que se dice en voz alta (1-3 frases)",
    "titular": "2 a 5 palabras impactantes para mostrar en pantalla",
    "icono": "un emoji que represente la escena",
    "visual": "descripción breve de lo que se ve",
    "prompt_video": "prompt EN INGLÉS para un generador de video hiperrealista: sujeto, acción, entorno, luz, lente y movimiento de cámara, estilo fotográfico realista; sin texto en pantalla"}
 ]
}"""


def research(topic: str, language: str = "es") -> str:
    """Investiga en la web y devuelve notas con datos verificables."""
    if not available():
        return ""
    return _ask(
        "Eres un investigador. Busca en la web y resume datos concretos, cifras y "
        "curiosidades verificables. Responde con viñetas breves.",
        f"Investiga este tema para un video corto (idioma: {language}): {topic}",
        web=True,
    )


def generate_script(idea: str, fmt: str, template: str, seconds: int, language: str = "es",
                    do_research: bool = True, commercial: dict | None = None) -> dict:
    n_scenes = max(3, min(14, round(seconds / 6)))
    words = int(seconds * 2.4)
    if not available():
        return _local_script(idea, n_scenes, commercial)
    notes = research(idea, language) if do_research and not commercial else ""
    if commercial:
        brief = (
            f"Crea un ANUNCIO comercial para este negocio.\nNegocio: {commercial.get('negocio')}\n"
            f"Qué ofrece: {commercial.get('oferta')}\nPúblico: {commercial.get('publico')}\n"
            f"Llamada a la acción: {commercial.get('cta')}\nContacto/web: {commercial.get('contacto')}\n"
            "La última escena debe ser la llamada a la acción con el contacto."
        )
    else:
        brief = f"Idea del video: {idea}"
    prompt = (
        f"{brief}\n\nFormato: {'vertical 9:16 (Short/Reel)' if fmt == '9:16' else 'horizontal 16:9 (YouTube)'}\n"
        f"Estilo/plantilla: {template}\nDuración objetivo: {seconds} segundos (~{words} palabras en total)\n"
        f"Número de escenas: {n_scenes}\nIdioma: {language}\n"
        + (f"\nNotas de investigación (usa los datos reales):\n{notes}\n" if notes else "")
        + "\n" + SCRIPT_SHAPE
    )
    data = ask_json(SCRIPT_SYSTEM, prompt)
    data["investigacion"] = notes
    return _normalize(data)


def _normalize(data: dict) -> dict:
    scenes = []
    for s in data.get("escenas", []):
        if not s.get("narracion"):
            continue
        scenes.append({
            "narracion": s.get("narracion", "").strip(),
            "titular": (s.get("titular") or "").strip(),
            "icono": (s.get("icono") or "").strip(),
            "visual": (s.get("visual") or "").strip(),
            "prompt_video": (s.get("prompt_video") or s.get("visual") or "").strip(),
        })
    tags = data.get("hashtags") or []
    tags = [t if t.startswith("#") else "#" + t for t in tags]
    return {
        "titulo": data.get("titulo", "Mi video"),
        "descripcion": data.get("descripcion", ""),
        "hashtags": tags,
        "escenas": scenes,
        "investigacion": data.get("investigacion", ""),
    }


def _local_script(idea: str, n: int, commercial: dict | None) -> dict:
    """Guion de respaldo sin IA (plantilla de estructura viral)."""
    if commercial:
        neg = commercial.get("negocio") or "Tu negocio"
        scenes = [
            ("¿Buscas " + (commercial.get("oferta") or "calidad") + "?", "¿LO BUSCAS?", "🔎"),
            (f"En {neg} lo tenemos para ti.", neg.upper(), "⭐"),
            (f"Pensado para {commercial.get('publico') or 'personas como tú'}.", "HECHO PARA TI", "🎯"),
            (f"{commercial.get('cta') or 'Contáctanos hoy'}. {commercial.get('contacto') or ''}",
             (commercial.get("cta") or "CONTÁCTANOS").upper(), "📞"),
        ]
        title = f"{neg} – {commercial.get('oferta') or ''}".strip(" –")
    else:
        base = [
            (f"Esto que vas a ver sobre {idea} te va a sorprender.", "NO LO SABÍAS", "😱"),
            (f"Casi nadie conoce la verdadera historia de {idea}.", "LA HISTORIA", "📜"),
            ("Todo empezó con un detalle que lo cambió todo.", "EL ORIGEN", "⚡"),
            ("Y aquí viene lo más interesante.", "LO MEJOR", "🔥"),
            ("Los expertos todavía debaten qué significa.", "EL DEBATE", "🧠"),
            ("Lo que pasó después nadie lo esperaba.", "GIRO FINAL", "🌀"),
            ("Ahora ya sabes algo que el resto ignora.", "AHORA LO SABES", "✅"),
            ("Sígueme para más datos como este.", "SÍGUEME", "👉"),
        ]
        scenes = base[: max(3, min(n, len(base)))]
        if scenes[-1][2] != "👉":
            scenes[-1] = base[-1]
        title = f"La verdad sobre {idea} que nadie te contó"
    words = re.findall(r"\w+", idea.lower())
    return {
        "titulo": title[:70],
        "descripcion": f"{title}.\n\nSuscríbete y activa la campanita para no perderte nada.",
        "hashtags": ["#" + w for w in words if len(w) > 3][:5] + ["#shorts", "#viral", "#curiosidades"],
        "escenas": [{"narracion": a, "titular": b, "icono": c, "visual": "",
                     "prompt_video": f"Photorealistic cinematic shot about {idea}, scene {i + 1}: {a} "
                                     "Natural light, 35mm lens, shallow depth of field, slow camera push-in, no text."}
                    for i, (a, b, c) in enumerate(scenes)],
        "investigacion": "",
        "aviso": "Guion generado sin IA. Configura tu clave de Claude en Ajustes para guiones reales.",
    }


# ---------------------------------------------------------------- Clips reales
def analyze_media(items: list[dict], context: str, language: str = "es") -> dict:
    """items: [{"id":..., "tipo": "video"|"foto", "duracion": s, "miniatura": path_jpg}]"""
    if not available():
        return {
            "titulo": context[:60] or "Mi reel",
            "descripcion": context,
            "hashtags": ["#reels", "#viral"],
            "orden": [
                {"id": it["id"], "narracion": "", "transicion": "fade", "sonido": "whoosh",
                 "efecto": "zoom"} for it in items
            ],
            "aviso": "Sin clave de Claude: se mantiene tu orden y no se escribe narración.",
        }
    content = []
    for it in items:
        content.append({"type": "text", "text": f"Archivo id={it['id']} ({it['tipo']}, {it['duracion']:.1f}s):"})
        b64 = base64.b64encode(open(it["miniatura"], "rb").read()).decode()
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}})
    content.append({"type": "text", "text": f"""Eres editor profesional de Reels.
Mira cada archivo, ordénalos para contar la mejor historia y escribe la narración.
Contexto del creador: {context or '(ninguno)'}
Idioma: {language}
Transiciones válidas: fade, slideleft, slideup, circleopen, wipeleft, zoomin, dissolve, pixelize, radial, smoothleft.
Sonidos válidos: whoosh, pop, impacto, ninguno. Efectos válidos: zoom, paneo, ninguno.
Responde SOLO JSON:
{{"titulo": "...", "descripcion": "...", "hashtags": ["#..."],
 "orden": [{{"id": "...", "narracion": "frase corta para ese clip", "transicion": "...", "sonido": "...", "efecto": "..."}}]}}"""})
    data = ask_json("Eres un editor de video experto. Respondes solo con JSON.", content)
    valid = {it["id"] for it in items}
    data["orden"] = [o for o in data.get("orden", []) if o.get("id") in valid]
    seen = {o["id"] for o in data["orden"]}
    for it in items:
        if it["id"] not in seen:
            data["orden"].append({"id": it["id"], "narracion": "", "transicion": "fade", "sonido": "whoosh", "efecto": "zoom"})
    return data


# ---------------------------------------------------------------- Canal
def channel_ideas(report: dict, language: str = "es") -> list[dict]:
    if not available():
        tops = report.get("mejores_videos", [])[:5]
        return [{"titulo": f"Parte 2: {v['titulo']}", "por_que": "Continuación de uno de tus videos con más vistas.",
                 "formato": "9:16", "idea": f"Continuación de: {v['titulo']}"} for v in tops]
    data = ask_json(
        "Eres estratega de crecimiento en YouTube. Respondes solo con JSON.",
        f"""Analiza estas métricas de mi canal y de canales similares y propón 8 ideas de video
con alto potencial. Idioma: {language}.
DATOS:
{json.dumps(report, ensure_ascii=False)[:30000]}
Responde JSON: {{"ideas": [{{"titulo": "...", "por_que": "razón basada en los datos",
"formato": "9:16 o 16:9", "idea": "descripción de la idea lista para producir"}}]}}""",
    )
    return data.get("ideas", [])


# ---------------------------------------------------------------- Prompts de video hiperrealista
PROMPT_SYSTEM = """Eres director de fotografía y experto en prompts para modelos de video hiperrealista
(Veo, Muse, Seedance). Conviertes una idea en un prompt cinematográfico detallado EN INGLÉS:
sujeto y apariencia, acción concreta, entorno, hora y luz, lente y encuadre, movimiento de cámara,
textura fotográfica realista (35mm, film grain sutil, profundidad de campo), sonido ambiente si aplica.
Si hay diálogo, escríbelo entre comillas en el idioma original. Sin texto ni logos en pantalla.
Respondes SOLO con JSON: {"prompt": "...", "negativo": "..."}"""


def enhance_video_prompt(idea: str, fmt: str, duration: int) -> dict:
    if not available():
        base = (f"{idea}. Photorealistic, cinematic lighting, shot on 35mm lens, shallow depth of field, "
                f"natural skin textures, smooth camera movement, ultra detailed, {'vertical framing' if fmt == '9:16' else 'widescreen framing'}.")
        return {"prompt": base, "negativo": "blurry, distorted faces, extra fingers, text, watermark, cartoon",
                "aviso": "Mejora básica sin IA. Añade tu clave de Claude para prompts de director."}
    data = ask_json(PROMPT_SYSTEM, f"Idea: {idea}\nFormato: {fmt}\nDuración: {duration} segundos")
    return {"prompt": data.get("prompt", idea), "negativo": data.get("negativo", "")}


# ------------------------------------------------------------------ VIDEO LARGO (hasta 30 min)
LONG_OUTLINE_SYSTEM = """Eres guionista y director de cine. Planificas un video largo hecho con clips de IA
hiperrealista (cada clip es una escena independiente de pocos segundos). Respondes SOLO con JSON:
{"titulo": "...", "descripcion": "descripción para YouTube (3-5 líneas)", "hashtags": ["#..."],
 "biblia": "EN INGLÉS: descripción visual fija que se repetirá en cada prompt para mantener coherencia: personajes (edad, cara, pelo, ropa exacta), lugares, época, paleta de color, estilo de cámara y de luz",
 "actos": [{"resumen": "qué pasa en este tramo", "escenas": N}]}
La suma de escenas de los actos debe ser exactamente el número pedido. Estructura con gancho, desarrollo y cierre."""

LONG_SCENES_SYSTEM = """Eres director de fotografía. Escribes escenas consecutivas de un video largo hecho con clips
de IA hiperrealista. Cada escena es UNA acción visual clara que cabe en un clip de la duración indicada.
Mantén la continuidad con la escena anterior y respeta siempre la biblia visual.
Respondes SOLO con JSON: {"escenas": [{"prompt": "EN INGLÉS, prompt cinematográfico autosuficiente: sujeto, acción, lugar, luz, lente, movimiento de cámara. Sin texto en pantalla.", "narracion": "texto en el idioma pedido que dirá el narrador en esta escena, o vacío"}]}"""


def _chunks(total: int, size: int):
    i = 0
    while i < total:
        yield i, min(size, total - i)
        i += size


def plan_long_video(idea: str, total_seconds: int, scene_seconds: int, fmt: str = "16:9",
                    narration: bool = True, language: str = "español", progress=lambda p, m: None) -> dict:
    """Divide un video largo en escenas (prompt + narración). Funciona para cientos de escenas."""
    n = max(1, round(total_seconds / scene_seconds))
    words = int(scene_seconds * 2.3)
    if not available():
        return _local_long_plan(idea, n, narration)
    progress(0.0, "Planificando la historia")
    outline = ask_json(LONG_OUTLINE_SYSTEM,
                       f"Idea: {idea}\nDuración total: {total_seconds} s\nNúmero de escenas: {n} de {scene_seconds} s\n"
                       f"Formato: {fmt}\nIdioma de títulos y narración: {language}")
    acts = outline.get("actos") or [{"resumen": idea, "escenas": n}]
    # asignar cada escena a su acto (corrige la suma si no cuadra)
    plan_acts = []
    for a in acts:
        plan_acts += [a.get("resumen", "")] * max(1, int(a.get("escenas", 1)))
    plan_acts = (plan_acts + [acts[-1].get("resumen", "")] * n)[:n]
    bible = outline.get("biblia", "")
    scenes = []
    for start, size in _chunks(n, 20):
        progress(0.1 + 0.9 * start / n, f"Escribiendo escenas {start + 1}–{start + size} de {n}")
        prev = scenes[-1]["prompt"] if scenes else "(es el comienzo del video)"
        tramo = "\n".join(f"Escena {start + k + 1}: tramo «{plan_acts[start + k]}»" for k in range(size))
        data = ask_json(LONG_SCENES_SYSTEM,
                        f"Idea general: {idea}\nBiblia visual: {bible}\nDuración de cada clip: {scene_seconds} s\n"
                        f"Escena anterior: {prev}\nEscribe exactamente {size} escenas:\n{tramo}\n"
                        + (f"Narración: unas {words} palabras por escena en {language}, que se entienda como un relato continuo."
                           if narration else "Sin narración: deja 'narracion' vacío."))
        got = data.get("escenas", [])[:size]
        while len(got) < size:  # rellena si la IA devolvió menos
            got.append({"prompt": got[-1]["prompt"] if got else idea, "narracion": ""})
        scenes += [{"prompt": s.get("prompt", idea), "narracion": s.get("narracion", "") if narration else ""} for s in got]
    return {"titulo": outline.get("titulo", idea[:70]), "descripcion": outline.get("descripcion", idea),
            "hashtags": outline.get("hashtags", []), "biblia": bible, "escenas": scenes}


def _local_long_plan(idea: str, n: int, narration: bool) -> dict:
    shots = ["establishing wide aerial shot", "slow dolly-in medium shot", "close-up detail shot",
             "tracking shot following the subject", "low-angle hero shot", "over-the-shoulder shot",
             "handheld documentary shot", "slow-motion shot", "golden hour silhouette shot", "top-down drone shot"]
    style = "Photorealistic, cinematic lighting, 35mm lens, shallow depth of field, natural colors, no text."
    scenes = [{"prompt": f"{idea}. {shots[i % len(shots)].capitalize()}, part {i + 1} of {n}. {style}",
               "narracion": ""} for i in range(n)]
    words = re.findall(r"\w+", idea.lower())
    return {"titulo": idea[:70], "descripcion": idea, "biblia": "",
            "hashtags": ["#" + w for w in words if len(w) > 3][:5] + ["#IA", "#videoIA"],
            "escenas": scenes,
            "aviso": "Plan básico sin IA (mismas ideas con distintos planos de cámara). "
                     "Añade tu clave de Claude para una historia real con narración, o edita las escenas a mano."}
