"""Subtítulos cinéticos en formato ASS (palabra por palabra, con resaltado y animación)."""
import re

from .templates import hex_rgb


def _ass_color(hexc: str, alpha: int = 0) -> str:
    r, g, b = hex_rgb(hexc)
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"


def _ts(t: float) -> str:
    t = max(t, 0)
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _clean(w: str) -> str:
    return w.replace("{", "(").replace("}", ")").replace("\\", "")


def chunk_words(words: list[dict], size: int) -> list[list[dict]]:
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= size or re.search(r"[.!?,;:]$", w["w"]):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def build_ass(words: list[dict], W: int, H: int, style: dict) -> str:
    u = min(W, H)
    size = int(u * (0.085 if H > W else 0.07))
    if style.get("palabras", 3) >= 5:
        size = int(size * 0.72)
    font = style.get("fuente", "Arial Black")
    upper = style.get("mayus", True)
    anim = style.get("anim", "pop")
    y = int(H * style.get("pos", 0.72))
    base, hi, border = style["color"], style["resalte"], style["borde"]
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: K,{font},{size},{_ass_color(base)},{_ass_color(hi)},{_ass_color(border)},&H96000000,-1,0,0,0,100,100,1,0,1,{max(3, size // 11)},{max(1, size // 30)},5,{int(W * 0.06)},{int(W * 0.06)},0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for chunk in chunk_words(words, style.get("palabras", 3)):
        c_start = chunk[0]["start"]
        c_end = chunk[-1]["end"] + 0.12
        for i, w in enumerate(chunk):
            st = w["start"] if i else c_start
            en = chunk[i + 1]["start"] if i + 1 < len(chunk) else c_end
            if en - st < 0.04:
                continue
            parts = []
            for j, ww in enumerate(chunk):
                txt = _clean(ww["w"].upper() if upper else ww["w"])
                if j == i:
                    if anim == "fade":
                        parts.append(r"{\c" + _ass_color(hi) + "}" + txt + r"{\c" + _ass_color(base) + "}")
                    else:
                        pop = r"\fscx125\fscy125\t(0,90,\fscx112\fscy112)" if anim == "pop" else r"\fscx100\fscy135\t(0,110,\fscx112\fscy112)"
                        parts.append(r"{\c" + _ass_color(hi) + pop + "}" + txt + r"{\c" + _ass_color(base) + r"\fscx100\fscy100}")
                else:
                    parts.append(txt)
            intro = ""
            if i == 0:
                if anim == "fade":
                    intro = r"\fad(150,0)"
                else:
                    intro = r"\fscx80\fscy80\t(0,100,\fscx100\fscy100)"
            text = "{" + rf"\an5\pos({W // 2},{y}){intro}" + "}" + " ".join(parts)
            lines.append(f"Dialogue: 0,{_ts(st)},{_ts(en)},K,,0,0,0,,{text}")
    return header + "\n".join(lines) + "\n"
