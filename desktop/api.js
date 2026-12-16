// The only place that talks to the backend. Local mode uses same-origin HTTP; GitHub Pages uses worker.js (Pyodide).
const PATHS = {
  status: '/api/status',
  catalog: '/api/catalog',
  plan: '/api/plan',
  guide: '/api/guide',
  reverse: '/api/reverse',
  retry: '/api/retry',
  discover: '/api/discover',
  observations: '/api/observations',
  progression: '/api/progression',
  options: '/api/options',
  inspect: '/api/inspect',
  compare: '/api/compare',
  search: '/api/search',
};

let worker = null;
let nextId = 1;
const pending = new Map();
let banner = null;

function setLoadingStatus(message) {
  if (!globalThis.document) return;
  if (!message) {
    if (banner) { banner.remove(); banner = null; }
    return;
  }
  if (!banner) {
    banner = document.createElement('div');
    banner.setAttribute('role', 'status');
    banner.style.cssText = 'position:fixed;bottom:16px;right:16px;z-index:9999;padding:10px 14px;border-radius:8px;background:#1c2330;color:#e6edf3;border:1px solid #30363d;font:13px/1.4 system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.4)';
    document.body.appendChild(banner);
  }
  banner.textContent = message;
}

function callWorker(name, body) {
  if (!worker) {
    worker = new Worker('worker.js');
    worker.onmessage = (event) => {
      const msg = event.data;
      if (msg.type === 'status') {
        setLoadingStatus(msg.message);
        return;
      }
      const entry = pending.get(msg.id);
      if (!entry) return;
      pending.delete(msg.id);
      if (msg.error) entry.reject(new Error(msg.error));
      else entry.resolve(msg.data);
    };
    worker.onerror = (err) => {
      setLoadingStatus('');
      for (const entry of pending.values()) {
        entry.reject(new Error(err.message || 'In-browser Python engine failed to load.'));
      }
      pending.clear();
    };
  }
  return new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    worker.postMessage({ id, name, body });
  });
}

async function call(name, body) {
  if (globalThis.__WORKBENCH_STATIC__) {
    return callWorker(name, body);
  }
  const init = {
    headers: { 'X-Workbench': '1' },
    cache: 'no-store',
    credentials: 'omit',
    redirect: 'error',
    referrerPolicy: 'no-referrer',
  };
  if (body !== undefined) {
    init.method = 'POST';
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(PATHS[name], init);
  } catch {
    throw new Error('The local workbench is not answering. Start it again with python tools/desktop.py.');
  }
  let data = null;
  try { data = await response.json(); } catch { /* handled below */ }
  if (!response.ok || data === null) {
    throw new Error(data && typeof data.error === 'string' ? data.error : `Request failed (${response.status}).`);
  }
  return data;
}

export const api = {
  catalog: () => call('catalog'),
  plan: body => call('plan', body),
  guide: body => call('guide', body),
  retry: body => call('retry', body),
  discover: body => call('discover', body),
  observations: body => call('observations', body),
  reverse: body => call('reverse', body),
  progression: body => call('progression', body),
  status: () => call('status'),
  options: () => call('options'),
  inspect: (text, baseId) => call('inspect', { text, base_id: baseId || '' }),
  compare: (current, candidate) => call('compare', {current, candidate}),
  search: (query) => call('search', query),
};
