# Item reconstruction · 1.0.0b candidate

A displayed line can come from several affixes, and several lines can come from one affix. Start with the actual base ID and item level. Never use an equip requirement as a substitute.

## Inspect one item

Run the [offline build](README.md) first. Supply a text file containing one English item from PoB or send the text on standard input.

```sh
python tools/item_reader.py item.txt
```

This example deliberately has overlapping tiers.

```text
Rarity: Rare
Test bow
Tribal Bow
Item Level: 58
Implicits: 1
Targets can be affected by +1 of your Poisons at the same time
{fractured}Gain 15 Mana per enemy killed
168% increased Physical Damage
Adds 8 to 15 Physical Damage
+104 to Accuracy Rating
{desecrated}Projectile Attacks have a 13% chance to fire two additional Projectiles while moving
{crafted}+2 to Level of all Attack Skills
```

The reader keeps implicit lines separate. **rows** holds literal catalogue matches. A literal match can be above item level. The separate **structure** search tests combinations of ordinary lines and reserves sides and families for explicitly tagged special candidates. Its line indices refer to the ordinary subset, mapped back to **rows** by **ordinary_row_indices**. It assumes the supplied explicit lines are complete and untagged lines or standalone fractures have ordinary origins. It uses the PoB implicit count as supplied. Clipboard text without this boundary stays at the individual line stage.

Under these assumptions the three prefixes are a hybrid contributing 45–54% physical and 104 accuracy, a pure physical prefix contributing the balance of 114–123%, and a flat physical roll that fits either Polished or Honed. The two percentage ranges are linked by their sum. Swapping in a separate accuracy prefix would exceed capacity. The result describes an arrangement, with no proof of acquisition, chronology or probability.

```sh
python tools/affix_fit.py Bows 58 "168% increased Physical Damage" "Adds 8 to 15 Physical Damage" "+104 to Accuracy Rating"
python tools/floor_audit.py Bows ManaGainedFromEnemyDeath
```

The second query partitions item levels 1–100 from each applicable minimum onward. It treats family and side as given. With a [Perfect Forgemark](https://poe2db.tw/us/Forgemarks), a level-45 mana roll needs further investigation at item level 55 because of the [minimum-level exception](https://poe2db.tw/us/Minimum_Modifier_Level). At 56 the same family has an ordinary tier above the floor, so the exception alone no longer explains the 45 line. This tests a hypothesized reveal on an unchanged item. It cannot identify the currency that was used.

## Magic starts and limits

For a uniquely resolved natural magic bow or quiver, **structure.magic_start** lists eligible families under the preliminary [magic-start model](Conquerors.md). An unresolved tier, special tag or ambiguous base can prevent this handoff. Check each action against the patch before using it.

Special pool labels, named modifier tiers and source tags can be ambiguous. Unknown item classes, complex advanced text, merged special effects, unknown sources and ambiguous IDs require manual review. A lack of matches never rules out all game paths. The tier filter covers ordinary class tables mapped to Iron, Gold or Hide. It cannot determine a particular base's availability, interactions with other lines, side selection or the distribution within an exception. The [review hold](review.md) applies.
