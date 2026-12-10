(() => {
  const ASL_ORIGIN = 'http://localhost:8000';
  const IFRAME_URL = `${ASL_ORIGIN}/?mode=extension`;
  const DEFAULT_SETTINGS = {
    enabled: true,
    corner: 'bottom-right',
    size: 'compact',
    rateOverride: 'auto',
    geminiApiKey: ''
  };

  let settings = { ...DEFAULT_SETTINGS };
  let overlayEl = null;
  let iframeEl = null;
  let currentVideoId = null;
  let attachedVideo = null;
  let videoCleanup = null;
  let lastSyncSentMs = 0;

  function isWatchPage() {
    return window.location.pathname === '/watch' && Boolean(getVideoId());
  }

  function getVideoId() {
    const id = new URLSearchParams(window.location.search).get('v') || '';
    return /^[A-Za-z0-9_-]{11}$/.test(id) ? id : null;
  }

  function postToAvatar(payload) {
    if (!iframeEl || !iframeEl.contentWindow) return;
    iframeEl.contentWindow.postMessage(payload, ASL_ORIGIN);
  }

  function applyOverlayClasses() {
    if (!overlayEl) return;
    overlayEl.classList.remove('asl-corner-bottom-right', 'asl-corner-bottom-left', 'asl-corner-top-right', 'asl-size-medium');
    overlayEl.classList.add(`asl-corner-${settings.corner || 'bottom-right'}`);
    if (settings.size === 'medium') overlayEl.classList.add('asl-size-medium');
  }

  function makeDraggable(container, handle) {
    let dragging = false;
    let startX = 0;
    let startY = 0;
    let origLeft = 0;
    let origTop = 0;

    handle.addEventListener('mousedown', (ev) => {
      if (ev.target.closest('button')) return;
      dragging = true;
      const rect = container.getBoundingClientRect();
      startX = ev.clientX;
      startY = ev.clientY;
      origLeft = rect.left;
      origTop = rect.top;
      container.style.left = `${origLeft}px`;
      container.style.top = `${origTop}px`;
      container.style.right = 'auto';
      container.style.bottom = 'auto';
      ev.preventDefault();
    });

    window.addEventListener('mousemove', (ev) => {
      if (!dragging) return;
      const maxX = Math.max(0, window.innerWidth - container.offsetWidth);
      const maxY = Math.max(0, window.innerHeight - container.offsetHeight);
      const nextX = Math.min(maxX, Math.max(0, origLeft + (ev.clientX - startX)));
      const nextY = Math.min(maxY, Math.max(0, origTop + (ev.clientY - startY)));
      container.style.left = `${nextX}px`;
      container.style.top = `${nextY}px`;
    });

    window.addEventListener('mouseup', () => {
      dragging = false;
    });
  }

  function ensureOverlay() {
    if (overlayEl) return overlayEl;
    overlayEl = document.createElement('div');
    overlayEl.id = 'asl-pip-overlay';

    const header = document.createElement('div');
    header.id = 'asl-pip-header';

    const title = document.createElement('div');
    title.className = 'asl-pip-title';
    const dot = document.createElement('span');
    dot.className = 'asl-pip-dot';
    title.appendChild(dot);
    title.appendChild(document.createTextNode('ASL Interpreter'));

    const actions = document.createElement('div');
    actions.className = 'asl-pip-actions';
    const minBtn = document.createElement('button');
    minBtn.id = 'asl-pip-min';
    minBtn.className = 'asl-pip-btn';
    minBtn.type = 'button';
    minBtn.title = 'Minimize';
    minBtn.textContent = '−';

    const closeBtn = document.createElement('button');
    closeBtn.id = 'asl-pip-close';
    closeBtn.className = 'asl-pip-btn';
    closeBtn.type = 'button';
    closeBtn.title = 'Close';
    closeBtn.textContent = '×';

    actions.appendChild(minBtn);
    actions.appendChild(closeBtn);
    header.appendChild(title);
    header.appendChild(actions);

    iframeEl = document.createElement('iframe');
    iframeEl.id = 'asl-pip-frame';
    iframeEl.src = IFRAME_URL;
    iframeEl.allow = 'autoplay';

    overlayEl.appendChild(header);
    overlayEl.appendChild(iframeEl);
    document.body.appendChild(overlayEl);

    makeDraggable(overlayEl, header);

    minBtn.addEventListener('click', () => {
      const minimized = overlayEl.classList.toggle('asl-minimized');
      minBtn.textContent = minimized ? '+' : '−';
    });

    closeBtn.addEventListener('click', () => {
      settings.enabled = false;
      chrome.storage.local.set({ enabled: false });
      removeOverlay();
    });

    iframeEl.addEventListener('load', () => {
      if (settings.geminiApiKey) {
        postToAvatar({ type: 'SET_GEMINI_KEY', apiKey: settings.geminiApiKey });
      }
      if (currentVideoId) {
        postToAvatar({ type: 'LOAD_VIDEO_ID', videoId: currentVideoId });
        syncVideoSnapshot(true);
      }
    });

    applyOverlayClasses();
    return overlayEl;
  }

  function removeOverlay() {
    if (videoCleanup) {
      videoCleanup();
      videoCleanup = null;
    }
    attachedVideo = null;
    if (overlayEl) {
      overlayEl.remove();
      overlayEl = null;
      iframeEl = null;
    }
  }

  function effectiveRate(video) {
    if (settings.rateOverride && settings.rateOverride !== 'auto') {
      const parsed = parseFloat(settings.rateOverride);
      if (Number.isFinite(parsed) && parsed > 0) return parsed;
    }
    return video ? (video.playbackRate || 1.0) : 1.0;
  }

  function syncVideoSnapshot(force = false) {
    const video = document.querySelector('video.html5-main-video') || document.querySelector('video');
    if (!video) return;
    const now = performance.now();
    if (!force && now - lastSyncSentMs < 150) return;
    lastSyncSentMs = now;
    postToAvatar({
      type: 'SYNC_TIME',
      currentTime: video.currentTime || 0,
      playing: !video.paused && !video.ended,
      playbackRate: effectiveRate(video)
    });
  }

  function attachVideoListeners() {
    const video = document.querySelector('video.html5-main-video') || document.querySelector('video');
    if (!video || video === attachedVideo) return;
    if (videoCleanup) videoCleanup();
    attachedVideo = video;

    const onTime = () => syncVideoSnapshot(false);
    const onSeeked = () => syncVideoSnapshot(true);
    const onPlay = () => postToAvatar({ type: 'PLAY_STATE', playing: true, currentTime: video.currentTime || 0 });
    const onPause = () => postToAvatar({ type: 'PLAY_STATE', playing: false, currentTime: video.currentTime || 0 });
    const onRate = () => postToAvatar({ type: 'SET_RATE', playbackRate: effectiveRate(video) });

    video.addEventListener('timeupdate', onTime);
    video.addEventListener('seeked', onSeeked);
    video.addEventListener('play', onPlay);
    video.addEventListener('pause', onPause);
    video.addEventListener('ratechange', onRate);

    videoCleanup = () => {
      video.removeEventListener('timeupdate', onTime);
      video.removeEventListener('seeked', onSeeked);
      video.removeEventListener('play', onPlay);
      video.removeEventListener('pause', onPause);
      video.removeEventListener('ratechange', onRate);
    };
  }

  function refreshPageState() {
    if (!settings.enabled || !isWatchPage()) {
      removeOverlay();
      return;
    }
    ensureOverlay();
    applyOverlayClasses();
    attachVideoListeners();

    const vid = getVideoId();
    if (vid && vid !== currentVideoId) {
      currentVideoId = vid;
      postToAvatar({ type: 'LOAD_VIDEO_ID', videoId: vid });
      setTimeout(() => syncVideoSnapshot(true), 400);
    }
  }

  chrome.storage.local.get(DEFAULT_SETTINGS, (stored) => {
    settings = { ...DEFAULT_SETTINGS, ...stored };
    refreshPageState();
  });

  chrome.runtime.onMessage.addListener((msg) => {
    if (msg && msg.type === 'ASL_SETTINGS_UPDATE' && msg.settings) {
      settings = { ...settings, ...msg.settings };
      if (overlayEl) {
        overlayEl.style.left = '';
        overlayEl.style.top = '';
        overlayEl.style.right = '';
        overlayEl.style.bottom = '';
      }
      refreshPageState();
      if (settings.enabled && iframeEl) {
        if (typeof msg.settings.geminiApiKey === 'string') {
          postToAvatar({ type: 'SET_GEMINI_KEY', apiKey: msg.settings.geminiApiKey });
        }
        postToAvatar({ type: 'SET_RATE', playbackRate: effectiveRate(attachedVideo) });
      }
    }
  });

  window.addEventListener('yt-navigate-finish', () => setTimeout(refreshPageState, 250));
  window.addEventListener('popstate', () => setTimeout(refreshPageState, 250));
  setInterval(() => {
    if (settings.enabled && isWatchPage()) attachVideoListeners();
  }, 1500);
})();
