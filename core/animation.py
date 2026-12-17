"""Motor de animación 2D/3D por fotogramas.

Todo se dibuja con Pillow + numpy y se envía a FFmpeg a 60 FPS. El mismo
motor sirve para la vista previa en vivo (a baja resolución) y para exportar.
"""
import math
import random
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import config
from .templates import hex_rgb

# ------------------------------------------------------------------ fuentes
FONT_CANDIDATES = {
    "bold": ["C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/arialbd.ttf", "/System/Library/Fonts/Supplemental/Impact.ttf",
             "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"],
    "serif": ["C:/Windows/Fonts/georgiab.ttf", "C:/Windows/Fonts/timesbd.ttf", "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"],
    "regular": ["C:/Windows/Fonts/arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
    "emoji": ["C:/Windows/Fonts/seguiemj.ttf", "/System/Library/Fonts/Apple Color Emoji.ttc",
              "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"],
}


@lru_cache(maxsize=64)
def font(kind: str, size: int):
    for p in FONT_CANDIDATES.get(kind, []) + FONT_CANDIDATES["bold"]:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default(size)


def emoji_image(ch: str, size: int):
    """Dibuja un emoji a color si el sistema tiene fuente de emojis."""
    if not ch:
        return None
    for p in FONT_CANDIDATES["emoji"]:
        if not Path(p).exists():
            continue
        try:
            native = 109 if "Noto" in p else size
            f = ImageFont.truetype(p, native)
            img = Image.new("RGBA", (int(native * 1.4), int(native * 1.4)), (0, 0, 0, 0))
            ImageDraw.Draw(img).text((native * 0.1, native * 0.1), ch, font=f, embedded_color=True)
            bbox = img.getbbox()
            if not bbox:
                return None
            img = img.crop(bbox)
            return img.resize((size, int(size * img.height / img.width)), Image.LANCZOS)
        except Exception:
            continue
    return None


def ease_out_back(x):
    x = min(max(x, 0), 1)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def ease_out(x):
    x = min(max(x, 0), 1)
    return 1 - (1 - x) ** 3


def mix(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


def gradient(W, H, c1, c2, angle=90):
    y = np.linspace(0, 1, H)[:, None]
    x = np.linspace(0, 1, W)[None, :]
    k = (y * math.sin(math.radians(angle)) + x * math.cos(math.radians(angle)))
    k = (k - k.min()) / (k.max() - k.min() + 1e-9)
    a, b = np.array(c1, float), np.array(c2, float)
    arr = a[None, None, :] * (1 - k[..., None]) + b[None, None, :] * k[..., None]
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def vignette(W, H, strength=0.6):
    y = np.linspace(-1, 1, H)[:, None]
    x = np.linspace(-1, 1, W)[None, :]
    d = np.sqrt(x ** 2 + y ** 2) / math.sqrt(2)
    a = (np.clip(d - 0.35, 0, 1) / 0.65) ** 1.5 * 255 * strength
    v = np.zeros((H, W, 4), np.uint8)
    v[..., 3] = a.astype(np.uint8)
    return Image.fromarray(v, "RGBA")


# ------------------------------------------------------------------ fondos 2D
class Background:
    def __init__(self, kind, W, H, c1, c2, accent, seed=0):
        self.kind, self.W, self.H = kind, W, H
        self.c1, self.c2, self.acc = hex_rgb(c1), hex_rgb(c2), hex_rgb(accent)
        self.u = min(W, H)
        self.rnd = random.Random(seed)
        self.base = gradient(W, H, self.c1, self.c2, 90 if H > W else 30)
        self.vig = vignette(W, H, 0.55 if kind not in ("degradado",) else 0.12)
        r = self.rnd
        self.pts = [(r.random(), r.random(), r.uniform(0.3, 1), r.uniform(0.002, 0.008)) for _ in range(70)]
        if kind == "niebla":
            self.blobs = []
            for i in range(4):
                s = int(self.u * r.uniform(0.7, 1.2))
                b = Image.new("RGBA", (s, s), (0, 0, 0, 0))
                col = self.acc if i == 0 else (60, 60, 70)
                ImageDraw.Draw(b).ellipse((s * .2, s * .2, s * .8, s * .8), fill=col + (70 if i == 0 else 90,))
                self.blobs.append((b.filter(ImageFilter.GaussianBlur(s * 0.12)), r.random(), r.random(), r.uniform(.03, .08)))

    def frame(self, t: float) -> Image.Image:
        W, H, u, k = self.W, self.H, self.u, self.kind
        img = self.base.copy()
        d = ImageDraw.Draw(img, "RGBA")
        if k in ("particulas", "polvo"):
            for x, y, s, v in self.pts:
                yy = (y - t * v * (12 if k == "particulas" else 3)) % 1.0
                xx = x + 0.01 * math.sin(t * 1.5 + y * 20)
                rad = u * (0.004 + 0.01 * s) * (1 if k == "particulas" else 0.5)
                col = self.acc if k == "particulas" else (255, 230, 190)
                a = int(120 + 120 * s * (0.5 + 0.5 * math.sin(t * 3 + x * 10)))
                d.ellipse((xx * W - rad, yy * H - rad, xx * W + rad, yy * H + rad), fill=col + (a // (1 if k == "particulas" else 2),))
        elif k == "lineas_velocidad":
            cx, cy = W / 2, H * 0.42
            rr = random.Random(int(t * 24))
            for _ in range(60):
                a = rr.random() * math.tau
                r0 = u * rr.uniform(0.35, 0.6)
                r1 = max(W, H) * 1.2
                w = rr.uniform(2, 10) * u / 1080
                pts = [(cx + math.cos(a) * r0, cy + math.sin(a) * r0),
                       (cx + math.cos(a + 0.01) * r1, cy + math.sin(a + 0.01) * r1),
                       (cx + math.cos(a - 0.01) * r1, cy + math.sin(a - 0.01) * r1)]
                d.polygon(pts, fill=(255, 255, 255, rr.randint(60, 160)))
                _ = w
        elif k == "niebla":
            for b, x, y, v in self.blobs:
                px = int((x + math.sin(t * v * 6 + y * 5) * 0.25) * W - b.width / 2)
                py = int((y + math.cos(t * v * 5 + x * 5) * 0.15) * H - b.height / 2)
                img.paste(b, (px, py), b)
            if int(t * 7) % 23 == 0:  # parpadeo
                d.rectangle((0, 0, W, H), fill=(255, 255, 255, 18))
        elif k == "degradado":
            cx = W * (0.5 + 0.3 * math.sin(t * 0.4))
            cy = H * (0.4 + 0.2 * math.cos(t * 0.3))
            r = u * 0.45
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=self.acc + (10,))
            d.line((W * 0.08, H * 0.92, W * 0.08 + W * 0.2 * ((t * 0.2) % 1), H * 0.92), fill=self.acc + (200,), width=max(2, u // 200))
        elif k == "formas":
            cx, cy = W / 2, H * 0.42
            for i in range(5):
                r = u * (0.12 + i * 0.09) * (1 + 0.04 * math.sin(t * 2 + i))
                a0 = (t * (40 + i * 25) * (1 if i % 2 else -1)) % 360
                d.arc((cx - r, cy - r, cx + r, cy + r), a0, a0 + 200 - i * 20,
                      fill=(self.acc if i % 2 == 0 else (255, 255, 255)) + (140,), width=max(2, int(u * 0.008)))
            for i in range(8):
                x = (i / 8 + t * 0.05) % 1 * W
                s = u * 0.03
                y = H * (0.85 + 0.05 * math.sin(t * 2 + i))
                rot = t * 90 + i * 45
                pts = [(x + s * math.cos(math.radians(rot + j * 90)), y + s * math.sin(math.radians(rot + j * 90))) for j in range(4)]
                d.polygon(pts, outline=self.acc + (180,), width=max(1, int(u * 0.004)))
        img.paste(self.vig, (0, 0), self.vig)
        return img


# ------------------------------------------------------------------ objetos 3D
def _project(pts, W, H, scale, cam=4.0, cy=0.45):
    out = []
    for x, y, z in pts:
        f = scale / (z + cam)
        out.append((W / 2 + x * f, H * cy + y * f, z))
    return out


def _rot(p, ax, ay, az=0.0):
    x, y, z = p
    y, z = y * math.cos(ax) - z * math.sin(ax), y * math.sin(ax) + z * math.cos(ax)
    x, z = x * math.cos(ay) + z * math.sin(ay), -x * math.sin(ay) + z * math.cos(ay)
    x, y = x * math.cos(az) - y * math.sin(az), x * math.sin(az) + y * math.cos(az)
    return (x, y, z)


def draw_3d(img, kind, t, acc, text=""):
    W, H = img.size
    u = min(W, H)
    d = ImageDraw.Draw(img, "RGBA")
    if kind == "cubo3d":
        v = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
        faces = [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)]
        rv = [_rot(p, t * 0.7, t * 1.1) for p in v]
        pv = _project(rv, W, H, u * 0.75)
        light = np.array([0.3, -0.6, -0.8])
        order = sorted(faces, key=lambda f: -sum(rv[i][2] for i in f))
        for f in order:
            a, b, c = (np.array(rv[i]) for i in f[:3])
            n = np.cross(b - a, c - a)
            n = n / (np.linalg.norm(n) + 1e-9)
            shade = 0.35 + 0.65 * abs(float(n @ light))
            col = tuple(int(ch * shade) for ch in acc)
            d.polygon([pv[i][:2] for i in f], fill=col + (235,), outline=(255, 255, 255, 120))
    elif kind == "esfera3d":
        pts = []
        n = 260
        for i in range(n):
            phi = math.acos(1 - 2 * (i + 0.5) / n)
            th = math.pi * (1 + 5 ** 0.5) * i
            pts.append((math.cos(th) * math.sin(phi), math.cos(phi), math.sin(th) * math.sin(phi)))
        rp = [_rot(p, 0.3, t * 0.8) for p in pts]
        pp = _project(rp, W, H, u * 0.9)
        for (x, y, z) in sorted(pp, key=lambda q: -q[2]):
            k = (1 - z) / 2
            r = u * (0.004 + 0.008 * k)
            d.ellipse((x - r, y - r, x + r, y + r), fill=mix((40, 40, 60), acc, k) + (int(90 + 165 * k),))
    elif kind == "tunel3d":
        for i in range(18):
            z = ((i - t * 3) % 18) * 0.6 + 0.2
            f = u * 0.9 / z
            cx = W / 2 + math.sin(t + z * 0.4) * u * 0.08
            cy = H * 0.45 + math.cos(t * 0.8 + z * 0.4) * u * 0.06
            a = int(max(0, min(255, 255 - z * 22)))
            d.rectangle((cx - f * .5, cy - f * .5, cx + f * .5, cy + f * .5), outline=acc + (a,), width=max(1, int(6 / z)))
    elif kind == "estrellas3d":
        rr = random.Random(7)
        for i in range(260):
            x, y = rr.uniform(-1, 1), rr.uniform(-1, 1)
            z = ((rr.random() * 4 - t * 1.2) % 4) + 0.05
            sx, sy = W / 2 + x / z * u * 0.5, H / 2 + y / z * u * 0.5
            r = max(1, u * 0.004 / z)
            d.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(255, 255, 255, int(min(255, 255 / z))))
    elif kind == "texto3d" and text:
        f = font("bold", int(u * 0.16))
        tw = d.textlength(text, font=f)
        layer = Image.new("RGBA", (int(tw + u * 0.1), int(u * 0.25)), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        depth = 14
        ang = math.sin(t * 1.2) * 0.9
        for i in range(depth, 0, -1):
            c = tuple(int(ch * (0.3 + 0.4 * (1 - i / depth))) for ch in acc)
            ld.text((u * 0.05 + i * math.sin(ang) * 1.5, u * 0.03 + i * 1.2), text, font=f, fill=c + (255,))
        ld.text((u * 0.05, u * 0.03), text, font=f, fill=(255, 255, 255, 255))
        sx = max(0.15, abs(math.cos(ang)))
        layer = layer.resize((max(1, int(layer.width * sx)), layer.height), Image.LANCZOS)
        if layer.width > W * 0.95:
            k = W * 0.95 / layer.width
            layer = layer.resize((int(layer.width * k), int(layer.height * k)), Image.LANCZOS)
        img.paste(layer, (int(W / 2 - layer.width / 2), int(H * 0.42 - layer.height / 2)), layer)


# ------------------------------------------------------------------ textos animados
def text_layer(text, W, H, color, box=None, serif=False, max_w=0.86, size=0.11, outline=True):
    u = min(W, H)
    fsize = int(u * size)
    kind = "serif" if serif else "bold"
    while True:
        f = font(kind, fsize)
        lines = _wrap(text, f, W * max_w)
        if len(lines) <= 3 or fsize < u * 0.05:
            break
        fsize = int(fsize * 0.88)
    dummy = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    lh = int(fsize * 1.12)
    wmax = max(dummy.textlength(l, font=f) for l in lines) if lines else 1
    pad = int(fsize * 0.35)
    img = Image.new("RGBA", (int(wmax + pad * 2), lh * len(lines) + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if box:
        d.rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius=pad, fill=hex_rgb(box) + (240,))
    stroke = 0 if (box or not outline) else max(2, fsize // 14)
    for i, l in enumerate(lines):
        lw = d.textlength(l, font=f)
        d.text(((img.width - lw) / 2, pad + i * lh), l, font=f, fill=hex_rgb(color) + (255,),
               stroke_width=stroke, stroke_fill=(0, 0, 0, 220))
    return img


def _wrap(text, f, maxw):
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    lines, cur = [], ""
    for w in text.split():
        test = (cur + " " + w).strip()
        if d.textlength(test, font=f) <= maxw or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def place_animated(img, layer, t, cx, cy, mode="pop", dur=None):
    """Pega una capa con animación de entrada (pop, slide, fade, slam, glitch)."""
    if layer is None:
        return
    p = t / 0.45
    if mode == "pop":
        s, a, dx = 0.4 + 0.6 * ease_out_back(p), ease_out(p * 2), 0
    elif mode == "slam":
        s, a, dx = 2.2 - 1.2 * ease_out(p * 1.6), ease_out(p * 3), 0
    elif mode == "slide":
        s, a, dx = 1, ease_out(p), (1 - ease_out(p)) * img.width * 0.25
    elif mode == "glitch":
        s, a = 1, ease_out(p)
        dx = (random.Random(int(t * 30)).uniform(-1, 1) * img.width * 0.015) if t < 0.6 or int(t * 10) % 17 == 0 else 0
    else:  # fade
        s, a, dx = 1 + 0.05 * (1 - ease_out(p * 0.6)), ease_out(p * 0.7), 0
    s *= 1 + 0.015 * math.sin(t * 2.2)  # respiración suave
    w, h = max(1, int(layer.width * s)), max(1, int(layer.height * s))
    lay = layer.resize((w, h), Image.BILINEAR) if (w, h) != layer.size else layer.copy()
    if a < 1:
        alpha = lay.getchannel("A").point(lambda v: int(v * a))
        lay.putalpha(alpha)
    img.paste(lay, (int(cx - w / 2 + dx), int(cy - h / 2)), lay)


def ken_burns(src: Image.Image, W, H, t, dur, mode="zoom", seed=0):
    """Movimiento de cámara suave (sub‑píxel) sobre una foto."""
    k = t / max(dur, 0.1)
    sw, sh = src.size
    base = max(W / sw, H / sh)
    if mode == "paneo":
        z = 1.12
        dirx = 1 if seed % 2 == 0 else -1
        ox = (0.5 + dirx * (k - 0.5) * 0.08)
        oy = 0.5
    elif mode == "ninguno":
        z, ox, oy = 1.0, 0.5, 0.5
    else:
        z = 1.0 + 0.12 * (k if seed % 2 == 0 else 1 - k)
        ox, oy = 0.5, 0.48
    scale = base * z
    vw, vh = W / scale, H / scale
    x0 = (sw - vw) * ox
    y0 = (sh - vh) * oy
    return src.transform((W, H), Image.AFFINE, (1 / scale, 0, x0, 0, 1 / scale, y0), resample=Image.BILINEAR)


# ------------------------------------------------------------------ escritura de video
class FrameWriter:
    def __init__(self, path: Path, W, H, fps=60):
        self.p = subprocess.Popen(
            [config.ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "17", "-pix_fmt", "yuv420p", str(path)],
            stdin=subprocess.PIPE)

    def write(self, img: Image.Image):
        self.p.stdin.write(img.convert("RGB").tobytes())

    def close(self):
        self.p.stdin.close()
        if self.p.wait() != 0:
            raise RuntimeError("FFmpeg falló al codificar el video")


# ------------------------------------------------------------------ generador de animaciones (pestaña 2D/3D)
ANIMATIONS = {
    "particulas": ("2D", "Partículas flotantes"),
    "ondas": ("2D", "Ondas de sonido"),
    "formas": ("2D", "Motion graphics geométrico"),
    "lineas_velocidad": ("2D", "Líneas de velocidad anime"),
    "niebla": ("2D", "Niebla misteriosa"),
    "degradado": ("2D", "Degradado minimalista"),
    "cubo3d": ("3D", "Cubo 3D giratorio"),
    "esfera3d": ("3D", "Esfera de puntos 3D"),
    "tunel3d": ("3D", "Túnel 3D"),
    "estrellas3d": ("3D", "Viaje entre estrellas 3D"),
    "texto3d": ("3D", "Texto 3D con profundidad"),
}


class AnimationScene:
    """Animación configurable: fondo + objeto 3D + título + subtítulo + logo."""

    def __init__(self, p: dict, W: int, H: int):
        self.p, self.W, self.H = p, W, H
        kind = p.get("tipo", "particulas")
        self.kind = kind
        bgkind = kind if kind in ("particulas", "formas", "lineas_velocidad", "niebla", "degradado") else "particulas"
        if kind in ("ondas",):
            bgkind = "degradado"
        if kind.endswith("3d"):
            bgkind = "niebla" if kind == "tunel3d" else "degradado"
        self.bg = Background(bgkind, W, H, p.get("color1", "#0b132b"), p.get("color2", "#3a0ca3"), p.get("acento", "#4cc9f0"))
        if kind.endswith("3d"):
            self.bg.base = gradient(W, H, hex_rgb(p.get("color1", "#0b132b")), hex_rgb(p.get("color2", "#3a0ca3")))
        self.acc = hex_rgb(p.get("acento", "#4cc9f0"))
        title = (p.get("texto") or "").strip()
        sub = (p.get("subtexto") or "").strip()
        self.title = text_layer(title.upper(), W, H, p.get("color_texto", "#ffffff"), size=0.1) if title and kind != "texto3d" else None
        self.sub = text_layer(sub, W, H, p.get("acento", "#4cc9f0"), size=0.05) if sub else None
        self.logo = None
        if p.get("logo") and Path(p["logo"]).exists():
            lg = Image.open(p["logo"]).convert("RGBA")
            s = min(W, H) * 0.22 / max(lg.size)
            self.logo = lg.resize((int(lg.width * s), int(lg.height * s)), Image.LANCZOS)

    def frame(self, t):
        W, H = self.W, self.H
        img = self.bg.frame(t)
        if self.kind == "ondas":
            d = ImageDraw.Draw(img, "RGBA")
            for j in range(5):
                pts = [(x, H * 0.45 + math.sin(x / W * math.tau * (2 + j * 0.5) + t * (2 + j)) * H * 0.06 * (1 - j * 0.15)
                        * math.sin(math.pi * x / W)) for x in range(0, W + 8, 8)]
                d.line(pts, fill=self.acc + (220 - j * 35,), width=max(2, min(W, H) // 150))
        if self.kind.endswith("3d"):
            draw_3d(img, self.kind, t, self.acc, (self.p.get("texto") or "").upper())
        cy_title = H * (0.75 if self.kind.endswith("3d") or self.kind == "ondas" else 0.42)
        place_animated(img, self.title, t - 0.2, W / 2, cy_title, self.p.get("entrada", "pop"))
        if self.sub is not None:
            place_animated(img, self.sub, t - 0.6, W / 2, cy_title + (self.title.height * 0.75 if self.title else H * 0.1), "slide")
        if self.logo is not None:
            place_animated(img, self.logo, t - 0.1, W / 2, H * 0.14, "pop")
        return img


def render_animation(p: dict, out: Path, W: int, H: int, fps: int = 60, progress=None):
    scene = AnimationScene(p, W, H)
    dur = float(p.get("duracion", 6))
    n = int(dur * fps)
    fw = FrameWriter(out, W, H, fps)
    for i in range(n):
        fw.write(scene.frame(i / fps))
        if progress and i % 30 == 0:
            progress(i / n)
    fw.close()
    return out
