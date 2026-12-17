"""Las 6 plantillas de estilo. Cada una define colores, fondo animado,
subtítulos cinéticos, transiciones, música y efectos de sonido."""

TEMPLATES = {
    "viral": {
        "nombre": "Clásico Viral",
        "desc": "Texto gigante amarillo, cortes rápidos y energía alta.",
        "bg": ["#0d0d0d", "#2b1055"], "accent": "#ffd400", "text": "#ffffff",
        "fondo": "particulas",
        "titular": {"color": "#ffd400", "caja": None, "mayus": True, "entrada": "pop"},
        "subs": {"fuente": "Impact", "color": "#ffffff", "resalte": "#ffd400", "borde": "#000000",
                 "palabras": 3, "mayus": True, "anim": "pop", "pos": 0.70},
        "transiciones": ["zoomin", "slideleft", "circleopen", "smoothleft"],
        "musica": {"tempo": 128, "escala": "menor", "raiz": 57, "energia": 1.0},
        "sfx": "whoosh",
    },
    "documental": {
        "nombre": "Documental",
        "desc": "Serio y elegante: serif, tonos cálidos, transiciones suaves.",
        "bg": ["#1a140e", "#4a3826"], "accent": "#e8c07d", "text": "#f5ecd9",
        "fondo": "polvo",
        "titular": {"color": "#f5ecd9", "caja": None, "mayus": False, "entrada": "fade", "serif": True},
        "subs": {"fuente": "Georgia", "color": "#f5ecd9", "resalte": "#e8c07d", "borde": "#000000",
                 "palabras": 6, "mayus": False, "anim": "fade", "pos": 0.85},
        "transiciones": ["fade", "dissolve", "fadeblack"],
        "musica": {"tempo": 70, "escala": "menor", "raiz": 50, "energia": 0.4},
        "sfx": "ninguno",
    },
    "misterio": {
        "nombre": "Misterio",
        "desc": "Oscuro, niebla y rojo intenso. Ideal para casos e historias.",
        "bg": ["#050505", "#1c0408"], "accent": "#ff1f3d", "text": "#eaeaea",
        "fondo": "niebla",
        "titular": {"color": "#ff1f3d", "caja": None, "mayus": True, "entrada": "glitch"},
        "subs": {"fuente": "Arial Black", "color": "#eaeaea", "resalte": "#ff1f3d", "borde": "#000000",
                 "palabras": 3, "mayus": True, "anim": "pop", "pos": 0.72},
        "transiciones": ["fadeblack", "pixelize", "radial"],
        "musica": {"tempo": 60, "escala": "frigio", "raiz": 45, "energia": 0.5},
        "sfx": "impacto",
    },
    "anime": {
        "nombre": "Anime",
        "desc": "Líneas de velocidad, colores vivos y textos con caja.",
        "bg": ["#ff3d7f", "#3d5afe"], "accent": "#ffffff", "text": "#ffffff",
        "fondo": "lineas_velocidad",
        "titular": {"color": "#111111", "caja": "#ffffff", "mayus": True, "entrada": "slam"},
        "subs": {"fuente": "Arial Black", "color": "#ffffff", "resalte": "#ffe600", "borde": "#1a1a1a",
                 "palabras": 2, "mayus": True, "anim": "bounce", "pos": 0.72},
        "transiciones": ["slideup", "wipeleft", "circleopen", "zoomin"],
        "musica": {"tempo": 150, "escala": "mayor", "raiz": 60, "energia": 1.0},
        "sfx": "pop",
    },
    "minimalista": {
        "nombre": "Minimalista",
        "desc": "Fondo claro, tipografía limpia, mucho aire.",
        "bg": ["#f4f4f0", "#e7e7e1"], "accent": "#111111", "text": "#111111",
        "fondo": "degradado",
        "titular": {"color": "#111111", "caja": None, "mayus": False, "entrada": "slide", "borde": False},
        "subs": {"fuente": "Arial", "color": "#111111", "resalte": "#ff5a36", "borde": "#f4f4f0",
                 "palabras": 4, "mayus": False, "anim": "fade", "pos": 0.80},
        "transiciones": ["fade", "smoothleft", "wipeleft"],
        "musica": {"tempo": 90, "escala": "mayor", "raiz": 62, "energia": 0.3},
        "sfx": "pop",
    },
    "motion": {
        "nombre": "Motion Graphics",
        "desc": "Formas geométricas animadas y colores corporativos.",
        "bg": ["#0b132b", "#1c2541"], "accent": "#5bc0be", "text": "#ffffff",
        "fondo": "formas",
        "titular": {"color": "#ffffff", "caja": "#5bc0be", "mayus": True, "entrada": "slide"},
        "subs": {"fuente": "Arial Black", "color": "#ffffff", "resalte": "#5bc0be", "borde": "#0b132b",
                 "palabras": 3, "mayus": False, "anim": "pop", "pos": 0.78},
        "transiciones": ["smoothleft", "slideup", "circleopen", "wipeleft"],
        "musica": {"tempo": 110, "escala": "mayor", "raiz": 55, "energia": 0.7},
        "sfx": "whoosh",
    },
}


def get(tid: str) -> dict:
    return TEMPLATES.get(tid) or TEMPLATES["viral"]


def listing() -> list[dict]:
    return [{"id": k, "nombre": v["nombre"], "desc": v["desc"], "bg": v["bg"], "accent": v["accent"],
             "fondo": v["fondo"]} for k, v in TEMPLATES.items()]


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
