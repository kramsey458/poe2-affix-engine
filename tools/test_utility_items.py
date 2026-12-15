"""Flask, charm and jewel reconstruction. Every item text is built from the pinned tables."""
import base64
import json
import os
import re
import unittest
import zlib
import xml.etree.ElementTree as ET
from unittest import mock

import utility_items as U
from starts import ROOT, connect

RANGE = re.compile(r'\((-?[0-9.]+)\s*[–—-]\s*(-?[0-9.]+)\)')
ODDS = re.compile(r'\bodds\b|probab|likel|on average|expected (?:cost|number|tries)|\b\d+ in \d+\b|% (?:of the time|chance to hit)', re.I)
KEYS = {'title', 'start', 'steps', 'materials', 'result', 'risk', 'grade', 'links'}
SAMPLE = os.environ.get('NINJA_SSF_DIR') or ROOT.parent / 'ice-shot-ssf' / 'data' / 'ninja-ssf'
WHOLE = 'Every pasted explicit line accounted for'


def roll(effect, high=False):
    return RANGE.sub(lambda m: m[2] if high else m[1], effect)


def text(rarity, base, ilvl, lines, name=None, implicits=(), extra=()):
    head = [f'Rarity: {rarity.upper()}'] + ([name or 'Test Knot'] if rarity in ('rare', 'unique') else []) + [name if rarity == 'magic' and name else base]
    return '\n'.join(head + [f'Item Level: {ilvl}', f'Implicits: {len(implicits)}', *implicits, *lines, *extra])


class Utility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect()
        cls.addClassCleanup(cls.db.close)
        cls.bases = {}
        for r in cls.db.execute("SELECT * FROM base_records WHERE category IN ('Flask','Charm','Jewel') ORDER BY name"):
            slot = U.equipment_slot(r)
            if slot and 'hidden' not in json.loads(r['tags'] or '[]'):
                cls.bases.setdefault(slot, dict(r))

    def rows(self, slot, pool='normal', side=None):
        out = [dict(r) for r in self.db.execute(
            'SELECT DISTINCT pool,side,family,level,name,effect FROM game_data WHERE slot=? AND pool=? ORDER BY side,family,level,name',
            (slot, pool)) if side in (None, r['side'])]
        return out

    def pick(self, slot, side, count, pool='normal', avoid=()):
        """Rows of distinct families and wordings, never a family or wording in avoid."""
        chosen, seen = [], {r['family'] for r in avoid} | {RANGE.sub('#', r['effect']) for r in avoid}
        if not count:
            return chosen
        for r in self.rows(slot, pool, side):
            if slot=='Mana_Flasks' and r['family']=='FlaskHealsOthers':continue
            if '[' in r['effect'] or r['family'] in seen or RANGE.sub('#', r['effect']) in seen or r['family'] == U.LIMIT:
                continue
            chosen.append(r)
            seen |= {r['family'], RANGE.sub('#', r['effect'])}
            if len(chosen) == count:
                return chosen
        self.fail(f'Not enough {pool} {side} rows in {slot}.')

    def implicit(self, slot):
        native = self.bases[slot]['implicit']
        return (native,) if slot == 'Charms' and native else ()

    def derive(self, raw):
        out = U.derive(self.db, raw)
        self.check(out)
        return out

    def check(self, out):
        """The contract, and the two promises: no odds, no partial result dressed as complete."""
        self.assertEqual(set(out), {'summary', 'warnings', 'routes'})
        self.assertIsInstance(out['summary'], str)
        self.assertTrue(all(isinstance(w, str) for w in out['warnings']))
        whole = [r for r in out['routes'] if r['result'].startswith(WHOLE)]
        self.assertEqual('Partial' in out['summary'], not whole and 'no modifiers to rebuild' not in out['summary'])
        for r in out['routes']:
            self.assertEqual(set(r), KEYS)
            self.assertIn(r['grade'], U.GRADES)
            self.assertTrue(r['steps'] and all(isinstance(s, str) and s for s in r['steps']))
            self.assertTrue(all(type(n) is int and n > 0 for n in r['materials'].values()))
            self.assertTrue(all(link.startswith('https://') for link in r['links']))
            self.assertEqual(r['grade'] == U.GRADES[5], r['result'].startswith('Partial'))
            if r['materials']:
                self.assertNotEqual(r['grade'], U.GRADES[0])
            if r['grade'] == U.GRADES[0]:
                self.assertTrue(r['result'].startswith('No explicit'))
            if 'Vaal Orb' in r['materials']:
                self.assertIn(r['grade'], U.GRADES[4:])
                self.assertIn('Last, use a Vaal Orb', r['steps'][-1] + r['steps'][-2])
            for name in r['materials']:
                self.assertIn(U.url(name), r['links'])
        said = json.dumps(dict(out, warnings=[w for w in out['warnings'] if w not in U.STANDING]))
        self.assertIsNone(ODDS.search(said), ODDS.search(said))
        self.assertTrue(set(U.STANDING) <= set(out['warnings']))
        self.assertFalse(re.search(r'\d\.\d+ ?(?:%|x\b)', ' '.join(r['risk'] for r in out['routes'])))
        json.dumps(out)

    # ---------------------------------------------------------------- what is not a utility item

    def test_other_items_are_left_to_the_caller(self):
        ring = self.db.execute("SELECT name FROM base_records WHERE category='Ring' AND name LIKE 'Sapphire%'").fetchone()
        self.assertIsNotNone(ring, 'needs a ring whose name starts with a jewel name')
        bow = self.db.execute("SELECT name FROM base_records WHERE category='Bow' ORDER BY name").fetchone()['name']
        for raw in (None, '', 'no item here', text('rare', ring['name'], 80, ['+20% to Cold Resistance']),
                    text('magic', ring['name'], 80, ['+20% to Cold Resistance'], name=ring['name'] + ' of the Seal'),
                    text('rare', bow, 70, ['Adds 8 to 15 Physical Damage']), text('rare', 'Sapphire Hoop', 80, []),
                    'Rarity: Rare\nKnot\nSapphire\x0bItem Level: 80'):
            self.assertIsNone(U.derive(self.db, raw), raw)

    def test_a_charm_named_after_a_gem_is_a_charm(self):
        charm = self.db.execute("SELECT name FROM base_records WHERE category='Charm' AND name LIKE 'Ruby%'").fetchone()
        self.assertIsNotNone(charm)
        out = self.derive(text('normal', charm['name'], 40, [], implicits=self.implicit('Charms') and
                               (self.db.execute('SELECT implicit FROM base_records WHERE name=?', (charm['name'],)).fetchone()[0],)))
        self.assertIn('Normal ' + charm['name'], out['summary'])
        self.assertEqual([r['grade'] for r in out['routes']], ['Stop'])

    # ---------------------------------------------------------------- reading tiers

    def test_every_ordinary_row_reads_back_at_its_own_level_and_not_below(self):
        for slot, base in self.bases.items():
            for row in self.rows(slot):
                if row['side'] not in U.SIDE or '[' in row['effect']:
                    continue
                name = f"{row['name']} {base['name']}" if row['side'] == 'P' else f"{base['name']} {row['name']}"
                for high in (False, True):
                    out = self.derive(text('magic', base['name'], row['level'], [roll(row['effect'], high)], name=name,
                                           implicits=self.implicit(slot)))
                    if slot=='Mana_Flasks' and row['family']=='FlaskHealsOthers':
                        self.assertFalse(out['routes'],'Life-only modifier on a mana flask')
                        continue
                    self.assertTrue(any(w.startswith(f"Read: {row['name']} ·") and f"modifier level {row['level']}," in w
                                        for w in out['warnings']), (slot, row, out['summary']))
                    self.assertEqual([r['grade'] for r in out['routes']], ['Research candidate'], (slot, row))
                    self.assertEqual(out['routes'][0]['materials'], {'Orb of Transmutation': 1})
                if row['level'] > 1:
                    out = self.derive(text('magic', base['name'], row['level'] - 1, [roll(row['effect'])], name=name,
                                           implicits=self.implicit(slot)))
                    readable = any(w.startswith(f"Read: {row['name']} ·") for w in out['warnings'])
                    self.assertFalse(readable, (slot, row))

    def test_a_tier_above_the_item_level_is_a_partial_result(self):
        row = max(self.rows('Charms'), key=lambda r: r['level'])
        out = self.derive(text('magic', self.bases['Charms']['name'], row['level'] - 1, [roll(row['effect'], True)],
                               implicits=self.implicit('Charms')))
        self.assertEqual(out['routes'], [])
        self.assertIn('Partial result, no recipe', out['summary'])
        self.assertTrue(any('higher item level' in w for w in out['warnings']))

    def test_accepted_tiers_run_from_the_seen_tier_up_to_the_item_level(self):
        rows = self.rows('Charms')
        family = next(f for f in dict.fromkeys(r['family'] for r in rows)
                      if len({r['level'] for r in rows if r['family'] == f and RANGE.sub('#', r['effect']) ==
                              RANGE.sub('#', next(x for x in rows if x['family'] == f)['effect'])}) >= 4)
        wording = RANGE.sub('#', next(r for r in rows if r['family'] == family)['effect'])
        tiers = sorted((r for r in rows if r['family'] == family and RANGE.sub('#', r['effect']) == wording), key=lambda r: r['level'])
        low, seen, above, top = tiers[0], tiers[1], tiers[2], tiers[-1]
        out = self.derive(text('magic', self.bases['Charms']['name'], above['level'], [roll(seen['effect'])],
                               implicits=self.implicit('Charms')))
        step = out['routes'][0]['steps'][0]
        self.assertIn(seen['name'], step)
        self.assertIn(above['name'], step)
        self.assertNotIn(low['name'] + ' ', step.split('Stop on')[0])
        if top is not above:
            self.assertNotIn(top['name'], step.split('Stop on')[0])
        self.assertIn(f"item level {seen['level']} or above", out['routes'][0]['start'])

    def test_a_two_stat_modifier_spread_over_two_lines_is_one_modifier(self):
        row = next(r for r in self.rows('Life_Flasks', side='P') if ' Removes ' in r['effect'])
        first, second = roll(row['effect']).split(' Removes ')
        suffix = self.pick('Life_Flasks', 'S', 1)[0]
        out = self.derive(text('magic', self.bases['Life_Flasks']['name'], 90, [first, 'Removes ' + second, roll(suffix['effect'])]))
        self.assertIn('2 sequences rebuild every line', out['summary'])
        self.assertEqual(sum(w.startswith('Read:') for w in out['warnings']), 2)
        self.assertEqual(out['routes'][0]['materials'], {'Orb of Transmutation': 1, 'Orb of Augmentation': 1})
        self.assertEqual(out['routes'][1]['materials'], {'Orb of Augmentation': 1})
        alone = self.derive(text('magic', self.bases['Life_Flasks']['name'], 90, [first]))
        self.assertEqual(alone['routes'], [], 'half of a two-stat modifier must not read as a modifier')

    # ---------------------------------------------------------------- capacity and families

    def test_magic_holds_one_prefix_and_one_suffix(self):
        for slot in ('Charms', 'Mana_Flasks', 'Emerald'):
            a, b = self.pick(slot, 'P', 2)
            out = self.derive(text('magic', self.bases[slot]['name'], 90, [roll(a['effect']), roll(b['effect'])],
                                   implicits=self.implicit(slot)))
            self.assertEqual(out['routes'], [])
            self.assertTrue(any('beyond capacity: 2 prefixes and 0 suffixes against 1 and 1' in w for w in out['warnings']), out)

    def test_two_tiers_of_one_family_cannot_share_an_item(self):
        rows = self.rows('Charms', side='S')
        a = next(r for r in rows if sum(x['family'] == r['family'] and RANGE.sub('#', x['effect']) != RANGE.sub('#', r['effect']) for x in rows))
        b = next(x for x in rows if x['family'] == a['family'] and RANGE.sub('#', x['effect']) != RANGE.sub('#', a['effect']))
        out = self.derive(text('magic', self.bases['Charms']['name'], 90, [roll(a['effect']), roll(b['effect'])],
                               implicits=self.implicit('Charms')))
        self.assertEqual(out['routes'], [])
        self.assertIn('Partial result', out['summary'])

    def test_a_rare_flask_or_charm_is_not_modelled(self):
        row = self.pick('Charms', 'P', 1)[0]
        out = self.derive(text('rare', self.bases['Charms']['name'], 80, [roll(row['effect'])], implicits=self.implicit('Charms')))
        self.assertEqual(out['routes'], [])
        self.assertIn('No rare charm is modelled', out['summary'])

    def jewel(self, prefixes=2, suffixes=2, slot='Emerald', avoid=()):
        return self.pick(slot, 'P', prefixes, avoid=avoid) + self.pick(slot, 'S', suffixes, avoid=avoid)

    def test_a_full_rare_jewel_needs_four_additions(self):
        mods = self.jewel()
        out = self.derive(text('rare', 'Emerald', 80, [roll(m['effect']) for m in mods]))
        self.assertEqual(len(out['routes']), 1)
        route = out['routes'][0]
        self.assertEqual(route['materials'], {'Orb of Transmutation': 1, 'Orb of Augmentation': 1, 'Regal Orb': 1, 'Exalted Orb': 1})
        self.assertEqual(route['grade'], 'Projected path')
        self.assertIn('Spare slots on the finished jewel: 0 prefix, 0 suffix', ' '.join(route['steps']))
        self.assertIn('any item level', route['start'])
        self.assertTrue(route['result'].startswith(WHOLE))
        three = self.derive(text('rare', 'Emerald', 80, [roll(m['effect']) for m in mods[:3]]))['routes'][0]
        self.assertEqual(three['materials'], {'Orb of Transmutation': 1, 'Orb of Augmentation': 1, 'Regal Orb': 1})
        self.assertEqual(three['grade'], 'Research candidate')
        self.assertIn('0 prefix, 1 suffix', ' '.join(three['steps']))

    def test_lines_on_one_side_skip_the_augmentation(self):
        mods = self.jewel(0, 2)
        route = self.derive(text('rare', 'Emerald', 80, [roll(m['effect']) for m in mods]))['routes'][0]
        self.assertEqual(route['materials'], {'Orb of Transmutation': 1, 'Regal Orb': 1})

    def test_a_rare_with_one_line_has_no_modelled_origin(self):
        out = self.derive(text('rare', 'Emerald', 80, [roll(self.jewel(1, 0)[0]['effect'])]))
        self.assertEqual(out['routes'], [])
        self.assertTrue(any('at least two lines' in w for w in out['warnings']))

    def test_a_fifth_line_requires_a_corruption_hypothesis(self):
        mods = self.jewel(3, 2)
        out = self.derive(text('rare', 'Emerald', 80, [roll(m['effect']) for m in mods], extra=['Corrupted']))
        self.assertEqual(len(out['routes']),3)
        for r in out['routes']:
            self.assertEqual(r['grade'],'Experiment · irreversible')
            self.assertEqual(r['materials']['Vaal Orb'],1)
            self.assertIn('retain all four',r['steps'][-1])
        plain=self.derive(text('rare','Emerald',80,[roll(m['effect']) for m in mods]))
        self.assertNotIn('Vaal Orb',plain['routes'][0]['materials'])
        self.assertTrue(any('3 prefixes and 2 suffixes against 2 and 2' in w for w in out['warnings']))

    def test_the_jewel_that_also_fits_another_base_names_it(self):
        mods = self.jewel()
        shared = [s for s in ('Ruby', 'Sapphire', 'Diamond') if all(
            self.db.execute('SELECT 1 FROM game_data WHERE slot=? AND pool=? AND side=? AND family=? AND effect=?',
                            (s, 'normal', m['side'], m['family'], m['effect'])).fetchone() for m in mods)]
        start = self.derive(text('rare', 'Emerald', 80, [roll(m['effect']) for m in mods]))['routes'][0]['start']
        for s in shared:
            self.assertIn(s, start)
        self.assertEqual('second candidate start' in start, bool(shared))

    # ---------------------------------------------------------------- source tags

    def liquid(self, side, slot='Emerald'):
        return self.pick(slot, side, 1, pool='liquid')[0]

    def test_a_crafted_line_is_a_liquid_emotion_that_replaces_one_line(self):
        craft = self.liquid('S')
        mods = self.jewel(2, 1, avoid=[craft])
        out = self.derive(text('rare', 'Emerald', 80, [roll(m['effect']) for m in mods] + ['{crafted}' + roll(craft['effect'])]))
        late, early = out['routes']
        self.assertEqual({r['grade'] for r in out['routes']}, {'Held · unpinned rule text'})
        self.assertEqual(late['materials'], {'Orb of Transmutation': 1, 'Orb of Augmentation': 1, 'Regal Orb': 1, 'Exalted Orb': 1,
                                             craft['name']: 1})
        build = late['steps'][0]
        self.assertIn('One disposable line also counts: one suffix,', build)
        self.assertIn('4 lines can be removed and 1 of them is disposable', late['steps'][-1])
        self.assertIn('count of lines, not a rate', late['steps'][-1])
        self.assertIn('If a kept line goes, stop', late['steps'][-1])
        self.assertEqual(early['title'], 'Liquid emotion first, ordinary lines after')
        self.assertEqual(early['materials'], {'Orb of Transmutation': 1, 'Regal Orb': 1, craft['name']: 1, 'Exalted Orb': 2})
        self.assertLess(early['steps'].index(next(s for s in early['steps'] if craft['name'] in s)),
                        early['steps'].index(next(s for s in early['steps'] if 'Exalted Orb' in s)))
        self.assertTrue(any(f"Read: {craft['name']} ·" in w and 'crafted' in w for w in out['warnings']))

    def test_the_disposable_line_may_sit_on_either_side_when_both_have_room(self):
        craft = self.liquid('S')
        mods = self.jewel(1, 1, avoid=[craft])
        late = self.derive(text('rare', 'Emerald', 80, [roll(m['effect']) for m in mods] + ['{crafted}' + roll(craft['effect'])]))['routes'][0]
        self.assertIn('one prefix or one suffix', late['steps'][0])
        self.assertIn('3 lines can be removed and 1 of them is disposable', late['steps'][-1])

    def test_crafted_tags_that_no_pool_supports_stay_unread(self):
        craft = self.liquid('S')
        plain = next(m for m in self.rows('Emerald', side='P') if not self.db.execute(
            "SELECT 1 FROM game_data WHERE slot='Emerald' AND pool='liquid' AND effect=?", (m['effect'],)).fetchone())
        mods = self.jewel(1, 1, avoid=[craft, plain])
        for lines in ([roll(m['effect']) for m in mods] + ['{crafted}' + roll(plain['effect'])],
                      [roll(mods[0]['effect']), '{crafted}' + roll(craft['effect']), '{crafted}' + roll(self.liquid('P')['effect'])]):
            out = self.derive(text('rare', 'Emerald', 80, lines))
            self.assertEqual(out['routes'], [], lines)
            self.assertIn('Partial result', out['summary'])
        twin = next(m for m in self.rows('Emerald') if m['family'] == craft['family'] and m['effect'] == craft['effect'])
        out = self.derive(text('rare', 'Emerald', 80, [roll(mods[0]['effect']), roll(twin['effect']), '{crafted}' + roll(craft['effect'])]))
        self.assertEqual(out['routes'], [])
        self.assertTrue(any('two lines of one modifier family' in w for w in out['warnings']))
        magic = self.derive(text('magic', 'Emerald', 80, ['{crafted}' + roll(craft['effect'])]))
        self.assertEqual(magic['routes'], [])
        self.assertTrue(any('asks for a rare item' in w for w in magic['warnings']))

    def test_a_fracture_comes_before_the_liquid_emotion_and_cannot_be_removed(self):
        craft = self.liquid('P')
        mods = self.jewel(1, 2, avoid=[craft])
        lines = ['{fractured}' + roll(mods[0]['effect'])] + [roll(m['effect']) for m in mods[1:]] + ['{crafted}' + roll(craft['effect'])]
        out = self.derive(text('rare', 'Emerald', 80, lines))
        self.assertEqual(len(out['routes']), 1)
        steps = out['routes'][0]['steps']
        orb, emotion = (next(i for i, s in enumerate(steps) if s.startswith(k)) for k in ('Use a Fracturing Orb', 'Use ' + craft['name']))
        self.assertLess(orb, emotion)
        self.assertIn('3 lines can be removed and 1 of them is disposable', steps[emotion])
        self.assertIn('One disposable line also counts: one prefix,', steps[0])
        self.assertEqual(out['routes'][0]['materials']['Fracturing Orb'], 1)
        alone = self.derive(text('rare', 'Emerald', 80, lines[:3]))
        self.assertEqual(alone['routes'], [])
        self.assertTrue(any('four fracturable lines' in w for w in alone['warnings']))
        whole = self.jewel()
        full = self.derive(text('rare', 'Emerald', 80, ['{fractured}' + roll(whole[0]['effect'])] + [roll(m['effect']) for m in whole[1:]]))
        self.assertEqual(list(full['routes'][0]['materials'])[-1], 'Fracturing Orb')

    def test_a_desecrated_line_goes_on_last_into_an_open_slot(self):
        mods = self.jewel(2, 1)
        own = next(r for r in self.rows('Emerald', 'desecrated', 'S') if '[' not in r['effect'])
        base_row = self.pick('Emerald', 'S', 1, avoid=mods)[0]
        for row, note in ((own, False), (base_row, True)):
            out = self.derive(text('rare', 'Emerald', 80, [roll(m['effect']) for m in mods] + ['{desecrated}' + roll(row['effect'])]))
            route = out['routes'][0]
            self.assertEqual(route['grade'], 'Held · unpinned rule text')
            self.assertEqual(route['materials'], {'Orb of Transmutation': 1, 'Orb of Augmentation': 1, 'Regal Orb': 1, 'Preserved Cranium': 1})
            last = route['steps'][-1]
            self.assertIn('The jewel is not full, so nothing is removed', last)
            self.assertIn('Omen of Dextral Necromancy', last)
            self.assertEqual('may include base modifiers' in last, note)
        two = self.derive(text('rare', 'Emerald', 80, [roll(mods[0]['effect']), roll(mods[1]['effect']),
                                                      '{desecrated}' + roll(own['effect']), '{desecrated}' + roll(base_row['effect'])]))
        self.assertEqual(two['routes'], [])
        self.assertTrue(any('Two desecrated lines' in w for w in two['warnings']))

    def test_an_unknown_tag_or_wording_is_reported_per_line(self):
        mods = self.jewel(1, 1)
        out = self.derive(text('rare', 'Emerald', 80, [roll(mods[0]['effect']), '{mutated}' + roll(mods[1]['effect']), '12% increased Sorcery']))
        self.assertEqual(out['routes'], [])
        notes = ' '.join(out['warnings'])
        self.assertIn('the source tag does not fit a pool', notes)
        self.assertIn('"12% increased Sorcery" · no row of this class has this wording', notes)

    # ---------------------------------------------------------------- end states

    def test_a_corrupted_jewel_ends_with_one_vaal_orb_and_its_pool_implicit(self):
        mods = self.jewel()
        enchant = next(r for r in self.rows('Emerald', 'corrupted') if RANGE.search(r['effect']))
        lines = [roll(m['effect']) for m in mods]
        out = self.derive(text('rare', 'Emerald', 80, lines, implicits=['{enchant}' + roll(enchant['effect'])], extra=['Corrupted']))
        route = out['routes'][0]
        self.assertEqual(route['grade'], 'Experiment · irreversible')
        self.assertEqual(route['materials']['Vaal Orb'], 1)
        self.assertIn(enchant['name'], route['steps'][-1])
        self.assertIn('and the corrupted state', out['summary'])
        self.assertTrue(route['result'].startswith(WHOLE))
        odd = self.derive(text('rare', 'Emerald', 80, lines, implicits=['{enchant}+3 to Level of all Skills'], extra=['Corrupted']))
        self.assertEqual([r['grade'] for r in odd['routes']], ['Partial · not a recipe'])
        self.assertIn('Partial', odd['summary'])
        clean = self.derive(text('rare', 'Emerald', 80, lines, implicits=['{enchant}' + roll(enchant['effect'])]))
        self.assertTrue(any('not marked Corrupted' in w for w in clean['warnings']))

    def test_flask_quality_and_corruption(self):
        p, s = self.pick('Life_Flasks', 'P', 1)[0], self.pick('Life_Flasks', 'S', 1)[0]
        base = self.bases['Life_Flasks']['name']
        lines = [roll(p['effect']), roll(s['effect'])]
        body = text('magic', base, 90, lines, extra=['Corrupted'])
        fine = self.derive(body.replace('Implicits:', 'Quality: 12\nImplicits:'))
        self.assertEqual({r['grade'] for r in fine['routes']}, {'Experiment · irreversible'})
        steps = fine['routes'][0]['steps']
        self.assertIn('Quality 12%', steps[-2])
        self.assertIn('Last, use a Vaal Orb', steps[-1])
        self.assertIn('no corruption pool for Life Flasks', steps[-1])
        over = self.derive(body.replace('Implicits:', f'Quality: {U.QUALITY_CAP + 2}\nImplicits:'))
        self.assertEqual({r['grade'] for r in over['routes']}, {'Experiment · irreversible'})
        self.assertTrue(all('final quality 22%' in r['steps'][-1] for r in over['routes']))
        outside=self.derive(body.replace('Implicits:', 'Quality: 24\nImplicits:'))
        self.assertEqual({r['grade'] for r in outside['routes']},{'Partial · not a recipe'})
        plain = self.derive(text('magic', base, 90, lines))
        self.assertEqual({r['grade'] for r in plain['routes']}, {'Research candidate'})
        self.assertNotIn('Vaal Orb', json.dumps(plain))
        self.assertIn('same modifier table is used by', plain['routes'][0]['start'])

    def test_a_charm_with_a_foreign_implicit_is_flagged(self):
        row = self.pick('Charms', 'P', 1)[0]
        out = self.derive(text('magic', self.bases['Charms']['name'], 90, [roll(row['effect'])], implicits=['Used when you sneeze']))
        self.assertTrue(any('implicit lines do not equal the base record' in w for w in out['warnings']))
        self.assertIn('only this base rebuilds the item', out['routes'][0]['start'])

    def test_unique_unidentified_and_levelless_items_are_partial(self):
        base = self.bases['Emerald']['name']
        for raw, word in ((text('unique', base, 80, ['Anything at all']), 'unique item'),
                          (text('rare', base, 80, [], extra=['Unidentified']), 'unidentified'),
                          (f'Rarity: RARE\nTest Knot\n{base}\nImplicits: 0\n10% increased Cold Damage', 'Item Level'),
                          (text('normal', base, 80, ['10% increased Cold Damage']), 'normal item cannot carry')):
            out = self.derive(raw)
            self.assertEqual(out['routes'], [], raw)
            self.assertIn('Partial result, no recipe', out['summary'])
            self.assertIn(word, out['summary'])

    def test_game_tooltip_blocks(self):
        p, s = self.pick('Mana_Flasks', 'P', 1)[0], self.pick('Mana_Flasks', 'S', 1)[0]
        base = self.bases['Mana_Flasks']['name']
        raw = '\r\n'.join(['Item Class: Mana Flasks', 'Rarity: Magic', f"{p['name']} {base} {s['name']}", '--------',
                           'Recovers 100 Mana over 3 Seconds', 'Consumes 10 of 75 Charges on use', '--------', 'Requires: Level 60',
                           '--------', 'Item Level: 84', '--------', roll(p['effect']), roll(s['effect']), '--------',
                           'Right click to drink. Can only hold charges while in belt.', '--------', 'Corrupted'])
        out = self.derive(raw)
        self.assertEqual(sum(w.startswith('Read:') for w in out['warnings']), 2)
        self.assertTrue(any('read as tooltip text' in w for w in out['warnings']))
        self.assertEqual({r['grade'] for r in out['routes']}, {'Experiment · irreversible'})
        charm = self.bases['Charms']
        row = self.pick('Charms', 'S', 1)[0]
        raw = '\n'.join(['Item Class: Charms', 'Rarity: Magic', f"{charm['name']} {row['name']}", '--------', 'Lasts 3 Seconds',
                         '--------', 'Item Level: 84', '--------', charm['implicit'] + ' (implicit)', '--------', roll(row['effect']),
                         '--------', 'Used automatically when condition is met.'])
        out = self.derive(raw)
        self.assertEqual([r['grade'] for r in out['routes']], ['Research candidate'])
        self.assertFalse(any('do not equal the base record' in w for w in out['warnings']))

    # ---------------------------------------------------------------- grounding

    def test_floor_currency_is_offered_only_when_a_wanted_tier_survives_it(self):
        rows = self.rows('Charms', side='S')
        low = min(rows, key=lambda r: r['level'])
        top = max((r for r in rows if r['family'] == low['family'] and RANGE.sub('#', r['effect']) == RANGE.sub('#', low['effect'])),
                  key=lambda r: r['level'])
        base, native = self.bases['Charms']['name'], self.implicit('Charms')
        below = self.derive(text('magic', base, 30, [roll(low['effect'])], implicits=native))
        self.assertNotIn('Minimum Modifier Level', json.dumps(below))
        above = self.derive(text('magic', base, 90, [roll(top['effect'])], implicits=native))['routes'][0]
        for grade, floor in U.FLOORS:
            self.assertEqual(f'{grade} Orb of Transmutation (Minimum Modifier Level {floor})' in above['steps'][0], top['level'] >= floor)
        self.assertEqual(above['materials'], {'Orb of Transmutation': 1})

    def test_missing_or_stale_rule_text_holds_every_route(self):
        p, s = self.pick('Life_Flasks', 'P', 1)[0], self.pick('Life_Flasks', 'S', 1)[0]
        raw = text('magic', self.bases['Life_Flasks']['name'], 90, [roll(p['effect']), roll(s['effect'])])
        self.assertIn('(pinned text)', self.derive(raw)['routes'][0]['steps'][0])
        with mock.patch.object(U, '_pinned', return_value=None):
            out = self.derive(raw)
        self.assertEqual({r['grade'] for r in out['routes']}, {'Held · unpinned rule text'})
        self.assertTrue(any('No pinned tooltip text' in w for w in out['warnings']))
        with mock.patch.object(U, 'PATCH', '0.0.0'):
            out = self.derive(raw)
        self.assertEqual({r['grade'] for r in out['routes']}, {'Held · unpinned rule text'})
        self.assertTrue(any('Hold every route' in w for w in out['warnings']))

    def test_quoted_rules_name_their_material_page(self):
        text_of = self.db.execute("SELECT description FROM league_materials WHERE name='Orb of Augmentation'").fetchone()
        self.assertIsNotNone(text_of, 'the snapshot pins the Augmentation tooltip')
        self.assertEqual(U._pinned(self.db, 'Orb of Augmentation'), text_of[0])
        self.assertIsNone(U._pinned(self.db, 'Vaal Orb'), 'if the snapshot pins it, quote the pinned text instead of RULES')

    # ---------------------------------------------------------------- private sample, never copied here

    @unittest.skipUnless(os.path.isdir(SAMPLE), 'private SSF exports are not on this machine')
    def test_private_ssf_exports(self):
        seen = partial_magic = 0
        for path in sorted(p for p in os.listdir(SAMPLE) if re.fullmatch(r'\d+\.json', p)):
            with open(os.path.join(SAMPLE, path), encoding='utf-8-sig') as handle:
                code = json.load(handle)['code']
            tree = ET.fromstring(zlib.decompress(base64.urlsafe_b64decode(code + '===')))
            for node in tree.find('Items').findall('Item'):
                raw = (node.text or '').strip()
                where = f"{path} item {node.attrib.get('id')}"
                item = U.read(self.db, raw)
                out = U.derive(self.db, raw)
                self.assertEqual(out is None, item is None, where)
                if out is None:
                    continue
                seen += 1
                self.check(out)
                clean = not item['flags'] and all(not r['tags'] for r in item['explicit'])
                over = any('beyond capacity' in w for w in out['warnings'])
                if clean and item['rarity'] in ('magic', 'rare'):
                    # No modifiable item in the sample exceeds the assumed capacity. A failure here questions the assumption.
                    self.assertFalse(over, where)
                if clean and item['rarity'] == 'magic' and item['slot']:
                    partial_magic += 'Partial' in out['summary']
                    self.assertTrue(all(r['result'].startswith(WHOLE) for r in out['routes']), where)
        self.assertGreater(seen, 0)
        self.assertEqual(partial_magic, 0, 'every untagged magic flask, charm and jewel in the sample reads completely')



class Ledger(unittest.TestCase):
    """with_odds ledger. Synthetic weights below test the arithmetic only. They are not game data."""
    @classmethod
    def setUpClass(cls):
        cls.db = connect()
        cls.addClassCleanup(cls.db.close)
        cls.slot = 'Life_Flasks'
        cls.base = next(dict(r) for r in cls.db.execute("SELECT * FROM base_records WHERE category='Flask' ORDER BY name")
                        if U.equipment_slot(r) == cls.slot and 'hidden' not in json.loads(r['tags'] or '[]'))
        rows = [dict(r) for r in cls.db.execute("SELECT * FROM game_data WHERE pool='normal' AND slot=? AND level<=60 "
                                                'ORDER BY level DESC,name', (cls.slot,))]
        cls.pair = [next(r for r in rows if r['side'] == s) for s in 'PS']
        cls.text = text('magic', cls.base['name'], 60, [roll(r['effect']) for r in cls.pair])

    def check(self, route):
        led = route['ledger']
        spent = {}
        for e in led['steps']:
            self.assertTrue(0 <= e['step'] < len(route['steps']))
            for k in ('chance', 'cumulative'):
                self.assertTrue(0 <= e[k]['lo'] <= e[k]['hi'] <= 1, e)
            self.assertTrue(e['basis'])
            self.assertIn('given_side', e)
            for m, n in e['materials'].items():
                spent[m] = spent.get(m, 0) + n
        self.assertEqual(spent, route['materials'])
        if led['finish'] and led['steps']:
            self.assertEqual(led['finish'], led['steps'][-1]['cumulative'])
        return led

    def test_default_has_no_ledger(self):
        out = U.derive(self.db, self.text)
        self.assertTrue(out['routes'])
        for r in out['routes']:
            self.assertEqual(set(r), KEYS)

    def test_pinned_snapshot_states_no_rate_it_cannot_support(self):
        out = U.derive(self.db, self.text, with_odds=True)
        self.assertEqual(len(out['routes']), 2)
        for r in out['routes']:
            led = self.check(r)
            self.assertEqual(set(r) - KEYS - {'magic_pair'}, {'ledger'})
            from utility_odds import load_pool
            if not any(w[5] for w in load_pool(self.db, self.slot, 60)):
                self.assertEqual(led['finish'], dict(lo=0, hi=1))
                self.assertIsNone(led['costs'])
                self.assertIn('no usable ordinary weight', led['notes'][0])

    def test_arithmetic_with_synthetic_weights(self):
        import utility_odds
        real = utility_odds.load_pool

        def fake(c, slot, level):   # prefix rows weigh 1 each except the target (3). Suffix rows weigh 1 each.
            return [r[:5] + (3 if r[3] == self.pair[0]['name'] and r[2] == self.pair[0]['level'] else 1,) for r in real(c, slot, level)]
        with mock.patch.object(utility_odds, 'load_pool', fake):
            out = U.derive(self.db, self.text, with_odds=True)
            pool = [r for r in fake(self.db, self.slot, 60)]
        hit = lambda m, r: r[:2] == (m['side'], m['family']) and r[2] >= m['level'] and any(
            (t['level'], t['name'], t['effect']) == r[2:5] for t in U._tiers(U._table(self.db, self.slot), dict(
                m, words=tuple(U.parse_effect(m['effect'])[0].split()))))
        part = []
        for m in self.pair:
            side = [r for r in pool if r[0] == m['side']]
            part.append(sum(r[5] for r in side if hit(m, r)) / sum(r[5] for r in side))
        a, b = part
        full, aug = out['routes']
        led = self.check(full)
        self.assertAlmostEqual(led['steps'][0]['chance']['lo'], min(a, b))
        self.assertAlmostEqual(led['steps'][0]['chance']['hi'], max(a, b))
        self.assertAlmostEqual(led['finish']['lo'], a * b)       # either order: the side split cancels
        self.assertAlmostEqual(led['finish']['hi'], a * b)
        cost = led['costs']['expected']
        self.assertAlmostEqual(cost['Orb of Transmutation']['lo'], 1 / (a * b))
        self.assertAlmostEqual(cost['Orb of Transmutation']['hi'], 1 / (a * b))
        self.assertAlmostEqual(cost['Orb of Augmentation']['lo'], 1 / max(a, b))
        self.assertAlmostEqual(cost['Orb of Augmentation']['hi'], 1 / min(a, b))
        led = self.check(aug)
        self.assertAlmostEqual(led['finish']['lo'], min(a, b))
        self.assertAlmostEqual(led['finish']['hi'], max(a, b))

    def test_rare_jewel_and_corruption_steps_stay_unknown(self):
        vaal = U.derive(self.db, self.text + '\nCorrupted', with_odds=True)
        for r in vaal['routes']:
            led = self.check(r)
            self.assertEqual(led['steps'][-1]['chance'], dict(lo=0, hi=1))
            self.assertEqual(led['finish']['lo'], 0)
            self.assertIsNone(led['costs'])
        rows = [dict(r) for r in self.db.execute("SELECT * FROM game_data WHERE pool='normal' AND slot='Ruby' AND level<=60 ORDER BY level DESC,name")]
        base = next(dict(r) for r in self.db.execute("SELECT * FROM base_records WHERE category='Jewel' ORDER BY name") if U.equipment_slot(r) == 'Ruby')
        picks, fams = [], set()
        for r in rows:
            if r['family'] not in fams and sum(p['side'] == r['side'] for p in picks) < 1:
                picks.append(r)
                fams.add(r['family'])
        out = U.derive(self.db, text('rare', base['name'], 60, [roll(r['effect']) for r in picks]), with_odds=True)
        for r in out['routes']:
            led = self.check(r)
            self.assertTrue(all(e['chance'] == dict(lo=0, hi=1) for e in led['steps'][1:]))
            self.assertIsNone(led['costs'])

if __name__ == '__main__':
    unittest.main()
