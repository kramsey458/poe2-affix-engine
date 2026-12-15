"""Cross-archetype reconstruction tests: casters, minions, melee, armour, jewellery, special bases, historical runes."""
import unittest
import desktop
from starts import connect
from replay_corpus import classify


CASTER_WAND_HISTORICAL_RUNE = """Rarity: RARE
Storm Branch
Attuned Wand
Item Level: 57
Quality: 0
Sockets: S
Rune: Greater Glacial Rune
LevelReq: 30
Implicits: 3
{enchant}{rune}Gain 10% of Damage as Extra Cold Damage
{enchant}{rune}Bonded: 30% increased Freeze Buildup
Grants Skill: Level 13 Mana Drain
{fractured}+87 to maximum Mana
Gain 22% of Damage as Extra Lightning Damage
Gain 18% of Damage as Extra Cold Damage
35% increased Critical Hit Chance for Spells
+14 to Intelligence
Gain 30 Life per enemy killed
"""

MELEE_KOPIS_OMITTED_SKILL = """Rarity: RARE
Ghoul Beak
Kopis
Item Level: 51
Quality: 16
Sockets: S
Rune: Greater Iron Rune
LevelReq: 51
Implicits: 2
{enchant}{rune}18% increased Physical Damage
{enchant}{rune}Bonded: 20% increased effect of Fully Broken Armour
{fractured}Gain 18 Mana per enemy killed
43% increased Physical Damage
Adds 1 to 4 Physical Damage
Adds 2 to 58 Lightning Damage
+91 to Accuracy Rating
+11 to Dexterity
{crafted}32% increased Critical Hit Chance
"""

ARMOUR_HISTORICAL_BODY_RUNE = """Rarity: RARE
Sorrow Halo
Solid Mask
Evasion: 159
Energy Shield: 51
Item Level: 53
Quality: 0
Sockets: S
Rune: Body Rune
LevelReq: 45
Implicits: 3
{enchant}{rune}+45 to maximum Life
{enchant}{rune}Bonded: +20 to maximum Life
{enchant}{rune}Bonded: +20 to maximum Mana
{fractured}11% increased Rarity of Items found
38% increased Evasion and Energy Shield
+113 to maximum Life
+27% to Fire Resistance
+27% to Cold Resistance
"""

BREACH_RING = """Rarity: RARE
Victory Circle
Breach Ring
Item Level: 71
LevelReq: 54
Implicits: 1
+20% to Maximum Quality
Adds 7 to 12 Physical Damage to Attacks
34% increased Chaos Damage
14% increased Rarity of Items found
+35% to Fire Resistance
+34% to Lightning Resistance
+23% to Chaos Resistance
"""

BELOW_DROP_LEVEL_BOW = """Rarity: RARE
Apocalypse Volley
Dualstring Bow
Item Level: 26
Quality: 20
Sockets: S S
Rune: Lesser Glacial Rune
Rune: Lesser Glacial Rune
LevelReq: 28
Implicits: 3
{enchant}{rune}Adds 6 to 10 Cold Damage
{enchant}{rune}Bonded: 60% increased Freeze Buildup
Bow Attacks have +50% Surpassing chance to fire an additional Projectile
{fractured}100% increased Physical Damage
Adds 1 to 18 Lightning Damage
+13% to Critical Damage Bonus
Leeches 5.6% of Physical Damage as Mana
Gain 4 Mana per enemy killed
{crafted}Adds 5 to 10 Physical Damage
"""

MINION_SCEPTRE = """Rarity: RARE
Spirit Baton
Rattling Sceptre
Item Level: 78
Implicits: 1
Grants Skill: Level 18 Skeletal Warrior Minion
50% increased Spirit
Allies in your Presence deal 30% increased Damage
+2 to Level of all Minion Skills
+25 to Intelligence
"""

ES_BODY_ARMOUR = """Rarity: RARE
Aegis Shroud
Vile Robe
Item Level: 80
Implicits: 0
+60 to maximum Energy Shield
85% increased Energy Shield
+35% to Fire Resistance
+35% to Cold Resistance
+35% to Lightning Resistance
"""


class UniversalCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect()
        cls.addClassCleanup(cls.db.close)

    def test_historical_pre_100_runes_reconstruct_conditionally(self):
        for text in (CASTER_WAND_HISTORICAL_RUNE, ARMOUR_HISTORICAL_BODY_RUNE):
            res = desktop.api_reverse(self.db, {'text': text})
            self.assertTrue(res['reconstruction']['complete'])
            self.assertEqual(classify(res), 'conditional_source')
            self.assertTrue(any('pre-1.0.0' in c for c in res['routes'][0].get('conditions', [])))

    def test_kopis_omitted_native_skill_reconstructs_conditionally(self):
        res = desktop.api_reverse(self.db, {'text': MELEE_KOPIS_OMITTED_SKILL})
        self.assertTrue(res['reconstruction']['complete'])
        self.assertEqual(classify(res), 'conditional_source')

    def test_breach_ring_special_base_reconstructs_conditionally(self):
        res = desktop.api_reverse(self.db, {'text': BREACH_RING})
        self.assertTrue(res['reconstruction']['complete'])
        self.assertEqual(classify(res), 'conditional_source')
        self.assertTrue(any('Special base' in c for c in res['routes'][0].get('conditions', [])))

    def test_below_drop_level_dualstring_bow_finds_upgrading_forgemark(self):
        res = desktop.api_reverse(self.db, {'text': BELOW_DROP_LEVEL_BOW})
        self.assertTrue(res['reconstruction']['complete'])
        self.assertEqual(classify(res), 'conditional_source')
        self.assertIn('Upgrading Forgemark', res['routes'][0]['title'])

    def test_minion_sceptre_and_es_armour_reconstruct(self):
        for text in (MINION_SCEPTRE, ES_BODY_ARMOUR):
            res = desktop.api_reverse(self.db, {'text': text})
            self.assertTrue(res['reconstruction']['complete'], res['reconstruction'].get('warnings'))
            self.assertEqual(classify(res), 'source_order')


if __name__ == '__main__':
    unittest.main()
