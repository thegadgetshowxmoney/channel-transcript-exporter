const VIDEO_ID = /^[A-Za-z0-9_-]{11}$/;

function waitForTab(tabId) {
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      chrome.tabs.onUpdated.removeListener(listener);
      reject(new Error('YouTube page timed out'));
    }, 45000);
    function listener(updatedId, changeInfo) {
      if (updatedId !== tabId || changeInfo.status !== 'complete') return;
      clearTimeout(timeout);
      chrome.tabs.onUpdated.removeListener(listener);
      resolve();
    }
    chrome.tabs.onUpdated.addListener(listener);
    chrome.tabs.get(tabId, tab => {
      if (chrome.runtime.lastError) return;
      if (tab.status === 'complete') {
        clearTimeout(timeout);
        chrome.tabs.onUpdated.removeListener(listener);
        resolve();
      }
    });
  });
}

async function extractFromPage(id, language) {
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  let player = null;
  for (let i = 0; i < 8; i++) {
    player = window.ytInitialPlayerResponse;
    if (player?.videoDetails?.videoId === id) break;
    await pause(350);
  }
  const clients = [
    { clientName: 'ANDROID_VR', clientVersion: '1.62.27', androidSdkVersion: 32, deviceMake: 'Oculus', deviceModel: 'Quest 3', osName: 'Android', osVersion: '12L', hl: 'en', gl: 'US' },
    { clientName: 'IOS', clientVersion: '20.10.4', deviceMake: 'Apple', deviceModel: 'iPhone16,2', osName: 'iOS', osVersion: '18.5.1.22F76', hl: 'en', gl: 'US' }
  ];
  const tracksOf = value => value?.captions?.playerCaptionsTracklistRenderer?.captionTracks || [];
  if (!tracksOf(player).length) {
    for (const client of clients) {
      try {
        const response = await fetch('/youtubei/v1/player?prettyPrint=false', {
          method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ context: { client }, videoId: id, contentCheckOk: true, racyCheckOk: true })
        });
        if (!response.ok) continue;
        const candidate = await response.json();
        if (tracksOf(candidate).length) { player = candidate; break; }
        if (!player?.videoDetails && candidate.videoDetails) player = candidate;
      } catch (_) { /* Try the next client. */ }
    }
  }
  const details = player?.videoDetails || {};
  const tracks = tracksOf(player);
  const preferences = String(language || 'en.*,en').split(',').map(value => value.trim()).filter(Boolean);
  const matches = (pattern, code) => {
    try { return new RegExp(`^(?:${pattern})$`, 'i').test(code || ''); } catch (_) { return false; }
  };
  let track;
  for (const generated of [false, true]) {
    for (const preferred of preferences) {
      track = tracks.find(item => (item.kind === 'asr') === generated && matches(preferred, item.languageCode));
      if (track) break;
    }
    if (track) break;
  }
  if (!track?.baseUrl) return { title: details.title || '', views: details.viewCount || null, transcript: '[Transcript unavailable in selected language]' };
  const url = new URL(track.baseUrl);
  url.searchParams.set('fmt', 'json3');
  const captionResponse = await fetch(url.toString(), { credentials: 'include' });
  if (!captionResponse.ok) throw new Error(`YouTube captions returned HTTP ${captionResponse.status}`);
  const captions = await captionResponse.json();
  const lines = [];
  for (const event of captions.events || []) {
    const line = (event.segs || []).map(segment => segment.utf8 || '').join('').trim();
    if (line && line !== lines.at(-1)) lines.push(line);
  }
  return { title: details.title || '', views: details.viewCount || null, transcript: lines.join('\n') || '[Transcript empty]' };
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (sender.url?.startsWith('https://channel-transcript-exporter.onrender.com/') !== true) return;
  if (message?.action !== 'extractVideo' || !VIDEO_ID.test(message.id || '')) return;
  (async () => {
    let tab;
    try {
      tab = await chrome.tabs.create({ url: `https://www.youtube.com/watch?v=${message.id}`, active: false });
      await chrome.tabs.update(tab.id, { muted: true });
      await waitForTab(tab.id);
      const result = await chrome.scripting.executeScript({
        target: { tabId: tab.id }, world: 'MAIN', func: extractFromPage, args: [message.id, message.language]
      });
      sendResponse(result[0]?.result || { error: 'Could not read YouTube page' });
    } catch (error) {
      sendResponse({ error: error.message || String(error) });
    } finally {
      if (tab?.id) await chrome.tabs.remove(tab.id).catch(() => {});
    }
  })();
  return true;
});
