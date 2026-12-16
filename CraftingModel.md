# Choosing the next craft

This is an offline research prototype for Conquerors 1.0.0b. A route is a way to pursue matching tiers. Starting rarity, base availability, specific values within a tier, quality, sockets and corruption can matter independently. Recheck the item after each change.

This page covers **Fixed routes** and reconstruction. The [craft guide](CraftGuide.md) uses a separate model that also plans repairs, fracturing and starting over.

## What each number answers

**Design** starts from an acquired magic or rare item. Exclude occupied modifier families, check item level, apply side and base restrictions, then sum the weights of every remaining acceptable tier on that side. Divide by all eligible weights on that side. After each hit, rebuild the pool. The ordinary loop counts any acceptable order along the chosen side schedule. The chance of reaching a step determines its expected material spend. The clean path stops on the first miss.

**Recreate** can instead follow one specific named tier sequence. Each conditional step keeps earlier assumptions. Its cumulative chance concerns that sequence only. A source tag can change the procedure even when the final tier also appears in the ordinary pool. Multiple fractures and a Well result are separate evidence questions. Do not use a held order on a keeper.

**Uncertainty.** The primary conditional model uses positive PoE2DB fields above 1. A field of 1 or a missing weight stays unresolved. In each pool, combine known outcomes in proportion to their recorded weights. Bound this mixture against every unknown outcome. When side choice is unknown, the result spans possible side mixtures. Bounds apply only within these assumptions. An upper bound is not a point forecast. Minimum rolls inside tiers need a distribution the snapshot does not supply.

**Restart costs.** With identical independent replacement starts and success probability p, mean starts are 1/p. For each material divide its expected spend in one attempt by p. The median and 90th percentile use geometric trials. No finite worst case exists for a repeatable random miss. A placed item and resources already spent have no replacement guarantee. The optional magic-pair model consumes one Transmutation and one Augmentation on each fresh base. These counts exclude drops, recovery and opportunity costs.

## Search for better orders

The strategy comparison starts on a rare or immediately after the Essence. It enumerates prefix and suffix orders, separate plain, Greater and Perfect Exalted Orbs on each side, and stopping immediately versus keeping one unrelated result when enough slots remain. It keeps each directed order distinct so a player can compare the cost in each currency separately. The comparison uses the same miss rule and side order for the plain-orb baseline. A blocked target or a miss with no remaining room ends the attempt. It cannot value the relative scarcity of two materials. It does not optimize a full inventory.

**Sensitivity mode.** Only the separate, expandable comparison uses the secondary Craft of Exile beta values for unresolved raw-1 rows. It names those families. The original bow and quiver audit is supplemented by 30 class tables with matching side, family and level counts. The offline builder in [sensitivity.py](tools/sensitivity.py) checks the pinned file hash and rejects unmatched pools. Duplicate keys qualify only when all candidate weights agree. No secondary numbers replace the primary model. A floor that would remove an entire family is evaluated under two interpretations, retaining its highest available tier or all its tiers. Neither behaviour has been confirmed here. Different outcomes are separate scenarios, not confidence intervals.

### Starting after a hit

A manual lock inserts an already occupied ordinary family at the player's tier threshold. A pasted item can block several groups while consuming one physical slot. The conditional graph excludes all these groups. For each eligible ordinary outcome the engine counts a qualifying hit, an unrelated roll with spare space, or a blocked add-only path. It computes these events separately before allowing for unknown side or weight mixtures. Endpoints of separate probability intervals need not sum to one.

On a fixed reconstructed order, the checkpoint multiplies only the remaining conditional rates. A failed check disables the forecast. One-item spending weights each click by its chance of being reached. With identical independent replacement states, the average number of payments for a click per finish is the reciprocal of the product of rates from that click through the end. Cancelling earlier probabilities before bounding avoids charging earlier uncertainty to later currency. If an unknown reveal remains, a separate subtotal stops before it. No recovery or replacement-item cost is silently assumed.

### Adaptive directed Exalts

The scenario optimizer considers every eligible directed plain, Greater or Perfect Exalt on either needed side. It requires a directional Omen while the opposite side is open. After each family hit or unrelated roll that fits, solve the reduced pool again. Each state maximizes the weighted sum of downstream finish chances. Ties minimize expected directional Omens, then Perfect, Greater and plain Exalts in that order. Only the optimal action per state and its reachable children are shown. The search uses every available spare on a needed side. It excludes deliberate filler rolls on the other side, which may save an Omen by filling it. The separate fixed orders use at most one spare.

Compare within the same floor assumption and the same acquired rare state. The fixed comparison keeps one grade per side. The adaptive plan may change grades within a side. This search excludes other actions, multi-additions, inventory limits and obtaining the rare. It uses the same sensitivity weights as the fixed comparison. Two scenarios can disagree about the best next move. Neither is verified server behaviour.

### A transferable example

Load the five-affix T3 physical bow. On a magic percentage-physical and attack-speed start, Greater Abrasion fills the second prefix. A Perfect Exalted Orb with prefix control can now target the hybrid physical and accuracy prefix. Only suffixes remain after a hit. A Greater Exalted Orb retains the level-36 projectile tier. A Perfect one would exclude it. An unrelated suffix can be tolerated once if there is still room for the projectile family. Adding a sixth mandatory affix consumes that spare slot.

The reason is the [minimum modifier level rule](https://poe2db.tw/us/Minimum_Modifier_Level), the [bow modifier table](https://poe2db.tw/us/Bows#ModifiersCalc) and the two currency descriptions for [Greater](https://poe2db.tw/us/Greater_Exalted_Orb) and [Perfect](https://poe2db.tw/us/Perfect_Exalted_Orb). This is a rule-derived comparison. Novelty, in-game probabilities and optimality are unproven.


## Following a roll

The directed strategy graph records the available target tiers and branch weights after every accepted result. Choosing an unrelated family consumes a spare slot and removes that family from future draws. A low tier in a target family still stops the attempt. Costs include attempts that stop early. The optional double-Exalt scenario assumes sequential draws without replacement. Its joint distribution is unverified.

The normal-base scenario Transmutes first and Augments only when the first modifier qualifies. With one desired tier on each side, the chance of the pair in either order is the product of the two side-conditional chances under the independent-side assumption. The number of Augmentations depends on which side rolls first. The simulator reports the range across side selections. Equal-row illustrations for utility items with no usable weights are separate from estimates.

## Character replay

In a saved sample of [100 level-sorted SSF Deadeyes](https://poe.ninja/poe2/builds/conquerorsofwraeclastssf?class=Deadeye&sort=level), the engine examined 1,009 rares and 414 magic items including swaps. It returned a reading marked complete for 1,399 and at least one candidate order with no recorded gap or substitution for 1,357. Utility items count only when the route accounts for all explicit lines and has no partial or stop grade. The remaining 66 have incomplete readings or orders. These figures measure coverage on this sample. They do not measure accuracy or confirm a crafting history.

The [Runeforging list](https://poe2db.tw/us/Runeforging) supplies 367 armour conversions matched by source ID, output ID, class, name and a single unambiguous Verisium price. The model treats conversion as preparation and requires confirmation of the actual starting state. Full desecration via [Omen of Putrefaction](https://poe2db.tw/us/Omen_of_Putrefaction) is a separate destructive branch on a spare. Repeated normal Desecration cannot explain that outcome.

Open questions include which replacement results actually survive a bench reveal, when to fracture relative to late additions, whether a tagged stat merges different sources, and the availability of special bases. An order may still be inefficient or fail in game. There is no claim of globally optimal currency spend.
