"""
SaveFrame — Production-Ready YouTube Video Downloader Backend (FastAPI + yt-dlp)

Supports:
  - Per-IP rate limiting (behind reverse proxies like Render, Railway, Cloudflare, Nginx)
  - Optional proxy & cookies file via environment variables (YTDLP_PROXY, YTDLP_COOKIES_FILE)
  - Max video duration guard (MAX_VIDEO_DURATION_MIN) to protect server disk & bandwidth
  - Live yt-dlp download progress polling (/api/progress/{job_id})
  - Dynamic /robots.txt and /sitemap.xml for search engine indexing
  - Mobile- and desktop-safe Content-Disposition filenames
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
import yt_dlp

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

ALLOWED_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "music.youtube.com",
}

STANDARD_HEIGHTS = [2160, 1440, 1080, 720, 480, 360]

# Environment configuration
RATE_LIMIT_INFO_PER_MIN = int(os.getenv("RATE_LIMIT_INFO_PER_MIN", "25"))
RATE_LIMIT_DOWNLOAD_PER_MIN = int(os.getenv("RATE_LIMIT_DOWNLOAD_PER_MIN", "6"))
MAX_VIDEO_DURATION_MIN = int(os.getenv("MAX_VIDEO_DURATION_MIN", "180"))
YTDLP_PROXY = os.getenv("YTDLP_PROXY", "").strip()
YTDLP_COOKIES_FILE = os.getenv("YTDLP_COOKIES_FILE", "").strip()
PUBLIC_SITE_URL = os.getenv("PUBLIC_SITE_URL", "").strip().rstrip("/")

# In-memory job progress tracker
_jobs_lock = threading.Lock()
_jobs: dict[str, dict[str, Any]] = {}

# In-memory sliding-window rate limiter
_rate_lock = threading.Lock()
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)

app = FastAPI(title="SaveFrame API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "Content-Length"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def check_rate_limit(request: Request, bucket: str, max_requests: int, window_sec: int = 60) -> None:
    ip = _client_ip(request)
    key = f"{bucket}:{ip}"
    now = time.monotonic()
    cutoff = now - window_sec
    with _rate_lock:
        dq = _rate_buckets[key]
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= max_requests:
            retry_after = max(1, int(window_sec - (now - dq[0])))
            raise HTTPException(
                status_code=429,
                detail=f"Too many requests. Please wait {retry_after} seconds and try again.",
                headers={"Retry-After": str(retry_after)},
            )
        dq.append(now)


def _prune_old_jobs() -> None:
    cutoff = time.time() - 600
    with _jobs_lock:
        stale = [jid for jid, info in _jobs.items() if info.get("updated", 0) < cutoff]
        for jid in stale:
            _jobs.pop(jid, None)


def _set_job(job_id: str | None, **fields: Any) -> None:
    if not job_id:
        return
    with _jobs_lock:
        entry = _jobs.setdefault(job_id, {"status": "starting", "percent": 0, "speed": "", "eta": ""})
        entry.update(fields)
        entry["updated"] = time.time()


def _base_ydl_opts() -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    if YTDLP_PROXY:
        opts["proxy"] = YTDLP_PROXY
    if YTDLP_COOKIES_FILE and Path(YTDLP_COOKIES_FILE).is_file():
        opts["cookiefile"] = YTDLP_COOKIES_FILE
    return opts


def validate_youtube_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="Please paste a YouTube video link.")

    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(status_code=400, detail="URL must start with https:// or http://.")

    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise HTTPException(
            status_code=400,
            detail="Only valid YouTube links (youtube.com, youtu.be, youtube.com/shorts) are supported.",
        )
    return url


def sanitize_filename(name: str, fallback: str = "saveframe-video") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", name).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned[:120] or fallback).rstrip(". ")


def ascii_filename(name: str, fallback: str = "saveframe-video") -> str:
    encoded = name.encode("ascii", "ignore").decode("ascii")
    encoded = re.sub(r"\s+", " ", encoded).strip()
    return encoded or fallback


def format_duration(seconds: int | float | None) -> str:
    if not seconds:
        return "0:00"
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_views(count: int | None) -> str:
    if not count:
        return "—"
    if count >= 1_000_000_000:
        return f"{count / 1_000_000_000:.1f}B views"
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M views"
    if count >= 1_000:
        return f"{count / 1_000:.1f}K views"
    return f"{count:,} views"


def estimate_bytes(bitrate_kbps: float | None, duration_sec: float | None) -> int | None:
    if not bitrate_kbps or not duration_sec:
        return None
    return int((bitrate_kbps * 1000 / 8) * duration_sec)


def format_bytes(num_bytes: int | None) -> str:
    if not num_bytes or num_bytes <= 0:
        return "Auto size"
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024 or unit == "GB":
            return f"{val:.1f} {unit}" if unit in ("MB", "GB") else f"{int(val)} {unit}"
        val /= 1024
    return "Auto size"


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def cleanup_dir(path: str) -> None:
    shutil.rmtree(path, ignore_errors=True)


def _site_url(request: Request) -> str:
    if PUBLIC_SITE_URL:
        return PUBLIC_SITE_URL
    return str(request.base_url).rstrip("/")


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots_txt(request: Request) -> str:
    base = _site_url(request)
    return f"User-agent: *\nAllow: /\nDisallow: /api/\nSitemap: {base}/sitemap.xml\n"


@app.get("/sitemap.xml")
def sitemap_xml(request: Request) -> Response:
    base = _site_url(request)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{base}/</loc><changefreq>weekly</changefreq><priority>1.0</priority></url>\n"
        "</urlset>\n"
    )
    return Response(content=xml, media_type="application/xml")


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    _prune_old_jobs()
    return {
        "status": "ok",
        "mode": "live",
        "ffmpeg": has_ffmpeg(),
        "ytdlp": yt_dlp.version.__version__,
        "maxDurationMin": MAX_VIDEO_DURATION_MIN,
    }


@app.get("/api/progress/{job_id}")
def get_progress(job_id: str) -> dict[str, Any]:
    with _jobs_lock:
        info = _jobs.get(job_id)
    if not info:
        return {"status": "starting", "percent": 0, "speed": "Connecting…", "eta": ""}
    return info


@app.get("/api/info")
def get_video_info(
    request: Request,
    url: str = Query(..., description="YouTube video URL"),
) -> dict[str, Any]:
    check_rate_limit(request, "info", RATE_LIMIT_INFO_PER_MIN)
    clean_url = validate_youtube_url(url)
    ffmpeg_available = has_ffmpeg()

    ydl_opts = _base_ydl_opts()
    ydl_opts.update({"skip_download": True, "socket_timeout": 20})

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(clean_url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Could not read YouTube video info: {str(exc)[:220]}",
        ) from exc
    except Exception as exc:  # pragma: no cover
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error fetching video metadata: {str(exc)[:180]}",
        ) from exc

    if not info:
        raise HTTPException(status_code=422, detail="No video metadata returned for that link.")

    duration = info.get("duration") or 0
    if MAX_VIDEO_DURATION_MIN > 0 and duration > MAX_VIDEO_DURATION_MIN * 60:
        raise HTTPException(
            status_code=422,
            detail=f"Videos longer than {MAX_VIDEO_DURATION_MIN} minutes are not supported on this server.",
        )

    formats = info.get("formats") or []

    best_audio_kbps = 128.0
    best_audio_bytes = 0
    for fmt in formats:
        if fmt.get("acodec") != "none" and fmt.get("vcodec") == "none":
            abr = fmt.get("abr") or 0
            if abr > best_audio_kbps:
                best_audio_kbps = float(abr)
                best_audio_bytes = int(fmt.get("filesize") or fmt.get("filesize_approx") or 0)

    height_map: dict[int, dict[str, Any]] = {}
    for fmt in formats:
        height = fmt.get("height")
        vcodec = fmt.get("vcodec")
        if not height or vcodec in (None, "none"):
            continue
        if height not in STANDARD_HEIGHTS:
            continue

        is_progressive = fmt.get("acodec") not in (None, "none")
        if not ffmpeg_available and not is_progressive:
            continue

        ext = fmt.get("ext") or "mp4"
        fps = int(fmt.get("fps") or 30)
        size = fmt.get("filesize") or fmt.get("filesize_approx")
        if not size:
            size = estimate_bytes(fmt.get("tbr") or fmt.get("vbr"), duration)
        if size and not is_progressive:
            size += best_audio_bytes or (estimate_bytes(best_audio_kbps, duration) or 0)

        existing = height_map.get(height)
        prefer_new = (
            existing is None
            or (ext == "mp4" and existing["ext"] != "mp4")
            or (ext == existing["ext"] and fps > existing["fps"])
            or (ext == existing["ext"] and fps == existing["fps"] and (size or 0) > (existing["bytes"] or 0))
        )
        if prefer_new:
            badge = (
                "4K Ultra HD"
                if height >= 2160
                else "2K QHD"
                if height >= 1440
                else "Full HD"
                if height >= 1080
                else "HD"
                if height >= 720
                else "SD"
            )
            height_map[height] = {
                "id": str(height),
                "label": f"{height}p",
                "badge": badge,
                "container": "MP4",
                "ext": ext,
                "fps": fps,
                "codec": "H.264 / AAC" if ext == "mp4" else ext.upper(),
                "bytes": size or 0,
                "sizeLabel": format_bytes(size),
                "recommended": height == 1080,
                "requiresMerge": not is_progressive,
            }

    video_options = [height_map[h] for h in sorted(height_map.keys(), reverse=True)]

    if not video_options:
        video_options = [
            {
                "id": "best",
                "label": "Best Available",
                "badge": "MP4",
                "container": "MP4",
                "ext": "mp4",
                "fps": 30,
                "codec": "Auto",
                "bytes": 0,
                "sizeLabel": "Auto size",
                "recommended": True,
                "requiresMerge": False,
            }
        ]
    elif not any(opt["recommended"] for opt in video_options):
        video_options[0]["recommended"] = True

    audio_options = [
        {
            "id": "320",
            "label": "320 kbps",
            "badge": "Studio MP3" if ffmpeg_available else "Best Audio",
            "container": "MP3" if ffmpeg_available else "M4A",
            "codec": "MP3 Stereo" if ffmpeg_available else "AAC Audio",
            "bytes": estimate_bytes(320, duration) or 0,
            "sizeLabel": format_bytes(estimate_bytes(320, duration)),
            "recommended": True,
        },
        {
            "id": "192",
            "label": "192 kbps",
            "badge": "High Quality",
            "container": "MP3" if ffmpeg_available else "M4A",
            "codec": "MP3 Stereo" if ffmpeg_available else "AAC Audio",
            "bytes": estimate_bytes(192, duration) or 0,
            "sizeLabel": format_bytes(estimate_bytes(192, duration)),
            "recommended": False,
        },
        {
            "id": "128",
            "label": "128 kbps",
            "badge": "Compact",
            "container": "MP3" if ffmpeg_available else "M4A",
            "codec": "MP3 Stereo" if ffmpeg_available else "AAC Audio",
            "bytes": estimate_bytes(128, duration) or 0,
            "sizeLabel": format_bytes(estimate_bytes(128, duration)),
            "recommended": False,
        },
    ]

    return {
        "id": info.get("id") or "",
        "title": info.get("title") or "Untitled Video",
        "channel": info.get("uploader") or info.get("channel") or "YouTube Creator",
        "thumbnail": info.get("thumbnail") or "",
        "duration": duration,
        "durationLabel": format_duration(duration),
        "viewsLabel": format_views(info.get("view_count")),
        "uploadDate": info.get("upload_date") or "",
        "ffmpeg": ffmpeg_available,
        "videoOptions": video_options,
        "audioOptions": audio_options,
    }


@app.get("/api/download")
def download_video(
    request: Request,
    background_tasks: BackgroundTasks,
    url: str = Query(...),
    media_type: str = Query("video", alias="type", pattern="^(video|audio)$"),
    quality: str = Query("1080"),
    title: str = Query("saveframe-video"),
    job_id: str | None = Query(None),
) -> FileResponse:
    check_rate_limit(request, "download", RATE_LIMIT_DOWNLOAD_PER_MIN)
    clean_url = validate_youtube_url(url)
    ffmpeg_available = has_ffmpeg()
    safe_title = sanitize_filename(title)

    temp_dir = tempfile.mkdtemp(prefix="saveframe_")
    output_template = os.path.join(temp_dir, "media.%(ext)s")

    _set_job(job_id, status="starting", percent=2, speed="Connecting to YouTube…", eta="")

    def progress_hook(d: dict[str, Any]) -> None:
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            pct = int(min(94, (downloaded / total) * 100)) if total else 45
            speed = d.get("speed")
            speed_str = f"{speed / (1024 * 1024):.1f} MB/s" if speed else "Downloading…"
            eta = d.get("eta")
            eta_str = f"~{int(eta)}s left" if eta is not None else ""
            _set_job(job_id, status="downloading", percent=pct, speed=speed_str, eta=eta_str)
        elif status == "finished":
            _set_job(job_id, status="merging", percent=96, speed="Finalizing file…", eta="")

    ydl_opts = _base_ydl_opts()
    ydl_opts.update(
        {
            "outtmpl": output_template,
            "socket_timeout": 30,
            "progress_hooks": [progress_hook],
        }
    )

    if media_type == "audio":
        bitrate = quality if quality in {"128", "192", "320"} else "192"
        if ffmpeg_available:
            ydl_opts["format"] = "bestaudio/best"
            ydl_opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": bitrate,
                }
            ]
        else:
            ydl_opts["format"] = "bestaudio[ext=m4a]/bestaudio/best"
    else:
        if quality == "best":
            if ffmpeg_available:
                ydl_opts["format"] = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
                ydl_opts["merge_output_format"] = "mp4"
            else:
                ydl_opts["format"] = "best[ext=mp4]/best"
        else:
            try:
                target_height = int(quality)
            except ValueError as exc:
                cleanup_dir(temp_dir)
                _set_job(job_id, status="error", error="Invalid video resolution requested.")
                raise HTTPException(status_code=400, detail="Invalid video resolution requested.") from exc

            if ffmpeg_available:
                ydl_opts["format"] = (
                    f"bestvideo[height<={target_height}][ext=mp4]+bestaudio[ext=m4a]/"
                    f"bestvideo[height<={target_height}]+bestaudio/"
                    f"best[height<={target_height}][ext=mp4]/best[height<={target_height}]/best"
                )
                ydl_opts["merge_output_format"] = "mp4"
            else:
                ydl_opts["format"] = (
                    f"best[height<={target_height}][ext=mp4]/best[height<={target_height}]/best"
                )

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.extract_info(clean_url, download=True)
    except Exception as exc:
        cleanup_dir(temp_dir)
        err_msg = f"Download failed: {str(exc)[:220]}"
        _set_job(job_id, status="error", error=err_msg)
        raise HTTPException(status_code=422, detail=err_msg) from exc

    files = list(Path(temp_dir).glob("media.*"))
    if not files:
        cleanup_dir(temp_dir)
        _set_job(job_id, status="error", error="Downloaded file was not found.")
        raise HTTPException(status_code=500, detail="Downloaded file was not found.")

    file_path = files[0]
    ext = file_path.suffix.lstrip(".").lower() or ("mp3" if media_type == "audio" else "mp4")
    suffix = f"{quality}kbps" if media_type == "audio" else (f"{quality}p" if quality != "best" else "HD")
    download_name = f"{safe_title} ({suffix}).{ext}"
    ascii_name = ascii_filename(download_name, f"saveframe-video.{ext}")

    mime_map = {
        "mp4": "video/mp4",
        "webm": "video/webm",
        "mkv": "video/x-matroska",
        "mp3": "audio/mpeg",
        "m4a": "audio/mp4",
    }
    media_mime = mime_map.get(ext, "application/octet-stream")

    _set_job(job_id, status="ready", percent=100, speed="Sending to your device…", eta="")
    background_tasks.add_task(cleanup_dir, temp_dir)

    return FileResponse(
        path=str(file_path),
        media_type=media_mime,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{ascii_name}"; '
                f"filename*=UTF-8''{quote(download_name)}"
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )


if STATIC_DIR.exists():
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
