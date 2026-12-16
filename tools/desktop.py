"""Local workbench for the affix engine. Loopback only, read only, research view only.

Run `python tools/desktop.py` and open the printed address. Nothing is saved, nothing
leaves this machine, and no result here is a released recipe or a success rate.
"""
import argparse
import json
import re
import socketserver
import sqlite3
import sys
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import item_reader
import bow_compare
import whole_item
import progression
from starts import connect, snapshot

BIND = '127.0.0.1'                 # Never configurable. No LAN exposure.
DEFAULT_PORT = 8765
REQUEST_TIMEOUT = 5                # Seconds for any single socket read.
MAX_BODY = 64 * 1024               # Bytes. An item block is at most 24,000 characters.
MAX_QUERY = 80
SEARCH_LIMIT = 200
ASSET_DIR = Path(__file__).resolve().parents[1] / 'desktop'
# Fixed table. A request path is a dictionary key, never part of a file path.
ASSETS = {
    '/InterVariable.woff2': ('InterVariable.woff2', 'font/woff2'),
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/app.css': ('app.css', 'text/css; charset=utf-8'),
    '/base-picker.js': ('base-picker.js', 'text/javascript; charset=utf-8'),
    '/base-picker.css': ('base-picker.css', 'text/css; charset=utf-8'),
    '/decisions.js': ('decisions.js', 'text/javascript; charset=utf-8'),
    '/step-view.js': ('step-view.js', 'text/javascript; charset=utf-8'),
    '/steps.js': ('steps.js', 'text/javascript; charset=utf-8'),
    '/guide.js': ('guide.js', 'text/javascript; charset=utf-8'),
    '/guide.css': ('guide.css', 'text/css; charset=utf-8'),
    '/retry.js': ('retry.js', 'text/javascript; charset=utf-8'),
    '/planner.js': ('planner.js', 'text/javascript; charset=utf-8'),
    '/planner.css': ('planner.css', 'text/css; charset=utf-8'),
    '/art.js': ('art.js', 'text/javascript; charset=utf-8'),
    '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
    '/dom.js': ('dom.js', 'text/javascript; charset=utf-8'),
    '/api.js': ('api.js', 'text/javascript; charset=utf-8'),
    '/item.js': ('item.js', 'text/javascript; charset=utf-8'),
    '/compare.js': ('compare.js', 'text/javascript; charset=utf-8'),
    '/search.js': ('search.js', 'text/javascript; charset=utf-8'),
    '/icon.svg': ('icon.svg', 'image/svg+xml'),
}
LINK_HOSTS = {'poe2db.tw', 'craftofexile.com', 'www.craftofexile.com'}
SECURITY_HEADERS = {
    'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; "
                               "img-src 'self'; font-src 'self'; connect-src 'self'; base-uri 'none'; "
                               "form-action 'none'; frame-ancestors 'none'",
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'DENY',
    'Referrer-Policy': 'no-referrer',
    'Cross-Origin-Resource-Policy': 'same-origin',
    'Cross-Origin-Opener-Policy': 'same-origin',
    'Cache-Control': 'no-store',
}
# Panels the front end may show. Pending panels have no code here and import nothing.
# To add one: write its function, add it to POST_ROUTES, and set its state to 'available'.
PANELS = [
    dict(id='planner', label='Craft planner', state='available'),
    dict(id='item', label='Item reader', state='available'),
    dict(id='compare', label='Compare bows', state='available'),
    dict(id='search', label='Gear search', state='available'),
]
SCOPE = ('Internal candidate. Research view of the local snapshot. No released recipe, '
         'no guaranteed odds, no complete reconstruction of how an item was made.')
# Synthetic. Written by hand for the demo button. Not a real or observed item.
SAMPLE = '''Item Class: Bows
Rarity: Rare
Synthetic Sample
Ironwood Shortbow
--------
Item Level: 70
Implicits: 0
140% increased Physical Damage (fractured)
Adds 45 to 70 Cold Damage
18% increased Attack Speed
Leeches 6% of Physical Damage as Life
Grants a sample line that matches nothing
'''


class Refused(Exception):
    """A request the workbench will not serve. Carries the HTTP status."""
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def safe_url(url):
    """Pass on only plain https links to the two reference sites."""
    if not isinstance(url, str) or len(url) > 300:
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.hostname not in LINK_HOSTS or parts.username or parts.port:
            return None
    except ValueError:
        return None
    return url


def open_db():
    c = connect()
    c.execute('PRAGMA query_only=ON')
    return c


def text_field(payload, key, limit, required=False):
    value = payload.get(key)
    if value is None and not required:
        return ''
    if not isinstance(value, str) or len(value) > limit:
        raise Refused(422, f'Field {key} must be text of at most {limit} characters.')
    return value


def fields(payload, allowed):
    if not isinstance(payload, dict) or set(payload) - allowed:
        raise Refused(422, 'Unexpected request fields.')


def checked_snapshot():
    try:
        snap = snapshot()
        if snap['patch'] != '1.0.0b':
            raise ValueError('Unexpected patch')
        return snap
    except (ValueError, OSError, KeyError, IndexError, TypeError):
        raise Refused(503, 'Local patch data could not be verified. Rebuild the snapshot before planning.') from None


def api_status(c, payload=None):
    try:
        snap = checked_snapshot()
        patch = dict(patch=snap['patch'], checked=snap['checked'], error=None)
    except Refused as err:
        patch = dict(patch=None, checked=None, error=str(err))
    rows, slots = c.execute('SELECT count(*),count(DISTINCT slot) FROM game_data').fetchone()
    gates = [dict(r) for r in c.execute('SELECT checkpoint,scope,status,notes FROM review_gate')]
    return dict(app='Affix Workbench', release='internal candidate', scope=SCOPE, **patch,
                review_gate=gates, catalogue=dict(rows=rows, slots=slots), panels=PANELS,
                limits=dict(item_chars=24000, query_chars=MAX_QUERY, search_rows=SEARCH_LIMIT))


def slots(c):
    return [r[0] for r in c.execute("SELECT DISTINCT slot FROM game_data WHERE pool='normal' ORDER BY slot")]


def api_options(c, payload=None):
    return dict(slots=slots(c), sides=[dict(id='', label='Any side'), dict(id='P', label='Prefix'),
                                       dict(id='S', label='Suffix')],
                sample=dict(label='Synthetic sample. Not a real item.', text=SAMPLE))


def mod_tags(c, slot, m):
    rows = c.execute('''SELECT DISTINCT tags FROM game_data WHERE slot=? AND pool=? AND side=?
        AND family=? AND level=? AND name=? AND effect=?''',
                     (slot, m['pool'], m['side'], m['family'], m['level'], m['name'], m['effect']))
    return sorted({t for r in rows for t in (r[0] or '').split()})


def describe(item):
    """Presentation layer only. Adds ambiguity notes and blockers, never new game claims."""
    blockers = [dict(level='check', text=w) for w in item['warnings']]
    counts = dict(lines=len(item['rows']), candidate=0, unresolved=0, separate=0, ambiguous=0)
    for row in item['rows']:
        counts[row['kind']] += 1
        matches = row['matches']
        ordinary = [m for m in matches if m['pool'] == 'normal']
        row['ambiguity'] = None
        if len(matches) > 1:
            counts['ambiguous'] += 1
            row['ambiguity'] = dict(records=len(matches),
                                    pools=sorted({m['pool'] for m in matches}),
                                    families=sorted({m['family'] for m in matches}),
                                    sides=sorted({m['side'] for m in matches}),
                                    levels=sorted({m['level'] for m in matches}))
            blockers.append(dict(level='check', text=f'{len(matches)} candidate records for "{row["text"]}". '
                                 'Tier or source is ambiguous.'))
        if row['kind'] == 'unresolved':
            blockers.append(dict(level='block', text=f'No literal single-record match for "{row["text"]}".'))
        elif row['kind'] == 'candidate':
            if not ordinary:
                blockers.append(dict(level='check', text=f'Only special-source records match "{row["text"]}". '
                                     'Check legality.'))
            elif not any(m['status'] == 'ordinary threshold met' for m in ordinary):
                blockers.append(dict(level='block', text=f'Every ordinary record for "{row["text"]}" '
                                     'needs a higher item level.'))
    for check in item.get('mark_checks') or item['iron_checks']:
        for entry in check['checks']:
            if entry['result'] != 'meets floor only':
                blockers.append(dict(level='check', text=f'{entry["mark"]} on "{check["text"]}": {entry["result"]}.'))
    return blockers, counts


def api_inspect(c, payload):
    fields(payload, {'text', 'base_id'})
    text = text_field(payload, 'text', 24000, required=True)
    base_id = text_field(payload, 'base_id', 200).strip() or None
    if base_id and not re.fullmatch(r'Metadata/[A-Za-z0-9_/]{1,190}', base_id):
        raise Refused(422, 'Base ID must be a Metadata/... identifier.')
    if not text.strip():
        raise Refused(422, 'Paste one item in English first.')
    try:
        item = item_reader.inspect(c, text, base_id)
    except (ValueError, StopIteration) as err:
        raise Refused(422, str(err) or 'Item text could not be read. Include Rarity and Item Level.')
    for row in item['rows']:
        for m in row['matches']:
            m['tags'] = mod_tags(c, item['slot'], m)
            m['url'] = safe_url(m['url'])
    for check in item['iron_checks'] + (item.get('mark_checks') or []):
        for entry in check['checks']:
            for key in ('source', 'rule'):
                if key in entry:
                    entry[key] = safe_url(entry[key])
    # Structural hypotheses pass through as data. A magic-start record carries next-step
    # leads, which this prototype does not show, so it is withheld and flagged.
    structure = item.get('structure')
    if isinstance(structure, dict) and structure.pop('magic_start', None) is not None:
        structure['magic_start_withheld'] = True
    item['base']['db_page'] = safe_url(item['base'].get('db_page'))
    blockers, counts = describe(item)
    return dict(item=item, blockers=blockers, counts=counts, scope=SCOPE)


def api_search(c, payload):
    fields(payload, {'slot', 'side', 'ilvl', 'query'})
    slot = text_field(payload, 'slot', 60, required=True)
    side = text_field(payload, 'side', 1)
    query = text_field(payload, 'query', MAX_QUERY).strip()
    ilvl = payload.get('ilvl')
    if slot not in slots(c):
        raise Refused(422, 'Unknown equipment table.')
    if side not in ('', 'P', 'S'):
        raise Refused(422, 'Side must be Prefix, Suffix or Any.')
    if type(ilvl) is not int or not 1 <= ilvl <= 100:
        raise Refused(422, 'Item level must be a whole number from 1 to 100.')
    like = '%' + re.sub(r'([\\%_])', r'\\\1', query) + '%'
    where = '''slot=? AND pool='normal' AND (?='' OR side=?) AND
        (name||' '||effect||' '||family||' '||coalesce(tags,'')) LIKE ? ESCAPE '\\' '''
    args = (slot, side, side, like)
    rows = c.execute(f'''SELECT side,level,name,effect,family,tags,source FROM game_data
        WHERE {where} AND level<=? ORDER BY family,side,level DESC LIMIT ?''',
                     args + (ilvl, SEARCH_LIMIT + 1)).fetchall()
    above = c.execute(f'SELECT count(*) FROM game_data WHERE {where} AND level>?', args + (ilvl,)).fetchone()[0]
    out = [dict(side=r['side'], level=r['level'], name=r['name'], effect=r['effect'], family=r['family'],
                tags=(r['tags'] or '').split(), url=safe_url(r['source'])) for r in rows[:SEARCH_LIMIT]]
    return dict(slot=slot, side=side, ilvl=ilvl, query=query, rows=out, truncated=len(rows) > SEARCH_LIMIT,
                above_item_level=above,
                scope='Ordinary pool only. Literal text match. A listed row is a catalogue entry, '
                      'not a roll chance, a recipe or proof that a line is reachable on your item.')


def api_compare(c, payload):
    checked_snapshot()
    fields(payload, {'current', 'candidate'})
    try:
        return bow_compare.compare(c, text_field(payload, 'current', 24000, required=True),
                                   text_field(payload, 'candidate', 24000, required=True))
    except ValueError as err:
        raise Refused(422, str(err))


def api_catalog(c, _):
    from roll_targets import controls
    cat=whole_item.catalogue(c)
    for slot in cat['slots']:
        for family in slot['families']:
            for tier in family['tiers']:
                limits=controls(tier,family['tiers'])
                if limits:
                    tier['controls']=limits
    return cat


def api_plan(c, payload):
    checked_snapshot()
    fields(payload, {'slot','base','ilvl','goals','current','stock','reading','owned'})
    try:
        import base_tradeoffs, forge_compare
        result = whole_item.plan(c, payload)
        base, level, slot, goals = whole_item.choices(c, payload)
        if not payload.get('current') and not payload.get('owned'):
            result['bases'] = base_tradeoffs.compare(c, payload)
            if base['verified'] and whole_item.mark_class(slot['slot']) and slot['slot'] not in whole_item.pools.slots():
                result['forge'] = forge_compare.compare(c, slot['slot'], level, goals)
        if not (payload.get('current') or '').strip():
            try:
                import inspect as _inspect
                import mdp_planner
                owned = payload.get('owned') or {}
                held = tuple(owned.get('families') or ())
                held_set = set(held)
                used = None
                if owned.get('rarity') == 'rare':
                    used = {'P': sum(1 for fam, g in goals.items() if fam in held_set and g['side'] == 'P'),
                            'S': sum(1 for fam, g in goals.items() if fam in held_set and g['side'] == 'S')}
                open_targets = [
                    {'side': g['side'], 'family': fam, 'level': g['level']}
                    for fam, g in goals.items() if fam not in held_set
                ]
                if open_targets:
                    kwargs = dict(held=held, used=used, budget=payload.get('stock') or None)
                    if 'baseline_ilvl' in _inspect.signature(mdp_planner.discover_strategies).parameters:
                        kwargs['baseline_ilvl'] = level
                    result['discoveries'] = mdp_planner.discover_strategies(
                        c, slot['slot'], base.get('id'), level, open_targets, **kwargs,
                    )
            except ValueError:
                pass
        return result
    except ValueError as err:
        raise Refused(422, str(err))


def api_reverse(c, payload):
    checked_snapshot()
    fields(payload, {'text','adjust'})
    try:
        if 'adjust' in payload and not isinstance(payload['adjust'],dict):
            raise ValueError('Choose a reading and its minimum tiers.')
        return whole_item.reverse_item(c, text_field(payload, 'text', 24000, required=True), payload.get('adjust'))
    except ValueError as err:
        raise Refused(422, str(err))


def api_retry(c, payload):
    from retry_budget import calculate
    fields(payload, {'text','adjust','route','after','observations','rounds','echoes','first','normal','budget'})
    reverse=api_reverse(c,{k:payload[k] for k in ('text','adjust') if k in payload})
    index=payload.get('route')
    if type(index)!=int or not 0<=index<len(reverse['routes']):
        raise Refused(422,'Choose one route.')
    route=reverse['routes'][index]
    after=payload.get('after',-1)
    if route.get('trial_ledger'):
        route=dict(route,ledger=route['trial_ledger'])
        if after==1 and payload.get('first') in ('P','S'):
            reach=route['after_first'][payload['first']]['finish']
            route['ledger']['steps'][-1]['chance']=reach
        elif after!=-1:
            raise Refused(422,'Choose the first successful magic modifier.')
    elif after!=-1 and after not in [p['step'] for p in route.get('checkpoints',[])]:
        raise Refused(422,'Choose a confirmed checkpoint.')
    budget=payload.get('budget')
    if budget is not None and not isinstance(budget,dict):
        raise Refused(422,'Budget must be a mapping of currency name to non-negative integer.')
    try:
        report=calculate(route,after,payload.get('observations',{}),payload.get('rounds',1),payload.get('echoes',False),budget=budget)
        mode=payload.get('normal')
        if mode is not None:
            from starting_cost import from_normal
            start=route.get('opening')
            if (after!=-1 or mode not in ('pool','scenario') or not start
                    or (mode=='scenario' and not start.get('scenario'))):
                raise ValueError('This route requires its listed starting item.')
            report['normal']=from_normal(start,report,mode=='scenario')
            report.pop('monte_carlo',None)
        return report
    except (ValueError,OverflowError) as e:
        raise Refused(422,str(e))


def api_discover(c, payload):
    checked_snapshot()
    fields(payload, {'slot','base_id','ilvl','targets','held','used','rule','floor','budget'})
    from mdp_planner import discover_strategies
    slot = text_field(payload, 'slot', 80, required=True)
    base_id = payload.get('base_id')
    if base_id is not None and not isinstance(base_id, str):
        raise Refused(422, 'Base ID must be text.')
    ilvl = payload.get('ilvl')
    if type(ilvl) is not int or not 1 <= ilvl <= 100:
        raise Refused(422, 'Item level must be an integer from 1 to 100.')
    targets = payload.get('targets')
    if not isinstance(targets, list) or not targets or len(targets) > 6:
        raise Refused(422, 'Provide 1 to 6 targets.')
    for t in targets:
        if (not isinstance(t, dict)
                or t.get('side') not in ('P', 'S')
                or not isinstance(t.get('family'), str) or not t['family'].strip()
                or type(t.get('level')) is not int or not 1 <= t['level'] <= 100):
            raise Refused(422, 'Each target must specify side (P or S), family (text), and integer level (1 to 100).')
    held_raw = payload.get('held')
    if held_raw is not None and (not isinstance(held_raw, list) or any(not isinstance(h, str) for h in held_raw)):
        raise Refused(422, 'Held families must be a list of strings.')
    used = payload.get('used')
    if used is not None and (not isinstance(used, dict)
                             or any(k not in ('P', 'S') or type(v) is not int or not 0 <= v <= 3 for k, v in used.items())):
        raise Refused(422, 'Used counts must map P/S to whole numbers from 0 to 3.')
    rule = payload.get('rule', 'highest')
    if rule not in ('highest', 'all'):
        raise Refused(422, 'Rule must be "highest" or "all".')
    floor_raw = payload.get('floor', 0)
    if type(floor_raw) is not int or floor_raw < 0:
        raise Refused(422, 'Floor must be a non-negative integer.')
    budget = payload.get('budget')
    if budget is not None and (not isinstance(budget, dict)
                               or any(not isinstance(k, str) or type(v) is not int or v < 0 for k, v in budget.items())):
        raise Refused(422, 'Budget must be a mapping of currency name to non-negative integer.')
    try:
        return discover_strategies(
            c, slot, base_id, ilvl, targets,
            held=tuple(held_raw or ()),
            used=used,
            rule=rule,
            floor=floor_raw,
            budget=budget,
        )
    except (ValueError, KeyError, TypeError) as err:
        raise Refused(422, str(err))


def api_observations(c, payload):
    checked_snapshot()
    fields(payload, {'kind','hits','tries','windows','known_weights','token_pools','families',
                     'target_tokens','blocked_tokens','with_reroll','n_bootstrap','seed',
                     'patch','source','slot','side','conditions'})
    from observations import evaluate_observation
    try:
        return evaluate_observation(payload)
    except (ValueError, KeyError, TypeError) as err:
        raise Refused(422, str(err))


def api_progression(c, payload):
    checked_snapshot()
    fields(payload, {'current','map_tier','max_ilvl','quality','stock'})
    text_field(payload,'current',24000,required=True)
    try:
        whole_item.validate_stock(payload.get('stock',{}))
        if not payload.get('stock'): payload.pop('stock',None)
        result = progression.recommend(c,payload,display=True)
        stock = whole_item.validate_stock(payload.get('stock', {}))
        for route in result['routes']:
            route['title'] = route['start'].split(' [finisher')[0].split(':')[0]
            route['shortfall'] = {name:n-stock.get(name.casefold(), 0)
                                  for name,n in route['materials'].items()
                                  if stock and n > stock.get(name.casefold(), 0)}
        return result
    except ValueError as err:
        raise Refused(422, str(err))


def api_guide(c, payload):
    checked_snapshot()
    from craft_guide import guide
    if not isinstance(payload, dict):
        raise Refused(422, 'Unexpected request fields.')
    try:
        return guide(c, payload)
    except (ValueError, KeyError) as err:
        raise Refused(422, str(err) if isinstance(err, ValueError) else 'Check the request fields.')


GET_ROUTES = {'/api/catalog': api_catalog, '/api/status': api_status, '/api/options': api_options}
POST_ROUTES = {'/api/guide': api_guide, '/api/retry': api_retry, '/api/discover': api_discover, '/api/observations': api_observations, '/api/plan': api_plan, '/api/reverse': api_reverse, '/api/progression': api_progression, '/api/compare': api_compare, '/api/inspect': api_inspect, '/api/search': api_search}


def run_api(function, payload=None):
    with closing(open_db()) as c:
        return function(c, payload)


class Handler(BaseHTTPRequestHandler):
    server_version = 'AffixWorkbench'
    sys_version = ''
    timeout = REQUEST_TIMEOUT

    def log_message(self, *args):   # Item text and searches are never logged.
        pass

    def reply(self, status, body, content_type):
        self.send_response(status)
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Connection', 'close')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def reply_json(self, status, data):
        self.reply(status, json.dumps(data, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')

    def send_error(self, code, message=None, explain=None):
        # Replaces the stock HTML error page for malformed requests.
        self.close_connection = True
        try:
            self.reply_json(code, dict(error='Request refused.'))
        except OSError:
            pass

    def guard(self, api):
        """Same-origin loopback requests only. Blocks DNS rebinding and cross-site callers."""
        host = self.headers.get_all('Host') or []
        if len(host) != 1 or host[0].strip().lower() not in self.server.hosts:
            raise Refused(403, 'Host not allowed.')
        origin = self.headers.get_all('Origin') or []
        if len(origin) > 1 or (origin and origin[0] not in self.server.origins):
            raise Refused(403, 'Origin not allowed.')
        site = self.headers.get('Sec-Fetch-Site')
        if site is not None and site not in (('same-origin',) if api else ('same-origin', 'none')):
            raise Refused(403, 'Cross-site request refused.')
        if api and self.headers.get('X-Workbench') != '1':
            raise Refused(403, 'Missing workbench header.')
        if self.command == 'POST' and not origin:
            raise Refused(403, 'Origin required.')

    def body(self):
        if self.headers.get('Transfer-Encoding'):
            raise Refused(400, 'Chunked bodies are not accepted.')
        if (self.headers.get('Content-Type') or '').split(';')[0].strip().lower() != 'application/json':
            raise Refused(415, 'Send application/json.')
        length = self.headers.get_all('Content-Length') or []
        if len(length) != 1 or not re.fullmatch('[0-9]{1,7}', length[0].strip()):
            raise Refused(411, 'Content-Length required.')
        size = int(length[0])
        if size > MAX_BODY:
            raise Refused(413, 'Request too large.')
        try:
            raw = self.rfile.read(size)
        except OSError:                     # Includes the socket timeout.
            raise Refused(408, 'Request timed out.')
        if len(raw) != size:
            raise Refused(400, 'Incomplete request body.')
        try:
            return json.loads(raw.decode('utf-8'))
        except (UnicodeDecodeError, ValueError, RecursionError):
            raise Refused(400, 'Body must be UTF-8 JSON.')

    def handle_request(self, routes, read_body):
        self.close_connection = True
        try:
            api = self.path.startswith('/api/')
            self.guard(api)
            if self.path in routes:
                payload = self.body() if read_body else None
                return self.reply_json(200, run_api(routes[self.path], payload))
            if self.path in GET_ROUTES or self.path in POST_ROUTES or self.path in ASSETS:
                if read_body or api:
                    raise Refused(405, 'Method not allowed.')
                name, content_type = ASSETS[self.path]
                return self.reply(200, (ASSET_DIR / name).read_bytes(), content_type)
            raise Refused(404, 'Not found.')
        except Refused as err:
            self.reply_json(err.status, dict(error=err.message))
        except (sqlite3.Error, OSError):
            self.reply_json(500, dict(error='Local data could not be read. Run python tools/build.py.'))

    def do_GET(self):
        self.handle_request(GET_ROUTES, False)

    do_HEAD = do_GET

    def do_POST(self):
        self.handle_request(POST_ROUTES, True)

    def refuse_method(self):
        self.close_connection = True
        self.reply_json(405, dict(error='Method not allowed.'))

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_TRACE = do_CONNECT = refuse_method


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False     # On Windows, reuse would let another process share the port.

    def __init__(self, port):
        super().__init__((BIND, port), Handler)
        self.set_port(self.server_address[1])

    def set_port(self, port):
        self.hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        self.origins = {'http://' + h for h in self.hosts}

    def server_bind(self):          # Skip the stock reverse name lookup.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--port', type=int, default=DEFAULT_PORT, help='Loopback port, 1024 to 65535. 0 picks a free one.')
    p.add_argument('--open', action='store_true', help='Open the local workbench in the default browser.')
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if args.port and not 1024 <= args.port <= 65535:
        p.error('Port must be 0 or 1024 to 65535.')
    missing = [name for name, _ in ASSETS.values() if not (ASSET_DIR / name).is_file()]
    if missing:
        p.error('Missing interface files: ' + ', '.join(missing))
    try:
        server = Server(args.port)
    except OSError as err:
        p.error(f'Could not open 127.0.0.1:{args.port} ({err}). Try --port 0.')
    with server:
        print(f'Affix Workbench (internal candidate) at http://127.0.0.1:{server.server_address[1]}/')
        print('Loopback only. Read only. Nothing is saved or sent. Press Ctrl+C to stop.')
        try:
            if args.open:
                import webbrowser
                webbrowser.open('http://127.0.0.1:%d/' % server.server_address[1])
            server.serve_forever()
        except KeyboardInterrupt:
            print('Stopped.')


if __name__ == '__main__':
    sys.exit(main())
