# Choosing the next craft

This is an offline research prototype for Conquerors 1.0.0b. A route is a way to pursue matching tiers. Starting rarity, base availability, specific values within a tier, quality, sockets and corruption can matter independently. Recheck the item after each change.

## What each number answers

**Design** starts from an acquired magic or rare item. Exclude occupied modifier families, check item level, apply side and base restrictions, then sum the weights of every remaining acceptable tier on that side. Divide by all eligible weights on that side. After each hit, rebuild the pool. The ordinary loop counts any acceptable order along the chosen side schedule. The chance of reaching a step determines its expected material spend. The clean path stops on the first miss.

**Recreate** can instead follow one specific named tier sequence. Each conditional step keeps earlier assumptions. Its cumulative chance concerns that sequence only. A source tag can change the procedure even when the final tier also appears in the ordinary pool. Multiple fractures and a Well result are separate evidence questions. Do not use a held order on a keeper.

**Uncertainty.** The primary conditional model uses positive PoE2DB fields above 1. A field of 1 or a missing weight stays unresolved. In each pool, combine known outcomes in proportion to their recorded weights. Bound this mixture against every unknown outcome. When side choice is unknown, the result spans possible side mixtures. Bounds apply only within these assumptions. An upper bound is not a point forecast. Minimum rolls inside tiers need a distribution the snapshot does not supply.

**Restart costs.** With identical independent replacement starts and success probability p, mean starts are 1/p. For each material divide its expected spend in one attempt by p. The median and 90th percentile use geometric trials. No finite worst case exists for a repeatable random miss. A placed item and resources already spent have no replacement guarantee. The optional magic-pair model consumes one Transmutation and one Augmentation on each fresh base. These counts exclude drops, recovery and opportunity costs.

## Search for better orders

The strategy comparison starts on a rare or immediately after the Essence. It enumerates prefix and suffix orders, separate plain, Greater and Perfect Exalted Orbs on each side, and stopping immediately versus keeping one unrelated result when enough slots remain. It retains orders minimizing Exalted Orbs or directional Omens within each configuration. A blocked target or a miss with no remaining room ends the attempt. It cannot value the relative scarcity of two materials. It does not optimize a full inventory.

**Sensitivity mode.** Only the separate, expandable comparison uses the secondary Craft of Exile beta values for unresolved raw-1 rows on audited bows and quivers, and it names those families. No secondary numbers replace the primary model. A floor that would remove an entire family is evaluated under two interpretations, retaining its highest available tier or all its tiers. Neither behaviour has been confirmed here. Different outcomes are separate scenarios, not confidence intervals.

### A transferable example

Load the five-affix T3 physical bow. On a magic percentage-physical and attack-speed start, Greater Abrasion fills the second prefix. A Perfect Exalted Orb with prefix control can now target the hybrid physical and accuracy prefix. Only suffixes remain after a hit. A Greater Exalted Orb retains the level-36 projectile tier. A Perfect one would exclude it. An unrelated suffix can be tolerated once if there is still room for the projectile family. Adding a sixth mandatory affix consumes that spare slot.

The reason is the [minimum modifier level rule](https://poe2db.tw/us/Minimum_Modifier_Level), the [bow modifier table](https://poe2db.tw/us/Bows#ModifiersCalc) and the two currency descriptions for [Greater](https://poe2db.tw/us/Greater_Exalted_Orb) and [Perfect](https://poe2db.tw/us/Perfect_Exalted_Orb). This is a rule-derived comparison. Novelty, in-game probabilities and optimality are unproven.
