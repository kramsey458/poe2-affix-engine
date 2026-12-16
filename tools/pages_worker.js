// Web Worker running the Python Affix Workbench engine in-browser via Pyodide (for GitHub Pages).
const PYODIDE_URL = 'https://cdn.jsdelivr.net/pyodide/v0.27.5/full/pyodide.js';

let pyodideReady = null;

async function initEngine() {
  self.postMessage({ type: 'status', message: 'Loading Python runtime (Pyodide)…' });
  importScripts(PYODIDE_URL);
  const pyodide = await loadPyodide({
    indexURL: 'https://cdn.jsdelivr.net/pyodide/v0.27.5/full/',
  });

  self.postMessage({ type: 'status', message: 'Loading SQLite and crafting data…' });
  const [, resp] = await Promise.all([
    pyodide.loadPackage('sqlite3'),
    fetch('bundle.zip'),
  ]);
  if (!resp.ok) {
    throw new Error(`Failed to fetch crafting bundle (${resp.status}).`);
  }
  const buf = new Uint8Array(await resp.arrayBuffer());
  pyodide.FS.writeFile('/bundle.zip', buf);

  self.postMessage({ type: 'status', message: 'Initializing PoE2 1.0.0b crafting engine…' });
  await pyodide.runPythonAsync(`
import json, os, sys, zipfile
os.makedirs('/app', exist_ok=True)
with zipfile.ZipFile('/bundle.zip', 'r') as zf:
    zf.extractall('/app')
os.remove('/bundle.zip')
os.chdir('/app')
sys.path.insert(0, '/app/tools')

import desktop

ROUTES = {
    'status': desktop.api_status,
    'catalog': desktop.api_catalog,
    'options': desktop.api_options,
    'plan': desktop.api_plan,
    'guide': desktop.api_guide,
    'reverse': desktop.api_reverse,
    'retry': desktop.api_retry,
    'discover': desktop.api_discover,
    'observations': desktop.api_observations,
    'progression': desktop.api_progression,
    'compare': desktop.api_compare,
    'inspect': desktop.api_inspect,
    'search': desktop.api_search,
}

def dispatch_json(name, payload_json):
    fn = ROUTES.get(name)
    if fn is None:
        return json.dumps({'__error__': f'Unknown endpoint: {name}', '__status__': 404})
    payload = json.loads(payload_json) if payload_json is not None else None
    try:
        result = desktop.run_api(fn, payload)
        return json.dumps(result, allow_nan=False)
    except desktop.Refused as err:
        return json.dumps({'__error__': str(err), '__status__': err.status})
    except Exception as err:
        return json.dumps({'__error__': str(err), '__status__': 500})
`);
  self.postMessage({ type: 'status', message: '' });
  return pyodide;
}

self.onmessage = async (event) => {
  const { id, name, body } = event.data;
  try {
    if (!pyodideReady) {
      pyodideReady = initEngine().catch((err) => {
        pyodideReady = null;
        self.postMessage({ type: 'status', message: '' });
        throw err;
      });
    }
    const pyodide = await pyodideReady;
    const dispatch = pyodide.globals.get('dispatch_json');
    const raw = dispatch(name, body === undefined ? null : JSON.stringify(body));
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed === 'object' && '__error__' in parsed) {
      self.postMessage({ id, error: parsed.__error__, status: parsed.__status__ || 500 });
    } else {
      self.postMessage({ id, data: parsed });
    }
  } catch (err) {
    self.postMessage({ id, error: err && err.message ? err.message : String(err), status: 500 });
  }
};
