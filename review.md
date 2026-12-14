# Review ledger · 1.0.0b

**All crafting candidates are held for verification.** This ledger takes precedence over earlier working notes, including any stronger wording in individual route descriptions. The public repository is a research checkpoint. No recommendation to spend materials follows from a lookup result.

## Findings that change a decision

- **Magic bases.** Resolve the exact base ID and the item's actual level before checking a tier. Two Runeforged Shortbows share a name. Four quiver records have different base drop and pinned requirement levels. See the [48-base comparison](data/base-audit.csv). Treat availability of special bases as a separate test.
- **Crafted additions.** Treat an existing Essence line as using crafted capacity. [PoE2DB's definition](https://poe2db.tw/us/Crafted_Modifiers) and [reported item text](https://www.pathofexile.com/forum/view-thread/4027166) support that precaution. A second crafted addition might be refused or displace a line. Keep chains requiring both on hold.
- **Removal sides.** Quiver attack speed is a suffix. A plan that removes the only suffix can destroy it. Projectile speed has a different role. Check the desired family, removal side, other removable lines and capacity after removal for every step.
- **Damage and freeze.** Compare total hit and cold input separately. Local physical increases, quality, socketed effects, conversion, attack speed and the choice of hit change the comparison. No sample result is a personal DPS forecast.
- **Probabilities.** The [weight audit](Weights.md) leaves twelve raw values of one unresolved. When any are eligible, withhold numerical odds. Even where weights agree, a single conditional draw cannot establish the odds of a full craft. Supplied rates and action coverage still need evidence.

## Conquerors checks

Assume one reforge opportunity and plan all marks before it. Keep every operation involving an irreplaceable unmarked line on hold. A [report of an unexpected replacement](https://www.pathofexile.com/forum/view-thread/4027166) and a [reported refusal with mixed marks](https://www.pathofexile.com/forum/view-thread/4027345) merit reproduction. Neither report establishes frequency or universal behavior.

[One Japanese campaign report](https://note.com/jiripon/n/n7769ca820415) describes a quiver's added physical changing from 2–6 to 4–8 with Crimson Copper. It lacks the item level and full before-and-after text. [Another player](https://note.com/koni_pu3/n/n823303d8e457) reports testing marks across rarities. These are text reports. Magic-item eligibility, what happens at the top tier, and exact fracture behavior need specific evidence for the target class. Do not generalize from a different item class.

## What the software proves

A bounded search depends on the supplied transitions and their evidence. A witness can coexist with unknown alternatives. Reverse matches are leads. Neither completeness across the live game nor selection of the cheapest route is established. The [probability module](Probability.md) evaluates a supplied policy with finite costs and carries unassigned probability into an unknown outcome. Its synthetic examples are software tests.

## Admission criteria for a player-facing recipe

1. Pin the patch and identify the exact base, actual item level, affixes, sources, rarity, occupied families and protected lines.
2. Check eligibility and outcomes for each action, including refusal, damage to kept lines, recovery and a stop condition. Record the material cost at each branch.
3. Separate observed outcomes from rule deductions and hypothetical branches. Withhold percentages where the eligible pool, weights or selection process remain uncertain.
4. Compare against a simpler route using the same initial state and objective. Include a counterexample that breaks the proposed shortcut.
5. Reproduce the result and have independent reviewers challenge the rules, calculations and evidence before promoting it.
