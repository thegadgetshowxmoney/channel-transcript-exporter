const SITE_ORIGIN = 'https://channel-transcript-exporter.onrender.com';

function respond(requestId, result) {
  window.postMessage({ source: 'channel-transcript-extension', requestId, result }, SITE_ORIGIN);
}

window.addEventListener('message', event => {
  if (event.source !== window || event.origin !== SITE_ORIGIN) return;
  const data = event.data;
  if (!data || data.source !== 'channel-transcript-site' || typeof data.requestId !== 'string') return;
  if (data.action === 'ping') {
    respond(data.requestId, { ready: true });
    return;
  }
  if (data.action !== 'extractVideo' || !/^[A-Za-z0-9_-]{11}$/.test(data.id || '')) return;
  chrome.runtime.sendMessage({ action: 'extractVideo', id: data.id, language: String(data.language || 'en.*,en').slice(0, 100) }, response => {
    const error = chrome.runtime.lastError;
    respond(data.requestId, error ? { error: error.message } : response || { error: 'No response from Chrome helper' });
  });
});

respond('ready', { ready: true });
