// The only place that talks to the local server. Paths are fixed and same-origin.
const PATHS = {
  status: '/api/status',
  catalog: '/api/catalog',
  plan: '/api/plan',
  reverse: '/api/reverse',
  retry: '/api/retry',
  progression: '/api/progression',
  options: '/api/options',
  inspect: '/api/inspect',
  compare: '/api/compare',
  search: '/api/search',
};

async function call(name, body) {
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
  retry: body => call('retry', body),
  reverse: body => call('reverse', body),
  progression: body => call('progression', body),
  status: () => call('status'),
  options: () => call('options'),
  inspect: (text, baseId) => call('inspect', { text, base_id: baseId || '' }),
  compare: (current, candidate) => call('compare', {current, candidate}),
  search: (query) => call('search', query),
};
