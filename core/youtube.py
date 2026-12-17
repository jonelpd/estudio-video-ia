"""Conexión con tu canal (YouTube Data API v3 con tu clave de API)."""
import re
import statistics
from collections import Counter
from datetime import datetime, timezone

import httpx

from . import config

API = "https://www.googleapis.com/youtube/v3"
STOP = set("de la el en y a los las un una que por con para del al se su sus lo es mi tu como mas más the of to and in".split())


def _get(path, **params):
    key = config.get_key("youtube_api_key")
    if not key:
        raise RuntimeError("Añade tu clave de la API de YouTube en Ajustes (Google Cloud > YouTube Data API v3).")
    r = httpx.get(f"{API}/{path}", params={**params, "key": key}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"YouTube respondió {r.status_code}: {r.text[:300]}")
    return r.json()


def resolve_channel(ref: str) -> str:
    ref = ref.strip()
    m = re.search(r"(UC[\w-]{22})", ref)
    if m:
        return m.group(1)
    m = re.search(r"@([\w.\-]+)", ref)
    handle = "@" + m.group(1) if m else ref
    data = _get("channels", part="id", forHandle=handle)
    if data.get("items"):
        return data["items"][0]["id"]
    data = _get("search", part="snippet", type="channel", q=ref, maxResults=1)
    if not data.get("items"):
        raise RuntimeError("No encontré ese canal")
    return data["items"][0]["snippet"]["channelId"]


def channel_info(cid: str) -> dict:
    it = _get("channels", part="snippet,statistics,contentDetails", id=cid)["items"][0]
    st = it["statistics"]
    return {
        "id": cid,
        "nombre": it["snippet"]["title"],
        "descripcion": it["snippet"].get("description", "")[:400],
        "avatar": it["snippet"]["thumbnails"]["default"]["url"],
        "suscriptores": int(st.get("subscriberCount", 0)),
        "vistas": int(st.get("viewCount", 0)),
        "videos": int(st.get("videoCount", 0)),
        "uploads": it["contentDetails"]["relatedPlaylists"]["uploads"],
    }


def _duration_s(iso: str) -> int:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


def recent_videos(uploads: str, n: int = 30) -> list[dict]:
    pl = _get("playlistItems", part="contentDetails", playlistId=uploads, maxResults=min(n, 50))
    ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
    if not ids:
        return []
    vids = _get("videos", part="snippet,statistics,contentDetails", id=",".join(ids))["items"]
    now = datetime.now(timezone.utc)
    out = []
    for v in vids:
        st = v["statistics"]
        pub = datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))
        days = max((now - pub).days, 1)
        views = int(st.get("viewCount", 0))
        out.append({
            "id": v["id"], "titulo": v["snippet"]["title"], "publicado": pub.strftime("%Y-%m-%d"),
            "vistas": views, "likes": int(st.get("likeCount", 0)), "comentarios": int(st.get("commentCount", 0)),
            "duracion": _duration_s(v["contentDetails"]["duration"]), "vistas_dia": round(views / days, 1),
            "miniatura": v["snippet"]["thumbnails"].get("medium", {}).get("url"),
            "tags": v["snippet"].get("tags", [])[:10],
        })
    return out


def _metrics(videos: list[dict]) -> dict:
    if not videos:
        return {}
    views = [v["vistas"] for v in videos]
    shorts = [v for v in videos if v["duracion"] <= 60]
    longs = [v for v in videos if v["duracion"] > 60]
    words = Counter()
    for v in sorted(videos, key=lambda x: -x["vistas"])[:10]:
        for w in re.findall(r"\w+", v["titulo"].lower()):
            if len(w) > 3 and w not in STOP:
                words[w] += 1
    dates = sorted(datetime.fromisoformat(v["publicado"]) for v in videos)
    gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
    return {
        "vistas_promedio": int(statistics.mean(views)),
        "vistas_mediana": int(statistics.median(views)),
        "engagement_%": round(100 * sum(v["likes"] + v["comentarios"] for v in videos) / max(sum(views), 1), 2),
        "shorts": len(shorts), "largos": len(longs),
        "vistas_prom_shorts": int(statistics.mean([v["vistas"] for v in shorts])) if shorts else 0,
        "vistas_prom_largos": int(statistics.mean([v["vistas"] for v in longs])) if longs else 0,
        "dias_entre_videos": round(statistics.mean(gaps), 1) if gaps else None,
        "palabras_ganadoras": [w for w, _ in words.most_common(10)],
    }


def similar_channels(info: dict, videos: list[dict], n: int = 6) -> list[dict]:
    top = sorted(videos, key=lambda x: -x["vistas"])[:3]
    q = " ".join(top[0]["titulo"].split()[:5]) if top else info["nombre"]
    res = _get("search", part="snippet", type="channel", q=q, maxResults=n + 3)
    ids = [i["snippet"]["channelId"] for i in res.get("items", []) if i["snippet"]["channelId"] != info["id"]][:n]
    out = []
    for cid in ids:
        try:
            ci = channel_info(cid)
            vids = recent_videos(ci["uploads"], 10)
            ci["mejores_videos"] = [{"titulo": v["titulo"], "vistas": v["vistas"]} for v in sorted(vids, key=lambda x: -x["vistas"])[:5]]
            ci["metricas"] = _metrics(vids)
            out.append(ci)
        except Exception:
            continue
    return out


def analyze(ref: str) -> dict:
    cid = resolve_channel(ref)
    info = channel_info(cid)
    videos = recent_videos(info["uploads"], 30)
    report = {
        "canal": info,
        "metricas": _metrics(videos),
        "mejores_videos": sorted(videos, key=lambda x: -x["vistas_dia"])[:8],
        "peores_videos": sorted(videos, key=lambda x: x["vistas_dia"])[:5],
        "videos": videos,
    }
    try:
        report["similares"] = similar_channels(info, videos)
    except Exception as e:
        report["similares"] = []
        report["aviso_similares"] = str(e)
    return report
