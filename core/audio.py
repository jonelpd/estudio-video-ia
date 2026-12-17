"""Música de fondo procedural, efectos de sonido y mezcla final."""
import math

import numpy as np

from .voice import SR

SCALES = {"mayor": [0, 2, 4, 5, 7, 9, 11], "menor": [0, 2, 3, 5, 7, 8, 10], "frigio": [0, 1, 3, 5, 7, 8, 10]}


def _midi(n):
    return 440.0 * 2 ** ((n - 69) / 12)


def _env(n, a=0.01, r=0.2):
    e = np.ones(n, np.float32)
    na, nr = int(a * SR), int(r * SR)
    if na:
        e[:na] = np.linspace(0, 1, na)
    if nr and nr < n:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


# ------------------------------------------------------------------ efectos
def sfx(name: str) -> np.ndarray:
    rng = np.random.default_rng(1)
    if name == "whoosh":
        n = int(0.55 * SR)
        noise = rng.standard_normal(n).astype(np.float32)
        t = np.linspace(0, 1, n)
        # filtro paso bajo móvil sencillo
        out = np.zeros(n, np.float32)
        y = 0.0
        for i in range(n):
            a = 0.02 + 0.25 * math.sin(math.pi * t[i])
            y += a * (noise[i] - y)
            out[i] = y
        return out * np.sin(np.pi * t) ** 2 * 1.6
    if name == "pop":
        n = int(0.12 * SR)
        t = np.arange(n) / SR
        f = 900 * np.exp(-t * 30) + 300
        return (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 35) * 0.6).astype(np.float32)
    if name == "impacto":
        n = int(1.2 * SR)
        t = np.arange(n) / SR
        boom = np.sin(2 * np.pi * (55 * t + 40 * (1 - np.exp(-t * 8)) / 8)) * np.exp(-t * 3.5)
        hit = rng.standard_normal(n) * np.exp(-t * 25) * 0.3
        return ((boom + hit) * 0.8).astype(np.float32)
    if name == "click":
        n = int(0.03 * SR)
        return (rng.standard_normal(n) * np.exp(-np.arange(n) / SR * 200) * 0.4).astype(np.float32)
    return np.zeros(1, np.float32)


# ------------------------------------------------------------------ música
def music(duration: float, cfg: dict) -> np.ndarray:
    tempo = cfg.get("tempo", 100)
    scale = SCALES.get(cfg.get("escala", "menor"), SCALES["menor"])
    root = cfg.get("raiz", 57)
    energy = cfg.get("energia", 0.6)
    n = int(duration * SR) + SR
    out = np.zeros(n, np.float32)
    beat = 60 / tempo
    bar = beat * 4
    prog = [0, 5, 3, 4] if scale is SCALES["mayor"] else [0, 5, 2, 6]
    t_bar = 0.0
    i = 0
    while t_bar < duration + bar:
        deg = prog[i % len(prog)]
        chord = [root + scale[(deg + k) % 7] + 12 * ((deg + k) // 7) for k in (0, 2, 4)]
        s0 = int(t_bar * SR)
        ln = int(bar * SR)
        tt = np.arange(ln) / SR
        pad = sum(np.sin(2 * np.pi * _midi(m) * tt) + 0.3 * np.sin(2 * np.pi * _midi(m) * 2.003 * tt) for m in chord)
        pad *= _env(ln, 0.4, 0.6) * 0.06
        bass = np.sin(2 * np.pi * _midi(chord[0] - 12) * tt) * 0.12 * _env(ln, 0.02, 0.3)
        seg = pad + bass
        if energy >= 0.65:  # batería sencilla
            for b in range(4):
                ks = int(b * beat * SR)
                kl = int(0.25 * SR)
                kt = np.arange(kl) / SR
                kick = np.sin(2 * np.pi * (50 + 90 * np.exp(-kt * 30)) * kt) * np.exp(-kt * 12) * 0.5
                seg[ks:ks + kl] += kick[: max(0, min(kl, ln - ks))]
                hs = int((b + 0.5) * beat * SR)
                hl = int(0.05 * SR)
                hat = np.random.default_rng(b).standard_normal(hl) * np.exp(-np.arange(hl) / SR * 90) * 0.06
                seg[hs:hs + hl] += hat[: max(0, min(hl, ln - hs))]
        elif energy >= 0.45:  # arpegio
            for b in range(8):
                m = chord[b % 3] + 12
                s = int(b * beat / 2 * SR)
                l = int(beat / 2 * SR)
                at = np.arange(l) / SR
                seg[s:s + l] += (np.sin(2 * np.pi * _midi(m) * at) * np.exp(-at * 6) * 0.05)[: max(0, min(l, ln - s))]
        end = min(s0 + ln, n)
        if end > s0:
            out[s0:end] += seg[: end - s0]
        t_bar += bar
        i += 1
    out = out[: int(duration * SR)]
    fade = min(len(out), int(1.5 * SR))
    out[-fade:] *= np.linspace(1, 0, fade)
    return out / (np.abs(out).max() + 1e-6) * 0.5


# ------------------------------------------------------------------ mezcla
def mix(narration: np.ndarray, music_track: np.ndarray | None, sfx_events: list[tuple[float, str]],
        music_volume: float = 0.18, extra: np.ndarray | None = None) -> np.ndarray:
    n = len(narration)
    out = narration.copy() * 1.0
    if music_track is not None and len(music_track):
        m = np.resize(music_track, n) if len(music_track) < n else music_track[:n]
        # "ducking": baja la música cuando hay voz
        env = np.abs(narration)
        win = int(0.25 * SR)
        k = np.ones(win) / win
        env = np.convolve(env, k, mode="same")
        duck = 1 - np.clip(env * 12, 0, 0.6)
        out += m * music_volume * duck
    if extra is not None and len(extra):
        e = extra[:n] if len(extra) >= n else np.pad(extra, (0, n - len(extra)))
        out += e
    for t, name in sfx_events:
        s = sfx(name)
        i = int(t * SR)
        if i >= n or len(s) < 2:
            continue
        j = min(n, i + len(s))
        out[i:j] += s[: j - i] * 0.45
    peak = np.abs(out).max()
    if peak > 0.98:
        out = out / peak * 0.98
    return out
