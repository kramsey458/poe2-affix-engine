# When should you decide which side to roll?

**Conditional research example for 1.0.0b.** This is a comparison of costs on successful branches. The chance of reaching a branch is unknown. The comparison does not authorize a craft on valuable gear.

Open **Design an item → Load example → Physical bow · five affixes and Omen choices → Can I save an Omen?** The comparison starts at the same rare item in both cases. The earlier magic base and Essence are outside the comparison.

## Five-affix example

The example has a level 77 Warmonger Bow with two prefixes and one suffix after the proposed Abrasion step. Its three held lines are physical percentage, added physical and attack speed. The remaining goals are the hybrid physical and accuracy prefix and the projectile skills suffix, at the selected tiers or higher.

| Order | Conditional result | Further side control |
| --- | --- | --- |
| Select a prefix first | The desired hybrid fills the last prefix slot. | The remaining addition can only be a suffix. One Sinistral Omen spent in total. |
| Begin with a plain addition | The desired hybrid fills the last prefix slot. | The remaining addition can only be a suffix. Zero Omens spent. |
| Begin with a plain addition | The desired projectile suffix lands. | There is still an unwanted suffix slot. Selecting a prefix next costs a Sinistral Omen. |

Both orders use two Exalted Orbs on a clean finish. Waiting can save one Omen. The saving is conditional on the result. Neither approach selects the hybrid family or the desired tier. If the first roll is an unwanted prefix, the hybrid no longer fits by addition. A low tier of the desired family also blocks a second addition of that family. Stop and reassess. A different suffix can leave a narrower continuation, so paste the actual item before deciding.

## Why this transfers and when it fails

The solver takes free slots and all remaining tier targets after the same fixed opening. It enumerates every distinct order of useful sides. It first minimizes Omen count among fixed orders. It then computes a second policy that defers side selection while both sides still have a target. It compares the actual suffix and prefix costs on every clean path, with no assumption of equal branch probabilities.

If the item starts with one prefix and one suffix and needs one more of each, the fixed order spends two directional Omens. Waiting spends one, but the required kind depends on the first hit. Owning only a Dextral Omen leaves you short after a suffix hit. The minimum count alone cannot describe an SSF inventory.

If the only goals are prefixes and a suffix slot is open, the first uncontrolled roll can land on an entirely unwanted side. The workbench withholds the comparison here. It also omits the comparison when filling every remaining slot already eliminates directional costs. The model assumes ordinary rare single additions and no extra active effects. It cannot establish whether selecting one side first is more likely to complete the item.

## Evidence and prior art

The [Exalted Orb reference](https://poe2db.tw/us/Exalted_Orb) lists the [Sinistral](https://poe2db.tw/us/Omen_of_Sinistral_Exaltation) and [Dextral](https://poe2db.tw/us/Omen_of_Dextral_Exaltation) directions. The comparison is a deduction from those directions and the ordinary three-slot limits. The live pages alone do not date the mechanics. The integrated example still needs patch-specific review.

A 14 December 2026 search for PoE2 bow crafting, saving an Omen on the first Exalt and needing both a prefix and suffix found [prior bow discussion](https://www.reddit.com/r/PathOfExile2/comments/1nh6dym/) and [other modelling work](https://github.com/roserodr/poe2-craft). These are prior-art leads only. This limited search cannot establish novelty. The derivation in [side_choices.py](tools/side_choices.py) uses no recipe lookup or assigned spawn weights.
