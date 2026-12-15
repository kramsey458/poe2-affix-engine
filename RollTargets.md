# Does this roll clear my minimum?

**Conditional research component for 1.0.0b. Not reviewed.** [roll_targets.py](tools/roll_targets.py) compares listed tier ranges with a minimum roll. It assigns no chance to any roll, releases no route and has had no independent Fable or Neon challenge. The planner and the catalogue endpoint began to call it while it was written. That wiring is separate work and is not covered by the tests of this component. See [Integration gaps](#integration-gaps).

The [first-release scope](FIRST_RELEASE.md) asks for minimum acceptable rolls next to tiers. A planner goal means "this family at the selected tier or a higher one". A roll minimum narrows it to "and every rolled number at or above my minimum". That changes three decisions.

1. **Before a hit.** Which tiers settle the target on their own, and which still depend on the number?
2. **After a hit.** Does the pasted item provably pass, provably miss, or leave the question open?
3. **After a miss.** Is the family still open, or is it occupied below the minimum?

## Three answers for one tier

| Answer | Test | In the code |
| --- | --- | --- |
| The whole tier always clears it | Even the worst roll of the tier meets the minimum. This is the [forced minimum](Blueprint.md) test. | `always` |
| The roll can miss it | The tier's range straddles the minimum. Read the number after the hit. | `overlap` |
| The tier never clears it | Even the best roll is below the minimum. | `never` |

A target is a **whole-tier** target when every tier that can roll at the item level always clears it. Otherwise it is an **exact roll requirement**. A higher tier is checked against its own range. It is never assumed to be better.

Examples from the local snapshot.

| Minimum | Lowest tier accepted | Item level | Result |
| --- | --- | --- | --- |
| 155% increased Physical Damage | Tyrannical, 155–169 | 82 | Whole tier. Tyrannical and Merciless always clear it. |
| 160% increased Physical Damage | Tyrannical, 155–169 | 82 | Exact roll. Tyrannical clears with 160 to 169. Merciless, 170–179, always clears. |
| 160% increased Physical Damage | Tyrannical, 155–169 | 77 | Exact roll. Merciless needs item level 82 and cannot roll. |
| Adds 28 to 50 Physical Damage | Tempered, 21–31 to 36–53 | 77 | Exact roll on both tiers. Flaring, 26–39 to 44–66, is higher and can still roll 26 to 44. |
| Adds 12 to 18 Fire damage to Attacks | Flaming, 12–13 to 18–20 | 60 | Flaming always clears its own floor. Scorching, the next tier, starts at 11 and can miss it. |

The last two rows are the reason for the per-tier check. The planner catalogue grew from 17 to 51 tables while this component was written ([ExpandedPools.md](ExpandedPools.md)). In the 51 tables as read at 2026-12-15T00:05Z, every single-number family steps up without overlap. Flat damage tiers overlap their neighbours in 23 tables. The Flaming and Scorching inversion appears on the six glove tables, quivers and rings. The code relies on none of these counts. It compares every tier with its own range.

## Reading a pasted item

| Status | Proof required |
| --- | --- |
| `met` | Every reading of the text has the family at the selected tier or higher, and even the lowest roll consistent with the displayed numbers clears the minimum. |
| `missed` | Every reading has the family below the selected tier or below the minimum. The family is occupied. Another addition cannot replace or reroll it. |
| `open` | No reading has the family. The roll is still to come. The message lists the tiers that always clear and those that can miss. |
| `unknown` | Anything else. The message says which detail would settle it. |

**A merged total proves less than it shows.** A level 82 bow shows 250% increased Physical Damage, +180 to Accuracy Rating and Adds 30 to 50 Physical Damage. The only reading of the first two lines is Merciless plus Dictator's, whose physical part is 75–79. That leaves 171 to 175 for Merciless. A minimum of 171 is met. A minimum of 176 is missed. Anything from 172 to 175 is unknown until the advanced item description shows the modifier's own value.

Remove the flat damage line and a prefix slot is free. A second reading appears: a small accuracy prefix, the lower hybrid Emperor's and a Merciless roll of 176 to 179. A minimum of 176 is then unknown instead of missed. Every reading counts, including the ones that need a spare slot.

**Tier readings can disagree.** "Adds 30 to 50 Physical Damage" fits Tempered and Flaring. With Flaring as the lowest accepted tier and a minimum of 28 to 46, one reading is met and the other is below the tier. The check stays unknown until a reading is selected. The lower tier counts as a miss even though its numbers clear. The message then says which tier to select if the numbers are what matter.

**A crafted number counts as one modifier only when nothing can hide in it.** The planner accepts one line tagged as crafted. The reader explains untagged lines only. An ordinary modifier with one stat merged into the crafted line would be missing from every reading. The check looks for such a modifier: another family's tier at or below item level, whose every stat is a line of the item and whose lowest roll fits under each displayed number. If one exists, a pass on the crafted number is unknown, and so is any family that shares a line with the hidden candidate. A number below the minimum stays a miss, because a merged total could only lower the modifier's own share. A crafted effect with no identical ordinary tier is unknown as well. The planner counts that family as occupied without counting the tier.

**An item the planner refuses proves nothing.** No implicit count, a second crafted line, a state flag, a different base or item level, implicit lines that do not match the base, an unread line: every check is unknown and the reason is given. The same holds for catalyst quality, which the planner does not refuse.

**A fractured or desecrated line holds every check.** The planner now reads such items through [source_plan.py](tools/source_plan.py). This component does not. Those readings carry no roll spans, and a tagged number could be a merged total like the crafted one. Every roll check on such an item is unknown, even when the tagged line shows a number above the minimum.

## Interface

```python
controls(tier, family=None)             # {name, level, effect} -> [{label, min, max}]
classify(tiers, level, ilvl, roll_min)  # one family's tiers -> {requirement, kind, needs, tiers}
evaluate(c, payload)                    # whole_item.plan payload -> {checks, warnings}
```

`controls` returns one entry per rolled whole number, in the order the effect shows them. `goals[].roll_min` is a list in the same order. Flat damage has two entries. A fixed end has none: "Adds 1 to (13—19) Lightning Damage" has one control and `roll_min` has one number. An unsupported tier returns an empty list.

`evaluate` returns `{checks: [{family, status, message}], warnings: [str]}` with one check per goal that carries a `roll_min`, in goal order. Without a pasted item every check is `open`. A malformed target raises `ValueError`, like the planner. An unreadable item raises nothing.

`classify` gives each tier at or above the selected one a `relation`, an `available` flag for the item level and the span of rolls that `clears`. Its `kind` is `whole_tier`, `exact_roll` or `unavailable`.

```sh
python tools/roll_targets.py Bows PhysicalDamage 65 77 28 50
python -m unittest discover -s tools -p test_roll_targets.py
```

## Integration gaps

Observed in the working tree at 2026-12-15T00:05Z. These need a decision in the files this component does not touch.

1. **Catalogue.** `desktop.api_catalog` calls `controls(tier)`. Use `controls(tier, family['tiers'])`. The second argument drops 22 tiers that read as whole numbers inside a decimal family: "(1—2) Life Regeneration per second" and the Sceptre line "Allies in your Presence Regenerate (1—2) Life per second". Without it the interface offers a minimum that `classify` and `evaluate` refuse with a `ValueError`.
2. **Missing and empty minimums.** `whole_item.plan` collects minimums with `'roll_min' in g`. `evaluate` skips a goal whose `roll_min` is `None`. A request that sends `"roll_min": null` therefore ends in "Cannot establish every minimum roll." Collect with `g.get('roll_min') is not None`.
3. **Fractured and desecrated items.** The planner reads them and `evaluate` returns `unknown` for every roll goal. `solve` then blocks those goals and the plan falls back to a restart, even for a fractured line that visibly clears the minimum. To lift this, `source_plan.read` has to give each modifier the same `contributions` and `possible_roll` spans as `affix_fit.fit`.
4. **Blocked families.** `solve` blocks a goal whose check is `missed` or `unknown`. `limits`, `read_start` and `complete` still count tier or higher as held. A summary that says an item meets its tier targets has to be read together with the roll check.
5. **Readings.** `read_start` merges readings that agree on tiers. Two such readings can still leave different spans for a roll inside a merged total. `evaluate` then returns `unknown` while the planner offers no reading to select.
6. **Route notes.** `plan` adds "Check the exact roll before continuing" to every `open` check. A `whole_tier` target needs no number check, and its message says so. `classify(...)['kind']` tells the two apart. `relation` says per tier whether an Essence or a random hit also needs a number check.
7. **Estimates.** `craft_loop.build` switches to tier-only output for any goal with a `roll_min`. A `whole_tier` target needs no such restriction. For an `exact_roll` target the tiers that always clear give a floor and the overlapping tiers a ceiling. Neither needs a roll distribution.
8. **Other panels.** Base comparison, Forgemark comparison, route replay, strategies and target import do not read `roll_min`.
9. **Cost.** `evaluate` reads the item a second time and builds the catalogue again. One extra pass per request.

## Limits

- Ordinary tiers only. Supported: one positive whole-number stat, and flat damage whose low end never exceeds its high end. Of 7,316 catalogue tiers in 51 tables, 5,833 take a minimum, in 817 of 1,127 families. The counts move with the catalogue. Hybrid tiers, decimal ranges such as leech, fixed values such as +4 to Level of all Projectile Skills and negative stats do not.
- A minimum must lie inside the selected tier's range. Select a higher tier to ask for more.
- The check assumes any whole number in a listed range can roll. It assumes nothing about how often.
- Whether the game shows a crafted stat merged with an ordinary stat of the same wording is not established here. The check treats it as possible.
- An untagged Essence result reads as an ordinary roll. Its displayed number still decides the check.
- Every class other than bows and quivers follows the local catalogue and an assumed three prefixes and three suffixes. Only bow and quiver rows are cross-checked with Craft of Exile. The 34 added tables have the checks recorded in [ExpandedPools.md](ExpandedPools.md) and no check of their own here.
- Catalyst quality scales the displayed numbers of matching modifiers. A text that carries a catalyst field or a "Quality (… Modifiers)" line is held as unknown. Weapon and armour quality change base values only, and rune lines are read as separate lines.

## Evidence

Ranges come from the PoE2DB rows in the local 1.0.0b snapshot, checked 14 December 2026. Nothing was fetched for this component. The bow examples use rows whose numeric endpoints also match Craft of Exile in the [241-row audit](model.md). The glove, quiver and ring fire damage rows have the PoE2DB source only. Confirm the Flaming and Scorching inversion on [PoE2DB gloves](https://poe2db.tw/us/Gloves_dex#ModifiersCalc) before relying on it.

One modifier per family and the reading of merged totals are the existing rules of [affix_fit.py](tools/affix_fit.py). The statuses are deductions from those rules and the listed ranges. No in-game roll was observed for this component. The [tests](tools/test_roll_targets.py) use synthetic items. They compare every relation with a full enumeration of whole rolls for bows, quivers, rings, gloves and boots. A one-off sweep at 2026-12-15T00:05Z did the same for every catalogue table: 77,014 comparisons, no mismatch. It also checked 304 one-line synthetic items across the tables against the rolls that made them: 148 met, 143 missed, 13 unknown, no contradiction. The sweep is not part of the test file.
