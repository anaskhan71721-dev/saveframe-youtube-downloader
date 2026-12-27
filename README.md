# SaveFrame — YouTube Video Downloader Web App

A modern, deployment-ready web app for fetching and downloading YouTube videos in **4K, 1440p, 1080p Full HD, 720p HD, 480p, 360p (MP4)** or **MP3 audio** directly to any PC or phone.

## Features Included
- **Real YouTube Fetching & Downloading** via FastAPI + `yt-dlp` + `ffmpeg`
- **Live Server-Side Progress** (`/api/progress/{job_id}`) with speed & ETA
- **Per-IP Rate Limiting** & max duration cap (`MAX_VIDEO_DURATION_MIN`) to protect your server
- **Worldwide SEO Ready** (`robots.txt`, `sitemap.xml`, Open Graph, Twitter Card, JSON-LD `WebApplication` schema)
- **Monetization Ad Slot Ready** (clean, hidden-by-default `.ad-slot` container in `static/index.html`)
- **Cloud IP Protection Config** (optional `YTDLP_PROXY` and `YTDLP_COOKIES_FILE` env vars)
- **One-Click Launchers** for Windows, macOS/Linux, Docker, and Render.com

## 1. Run Locally (PC + Same Wi-Fi Phone)
- **Windows:** Double-click `start-windows.bat`
- **macOS / Linux:** Run `./start-mac-linux.sh`
- Open `http://127.0.0.1:8000` on your PC (or `http://<YOUR-PC-IP>:8000` on your phone).

## 2. Deploy Worldwide (Cloud / VPS)
### Option A: Render.com (`render.yaml`)
1. Push this folder to a GitHub repository.
2. On [Render](https://render.com), click **New → Blueprint** and select your repository.
3. Render automatically builds the `Dockerfile` (including `ffmpeg`), sets health checks on `/api/health`, and gives you a live HTTPS URL.
4. Connect your custom domain and set `PUBLIC_SITE_URL`.

### Option B: Any VPS with Docker (DigitalOcean, Hetzner, Hostinger)
```bash
cp .env.example .env
# Edit .env with your domain and limits
docker compose up -d --build
```
Put Nginx or Cloudflare in front for HTTPS and caching.

## 3. Enabling Ads
Open `static/index.html`, find `<!-- OPTIONAL AD SLOT #1 -->`, paste your ad network script inside `.ad-slot-inner`, and remove the `hidden` class.

## Responsible Use
Only use this application to download content you own or have permission to save for offline viewing, in compliance with copyright laws and YouTube's Terms of Service.
