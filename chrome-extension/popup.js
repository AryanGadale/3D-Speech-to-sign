const DEFAULT_SETTINGS = {
  enabled: true,
  corner: 'bottom-right',
  size: 'compact',
  rateOverride: 'auto',
  geminiApiKey: ''
};

const statusEl = document.getElementById('server-status');
const toggleEl = document.getElementById('toggle-enabled');
const cornerEl = document.getElementById('corner-select');
const sizeEl   = document.getElementById('size-select');
const rateEl   = document.getElementById('rate-select');
const keyEl    = document.getElementById('ext-gemini-key');
const saveKeyBtn = document.getElementById('ext-save-key');

async function checkServerHealth() {
  try {
    const res = await fetch('http://localhost:8000/api/config-status', { method: 'GET', cache: 'no-store' });
    if (res.ok) {
      const cfg = await res.json();
      statusEl.textContent = cfg && cfg.has_key ? 'Connected • AI' : 'Connected';
      statusEl.className = 'status-pill online';
      return;
    }
  } catch (_) {}
  statusEl.textContent = 'Server Offline';
  statusEl.className = 'status-pill offline';
}

function broadcastSettings(settings) {
  chrome.storage.local.set(settings, () => {
    chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
      const tab = tabs && tabs[0];
      if (tab && tab.id) {
        chrome.tabs.sendMessage(tab.id, { type: 'ASL_SETTINGS_UPDATE', settings }, () => {
          void chrome.runtime.lastError;
        });
      }
    });
  });
}

function readFormSettings() {
  return {
    enabled: Boolean(toggleEl.checked),
    corner: cornerEl.value || 'bottom-right',
    size: sizeEl.value || 'compact',
    rateOverride: rateEl.value || 'auto',
    geminiApiKey: keyEl ? keyEl.value.trim() : ''
  };
}

chrome.storage.local.get(DEFAULT_SETTINGS, (stored) => {
  toggleEl.checked = Boolean(stored.enabled);
  cornerEl.value = stored.corner || 'bottom-right';
  sizeEl.value = stored.size || 'compact';
  rateEl.value = stored.rateOverride || 'auto';
  if (keyEl) keyEl.value = stored.geminiApiKey || '';
});

[toggleEl, cornerEl, sizeEl, rateEl].filter(Boolean).forEach((el) => {
  el.addEventListener('change', () => {
    broadcastSettings(readFormSettings());
  });
});

if (saveKeyBtn) {
  saveKeyBtn.addEventListener('click', () => {
    broadcastSettings(readFormSettings());
    const orig = saveKeyBtn.textContent;
    saveKeyBtn.textContent = 'Saved';
    setTimeout(() => { saveKeyBtn.textContent = orig; }, 1200);
  });
}

checkServerHealth();
