const form = document.getElementById('cover-form');
const statusEl = document.getElementById('status');
const metaEl = document.getElementById('meta');
const resultEl = document.getElementById('result');
const playerEl = document.getElementById('player');
const downloadEl = document.getElementById('download-link');
const submitBtn = form.querySelector('button[type="submit"]');
const audioEl = document.getElementById('audio');
const youtubeUrlEl = document.getElementById('youtube-url');
const audioFilenameEl = document.getElementById('audio-filename');
const sourceTabEls = Array.from(document.querySelectorAll('.source-tab'));
const sourcePanelEls = Array.from(document.querySelectorAll('[data-source-panel]'));

let sourceMode = 'file';
let playerObjectUrl = null;
let coverRequestId = 0;

function setStatus(message, type = '') {
  statusEl.textContent = message;
  statusEl.classList.remove('error');
  if (type === 'error') {
    statusEl.classList.add('error');
  }
}

function resetPlayer() {
  if (playerObjectUrl) {
    URL.revokeObjectURL(playerObjectUrl);
    playerObjectUrl = null;
  }
  playerEl.removeAttribute('src');
  playerEl.load();
  downloadEl.href = '#';
}

function waitForAudioMetadata(audio, timeoutMs) {
  return new Promise((resolve, reject) => {
    const cleanup = () => {
      clearTimeout(timer);
      audio.removeEventListener('loadedmetadata', onLoaded);
      audio.removeEventListener('error', onError);
    };

    const onLoaded = () => {
      cleanup();
      resolve();
    };

    const onError = () => {
      cleanup();
      reject(new Error('audio error event'));
    };

    const timer = setTimeout(() => {
      cleanup();
      reject(new Error(`metadata timeout after ${timeoutMs}ms`));
    }, timeoutMs);

    audio.addEventListener('loadedmetadata', onLoaded);
    audio.addEventListener('error', onError);
  });
}

function extractYouTubeId(urlText) {
  const raw = (urlText || '').trim();
  if (!raw) {
    return null;
  }

  let parsed;
  try {
    parsed = new URL(raw);
  } catch (_error) {
    return null;
  }

  const host = parsed.hostname.toLowerCase().replace(/^www\./, '');
  const pathSegments = parsed.pathname.split('/').filter(Boolean);

  if (host === 'youtu.be') {
    return pathSegments[0] || null;
  }

  if (host.endsWith('youtube.com')) {
    if (parsed.pathname === '/watch') {
      return parsed.searchParams.get('v');
    }

    if (pathSegments[0] === 'shorts' || pathSegments[0] === 'embed') {
      return pathSegments[1] || null;
    }
  }

  return null;
}

function getYouTubeThumbnailCandidates(videoId) {
  return [
    `https://img.youtube.com/vi/${videoId}/maxresdefault.jpg`,
    `https://img.youtube.com/vi/${videoId}/sddefault.jpg`,
    `https://img.youtube.com/vi/${videoId}/hqdefault.jpg`,
  ];
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(url);
    img.onerror = () => reject(new Error(`thumbnail failed: ${url}`));
    img.src = url;
  });
}

async function resolveFirstThumbnail(urls) {
  for (const url of urls) {
    try {
      await loadImage(url);
      return url;
    } catch (_error) {
      // try next thumbnail candidate
    }
  }
  return null;
}

function clearYouTubeCover() {
  document.documentElement.style.setProperty('--yt-cover-image', 'none');
  document.documentElement.style.setProperty('--yt-cover-opacity', '0');
}

async function updateYouTubeCoverFromInput() {
  if (sourceMode !== 'youtube') {
    clearYouTubeCover();
    return;
  }

  const videoId = extractYouTubeId(youtubeUrlEl.value);
  if (!videoId) {
    clearYouTubeCover();
    return;
  }

  const requestId = ++coverRequestId;
  const thumbnailUrl = await resolveFirstThumbnail(getYouTubeThumbnailCandidates(videoId));
  if (requestId !== coverRequestId) {
    return;
  }

  if (!thumbnailUrl) {
    clearYouTubeCover();
    return;
  }

  document.documentElement.style.setProperty('--yt-cover-image', `url(\"${thumbnailUrl}\")`);
  document.documentElement.style.setProperty('--yt-cover-opacity', '0.26');
}

function updateAudioFilename() {
  const file = audioEl.files && audioEl.files[0];
  audioFilenameEl.textContent = file ? file.name : 'No file selected';
}

function setSourceMode(mode) {
  sourceMode = mode;

  for (const tabEl of sourceTabEls) {
    const isActive = tabEl.dataset.source === mode;
    tabEl.classList.toggle('active', isActive);
    tabEl.setAttribute('aria-selected', String(isActive));
  }

  for (const panelEl of sourcePanelEls) {
    const isActive = panelEl.dataset.sourcePanel === mode;
    panelEl.classList.toggle('active', isActive);
    panelEl.hidden = !isActive;
  }

  if (mode === 'file') {
    youtubeUrlEl.value = '';
    youtubeUrlEl.disabled = true;
    audioEl.disabled = false;
    clearYouTubeCover();
  } else {
    audioEl.value = '';
    updateAudioFilename();
    audioEl.disabled = true;
    youtubeUrlEl.disabled = false;
    updateYouTubeCoverFromInput();
  }
}

for (const tabEl of sourceTabEls) {
  tabEl.addEventListener('click', () => {
    setSourceMode(tabEl.dataset.source);
  });
}

audioEl.addEventListener('change', () => {
  updateAudioFilename();
});

youtubeUrlEl.addEventListener('input', () => {
  updateYouTubeCoverFromInput();
});

resultEl.hidden = true;
resetPlayer();
setSourceMode('file');
updateAudioFilename();
clearYouTubeCover();

form.addEventListener('submit', async (event) => {
  event.preventDefault();

  const hasFile = Boolean(audioEl.files && audioEl.files.length > 0);
  const hasYoutube = Boolean(youtubeUrlEl.value.trim());

  if (sourceMode === 'file' && !hasFile) {
    setStatus('Please choose an audio file before generating.', 'error');
    return;
  }

  if (sourceMode === 'youtube' && !hasYoutube) {
    setStatus('Please paste a YouTube URL before generating.', 'error');
    return;
  }

  submitBtn.disabled = true;
  setStatus('Processing audio with Basic Pitch...');
  metaEl.textContent = '';
  resultEl.classList.add('hidden');
  resultEl.hidden = true;
  resetPlayer();

  const formData = new FormData(form);

  let response;
  try {
    response = await fetch('/api/covers', {
      method: 'POST',
      body: formData,
    });
  } catch (error) {
    submitBtn.disabled = false;
    setStatus(`Failed: ${error.message || 'Network error'}`, 'error');
    return;
  }

  submitBtn.disabled = false;

  let payload;
  try {
    payload = await response.json();
  } catch (_error) {
    setStatus('Failed: Server response was not valid JSON.', 'error');
    return;
  }

  if (!response.ok) {
    setStatus(`Failed: ${payload.detail || 'Unknown error'}`, 'error');
    return;
  }

  if (!payload.outputUrl || typeof payload.outputUrl !== 'string') {
    setStatus('Failed: Missing output URL in server response.', 'error');
    return;
  }

  const warningText = (payload.warnings || []).join(' ');
  setStatus(warningText ? `Cover generated with warning: ${warningText}` : 'ML cover generated.');

  metaEl.textContent = `Job: ${payload.jobId} | Source: ${payload.sourceType} | Instrument: ${payload.instrument} | Processing: ${payload.processingMode}`;

  const outputUrl = payload.outputUrl;
  const cacheBustedUrl = `${payload.outputUrl}?t=${Date.now()}`;
  downloadEl.href = cacheBustedUrl;

  const sourceAttempts = [];

  try {
    const audioResponse = await fetch(cacheBustedUrl);
    if (!audioResponse.ok) {
      throw new Error(`output fetch failed with status ${audioResponse.status}`);
    }

    const bytes = await audioResponse.arrayBuffer();
    if (!bytes.byteLength) {
      throw new Error('output audio file is empty');
    }

    const forcedMp3Blob = new Blob([bytes], { type: 'audio/mpeg' });
    playerObjectUrl = URL.createObjectURL(forcedMp3Blob);
    sourceAttempts.push(playerObjectUrl);
  } catch (error) {
    setStatus(`Cover generated with playback warning: ${error.message || 'unknown error'}`, 'error');
  }

  sourceAttempts.push(cacheBustedUrl);
  sourceAttempts.push(outputUrl);

  let loaded = false;
  for (const src of sourceAttempts) {
    playerEl.src = src;
    playerEl.load();
    try {
      await waitForAudioMetadata(playerEl, 5000);
      loaded = true;
      break;
    } catch (_error) {
      // continue to next source strategy
    }
  }

  if (!loaded) {
    setStatus(`Output generated, but browser could not load audio metadata. Use download link: ${outputUrl}`, 'error');
  }

  resultEl.classList.remove('hidden');
  resultEl.hidden = false;
});

playerEl.addEventListener('error', () => {
  const currentSrc = playerEl.currentSrc || playerEl.src || '(empty src)';
  setStatus(`Output generated, but browser could not play audio. Try download link. Source: ${currentSrc}`, 'error');
});
