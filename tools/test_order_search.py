"""Snapshot checks and synthetic edge cases for order_search. No game behaviour is asserted by the
synthetic fixtures. Snapshot checks assert what the model derives from held rules, nothing more."""
import json, unittest
from order_search import (Snapshot, Tier, Line, Base, Evidence, Target, OrderSearch, AUGMENT, REGAL, essence, rare_essence,
                          magic_start, observed_rare, apply, search, demo, logic_moves, target_from_material, ItemState, Mod)

GA, GH, PI, HY = 'Greater Essence of Abrasion', 'Greater Essence of Haste', 'Perfect Essence of Ice', 'Essence of Hysteria'
PB = 'Perfect Essence of Battle'
DEX, SIN = 'dextral', 'sinistral'
SEEN = 'test fixture, not an observation'


def floats(x):
    if isinstance(x, float):
        return True
    if isinstance(x, dict):
        return any(floats(v) for v in x.values())
    return isinstance(x, (list, tuple)) and any(floats(v) for v in x)


class SnapshotCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Snapshot.load()

    def run_order(self, start, actions, targets, **kw):
        return OrderSearch(self.s, targets, **kw).replay(start, actions)

    def bow(self, lines, ilvl=77, base='Warmonger Bow'):
        return observed_rare(self.s, base, ilvl, lines, evidence=SEEN)

    def clean(self):
        return self.bow([('LocalPhysicalDamagePercent', 75, 'keep'), ('PhysicalDamage', 60, 'keep'), ('LifeGainedFromEnemyDeath', 77, 'disposable')])

    def quiver(self, extra=()):
        return observed_rare(self.s, 'Primed Quiver', 65, [('IncreasedAccuracy', 58, 'disposable'), ('IncreaseSocketedGemLevel', 5, 'keep'),
                                                           ('IncreasedAttackSpeed', 60, 'keep'), *extra], evidence=SEEN)

    def ice(self):
        return [target_from_material(self.s, 'Bows', PI)]


class TestSnapshot(SnapshotCase):
    def test_scope_and_evidence_are_exact(self):
        self.assertEqual(self.s.patch, '1.0.0b')
        self.assertEqual(len(self.s.tiers), 241)
        self.assertEqual({k for k in self.s.evidence if k[0] == 'essence'},
                         {('essence', 'Bows', n) for n in (GA, GH, 'Greater Essence of Ice')})
        self.assertEqual({k for k in self.s.evidence if k[0] == 'rare_essence'},
                         {('rare_essence', 'Bows', PI, DEX), ('rare_essence', 'Quivers', HY, SIN), ('rare_essence', 'Quivers', HY, DEX)})
        self.assertEqual(self.s.evidence[('augment',)].grade, 'snapshot_text')
        self.assertEqual(self.s.evidence[('regal',)].grade, 'snapshot_text')
        self.assertEqual(self.s.evidence[('rare_essence', 'Bows', PI, DEX)].grade, 'register')
        self.assertEqual(self.s.rule('crafted')['release'], 'held')

    def test_start_validation(self):
        bad = [('Ironwood Shortbow', 70, [('LocalPhysicalDamagePercent', 75)]),  # tier above item level
               ('Ironwood Shortbow', 70, [('LocalPhysicalDamagePercent', 60), ('PhysicalDamage', 60)]),  # two prefixes on magic
               ('Runeforged Shortbow', 70, [('LocalPhysicalDamagePercent', 60)]),  # two records share the name
               ('Heartwood Shortbow', 70, [('LocalPhysicalDamagePercent', 60)]),  # not an ordinary base
               ('Warmonger Bow', 70, [('LocalPhysicalDamagePercent', 60)]),  # below drop level
               ('Ironwood Shortbow', True, [('LocalPhysicalDamagePercent', 1)]),
               ('Ironwood Shortbow', 70, [('NoSuchFamily', 1)]),
               ('Ironwood Shortbow', 70, [])]
        for case in bad:
            with self.assertRaises(ValueError, msg=case):
                magic_start(self.s, *case)
        ok = magic_start(self.s, 'Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBow2Endgame', 70, [('LocalPhysicalDamagePercent', 60)])
        self.assertEqual((ok.count('P'), ok.count('S'), ok.free('P'), ok.free('S')), (1, 0, 0, 1))
        self.assertTrue(ok.mods[0].keep)

    def test_observed_rare_is_constrained(self):
        lines = [('LocalPhysicalDamagePercent', 75, 'keep'), ('LifeGainedFromEnemyDeath', 77, 'disposable')]
        for kw in ({'evidence': ''}, {'evidence': '  '}):
            with self.assertRaises(ValueError):
                observed_rare(self.s, 'Warmonger Bow', 77, lines, **kw)
        with self.assertRaises(ValueError):  # role is mandatory on a rare
            self.bow([('LocalPhysicalDamagePercent', 75)])
        with self.assertRaises(ValueError):  # four prefixes
            self.bow([(f, lv, 'keep') for f, lv in (('LocalPhysicalDamagePercent', 75), ('PhysicalDamage', 60), ('ColdDamage', 60), ('FireDamage', 60))])
        with self.assertRaises(ValueError):  # crafted-only family is not an ordinary tier
            self.bow([('MartialWeaponGainedDamage', 72, 'keep')])
        out = search(self.s, self.clean(), self.ice())
        self.assertEqual(out['start']['origin'], 'observed_rare')
        self.assertTrue(any('not modelled' in c for c in out['caveats']))

    def test_augment_can_occupy_the_essence_family(self):
        flat = magic_start(self.s, 'Ironwood Shortbow', 70, [('PhysicalDamage', 60)])
        t = [Target('IncreasedAttackSpeed', 30)]
        self.assertEqual(self.run_order(flat, [essence(GH)], t)['status'], 'DETERMINATE_COMPLETE')
        late = self.run_order(flat, [AUGMENT, essence(GH)], t)
        self.assertEqual(late['status'], 'PROJECTION')
        miss = [c for c in late['leaf_classes'] if c['result'] != 'COMPLETE']
        self.assertEqual([(c['result'], c['reason']['kind'], c['reason']['rule'], c['count']) for c in miss], [('REFUSED', 'ILLEGAL', 'family', 1)])
        self.assertIn('IncreasedAttackSpeed[1,11,22]', miss[0]['examples'][0])
        early = [c for c in late['leaf_classes'] if c['result'] == 'COMPLETE' and c['at_step'] == 1]
        self.assertEqual(early[0]['examples'], ['adds S IncreasedAttackSpeed[30,37] random'])

    def test_same_click_harmless_on_the_other_side(self):
        pct = magic_start(self.s, 'Ironwood Shortbow', 70, [('LocalPhysicalDamagePercent', 60)])
        t = [Target('PhysicalDamage', 60)]
        self.assertEqual(self.run_order(pct, [essence(GA)], t)['status'], 'DETERMINATE_COMPLETE')
        self.assertEqual(self.run_order(pct, [AUGMENT, essence(GA)], t)['status'], 'COMPLETE_ALL_BRANCHES')
        out = search(self.s, pct, t)
        self.assertEqual([(r['action'], r['status']) for r in out['routes'][:3]],
                         [(GA, 'DETERMINATE_COMPLETE'), ('Orb of Augmentation', 'COMPLETE_ALL_BRANCHES'), ('Regal Orb', 'PROJECTION')])
        end = out['routes'][0]['outcome_classes'][0]['next']['state']
        self.assertEqual((end['rarity'], end['occupancy'], end['crafted_lines']), ('rare', {'P': [2, 3], 'S': [0, 3]}, 1))

    def test_crafted_cap_is_conservative_and_named(self):
        magic = magic_start(self.s, 'Warmonger Bow', 77, [('LocalPhysicalDamagePercent', 75), ('LifeGainedFromEnemyDeath', 77, 'disposable')])
        both = [Target('PhysicalDamage', 60)] + self.ice()
        chain = self.run_order(magic, [essence(GA), rare_essence(PI, DEX)], both)
        self.assertEqual(chain['status'], 'HELD_BLOCKED')
        self.assertEqual(chain['leaf_classes'][0]['reason']['kind'], 'CONSERVATIVE_BLOCK')
        self.assertEqual(chain['leaf_classes'][0]['reason']['rule'], 'crafted')
        self.assertEqual(self.run_order(self.clean(), [rare_essence(PI, DEX)], both)['status'], 'DETERMINATE_COMPLETE')
        out = search(self.s, magic, both)
        self.assertEqual(out['status'], 'PROJECTION')
        self.assertEqual(out['routes'][0]['action'], 'Regal Orb')
        self.assertEqual([c['members'] for c in out['routes'][0]['outcome_classes'] if c['status'] != 'INCOMPLETE'], [['adds P PhysicalDamage[60,65,75] random']])
        self.assertEqual({r['action']: r['status'] for r in out['routes']}[GA], 'NO_PROGRESS')
        self.assertTrue(any(q['kind'] == 'CONSERVATIVE_BLOCK' and q['rule'] == 'crafted' for q in out['open_questions']))

    def test_regal_keeps_the_guaranteed_line_open(self):
        magic = magic_start(self.s, 'Warmonger Bow', 77, [('LocalPhysicalDamagePercent', 75), ('LifeGainedFromEnemyDeath', 77, 'disposable')])
        out = search(self.s, magic, self.ice())
        self.assertEqual(out['status'], 'COMPLETE_ALL_BRANCHES')
        self.assertEqual(out['routes'][0]['materials_worst_branch'], {'Regal Orb': 1, PI: 1, 'Omen of Dextral Crystallisation': 1})
        self.assertEqual(sum(c['count'] for c in out['routes'][0]['outcome_classes']), 22)
        keeper = magic_start(self.s, 'Warmonger Bow', 77, [('LocalPhysicalDamagePercent', 75), ('LifeGainedFromEnemyDeath', 77)])
        out = search(self.s, keeper, self.ice())  # the suffix is now a keeper
        self.assertEqual(out['status'], 'NO_ROUTE_IN_SCOPE')
        self.assertFalse(out['positive'])

    def test_isolation_and_forbidden_loss(self):
        dex = [rare_essence(PI, DEX)]
        self.assertEqual(self.run_order(self.clean(), dex, self.ice())['status'], 'DETERMINATE_COMPLETE')
        two = self.bow([('LocalPhysicalDamagePercent', 75, 'keep'), ('PhysicalDamage', 60, 'keep'),
                        ('LifeGainedFromEnemyDeath', 77, 'disposable'), ('IncreasedAttackSpeed', 37, 'keep')])
        r = self.run_order(two, dex, self.ice())
        self.assertEqual(r['status'], 'FORBIDDEN_LOSS')
        self.assertEqual(sorted(c['result'] for c in r['leaf_classes']), ['COMPLETE', 'FORBIDDEN_LOSS'])  # one good branch never hides the loss
        out = search(self.s, two, self.ice())
        self.assertEqual(out['status'], 'NO_ROUTE_IN_SCOPE')
        self.assertIn('1 of 2', {r['action']: r for r in out['routes']}['Omen of Dextral Crystallisation + ' + PI]['reason']['detail'])
        sole = self.bow([('LocalPhysicalDamagePercent', 75, 'keep'), ('PhysicalDamage', 60, 'keep'), ('IncreasedAttackSpeed', 37, 'keep')])
        out = search(self.s, sole, self.ice())
        self.assertIn('every', {r['action']: r for r in out['routes']}['Omen of Dextral Crystallisation + ' + PI]['reason']['detail'])

    def test_capacity_ilvl_and_empty_side(self):
        dex = [rare_essence(PI, DEX)]
        full = self.bow([('LocalPhysicalDamagePercent', 75, 'keep'), ('PhysicalDamage', 60, 'keep'), ('ColdDamage', 75, 'keep'),
                         ('LifeGainedFromEnemyDeath', 77, 'disposable')])
        r = self.run_order(full, dex, self.ice())
        self.assertEqual((r['status'], r['leaf_classes'][0]['reason']['rule']), ('FAILS', 'capacity'))
        mixed = apply(self.s, full, rare_essence(PI)).refusal  # no omen: room depends on the removed side
        self.assertEqual((mixed.kind, mixed.rule), ('MISSING_EVIDENCE', 'capacity'))
        low = self.bow([('LocalPhysicalDamagePercent', 60, 'keep'), ('PhysicalDamage', 60, 'keep'), ('LifeGainedFromEnemyDeath', 66, 'disposable')],
                       70, 'Ironwood Shortbow')
        r = self.run_order(low, dex, self.ice())
        self.assertEqual((r['status'], r['leaf_classes'][0]['reason']['rule']), ('UNKNOWN', 'ilvl'))
        self.assertEqual(search(self.s, low, self.ice())['status'], 'UNRESOLVED')  # unknown is not impossible
        bare = self.bow([('LocalPhysicalDamagePercent', 75, 'keep'), ('PhysicalDamage', 60, 'keep')])
        no = apply(self.s, bare, dex[0]).refusal
        self.assertEqual((no.kind, no.rule), ('MISSING_EVIDENCE', 'remove-side'))

    def test_quiver_direction_and_class_pool(self):
        t = [Target('DamageWithWeaponTypeSkill', 60)]
        q = self.quiver()
        good = self.run_order(q, [rare_essence(HY, SIN)], t)
        self.assertEqual(good['status'], 'DETERMINATE_COMPLETE')
        self.assertEqual(good['leaf_classes'][0]['example_state']['occupancy'], {'P': [1, 3], 'S': [2, 3]})
        self.assertEqual(self.run_order(q, [rare_essence(HY, DEX)], t)['status'], 'FORBIDDEN_LOSS')
        self.assertEqual(self.run_order(q, [rare_essence(HY)], t)['status'], 'FORBIDDEN_LOSS')
        second = self.quiver([('ColdDamage', 65, 'keep')])
        self.assertEqual(self.run_order(second, [rare_essence(HY, SIN)], t)['status'], 'FORBIDDEN_LOSS')
        magic = magic_start(self.s, 'Primed Quiver', 65, [('IncreaseSocketedGemLevel', 5)])
        no = apply(self.s, magic, essence(GA)).refusal  # bow essence coverage does not transfer
        self.assertEqual((no.kind, no.rule), ('ILLEGAL', 'class-pool'))
        self.assertEqual(search(self.s, q, t)['routes'][0]['action'], 'Omen of Sinistral Crystallisation + ' + HY)

    def test_family_conflict_depends_on_what_survives(self):
        own = observed_rare(self.s, 'Primed Quiver', 65, [('DamageWithWeaponTypeSkill', 46, 'disposable'), ('IncreaseSocketedGemLevel', 5, 'keep'),
                                                          ('Dexterity', 55, 'disposable')], evidence=SEEN)
        swap = apply(self.s, own, rare_essence(HY, SIN)).refusal  # the removed line holds the incoming family
        self.assertEqual((swap.kind, swap.rule), ('MISSING_EVIDENCE', 'family'))
        stays = apply(self.s, own, rare_essence(HY, DEX)).refusal  # the weak line survives
        self.assertEqual((stays.kind, stays.rule), ('ILLEGAL', 'family'))
        magic = magic_start(self.s, 'Ironwood Shortbow', 70, [('PhysicalDamage', 60), ('IncreasedAttackSpeed', 1)])
        self.assertEqual(apply(self.s, magic, essence(GH)).refusal.rule, 'family')

    def test_unsupported_is_never_positive(self):
        bow = self.bow([('LocalPhysicalDamagePercent', 75, 'keep'), ('PhysicalDamage', 60, 'keep'), ('LifeGainedFromEnemyDeath', 77, 'disposable')])
        t = [target_from_material(self.s, 'Bows', PB)]
        r = self.run_order(bow, [rare_essence(PB, DEX)], t)
        self.assertEqual((r['status'], r['structural_status'], r['positive']), ('UNSUPPORTED', 'DETERMINATE_COMPLETE', False))
        out = search(self.s, bow, t)
        self.assertEqual((out['status'], out['positive']), ('UNRESOLVED', False))
        lead = [x for x in out['routes'] if x['status'] == 'UNSUPPORTED']
        self.assertEqual((lead[0]['would_be'], lead[0]['evidence']['grade']), ('DETERMINATE_COMPLETE', 'pool_row'))
        name = 'Omen of Dextral Crystallisation + ' + PB
        out = search(self.s, bow, t, extra_evidence={name: 'trial row 1'})
        self.assertEqual((out['status'], out['routes'][0]['evidence']['grade']), ('DETERMINATE_COMPLETE', 'caller_supplied'))
        strict = search(self.s, self.clean(), self.ice(), accept=('snapshot_text',))
        self.assertFalse(strict['positive'])
        wrong_class = search(self.s, self.clean(), self.ice())['routes']
        self.assertNotIn('Omen of Sinistral Crystallisation + ' + PI, [x['action'] for x in wrong_class if x['positive']])

    def test_exact_line_targets(self):
        other = 'Perfect Essence of Abrasion'
        name = 'Omen of Dextral Crystallisation + ' + other
        r = OrderSearch(self.s, self.ice(), extra_evidence={name: 'fixture'}).replay(self.clean(), [rare_essence(other, DEX)])
        self.assertEqual(r['status'], 'FAILS')  # same family, different line
        loose = OrderSearch(self.s, [Target('MartialWeaponGainedDamage')], extra_evidence={name: 'fixture'}).replay(self.clean(), [rare_essence(other, DEX)])
        self.assertEqual(loose['status'], 'DETERMINATE_COMPLETE')
        with self.assertRaises(ValueError):
            OrderSearch(self.s, [Target('PhysicalDamage', 0, 'No Such Essence')])

    def test_scope_guards(self):
        cursed = observed_rare(self.s, 'Warmonger Bow', 77, [('LocalPhysicalDamagePercent', 75, 'keep'), ('LifeGainedFromEnemyDeath', 77, 'disposable')],
                               evidence=SEEN, corrupted=True)
        self.assertEqual(apply(self.s, cursed, rare_essence(PI, DEX)).refusal.kind, 'OUT_OF_SCOPE')
        self.assertEqual(search(self.s, cursed, self.ice())['status'], 'UNRESOLVED')
        magic = magic_start(self.s, 'Ironwood Shortbow', 70, [('PhysicalDamage', 60)])
        many = apply(self.s, magic, essence('Greater Essence of the Infinite')).refusal
        self.assertEqual((many.kind, many.rule), ('MISSING_EVIDENCE', 'ambiguous-line'))
        self.assertEqual(apply(self.s, magic, rare_essence(PI, DEX)).refusal.rule, 'rarity')
        self.assertEqual(apply(self.s, self.clean(), essence(GA)).refusal.rule, 'rarity')
        self.assertEqual(apply(self.s, self.clean(), REGAL).refusal.rule, 'rarity')
        with self.assertRaises(ValueError):
            OrderSearch(self.s, self.ice()).result(ItemState('0.9', 'Bows', 'x', 'x', 70, 'magic', magic.mods))
        for bad in ({'max_steps': 99}, {'stock': {'Regal Orb': -1}}):
            with self.assertRaises(ValueError):
                OrderSearch(self.s, self.ice(), **bad)
        with self.assertRaises(ValueError):
            OrderSearch(self.s, [])

    def test_output_is_machine_readable_and_carries_no_rates(self):
        d = demo(self.s)
        text = json.dumps(d, ensure_ascii=False)
        self.assertEqual(json.loads(text)['schema'], 'order_search/1')
        self.assertFalse(floats(d))
        self.assertEqual(len(d['pairs']), 8)
        self.assertTrue(all(p['differs'] and p['release'] == 'held' for p in d['pairs']))
        again = json.dumps(demo(self.s), ensure_ascii=False)
        self.assertEqual(text, again)  # deterministic
        out = d['search_example']
        self.assertEqual(out['release'], 'held')
        self.assertTrue(all(r.get('counts_are_not_odds', True) for r in out['routes']))
        self.assertEqual(out['routes'][0]['shortfall'], {'Omen of Dextral Crystallisation': 1, PI: 1})

    def test_logic_bridge(self):
        from logic import Move
        magic = magic_start(self.s, 'Ironwood Shortbow', 70, [('LocalPhysicalDamagePercent', 60)])
        out = logic_moves(self.s, magic, [AUGMENT, essence(GA)], [Target('PhysicalDamage', 60)])
        moves = [Move(**m) for m in out['moves']]
        self.assertEqual(out['resources'], [GA, 'Orb of Augmentation'])
        self.assertEqual(moves[0].cost, (0, 1))
        self.assertTrue(all(m.exhaustive is False and m.patch == '1.0.0b' for m in moves))
        self.assertEqual(len(moves), 1 + len(moves[0].after))


def fixture(evidence=None):
    """Invented families and materials. Tests the mechanics only."""
    tiers = [Tier('Bows', 'P', 'A', 10), Tier('Bows', 'P', 'A', 50), Tier('Bows', 'P', 'B', 10), Tier('Bows', 'P', 'D', 10),
             Tier('Bows', 'S', 'X', 10), Tier('Bows', 'S', 'X', 40), Tier('Bows', 'S', 'Y', 10), Tier('Bows', 'S', 'Z', 10)]
    lines = [Line('Bows', 'Ess A', 'P', 'A', 30), Line('Bows', 'Ess A2', 'P', 'A', 30), Line('Bows', 'Ess X', 'S', 'X', 20),
             Line('Bows', 'Perf C', 'P', 'C', 60, pool='perfect_essence'), Line('Bows', 'Perf X', 'S', 'X', 60, pool='perfect_essence')]
    ev = {('augment',): Evidence('snapshot_text', ('fixture',)), ('regal',): Evidence('snapshot_text', ('fixture',))}
    ev |= {('essence', 'Bows', n): Evidence('snapshot_text', ('fixture',)) for n in ('Ess A', 'Ess A2', 'Ess X')}
    ev |= {('rare_essence', 'Bows', n, o): Evidence('register', ('fixture',)) for n in ('Perf C', 'Perf X') for o in (DEX, SIN)}
    return Snapshot('fixture', 'never', tiers, lines, [Base('b', 'Test Bow', 'Bows', 'ordinary', 1)], evidence=ev if evidence is None else evidence)


class TestSynthetic(unittest.TestCase):
    def setUp(self):
        self.s = fixture()

    def test_shortfall_orders_but_never_decides(self):
        start = magic_start(self.s, 'Test Bow', 80, [('X', 10)])
        order = lambda stock: [(r['action'], r['status']) for r in search(self.s, start, ['A'], stock=stock)['routes'] if r['positive']]
        a_first = order({'Ess A': 1, 'Ess A2': 0})
        b_first = order({'Ess A': 0, 'Ess A2': 1})
        self.assertEqual(a_first[0], ('Ess A', 'DETERMINATE_COMPLETE'))
        self.assertEqual(b_first[0], ('Ess A2', 'DETERMINATE_COMPLETE'))
        self.assertEqual(sorted(a_first), sorted(b_first))
        self.assertEqual(sorted(order({})), sorted(a_first))  # owning nothing changes no status
        out = search(self.s, start, ['A'], stock={})
        self.assertEqual(out['routes'][0]['shortfall'], {'Ess A': 1})
        self.assertIsNone(search(self.s, start, ['A'])['routes'][0]['shortfall'])

    def test_tier_bands_split_at_the_target(self):
        start = magic_start(self.s, 'Test Bow', 80, [('B', 10)])
        bands = [o.added.levels for o in apply(self.s, start, AUGMENT, split={'X': (40,)}).outcomes if o.added.family == 'X']
        self.assertEqual(bands, [(10,), (40,)])
        low = magic_start(self.s, 'Test Bow', 30, [('B', 10)])
        self.assertEqual([o.added.levels for o in apply(self.s, low, AUGMENT, split={'X': (40,)}).outcomes if o.added.family == 'X'], [(10,)])
        self.assertEqual({o.added.side for o in apply(self.s, start, AUGMENT).outcomes}, {'S'})  # magic: one per side
        self.assertEqual({o.added.family for o in apply(self.s, start, REGAL).outcomes}, {'A', 'D', 'X', 'Y', 'Z'})

    def test_one_and_two_removal_candidates(self):
        t = [Target('C')]
        rare = lambda lines: observed_rare(self.s, 'Test Bow', 80, lines, evidence=SEEN)
        eng = OrderSearch(self.s, t)
        one = eng.replay(rare([('A', 50, 'keep'), ('X', 10, 'disposable')]), [rare_essence('Perf C', DEX)])
        self.assertEqual((one['status'], one['random_steps']), ('DETERMINATE_COMPLETE', []))
        junk = eng.replay(rare([('A', 50, 'keep'), ('X', 10, 'disposable'), ('Y', 10, 'disposable')]), [rare_essence('Perf C', DEX)])
        self.assertEqual((junk['status'], junk['random_steps']), ('COMPLETE_ALL_BRANCHES', ['Omen of Dextral Crystallisation + Perf C']))
        kept = eng.replay(rare([('A', 50, 'keep'), ('X', 10, 'disposable'), ('Y', 10, 'keep')]), [rare_essence('Perf C', DEX)])
        self.assertEqual(kept['status'], 'FORBIDDEN_LOSS')
        swap = eng.replay(rare([('A', 50, 'disposable'), ('B', 10, 'disposable'), ('D', 10, 'disposable'), ('X', 10, 'keep')]), [rare_essence('Perf C', SIN)])
        self.assertEqual(swap['status'], 'COMPLETE_ALL_BRANCHES')  # full side, removal frees the slot
        self.assertEqual(swap['leaf_classes'][0]['example_state']['occupancy'], {'P': [3, 3], 'S': [1, 3]})

    def test_a_met_target_becomes_protected(self):
        eng = OrderSearch(self.s, [Target('X', 40), Target('C')])
        rare = observed_rare(self.s, 'Test Bow', 80, [('A', 50, 'disposable'), ('X', 40, 'disposable')], evidence=SEEN)
        self.assertEqual([eng.protected(m) for m in rare.mods], [False, True])
        r = eng.replay(rare, [rare_essence('Perf C', DEX)])
        self.assertEqual(r['status'], 'FORBIDDEN_LOSS')
        weak = observed_rare(self.s, 'Test Bow', 80, [('A', 50, 'disposable'), ('X', 10, 'disposable')], evidence=SEEN)
        self.assertEqual(eng.replay(weak, [rare_essence('Perf C', DEX)])['status'], 'FAILS')  # legal, X 40 still missing

    def test_second_guaranteed_line_blocked_either_order(self):
        eng = OrderSearch(self.s, [Target('A', 30), Target('C')])
        start = magic_start(self.s, 'Test Bow', 80, [('X', 10, 'disposable')])
        r = eng.replay(start, [essence('Ess A'), rare_essence('Perf C', DEX)])
        self.assertEqual((r['status'], r['leaf_classes'][0]['at_step']), ('HELD_BLOCKED', 2))
        out = eng.result(start)
        self.assertEqual(out['status'], 'PROJECTION')  # only a natural A 50 leaves the crafted slot free
        path = out['routes'][0]
        self.assertEqual(path['action'], 'Regal Orb')
        self.assertEqual([c['members'] for c in path['outcome_classes'] if c['status'] != 'INCOMPLETE'], [['adds P A[50] random']])

    def test_depth_bound_is_reported(self):
        start = magic_start(self.s, 'Test Bow', 80, [('X', 10, 'disposable')])
        out = search(self.s, start, [Target('C')], max_steps=1)
        self.assertEqual(out['status'], 'NO_ROUTE_IN_SCOPE')
        self.assertEqual(out['bounds']['max_steps'], 1)
        self.assertEqual(search(self.s, start, [Target('C')], max_steps=2)['status'], 'COMPLETE_ALL_BRANCHES')
        self.assertEqual(search(self.s, start, ['X'], max_steps=0)['status'], 'ALREADY_MET')

    def test_missing_evidence_record_fails_closed(self):
        bare = fixture(evidence={})
        start = magic_start(bare, 'Test Bow', 80, [('X', 10)])
        out = search(bare, start, ['A'])
        self.assertEqual((out['status'], out['positive']), ('UNRESOLVED', False))
        self.assertTrue(all(not r['positive'] for r in out['routes']))
        self.assertEqual({r['status'] for r in out['routes']}, {'UNSUPPORTED'})

    def test_state_invariants(self):
        m = Mod('P', ('A',), (10,), 'natural')
        with self.assertRaises(ValueError):
            ItemState('fixture', 'Bows', 'b', 'Test Bow', 80, 'magic', (m, Mod('P', ('B',), (10,), 'natural')))
        with self.assertRaises(ValueError):
            ItemState('fixture', 'Bows', 'b', 'Test Bow', 80, 'rare', (m, Mod('S', ('A',), (10,), 'natural')))
        with self.assertRaises(ValueError):
            Snapshot('fixture', 'never', [Tier('Rings', 'P', 'A', 1)], [], [])
        a = ItemState('fixture', 'Bows', 'b', 'Test Bow', 80, 'rare', (m, Mod('S', ('X',), (10,), 'natural')))
        b = ItemState('fixture', 'Bows', 'b', 'Test Bow', 80, 'rare', (Mod('S', ('X',), (10,), 'natural'), m))
        self.assertEqual(a, b)
        self.assertNotEqual(a, ItemState('fixture', 'Bows', 'b', 'Test Bow', 80, 'rare', (m, Mod('S', ('X',), (10,), 'natural', keep=True))))


if __name__ == '__main__':
    unittest.main()
