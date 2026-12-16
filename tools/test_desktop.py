"""Isolated tests for the local workbench. No socket is opened and no server is started."""
import io
import json
import re
import unittest
from contextlib import closing, redirect_stderr
from email.parser import BytesParser
from pathlib import Path

import desktop

PORT = 8765
HOST = f'127.0.0.1:{PORT}'
ORIGIN = 'http://' + HOST


class FakeServer:
    def __init__(self):
        desktop.Server.set_port(self, PORT)


class FakeSocket:
    """Feeds one request to the real handler and records what it writes."""
    def __init__(self, raw):
        self.raw = raw
        self.sent = b''
        self.timeout = None

    def makefile(self, mode, *args):
        return io.BytesIO(self.raw)

    def sendall(self, data):
        self.sent += bytes(data)

    def settimeout(self, value):
        self.timeout = value


def call(method, path, headers=None, body=None, raw_body=None):
    headers = dict({'Host': HOST} if headers is None else headers)
    data = raw_body if raw_body is not None else (json.dumps(body).encode() if body is not None else b'')
    if method == 'POST':
        headers.setdefault('Content-Length', str(len(data)))
    lines = [f'{method} {path} HTTP/1.1'] + [f'{k}: {v}' for k, v in headers.items()]
    sock = FakeSocket('\r\n'.join(lines).encode() + b'\r\n\r\n' + data)
    desktop.Handler(sock, ('127.0.0.1', 50000), FakeServer())
    head, _, payload = sock.sent.partition(b'\r\n\r\n')
    status_line, _, rest = head.partition(b'\r\n')
    return int(status_line.split()[1]), BytesParser().parsebytes(rest + b'\r\n\r\n'), payload, sock


def api_headers(**extra):
    return {'Host': HOST, 'Origin': ORIGIN, 'X-Workbench': '1', 'Content-Type': 'application/json',
            'Sec-Fetch-Site': 'same-origin', **extra}


def post(path, body, **extra):
    status, headers, payload, _ = call('POST', path, api_headers(**extra), body)
    return status, json.loads(payload)


def get(path):
    status, headers, payload, _ = call('GET', path, {'Host': HOST, 'X-Workbench': '1'})
    return status, json.loads(payload)


class TestAssets(unittest.TestCase):
    def test_every_listed_asset_is_served_with_headers(self):
        for path, (name, content_type) in desktop.ASSETS.items():
            status, headers, payload, sock = call('GET', path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers['Content-Type'], content_type)
            self.assertEqual(payload, (desktop.ASSET_DIR / name).read_bytes())
            self.assertIn("default-src 'none'", headers['Content-Security-Policy'])
            self.assertIn("font-src 'self';", headers['Content-Security-Policy'])
            self.assertNotIn('unsafe', headers['Content-Security-Policy'])
            self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
            self.assertEqual(headers['Cache-Control'], 'no-store')
            self.assertEqual(sock.timeout, desktop.REQUEST_TIMEOUT)
            self.assertIsNone(headers['Access-Control-Allow-Origin'])

    def test_no_arbitrary_files(self):
        for path in ['/desktop.py', '/../tools/desktop.py', '/..%2ftools/desktop.py', '/app.js/../../README.md',
                     '/ice-shot.sqlite', '/desktop/app.js', '/app.js?x=1', '/index.html', '/C:/Windows/win.ini',
                     '/%2e%2e/README.md']:
            self.assertEqual(call('GET', path)[0], 404, path)
        for path in ['/api/', '/api/inspect/../status', '/api/status?x=1', '/api/../app.js']:
            self.assertEqual(call('GET', path, {'Host': HOST, 'X-Workbench': '1'})[0], 404, path)
        self.assertEqual(sorted(p.name for p in desktop.ASSET_DIR.iterdir()),
                         sorted(name for name, _ in desktop.ASSETS.values()))

    def test_head_has_no_body(self):
        status, headers, payload, _ = call('HEAD', '/')
        self.assertEqual((status, payload), (200, b''))

    def test_local_assets_only_and_no_unsafe_script(self):
        for name, _ in desktop.ASSETS.values():
            if name == 'InterVariable.woff2':
                self.assertEqual((desktop.ASSET_DIR / name).read_bytes()[:4], b'wOF2')
                continue
            text = (desktop.ASSET_DIR / name).read_text(encoding='utf-8')
            if name == 'app.css':
                self.assertEqual(re.findall(r'url\((.*?)\)', text), ['InterVariable.woff2'])
                text = text.replace('url(InterVariable.woff2)', '')
            for banned in ['innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'eval(',
                           'new Function', 'localStorage', 'sessionStorage', 'indexedDB', 'document.cookie',
                           'sendBeacon', 'WebSocket', 'XMLHttpRequest', 'EventSource', '@import', 'url(']:
                self.assertNotIn(banned, text, f'{banned} in {name}')
            if name == 'icon.svg':
                continue
            self.assertFalse(re.search(r'(?:https?:)?//[a-z0-9.-]+\.[a-z]{2,}', text.replace('// ', '')), name)
        html = (desktop.ASSET_DIR / 'index.html').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'(?:src|href)="([^"]+)"', html), ['icon.svg', 'app.css', 'planner.css', 'guide.css', 'base-picker.css', 'app.js', 'icon.svg'])
        self.assertNotIn('style=', html)
        self.assertNotRegex(html, r'\son[a-z]+=')
        self.assertEqual(html.count('<script'), 1)
        scripts = ''.join((desktop.ASSET_DIR / n).read_text(encoding='utf-8') for n, _ in desktop.ASSETS.values() if n.endswith('.js'))
        self.assertEqual(re.findall(r'fetch\(([^,)]+)', scripts), ['PATHS[name]'])
        self.assertEqual(set(re.findall(r"from '([^']+)'", scripts)), {'./api.js', './dom.js', './item.js', './search.js', './compare.js', './planner.js', './steps.js', './step-view.js', './base-picker.js', './decisions.js', './retry.js', './art.js', './guide.js'})


class TestGuards(unittest.TestCase):
    def test_host(self):
        for host in ['evil.example', 'evil.example:8765', '127.0.0.1:9999', '127.0.0.1', '192.168.1.20:8765',
                     '0.0.0.0:8765', '[::1]:8765', 'localhost.evil.example:8765']:
            self.assertEqual(call('GET', '/', {'Host': host})[0], 403, host)
            self.assertEqual(call('GET', '/api/status', {'Host': host, 'X-Workbench': '1'})[0], 403, host)
        self.assertEqual(call('GET', '/', {})[0], 403)
        self.assertEqual(call('GET', '/', {'Host': f'localhost:{PORT}'})[0], 200)

    def test_origin_and_fetch_site(self):
        body = dict(slot='Bows', side='', ilvl=70, query='')
        self.assertEqual(post('/api/search', body)[0], 200)
        self.assertEqual(post('/api/search', body, Origin=f'http://localhost:{PORT}')[0], 200)
        for origin in ['https://evil.example', 'null', 'http://127.0.0.1:9999', 'https://127.0.0.1:8765', ORIGIN + '.evil.example']:
            self.assertEqual(post('/api/search', body, Origin=origin)[0], 403, origin)
        for site in ['cross-site', 'same-site', 'none']:
            self.assertEqual(post('/api/search', body, **{'Sec-Fetch-Site': site})[0], 403, site)
        headers = api_headers()
        del headers['Origin']
        self.assertEqual(call('POST', '/api/search', headers, body)[0], 403)
        headers = api_headers()
        del headers['X-Workbench']
        self.assertEqual(call('POST', '/api/search', headers, body)[0], 403)
        self.assertEqual(call('GET', '/api/status', {'Host': HOST})[0], 403)
        self.assertEqual(call('GET', '/', {'Host': HOST, 'Sec-Fetch-Site': 'cross-site'})[0], 403)
        self.assertEqual(call('GET', '/', {'Host': HOST, 'Sec-Fetch-Site': 'none'})[0], 200)
        self.assertEqual(call('GET', '/app.js', {'Host': HOST, 'Origin': 'https://evil.example'})[0], 403)

    def test_methods(self):
        self.assertEqual(call('GET', '/api/inspect', {'Host': HOST, 'X-Workbench': '1'})[0], 405)
        self.assertEqual(call('POST', '/api/status', api_headers(), {})[0], 405)
        self.assertEqual(call('POST', '/', api_headers(), {})[0], 405)
        for method in ['PUT', 'DELETE', 'PATCH', 'OPTIONS', 'TRACE', 'CONNECT']:
            status, headers, _, _ = call(method, '/api/search', api_headers())
            self.assertEqual(status, 405, method)
            self.assertIsNone(headers['Access-Control-Allow-Origin'])
        self.assertEqual(call('BREW', '/', {'Host': HOST})[0], 501)

    def test_bounded_post(self):
        big = b'{"text":"' + b'a' * desktop.MAX_BODY + b'"}'
        self.assertEqual(call('POST', '/api/inspect', api_headers(), raw_body=big)[0], 413)
        self.assertEqual(call('POST', '/api/inspect', api_headers(**{'Content-Length': '500'}), raw_body=b'{}')[0], 400)
        for length in ['-1', 'abc', '1e3', '99999999999']:
            self.assertIn(call('POST', '/api/inspect', api_headers(**{'Content-Length': length}), raw_body=b'{}')[0], (411, 413), length)
        self.assertEqual(call('POST', '/api/inspect', api_headers(**{'Transfer-Encoding': 'chunked'}), raw_body=b'{}')[0], 400)
        self.assertEqual(call('POST', '/api/inspect', api_headers(**{'Content-Type': 'text/plain'}), raw_body=b'{}')[0], 415)
        self.assertEqual(call('POST', '/api/inspect', api_headers(**{'Content-Type': 'application/x-www-form-urlencoded'}), raw_body=b'text=x')[0], 415)
        for raw in [b'not json', b'\xff\xfe', b'[' * 5000, b'[]', b'"text"', b'null']:
            self.assertIn(call('POST', '/api/inspect', api_headers(), raw_body=raw)[0], (400, 422), raw[:10])
        self.assertLessEqual(desktop.REQUEST_TIMEOUT, 10)
        self.assertEqual(desktop.Handler.timeout, desktop.REQUEST_TIMEOUT)

    def test_loopback_only(self):
        self.assertEqual(desktop.BIND, '127.0.0.1')
        self.assertFalse(desktop.Server.allow_reuse_address)
        options = {o for a in desktop.parser()._actions for o in a.option_strings}
        self.assertEqual(options, {'-h', '--help', '--port', '--open'})
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            desktop.main(['--port', '80'])
        source = Path(desktop.__file__).read_text(encoding='utf-8')
        self.assertFalse(desktop.parser().parse_args([]).open)
        self.assertTrue(desktop.parser().parse_args(['--open']).open)
        for banned in ['urllib.request', 'http.client', 'subprocess', 'os.system', 'eval(', 'exec(',
                       'connect(True', 'smtplib', 'ftplib']:
            self.assertNotIn(banned, source)


class TestItem(unittest.TestCase):
    def test_synthetic_sample(self):
        status, data = get('/api/options')
        self.assertEqual(status, 200)
        self.assertIn('Synthetic', data['sample']['label'])
        self.assertIn('Synthetic Sample', data['sample']['text'])
        status, out = post('/api/inspect', dict(text=data['sample']['text']))
        self.assertEqual(status, 200, out)
        item = out['item']
        self.assertEqual((item['base']['name'], item['ilvl'], item['slot'], item['rarity']), ('Ironwood Shortbow', 70, 'Bows', 'rare'))
        self.assertEqual(out['counts'], dict(lines=5, candidate=4, unresolved=1, separate=0, ambiguous=out['counts']['ambiguous']))
        rows = {r['text']: r for r in item['rows']}
        phys = rows['140% increased Physical Damage']
        self.assertEqual(phys['tags'], ['fractured'])
        ordinary = [m for m in phys['matches'] if m['pool'] == 'normal']
        self.assertEqual([(m['family'], m['level'], m['side']) for m in ordinary], [('LocalPhysicalDamagePercent', 60, 'P')])
        self.assertIn('physical', ordinary[0]['tags'])
        self.assertTrue(ordinary[0]['url'].startswith('https://poe2db.tw/'))
        leech = rows['Leeches 6% of Physical Damage as Life']
        self.assertGreaterEqual(out['counts']['ambiguous'], 1)
        self.assertEqual(leech['ambiguity']['records'], len(leech['matches']))
        self.assertIn('normal', leech['ambiguity']['pools'])
        self.assertGreater(len(leech['ambiguity']['pools']), 1)
        self.assertTrue(any('candidate records' in b['text'] for b in out['blockers']))
        self.assertEqual(rows['Grants a sample line that matches nothing']['kind'], 'unresolved')
        self.assertTrue(any(b['level'] == 'block' and 'matches nothing' in b['text'] for b in out['blockers']))
        self.assertEqual(item['iron_checks'], [])  # unresolved sample cannot support a floor verdict
        for row in item['rows']:
            if len(row['matches']) > 1:
                self.assertEqual(row['ambiguity']['records'], len(row['matches']))
            else:
                self.assertIsNone(row['ambiguity'])
        text = json.dumps(out).lower()
        for phrase in ['guaranteed to', 'success rate', 'recommended recipe', 'will succeed', 'magic_start"', 'essence_leads']:
            self.assertNotIn(phrase, text)
        self.assertIn('no released recipe', out['scope'].lower())

    def test_matches_item_reader_directly(self):
        import item_reader
        with closing(desktop.open_db()) as c:
            direct = item_reader.inspect(c, desktop.SAMPLE)
        _, out = post('/api/inspect', dict(text=desktop.SAMPLE))
        self.assertEqual(direct['warnings'], out['item']['warnings'])
        self.assertEqual([(r['text'], r['kind'], len(r['matches'])) for r in direct['rows']],
                         [(r['text'], r['kind'], len(r['matches'])) for r in out['item']['rows']])
        self.assertEqual(len(direct['iron_checks']), len(out['item']['iron_checks']))
        self.assertEqual(direct['structure']['status'], out['item']['structure']['status'])

    def test_magic_start_leads_are_withheld(self):
        text = 'Rarity: Magic\nCruel Ironwood Shortbow\n--------\nItem Level: 70\nImplicits: 0\n140% increased Physical Damage\n'
        status, out = post('/api/inspect', dict(text=text))
        self.assertEqual(status, 200, out)
        structure = out['item']['structure']
        self.assertNotIn('magic_start', structure)
        self.assertNotIn('essence_leads', json.dumps(out))
        with closing(desktop.open_db()) as c:
            import item_reader
            self.assertEqual('magic_start' in item_reader.inspect(c, text)['structure'], structure.get('magic_start_withheld', False))

    def test_ambiguous_base_and_base_id(self):
        text = desktop.SAMPLE.replace('Ironwood Shortbow', 'Runeforged Shortbow')
        status, out = post('/api/inspect', dict(text=text))
        self.assertEqual(status, 422)
        self.assertIn('Ambiguous base', out['error'])
        base_id = 'Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBowVerisium2b'
        status, out = post('/api/inspect', dict(text=text, base_id=base_id))
        self.assertEqual(status, 200)
        self.assertEqual(out['item']['base']['base_id'], base_id)
        self.assertTrue(any('special or unaudited' in b['text'] for b in out['blockers']))
        self.assertEqual(out['item']['iron_checks'], [])

    def test_rejects_bad_input(self):
        for body in [dict(text=''), dict(text='   \n'), dict(text='hello'), dict(text=5), dict(), dict(text='x', other=1),
                     dict(text='x' * 24001), dict(text=desktop.SAMPLE, base_id="x' OR 1=1 --"),
                     dict(text=desktop.SAMPLE, base_id='../../etc/passwd'), dict(text=desktop.SAMPLE, base_id=['a']),
                     dict(text='Rarity: Rare\nIronwood Shortbow\n--------\n<img src=x onerror=alert(1)>'),
                     dict(text=desktop.SAMPLE.replace('Item Level: 70', 'Item Level: 700'))]:
            status, out = post('/api/inspect', body)
            self.assertEqual(status, 422, body)
            self.assertIsInstance(out['error'], str)

    def test_read_only(self):
        with closing(desktop.open_db()) as c:
            import sqlite3
            with self.assertRaises(sqlite3.OperationalError):
                c.execute('CREATE TABLE saved_items(x)')
            with self.assertRaises(sqlite3.OperationalError):
                c.execute("INSERT INTO trials VALUES('a','b','c','d','e','f','g')")
            before = c.execute('SELECT count(*) FROM trials').fetchone()[0]
        post('/api/inspect', dict(text=desktop.SAMPLE))
        with closing(desktop.open_db()) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM trials').fetchone()[0], before)


class TestSearch(unittest.TestCase):
    def search(self, **changes):
        return post('/api/search', {**dict(slot='Bows', side='P', ilvl=70, query='physical damage'), **changes})

    def test_ordinary_lookup(self):
        status, out = self.search()
        self.assertEqual(status, 200)
        rows = [r for r in out['rows'] if r['family'] == 'LocalPhysicalDamagePercent']
        self.assertEqual([r['level'] for r in rows], [60, 46, 33, 16, 8, 1])
        self.assertTrue(all(r['side'] == 'P' and r['level'] <= 70 for r in out['rows']))
        self.assertGreaterEqual(out['above_item_level'], 2)
        self.assertIn('physical', rows[0]['tags'])
        self.assertIn('not a roll chance', out['scope'])
        with closing(desktop.open_db()) as c:
            expected = c.execute("""SELECT count(*) FROM game_data WHERE slot='Bows' AND pool='normal' AND side='P'
                AND level<=70 AND (name||' '||effect||' '||family||' '||tags) LIKE '%physical damage%'""").fetchone()[0]
            ordinary = {tuple(r) for r in c.execute("SELECT name,effect,family FROM game_data WHERE slot='Bows' AND pool='normal'")}
        self.assertEqual(len(out['rows']), expected)
        self.assertTrue(all((r['name'], r['effect'], r['family']) in ordinary for r in out['rows']))

    def test_filters(self):
        self.assertTrue(all(r['side'] == 'S' for r in self.search(side='S', query='')[1]['rows']))
        both = self.search(side='', query='')[1]
        self.assertEqual({r['side'] for r in both['rows']}, {'P', 'S'})
        self.assertEqual(self.search(ilvl=1, query='')[1]['rows'], [r for r in self.search(ilvl=1, query='')[1]['rows'] if r['level'] == 1])
        self.assertEqual(self.search(slot='Quivers', side='', query='')[0], 200)

    def test_literal_text_is_not_a_pattern(self):
        self.assertEqual(self.search(query='%')[1]['rows'] != [], True)   # Literal percent sign appears in effects.
        self.assertEqual(self.search(query='phys_cal')[1]['rows'], [])
        self.assertEqual(self.search(query='p%damage')[1]['rows'], [])
        self.assertEqual(self.search(query="' OR 1=1 --")[1]['rows'], [])
        self.assertEqual(self.search(query='\\')[0], 200)
        status, out = self.search(query='"; DROP TABLE game_data; --')
        self.assertEqual((status, out['rows']), (200, []))
        self.assertEqual(self.search()[0], 200)

    def test_rejects_bad_input(self):
        for changes in [dict(slot='NoSuchBase'), dict(slot="Bows' --"), dict(slot=None), dict(side='X'), dict(side='other'),
                        dict(ilvl=0), dict(ilvl=101), dict(ilvl='70'), dict(ilvl=70.5), dict(ilvl=True), dict(ilvl=None),
                        dict(query='x' * 81), dict(query=5), dict(limit=100000), dict(pool='essence')]:
            status, out = self.search(**changes)
            self.assertEqual(status, 422, changes)

    def test_row_cap(self):
        status, out = post('/api/search', dict(slot='Rings', side='', ilvl=100, query=''))
        self.assertEqual(len(out['rows']), desktop.SEARCH_LIMIT)
        self.assertTrue(out['truncated'])


class TestStatus(unittest.TestCase):
    def test_research_status(self):
        status, out = get('/api/status')
        self.assertEqual(status, 200)
        self.assertEqual(out['release'], 'internal candidate')
        self.assertEqual(out['patch'], '1.0.0b')
        self.assertIsNone(out['error'])
        self.assertTrue(out['review_gate'])
        self.assertIn('No released recipe', out['scope'])
        states = {p['id']: p['state'] for p in out['panels']}
        self.assertEqual(states, dict(item='available', compare='available', search='available', planner='available'))

    def test_no_pending_module_dependency(self):
        # item_reader may load its own helpers. The workbench itself names none of them.
        source = Path(desktop.__file__).read_text(encoding='utf-8')
        self.assertEqual(set(re.findall(r'^(?:import|from)\s+(\w+)', source, re.M)),
                         {'argparse', 'json', 're', 'socketserver', 'sqlite3', 'sys', 'contextlib', 'http',
                          'pathlib', 'urllib', 'item_reader', 'starts', 'bow_compare', 'whole_item', 'progression'})

    def test_safe_url(self):
        self.assertEqual(desktop.safe_url('https://poe2db.tw/us/Bows#ModifiersCalc'), 'https://poe2db.tw/us/Bows#ModifiersCalc')
        for bad in ['http://poe2db.tw/us/Bows', 'javascript:alert(1)', 'https://poe2db.tw.evil.example/', 'https://user@poe2db.tw/',
                    'https://evil.example/poe2db.tw', 'file:///C:/x', '//poe2db.tw/x', None, 5, 'https://poe2db.tw:8443/x']:
            self.assertIsNone(desktop.safe_url(bad), bad)


class TestPagesWorker(unittest.TestCase):
    def test_embedded_dispatch_json_handles_refused_status(self):
        worker_src = (Path(desktop.__file__).resolve().parent / 'pages_worker.js').read_text(encoding='utf-8')
        self.assertNotIn('err.code', worker_src)
        self.assertIn('pyodideReady = null', worker_src)
        m = re.search(r'(ROUTES = \{.*?\ndef dispatch_json\(name, payload_json\):.*?)\n`\);', worker_src, re.S)
        self.assertIsNotNone(m, 'Could not locate embedded Python dispatch_json in pages_worker.js')
        ns = {'json': json, 'desktop': desktop}
        exec(m.group(1), ns)
        dispatch_json = ns['dispatch_json']

        refused = json.loads(dispatch_json('reverse', json.dumps({'text': ''})))
        self.assertEqual(refused['__status__'], 422)
        self.assertIsInstance(refused['__error__'], str)
        self.assertTrue(refused['__error__'])

        missing = json.loads(dispatch_json('nonexistent_route', None))
        self.assertEqual(missing['__status__'], 404)
        self.assertIn('__error__', missing)

        ok = json.loads(dispatch_json('status', None))
        self.assertNotIn('__error__', ok)
        self.assertEqual(ok['patch'], '1.0.0b')


class TestApiContracts(unittest.TestCase):
    def test_plan_discoveries_design_owned_and_current(self):
        base_id = 'Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBow8Endgame'
        goals = [
            dict(family='IncreaseSocketedGemLevel', level=36, optional=False),
            dict(family='IncreasedAttackSpeed', level=37, optional=False),
        ]
        # Clean Design mode populates discoveries.
        status, out = post('/api/plan', dict(slot='Bows', base=base_id, ilvl=78, goals=goals))
        self.assertEqual(status, 200, out)
        self.assertIn('discoveries', out)
        self.assertEqual(out['discoveries']['slot'], 'Bows')
        self.assertTrue(out['discoveries']['grade_dominance'])

        # Owned rare mode computes used P/S counts accurately from goals dict.
        owned_goals = [
            dict(family='LocalPhysicalDamagePercent', level=60, optional=False),
            dict(family='PhysicalDamage', level=54, optional=False),
            *goals,
        ]
        status, out = post('/api/plan', dict(
            slot='Bows', base=base_id, ilvl=78, goals=owned_goals,
            owned=dict(rarity='rare', families=['LocalPhysicalDamagePercent', 'PhysicalDamage']),
        ))
        self.assertEqual(status, 200, out)
        self.assertIn('discoveries', out)
        self.assertIsNotNone(out['discoveries']['capacity_manipulation'])
        self.assertEqual(out['discoveries']['capacity_manipulation']['open_opposite_slots'], 1)

        # Pasted current item skips passive discovery.
        current_item = (
            'Rarity: Rare\nTest Bow\nWarmonger Bow\nItem Level: 78\nImplicits: 0\n'
            '140% increased Physical Damage\nAdds 20 to 35 Physical Damage\n'
        )
        status, out = post('/api/plan', dict(
            slot='Bows', base=base_id, ilvl=78, goals=owned_goals, current=current_item,
        ))
        self.assertEqual(status, 200, out)
        self.assertNotIn('discoveries', out)

    def test_retry_normal_mode_omits_magic_start_monte_carlo(self):
        from test_reverse_tiers import RARE
        status, out = post('/api/retry', dict(
            text=RARE, route=0, after=-1,
            observations={'5': {'percent': 25}}, rounds=1, normal='pool',
        ))
        self.assertEqual(status, 200, out)
        self.assertIn('normal', out)
        self.assertNotIn('monte_carlo', out)

        status, out = post('/api/retry', dict(
            text=RARE, route=0, after=4,
            observations={'5': {'percent': 25}}, rounds=3, echoes=True,
        ))
        self.assertEqual(status, 200, out)
        self.assertIn('monte_carlo', out)

    def test_discover_malformed_inputs_return_422(self):
        valid_target = dict(side='S', family='IncreasedAttackSpeed', level=37)
        bad_payloads = [
            dict(slot='Bows', ilvl=78, targets=['not_a_dict']),
            dict(slot='Bows', ilvl=78, targets=[dict(side='X', family='IncreasedAttackSpeed', level=37)]),
            dict(slot='Bows', ilvl=78, targets=[dict(side='S', family=123, level=37)]),
            dict(slot='Bows', ilvl=78, targets=[dict(side='S', family='', level=37)]),
            dict(slot='Bows', ilvl=78, targets=[dict(side='S', family='IncreasedAttackSpeed', level='37')]),
            dict(slot='Bows', ilvl=78, targets=[dict(side='S', family='IncreasedAttackSpeed', level=True)]),
            dict(slot='Bows', ilvl=78, targets=[dict(side='S', family='IncreasedAttackSpeed', level=0)]),
            dict(slot='Bows', ilvl=78, targets=[valid_target], used='bad'),
            dict(slot='Bows', ilvl=78, targets=[valid_target], used=dict(P=5)),
            dict(slot='Bows', ilvl=78, targets=[valid_target], held=123),
            dict(slot='Bows', ilvl=78, targets=[valid_target], floor='abc'),
            dict(slot='Bows', ilvl=78, targets=[valid_target], rule='other'),
            dict(slot='Bows', ilvl=78, targets=[valid_target], budget={'Exalted Orb': -1}),
            dict(slot='Bows', ilvl=78, targets=[valid_target], base_id=123),
        ]
        for body in bad_payloads:
            status, out = post('/api/discover', body)
            self.assertEqual(status, 422, body)
            self.assertIsInstance(out['error'], str)

    def test_observations_malformed_inputs_return_422(self):
        bad_payloads = [
            dict(kind='trials', hits='a', tries=10),
            dict(kind='windows', windows=[123]),
            dict(kind='windows', windows=[dict(options=['a', 'b', 'c'])], n_bootstrap='bad'),
            dict(kind='windows', windows=[dict(options=['a', 'b', 'c'])], seed='bad'),
            dict(kind='historical_ring_study', side='X'),
            dict(kind='unknown'),
        ]
        for body in bad_payloads:
            status, out = post('/api/observations', body)
            self.assertEqual(status, 422, body)
            self.assertIsInstance(out['error'], str)


if __name__ == '__main__':
    unittest.main()
