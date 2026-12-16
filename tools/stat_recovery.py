"""Second pass for an explicit affix group that the strict matcher cannot read. Offline, read only.

recover(c,slot,level,texts,tags,capacity) -> (readings, cut), the shape source_plan.matches returns.

It retries the strict matcher on a display-equivalent input, checks every reading against the
displayed values and puts the displayed lines back. It never drops a line, never invents a row
and never reads a tagged line from another pool than the strict matcher would.

Rules. A modifier read with a rule lists it under 'recovery'.
  decimal-display   certain    A fractional value inside whole-number catalogue bounds, for a wording
                               whose other catalogue rows carry fractional bounds. Example: 1.6 Life
                               Regeneration per second against (1–2), next tier (2.1–3).
  singular-wording  certain    The item shows the singular of a counted word ("+1 time"). The
                               catalogue of the class lists only the plural ("+1 times").
  tier-above-level  uncertain  Untagged lines only. The value fits an ordinary tier that the item
                               level does not allow. The modifier carries a 'caveat'.

A modifier with a 'caveat' is a literal reading, not a verified one. The caller must keep the item
incomplete: caveats(readings) gives the texts to show.

Left unread on purpose: several desecrated or crafted lines in one group, a value between tiers or
outside every tier, more modifiers than the capacity, hidden value multipliers.
"""
from decimal import ROUND_CEILING, ROUND_FLOOR
from itertools import product
import inspect
import re

import affix_fit as fit

TOP = 100       # highest item level: asks the strict matcher for every ordinary tier
VARIANTS = 16   # display-equivalent inputs tried per pass
DECIMAL, SINGULAR, LEVEL = 'decimal-display', 'singular-wording', 'tier-above-level'
_number = re.compile(fit.NUM)
_one = re.compile(r'(?<![\d.])1(?![\d.]) ([A-Za-z]+)')
_an = re.compile(r'\b[Aa]n? additional\b')
_word = re.compile(r'[A-Za-z]+')


class _Unverified(Exception):
    """A reading that the displayed values can neither confirm nor rule out."""


def _strict(c, slot, level, texts, tags, capacity):
    from source_plan import matches
    if 'allow_recovery' in inspect.signature(matches).parameters:
        return matches(c, slot, level, texts, tags, capacity, allow_recovery=False)
    return matches(c, slot, level, texts, tags, capacity)


def _whole(x):
    return x == x.to_integral_value()


def _places(x):
    return max(0, -x.as_tuple().exponent)


def _catalogue(c, slot):
    """Every affix wording of the class with its bounds, all pools: {template: [ranges, ...]}."""
    out = {}
    import legacy
    for (effect,) in c.execute("select distinct effect from " + legacy.table() + " where slot=? and side in ('P','S') "
                               "and effect!='' and family!=''", (slot,)):
        template, ranges = fit.parse_effect(effect)
        out.setdefault(template, []).append(ranges)
    return out


def _decimal(text, rows):
    """Whole-number stand-ins for a fractional value that sits inside whole catalogue bounds.

    Only for a wording whose other rows of the class show fractional bounds of at least the same
    precision: that is the evidence that the stat is displayed with decimals."""
    template, values = fit.parse_line(text)
    spans = [m.span() for m in _number.finditer(text)]
    picks = []
    for k, v in enumerate(values):
        pick = [None]  # None keeps the displayed number
        if not _whole(v):
            same = [r[k] for r in rows.get(template, ()) if len(r) == len(values)]
            inside = any(_whole(lo) and _whole(hi) and lo <= v <= hi for lo, hi in same)
            if inside and _places(v) <= max(_places(b) for pair in same for b in pair):
                pick += [v.to_integral_value(ROUND_FLOOR), v.to_integral_value(ROUND_CEILING)]
        picks.append(pick)
    out = []
    for combo in product(*picks):
        if all(n is None for n in combo):
            continue
        proxy = text
        for (a, b), n in reversed(list(zip(spans, combo))):
            if n is not None:
                proxy = proxy[:a] + str(int(n)) + proxy[b:]
        out.append(proxy)
    return out


def _plural(text, rows):
    """The plural of a word counted as 1, when the class lists that wording and not the displayed one."""
    padded = [' ' + t + ' ' for t in rows]

    def known(line):
        return any(' ' + fit.parse_line(line)[0] + ' ' in t for t in padded)
    if known(text):
        return []
    out = []
    # "an additional Arrow" is "1 additional Arrow". The counted noun is one of the next three words.
    for base in dict.fromkeys([text, _an.sub('1 additional', text)]):
        if base != text and known(base):
            out.append(base)
        for m in _one.finditer(base):
            for word in list(_word.finditer(base, m.start(1)))[:3]:
                proxy = base[:word.end()] + 's' + base[word.end():]
                if known(proxy) and proxy not in out:
                    out.append(proxy)
    return out


def _variants(texts, rows):
    """Display-equivalent inputs as (lines, {line index: rule}), fewest changes first.

    The first entry is the input itself. None when the lines cannot be told apart afterwards or
    the count passes VARIANTS."""
    options, count = [], 1
    for text in texts:
        alternatives = [(text, None)] + [(t, DECIMAL) for t in _decimal(text, rows)] \
            + [(t, SINGULAR) for t in _plural(text, rows)]
        count *= len(alternatives)
        if count > VARIANTS + 1:
            return None
        options.append(alternatives)
    out = []
    for combo in product(*options):
        proxy = [t for t, _ in combo]
        changed = {i: rule for i, (_, rule) in enumerate(combo) if rule}
        if any(texts.count(texts[i]) > 1 or proxy.count(proxy[i]) > 1 for i in changed):
            return None
        out.append((proxy, changed))
    return sorted(out, key=lambda v: len(v[1]))


def _inside(mod, text):
    """How the displayed line fits this one modifier.

    True: only with the decimal rule. False: the bounds are fractional anyway. None: no fit."""
    template, ranges = fit.parse_effect(mod['effect'])
    parsed = [fit.parse_line(t) for t in mod['lines']]
    words = [tuple(t.split(' ')) for t, _ in parsed]
    at = mod['lines'].index(text)
    verdict = None
    for assignment in fit._segment(tuple(template.split(' ')), tuple(ranges), words):
        for i, bounds in assignment:
            values = parsed[i][1]
            if i != at or len(bounds) != len(values):
                continue
            if all(lo <= v <= hi for v, (lo, hi) in zip(values, bounds)):
                rule = any(not _whole(v) and _whole(lo) and _whole(hi) for v, (lo, hi) in zip(values, bounds))
                verdict = rule if verdict is None else verdict and rule
    return verdict


def _restore(mods, texts, proxy, changed):
    """The reading with the displayed lines put back. None when a displayed value does not fit it."""
    back = dict(zip(proxy, texts))
    out = [dict(m, lines=[back[t] for t in m['lines']]) for m in mods]
    for i, rule in changed.items():
        hit = [m for m in out if texts[i] in m['lines']]
        if rule == DECIMAL:
            if len(hit) != 1:
                raise _Unverified  # a fractional line summed from several modifiers
            needed = _inside(hit[0], texts[i])
            if needed is None:
                return None
            if not needed:
                continue
        for m in hit:
            m['recovery'] = m.get('recovery', []) + [rule]
    return out


def _pass(c, slot, level, texts, tags, capacity, variants):
    out, seen, cut = [], set(), False
    for proxy, changed in variants:
        options, part = _strict(c, slot, level, proxy, tags, capacity)
        cut = cut or part
        for mods in options:
            try:
                fixed = _restore(mods, texts, proxy, changed)
            except _Unverified:
                return [], cut
            if fixed is None:
                continue
            key = tuple((m['family'], m['level'], m['side'], m['name'], m['pool']) for m in fixed)
            if key not in seen:
                seen.add(key)
                out.append(fixed)
    return out, cut


def _reach(c, slot, level, mod):
    """The highest ordinary tier of the modifier's family and wording that the item level allows."""
    template = fit.parse_effect(mod['effect'])[0]
    import legacy
    for effect, n in c.execute("select distinct effect,level from " + legacy.table() + " where slot=? and pool='normal' and "
                               "family=? and side=? and level<=? order by level desc",
                               (slot, mod['family'], mod['side'], level)):
        if fit.parse_effect(effect)[0] == template:
            return effect, n
    return None


def _flag(c, slot, level, mods):
    for m in mods:
        if m['pool'] != 'normal' or m['level'] <= level:
            continue
        best = _reach(c, slot, level, m)
        m['recovery'] = m.get('recovery', []) + [LEVEL]
        m['caveat'] = (f"Tier above item level. {m['name']} · {m['effect']} needs item level {m['level']}. "
                       f"The item is level {level}. "
                       + (f"At level {level} this family reaches {best[0]} (level {best[1]}). " if best else
                          f"No tier of this family is available at level {level}. ")
                       + 'Literal reading. The tier and its source are unverified.')


def recover(c, slot, level, texts, tags, capacity):
    """Readings for a group without a strict reading. Same result shape as source_plan.matches."""
    texts, tags = list(texts), tuple(tags)
    found, cut = _strict(c, slot, level, texts, tags, capacity)
    if found:
        return found, cut  # nothing to recover
    variants = _variants(texts, _catalogue(c, slot)) if texts else None
    if not variants:
        return [], cut
    found, part = _pass(c, slot, level, texts, tags, capacity, variants[1:])
    cut = cut or part
    if found or tags or type(level) is not int or level >= TOP:
        return found, cut
    found, part = _pass(c, slot, TOP, texts, tags, capacity, variants)
    for mods in found:
        _flag(c, slot, level, mods)
    return found, cut or part


def caveats(readings):
    """Every caveat of the readings, once each, in order."""
    return list(dict.fromkeys(m['caveat'] for mods in readings for m in mods if m.get('caveat')))


def blockers(c, slot, level, texts, tags, capacity):
    """Lines whose removal lets all other lines of the group read under the certain rules.

    Diagnostic only. It tells which single line stops the group. It says nothing about that line."""
    texts, tags, out = list(texts), tuple(tags), []
    rows = _catalogue(c, slot)
    for i, text in enumerate(texts):
        rest = texts[:i] + texts[i + 1:]
        variants = _variants(rest, rows) if rest else None
        if variants and _pass(c, slot, level, rest, tags, capacity, variants)[0]:
            out.append(text)
    return out
