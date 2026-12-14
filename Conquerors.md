# Pricing a magic start and keeping the 1.0 bench available

**Working methods, 14 December 2026. No recipe approved.** The [official launch](https://pathofexile2.com/community/post/683) and [1.0.0b](https://pathofexile2.com/community/post/8442) bound this snapshot. [Live gate](tools/recheck_starts.py) compared all 11 post hashes, 330 bow and quiver records across ordinary, essence, Perfect Essence, desecrated and Bloodmark pools, and [23 material descriptions](data/conquerors-1.0.0b.json) with their recorded versions. This checks the published inputs. It cannot certify hidden bench behavior.

## Treat the start as part of the craft

Record exact base ID, current item level, implicit roll, native stats, requirement, actual affix groups, tiers and rolls. Price these starts separately.

- **One premium prefix.** Which ordinary suffixes help, which are tolerable, and which block the intended essence? Compare taking a random second line with using a compatible magic-to-rare currency immediately.
- **One premium suffix.** Reverse the question for the prefix pool. If natural attack speed or projectile levels are hard to supply later, this can be the better starting direction.
- **Two keepers.** Charge all bases checked and materials spent reaching the pair. A creator buying this pair demonstrates nothing about how many tries it takes to produce.
- **One keeper and a miss.** Preserve the possibility that the bad line can be selected for replacement after rarity conversion. Value the guaranteed retained core, even if the new line is junk again.
- **Existing rare.** Compare a rare already holding the important families against spending for the perfect magic pair. Include already-fractured items as a separate route with less bench flexibility.

Never add the price of a failed augmentation to a route that skipped it. Distinguish a found item, vendor purchase and individually rolled base. Keep counts of natural drops inspected separate from counts of Transmutations. Separate variants of each currency. A conditional rate after seeing one premium affix is not a rate per fresh base.

**Important order test.** On a [magic bow](https://poe2db.tw/us/Bows#ModifiersCalc) with only a local physical percentage prefix, an [Augmentation](https://poe2db.tw/us/Orb_of_Augmentation) produces a suffix under the ordinary one-per-side rule. That suffix cannot occupy the flat physical prefix family used by [Greater Abrasion](https://poe2db.tw/us/Greater_Essence_of_Abrasion). But even a weak natural attack speed roll occupies the family targeted by [Greater Haste](https://poe2db.tw/us/Greater_Essence_of_Haste). The additional click changes future options. Confirm exact magic state and legality before any use. The quiver table has different essence coverage. Never transfer the bow's guaranteed additions to it.

## What the Conquerors mechanic changes

[League item list](https://poe2db.tw/us/Conquerors_of_Wraeclast) · [Forgemarks](https://poe2db.tw/us/Forgemarks) · [Bloodmarks](https://poe2db.tw/us/Bloodmarks) · [minimum levels](https://poe2db.tw/us/Minimum_Modifier_Level)

| Operation | What is controlled | What remains unresolved |
|---|---|---|
| Normal, Greater and Perfect replacement marks | Select the outgoing modifier. Reforge produces a fractured line from the applicable normal pool. Greater and Perfect have 35 and 50 modifier floors. | The incoming family and roll. A whole family may survive a floor that otherwise excludes every tier. No assumed odds. |
| Upgrading marks | Raise the selected modifier one tier. Copper covers weapons and quivers, Leather covers armour or belts, Silver covers amulets or rings. | Roll position, over-level behavior, interactions with crafted lines, top-tier rejection and requirements must be checked per case. Copper's level 35 cap is visible in [this trap example](https://www.youtube.com/watch?v=pG2oSKHesAE&t=147s). |
| Bloodmarks | A selected suffix and an exclusive pool, at most one Bloodmark. | Four recorded bow outcomes do not imply equal weights. [Komaki](https://poe2db.tw/us/Bloodvial_of_Komaki) has inconsistent quiver wording and no recorded quiver pool. Hold that path. |

An existing fracture closes the marking path. Plan all intended marks before a fracture-producing reveal. Compare retaining a replaceable mediocre line with locking in a random one. A [recorded bow](https://www.youtube.com/watch?v=IXOwWa-0brw&t=312s) got the unwanted family back. Unrevealed marks, which actions can intervene, and interactions between multiple mark types require direct tests. Do not infer that all other crafting is closed after a fracture.

**Bench experiment.** Take an ordinary rare with three protected prefixes and two unwanted suffixes. If both suffixes are selected, no prefix slot remains for either replacement. Conversely if only two prefixes are protected and a prefix is open, capacity alone no longer proves where the replacement lands. This does not establish that a mark can change sides. Test the partially filled state independently. When a rare already has one excellent suffix, protect it explicitly. The model excludes keepers from every subset. Never assume the item must be filled before marking.

**First integration target.** Compare three ways to use the same scarce magic start. Start from a single valuable prefix or suffix, model the other side, then compare immediate magic-to-rare addition, augmentation followed by a compatible essence, and a Regal retaining a later crafted option. Branch at every new line. On eligible rare results evaluate stop, fill, ordinary replacement, tier upgrade if legal and exclusive replacement. Compare one mark versus several in the same reveal. A subsequent mark pass after fracture is excluded. Direct marking on a magic item is held pending evidence.

## How to inspect the model

From this folder run these offline commands.

~~~powershell
python tools/starts.py --register
python tools/starts.py --base "Ironwood Shortbow" --ilvl 70 --line LocalPhysicalDamagePercent 60
python tools/starts.py --base "Primed Quiver" --ilvl 65 --line IncreaseSocketedGemLevel 5
python tools/find.py "Bloodmark"
~~~

The number after the family is the modifier's level, not the roll or tier number. The lookup compares one or two exact ordinary families against recorded same-class magic essence options, with special random-attribute essences excluded. It gives candidate counts conditional on acceptance. It does not prove eligibility or recommend spending. Use the [base audit](data/base-audit.csv) and offline index for identification.

[starts.py](tools/starts.py) also accepts --batch followed by a JSON file with batch_id, base_id, ilvl, method, target, checked, accepted, materials (currency to count) and evidence. Use one consistent starting definition per batch. Zero-hit batches stay in start_batches. Unknown costs remain unknown. No player batch is recorded yet. Call mark_subsets only on standard rare items with ordinary individually removable lines, with all protected lines labelled keep. Results are capacity possibilities, not a server simulation.

## Evidence queue

[Video leads](data/video-leads.json) flags [Malagant at 06:16](https://www.youtube.com/watch?v=rN4c5sxbO0g&t=376s) and a [linked stream at 08:25:31](https://www.youtube.com/watch?v=3vtyGOLlcjc&t=30331s). The first is a caption report. The exact material, ordering and both item states need visual verification. The second is a lead only. Purchased starts are never counted as SSF observations. [Community register](data/community.json) is a source register. Its speculative level 75–76 bow suffix counterexamples do not occur in the currently checked ordinary pool. Never use a search excerpt or pre-release plan as proof.

Next tests should vary just one thing at a time. Compare magic vs rare acceptance, replacing an unwanted suffix with two vs three prefixes retained, selecting a different mark order, using a fractured control, and inspecting a case where the minimum level would exclude every tier in a family. Capture disabled actions as evidence as well as successes.
