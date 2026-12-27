(() => {
  const SAMPLE_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";
  const SAMPLE_VIDEO = {
    id: "sample-creator",
    title: "Cinematic Filmmaking from a Mountain Cabin — 4K Color Grading Breakdown",
    channel: "Northbound Studio",
    thumbnail: "./sample-thumb.jpg",
    duration: 868,
    durationLabel: "14:28",
    viewsLabel: "1.4M views",
    isSampleDemo: true,
    videoOptions: [
      { id: "2160", label: "2160p", badge: "4K Ultra HD", container: "MP4", fps: 60, codec: "H.264 / AAC", sizeLabel: "412.6 MB", recommended: false },
      { id: "1440", label: "1440p", badge: "2K QHD", container: "MP4", fps: 60, codec: "H.264 / AAC", sizeLabel: "218.4 MB", recommended: false },
      { id: "1080", label: "1080p", badge: "Full HD", container: "MP4", fps: 60, codec: "H.264 / AAC", sizeLabel: "114.2 MB", recommended: true },
      { id: "720", label: "720p", badge: "HD", container: "MP4", fps: 30, codec: "H.264 / AAC", sizeLabel: "58.7 MB", recommended: false },
      { id: "480", label: "480p", badge: "SD", container: "MP4", fps: 30, codec: "H.264 / AAC", sizeLabel: "31.5 MB", recommended: false },
      { id: "360", label: "360p", badge: "Data Saver", container: "MP4", fps: 30, codec: "H.264 / AAC", sizeLabel: "18.9 MB", recommended: false },
    ],
    audioOptions: [
      { id: "320", label: "320 kbps", badge: "Studio MP3", container: "MP3", codec: "MP3 Stereo", sizeLabel: "34.7 MB", recommended: true },
      { id: "192", label: "192 kbps", badge: "High Quality", container: "MP3", codec: "MP3 Stereo", sizeLabel: "20.8 MB", recommended: false },
      { id: "128", label: "128 kbps", badge: "Compact", container: "MP3", codec: "MP3 Stereo", sizeLabel: "13.9 MB", recommended: false },
    ],
  };

  const state = {
    liveBackend: false,
    ffmpeg: false,
    url: "",
    video: null,
    mediaType: "video", // "video" | "audio"
    selectedId: "1080",
    progressTimer: null,
  };

  // DOM References
  const form = document.getElementById("url-form");
  const urlInput = document.getElementById("youtube-url-input");
  const clearBtn = document.getElementById("clear-btn");
  const pasteBtn = document.getElementById("paste-btn");
  const fetchBtn = document.getElementById("fetch-btn");
  const sampleBtn = document.getElementById("sample-btn");
  const errorBanner = document.getElementById("error-banner");
  const errorText = document.getElementById("error-text");

  const modeIndicator = document.getElementById("mode-indicator");
  const modeLabel = document.getElementById("mode-label");

  const resultStage = document.getElementById("result-stage");
  const skeletonCard = document.getElementById("skeleton-card");
  const videoCard = document.getElementById("video-card");

  const videoThumb = document.getElementById("video-thumb");
  const videoDuration = document.getElementById("video-duration");
  const videoTitle = document.getElementById("video-title");
  const videoChannel = document.getElementById("video-channel");
  const videoViews = document.getElementById("video-views");
  const sourceLink = document.getElementById("source-link");

  const tabVideo = document.getElementById("tab-video");
  const tabAudio = document.getElementById("tab-audio");
  const qualityList = document.getElementById("quality-list");
  const downloadBtn = document.getElementById("download-btn");
  const downloadBtnLabel = document.getElementById("download-btn-label");
  const downloadNote = document.getElementById("download-note");

  const statusBox = document.getElementById("status-box");
  const statusTitle = document.getElementById("status-title");
  const statusPct = document.getElementById("status-pct");
  const progressFill = document.getElementById("progress-fill");
  const statusSpeed = document.getElementById("status-speed");
  const statusEta = document.getElementById("status-eta");
  const statusActions = document.getElementById("status-actions");
  const chooseAnotherBtn = document.getElementById("choose-another-btn");
  const newLinkBtn = document.getElementById("new-link-btn");

  function normalizeUrl(value) {
    const trimmed = value.trim();
    if (!trimmed) return "";
    if (/^https?:\/\//i.test(trimmed)) return trimmed;
    return `https://${trimmed}`;
  }

  function isValidYouTubeUrl(value) {
    try {
      const parsed = new URL(normalizeUrl(value));
      if (!["http:", "https:"].includes(parsed.protocol)) return false;
      const host = parsed.hostname.toLowerCase();
      return ["youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com"].includes(host);
    } catch {
      return false;
    }
  }

  function showError(msg) {
    errorText.textContent = msg;
    errorBanner.classList.remove("hidden");
  }

  function clearError() {
    errorBanner.classList.add("hidden");
    errorText.textContent = "";
  }

  function updateClearVisibility() {
    clearBtn.classList.toggle("hidden", !urlInput.value.trim());
  }

  function getActiveOptions() {
    if (!state.video) return [];
    return state.mediaType === "video" ? state.video.videoOptions : state.video.audioOptions;
  }

  function getSelectedOption() {
    const opts = getActiveOptions();
    return opts.find((o) => o.id === state.selectedId) || opts[0] || null;
  }

  function updateDownloadButton() {
    const opt = getSelectedOption();
    if (!opt) {
      downloadBtn.disabled = true;
      downloadBtnLabel.textContent = "Unavailable";
      return;
    }
    downloadBtn.disabled = false;
    downloadBtnLabel.textContent = `Download ${opt.label} ${opt.container} (${opt.sizeLabel})`;
  }

  function renderQualityOptions() {
    const opts = getActiveOptions();
    if (!opts.length) {
      qualityList.innerHTML = `<div class="download-note" style="padding:18px 0;">No formats available for this selection.</div>`;
      updateDownloadButton();
      return;
    }

    if (!opts.some((o) => o.id === state.selectedId)) {
      const rec = opts.find((o) => o.recommended) || opts[0];
      state.selectedId = rec.id;
    }

    qualityList.innerHTML = opts
      .map((opt) => {
        const isSelected = opt.id === state.selectedId;
        const isHighDef = ["2160", "1440", "1080", "320"].includes(opt.id);
        const subText =
          state.mediaType === "video"
            ? `${opt.container} · ${opt.codec} · ${opt.fps || 30}fps`
            : `${opt.container} · ${opt.codec}`;
        return `
          <button
            type="button"
            class="quality-option ${isSelected ? "is-selected" : ""}"
            role="radio"
            aria-checked="${isSelected}"
            data-id="${opt.id}"
          >
            <span class="quality-left">
              <span class="radio-circle" aria-hidden="true"></span>
              <span>
                <span class="quality-main">
                  <span class="quality-res">${opt.label}</span>
                  <span class="quality-badge ${isHighDef ? "is-hd" : ""}">${opt.badge}</span>
                </span>
                <span class="quality-sub" style="display:block;">${subText}</span>
              </span>
            </span>
            <span class="quality-size">${opt.sizeLabel}</span>
          </button>
        `;
      })
      .join("");

    qualityList.querySelectorAll(".quality-option").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedId = btn.dataset.id;
        resetStatusBox();
        renderQualityOptions();
      });
    });

    updateDownloadButton();
  }

  function stopProgressPolling() {
    if (state.progressTimer) {
      clearInterval(state.progressTimer);
      state.progressTimer = null;
    }
  }

  function resetStatusBox() {
    stopProgressPolling();
    statusBox.classList.add("hidden");
    statusBox.classList.remove("is-done");
    statusActions.classList.add("hidden");
    downloadBtn.classList.remove("hidden");
    downloadNote.classList.remove("hidden");
    progressFill.style.width = "0%";
    statusPct.textContent = "0%";
    statusSpeed.textContent = "";
    statusEta.textContent = "";
  }

  function renderVideoCard(video, url) {
    state.video = video;
    state.url = url;
    state.mediaType = "video";
    tabVideo.classList.add("is-active");
    tabVideo.setAttribute("aria-selected", "true");
    tabAudio.classList.remove("is-active");
    tabAudio.setAttribute("aria-selected", "false");

    const rec = video.videoOptions.find((o) => o.recommended) || video.videoOptions[0];
    state.selectedId = rec ? rec.id : "1080";

    videoThumb.src = video.thumbnail || "./sample-thumb.jpg";
    videoThumb.alt = video.title;
    videoDuration.textContent = video.durationLabel || "0:00";
    videoTitle.textContent = video.title;
    videoChannel.textContent = video.channel;
    videoViews.textContent = video.viewsLabel || "—";
    sourceLink.href = url;

    if (video.isSampleDemo && !state.liveBackend) {
      downloadNote.textContent = "UI Demo only — start the Python backend (server.py) to fetch and save real YouTube videos.";
    } else if (!state.ffmpeg) {
      downloadNote.textContent = "Live engine ready. Install ffmpeg on the host machine to enable 1080p/4K merging & MP3.";
    } else {
      downloadNote.textContent = "Connected to live YouTube engine. File saves directly to your device’s Downloads folder.";
    }

    resetStatusBox();
    renderQualityOptions();

    skeletonCard.classList.add("hidden");
    videoCard.classList.remove("hidden");
    resultStage.classList.remove("hidden");
    videoCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function parseFilenameFromHeader(headerValue, fallback) {
    if (!headerValue) return fallback;
    const utf8Match = headerValue.match(/filename\*=UTF-8''([^;]+)/i);
    if (utf8Match && utf8Match[1]) {
      try {
        return decodeURIComponent(utf8Match[1].trim());
      } catch {
        // fall through
      }
    }
    const asciiMatch = headerValue.match(/filename="([^"]+)"/i) || headerValue.match(/filename=([^;]+)/i);
    if (asciiMatch && asciiMatch[1]) {
      return asciiMatch[1].trim().replace(/^"|"$/g, "");
    }
    return fallback;
  }

  async function detectBackend() {
    if (location.protocol === "file:") {
      modeLabel.textContent = "No Backend";
      return;
    }
    try {
      const res = await fetch("/api/health", { method: "GET", cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      if (data && data.status === "ok") {
        state.liveBackend = true;
        state.ffmpeg = Boolean(data.ffmpeg);
        modeIndicator.classList.add("is-live");
        const isLocal = ["localhost", "127.0.0.1"].includes(location.hostname);
        modeLabel.textContent = state.ffmpeg
          ? (isLocal ? "Local Engine Ready" : "Online · Ready")
          : "Engine Ready (No FFmpeg)";
      }
    } catch {
      state.liveBackend = false;
      modeLabel.textContent = "No Backend";
    }
  }

  async function fetchVideoInfo(rawUrl, allowSampleFallback = false) {
    clearError();
    const normalized = normalizeUrl(rawUrl);
    if (!normalized) {
      showError("Please paste a YouTube video link first.");
      urlInput.focus();
      return;
    }
    if (!isValidYouTubeUrl(normalized)) {
      showError("That doesn’t look like a valid YouTube link. Use youtube.com/watch?v=... or youtu.be/...");
      urlInput.focus();
      return;
    }

    if (!state.liveBackend) {
      if (allowSampleFallback) {
        renderVideoCard(SAMPLE_VIDEO, normalized);
        return;
      }
      resultStage.classList.add("hidden");
      showError(
        "The download backend is not running here. To fetch real YouTube video data and save files to your PC or phone, start server.py using start-windows.bat or start-mac-linux.sh, then open the server URL (http://127.0.0.1:8000)."
      );
      return;
    }

    fetchBtn.disabled = true;
    fetchBtn.textContent = "Fetching…";
    resultStage.classList.remove("hidden");
    videoCard.classList.add("hidden");
    skeletonCard.classList.remove("hidden");

    try {
      const res = await fetch(`/api/info?url=${encodeURIComponent(normalized)}`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `Server error (${res.status}) fetching YouTube video info.`);
      }
      renderVideoCard(data, normalized);
    } catch (err) {
      resultStage.classList.add("hidden");
      skeletonCard.classList.add("hidden");
      showError(err.message || "Could not load video info from YouTube. Check the link and try again.");
    } finally {
      fetchBtn.disabled = false;
      fetchBtn.textContent = "Fetch Video";
    }
  }

  async function startLiveDownload(opt) {
    clearError();
    downloadBtn.classList.add("hidden");
    downloadNote.classList.add("hidden");
    statusBox.classList.remove("hidden", "is-done");
    statusActions.classList.add("hidden");
    statusTitle.textContent = `Fetching ${opt.label} ${opt.container} from YouTube…`;
    statusSpeed.textContent = "Connecting…";
    statusEta.textContent = opt.sizeLabel;
    progressFill.style.width = "3%";
    statusPct.textContent = "3%";

    const jobId = `job_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;

    // Poll real yt-dlp download progress from server.py
    stopProgressPolling();
    state.progressTimer = setInterval(async () => {
      try {
        const pRes = await fetch(`/api/progress/${jobId}`, { cache: "no-store" });
        if (!pRes.ok) return;
        const p = await pRes.json();
        if (p.status === "downloading") {
          const pct = Math.max(5, Math.min(95, p.percent || 5));
          progressFill.style.width = `${pct}%`;
          statusPct.textContent = `${pct}%`;
          statusTitle.textContent = `Downloading ${opt.label} ${opt.container}…`;
          statusSpeed.textContent = p.speed || "Downloading…";
          statusEta.textContent = p.eta || "";
        } else if (p.status === "merging") {
          progressFill.style.width = "96%";
          statusPct.textContent = "96%";
          statusTitle.textContent = "Merging video & audio…";
          statusSpeed.textContent = "Finalizing file";
          statusEta.textContent = "";
        }
      } catch {
        // ignore transient poll errors
      }
    }, 450);

    const params = new URLSearchParams({
      url: state.url,
      type: state.mediaType,
      quality: opt.id,
      title: state.video.title,
      job_id: jobId,
    });

    try {
      const res = await fetch(`/api/download?${params.toString()}`);
      stopProgressPolling();

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || `Download failed (HTTP ${res.status}).`);
      }

      statusTitle.textContent = "Saving file to your device…";
      statusSpeed.textContent = "Preparing download";
      progressFill.style.width = "98%";
      statusPct.textContent = "98%";

      const blob = await res.blob();
      const ext = opt.container.toLowerCase();
      const fallbackName = `${state.video.title.slice(0, 80)} (${opt.label}).${ext}`;
      const filename = parseFilenameFromHeader(res.headers.get("Content-Disposition"), fallbackName);

      const blobUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);

      const mb = (blob.size / (1024 * 1024)).toFixed(1);
      progressFill.style.width = "100%";
      statusPct.textContent = "100%";
      statusBox.classList.add("is-done");
      statusTitle.textContent = `Saved to your Downloads folder`;
      statusSpeed.textContent = filename;
      statusEta.textContent = `${mb} MB`;
      statusActions.classList.remove("hidden");
    } catch (err) {
      stopProgressPolling();
      resetStatusBox();
      showError(err.message || "Failed to download video from YouTube.");
    }
  }

  // Event Listeners
  urlInput.addEventListener("input", () => {
    updateClearVisibility();
    clearError();
  });

  clearBtn.addEventListener("click", () => {
    urlInput.value = "";
    updateClearVisibility();
    clearError();
    urlInput.focus();
  });

  pasteBtn.addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        urlInput.value = text.trim();
        updateClearVisibility();
        clearError();
        if (isValidYouTubeUrl(urlInput.value)) {
          fetchVideoInfo(urlInput.value);
        }
      }
    } catch {
      urlInput.focus();
      showError("Clipboard access was blocked. Press Ctrl+V (or ⌘+V) to paste your link.");
    }
  });

  sampleBtn.addEventListener("click", () => {
    urlInput.value = SAMPLE_URL;
    updateClearVisibility();
    fetchVideoInfo(SAMPLE_URL, true);
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    fetchVideoInfo(urlInput.value, false);
  });

  tabVideo.addEventListener("click", () => {
    state.mediaType = "video";
    tabVideo.classList.add("is-active");
    tabVideo.setAttribute("aria-selected", "true");
    tabAudio.classList.remove("is-active");
    tabAudio.setAttribute("aria-selected", "false");
    resetStatusBox();
    renderQualityOptions();
  });

  tabAudio.addEventListener("click", () => {
    state.mediaType = "audio";
    tabAudio.classList.add("is-active");
    tabAudio.setAttribute("aria-selected", "true");
    tabVideo.classList.remove("is-active");
    tabVideo.setAttribute("aria-selected", "false");
    resetStatusBox();
    renderQualityOptions();
  });

  downloadBtn.addEventListener("click", () => {
    const opt = getSelectedOption();
    if (!opt || !state.video) return;

    if (!state.liveBackend) {
      showError(
        "No backend connected — cannot download in Preview Mode. Run start-windows.bat or start-mac-linux.sh inside the saveframe folder and open http://127.0.0.1:8000 for real downloads."
      );
      return;
    }
    startLiveDownload(opt);
  });

  chooseAnotherBtn.addEventListener("click", resetStatusBox);

  newLinkBtn.addEventListener("click", () => {
    resetStatusBox();
    resultStage.classList.add("hidden");
    urlInput.value = "";
    updateClearVisibility();
    window.scrollTo({ top: 0, behavior: "smooth" });
    setTimeout(() => urlInput.focus(), 350);
  });

  // Init
  detectBackend();
})();
