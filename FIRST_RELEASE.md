# First release · Product scope and acceptance criteria

**The first release must reason about how to craft an entire item from a desired outcome.** An experienced player should be able to use the engine to find a better way to make an item, understand why the method works and recognize when it stops working.

This document defines the minimum for the first usable release. It describes the capabilities required for release. Some are still in development. See the [current snapshot](README.md) and [review ledger](review.md) for implementation and evidence status.

The product is a standalone local application with a browser interface. A player can use its core workflows without editing files, writing requests, connecting a game account or uploading gear. A searchable database and a currency simulator support the planner. Neither alone meets this standard.

## 1. Reverse engineer a finished item

Paste a finished item from the game, Path of Building, a ladder profile or a build guide. The engine must explain the item as a whole.

- Resolve the exact base, implicit properties, relevant native stats and alternative bases. Explain what the base contributes and what switching it would sacrifice.
- Distinguish the base drop level, equip requirement, actual item level and modifier levels. Derive the minimum item level needed for each proposed route, including any narrower useful window.
- Recover prefixes and suffixes, including hybrid contributions hidden in displayed totals. Identify tiers, roll ranges, sources, occupied families, exclusions and open slots.
- Preserve competing explanations where the text cannot distinguish them. Explain which extra detail would resolve an ambiguity.
- Identify what must already be on the starting item, what can be deliberately added and what depends on a random outcome. Generate plausible sequences and replay them forward against the same rules.
- Distinguish exact reproduction, matching the tier with another roll, and a functional substitute. Show a cheaper substitute when it preserves most of the value for the selected build. Identify every target it misses.

A matching final appearance cannot establish the original owner's crafting history. A partial reconstruction must say precisely what it leaves unexplained.

## 2. Design a complete target from scratch

Choose an item class and base, or ask the engine to compare suitable bases. Specify multiple desired modifiers together, minimum acceptable rolls, alternatives and which properties may be sacrificed. The engine must handle **three-, four-, five- and six-affix objectives** where the item class allows them.

An illustrative physical bow target might use the following priorities.

| Desired property | Priority |
| --- | --- |
| High increased physical damage | Mandatory |
| High added physical damage | Mandatory |
| Attack speed | Mandatory |
| Projectile skill levels | Highly desirable |
| Hybrid physical damage and accuracy | Desirable |
| Critical hit chance | Optional |

Solve for the combination. A sequence that secures one line while blocking another mandatory line does not satisfy the request. Show how changing a minimum roll, moving a requirement onto the starting base or relaxing one preference changes the available paths. A controlled step means only what it controls. Forcing a suffix does not force a specific family, tier or numerical roll.

## 3. Generate actionable recipes and adapt after each attempt

Offer competing strategies when the evidence supports them. Compare candidates against the same goal and starting assumptions.

| Strategy | Decision it supports |
| --- | --- |
| Budget | Which path consumes the fewest scarce materials? |
| Consistent | Which path limits exposure to unfavorable rolls and irreversible loss? |
| High ceiling | What extra investment gives access to a stronger final item? |
| Recovery | What can still be made from the item after a miss? |
| Experimental | Which promising interaction deserves investigation, and what evidence is missing? |

Every usable recipe must include the following.

1. The exact base, item-level requirements, rarity, starting modifiers and any special conditions. Include valuable one- and two-affix magic starts. Make the difficulty of acquiring the start visible.
2. The materials required, quantities by step and any shortfall. Separate the cost of finding or making the start from the cost of finishing it.
3. The action order and why it matters. Show the before and expected after state, occupied sides, protected lines, consumed materials and remaining possibilities.
4. What each action forces, what can vary, what can fail and which assumptions remain conditional.
5. What to do on each material outcome, including when to continue, repair, keep a useful partial result, switch targets or restart.
6. Patch-specific evidence, relevant source links, confidence and the circumstances that invalidate the route.

After a click, paste the actual result and continue toward the **same objective**. Recompute from the new state and remaining resources. Preserve completed work and flag endangered lines. Never quietly downgrade a requirement to make a route appear successful.

## 4. Discover methods from rules

The planner must generate sequences that were never manually entered as recipes. Guides, demonstrations and player reports supply evidence and hypotheses. The search itself operates on item states and legal transitions.

Consider affix capacity, group exclusion, base restrictions, item-level windows, currency eligibility, order of operations, tag manipulation and modifier blocking. Evaluate applicable interactions among Essences, Omens, catalysts, fracturing, Forgemarks, Bloodmarks, Desecration, corruption and other patch-specific systems. Verify availability and behavior before enabling any system for a class. Preserve failures, refusals and unexpected changes as evidence.

**The discovery requirement is at least one genuinely useful, independently derived crafting strategy that survives adversarial review.** Demonstrate it on a concrete item, compare it with a simpler conventional route, show the advantage and provide a counterexample that breaks it. Record the prior-art search. Independent derivation is demonstrable. A claim that nobody has ever published the method requires stronger evidence.

## 5. Quantify outcomes honestly

When the data permits, calculate the probability of meeting the full target, the probability of an acceptable substitute, the risk of losing a required line, expected attempts and material consumption. Compare how those outcomes change with the starting state and action order. Include the effect of recovery, stopping early and irreversible failure. Report median and practical high-cost outcomes when supported.

Keep observed results, rule deductions, calculated estimates and hypotheses distinguishable. Use [PoE2DB as the primary database](Weights.md) for disputed weights and Craft of Exile as a secondary check. Bind every estimate to a patch, action, eligible pool and stated assumptions. A creator's successful clip, a count of outcome classes or a raw database weight cannot establish an in-game probability.

Where information is missing, give a defensible bound if possible. Otherwise state what is unknown and what evidence would resolve it. A useful deterministic conclusion can stand even when the odds of reaching its starting state are unknown.

## 6. Help an SSF character progress from T1 to T16

Ice Shot Deadeye is the first fully developed build profile. It should support decisions throughout mapping, including early upgrades, transitional equipment and high-end goals.

> I'm entering yellow maps. Here's my current bow. I want a substantial physical damage upgrade without consuming my most expensive crafting currencies.

For a request like this, compare keeping the current item, crafting a spare now and gathering materials for a better route. Identify worthwhile drops, practical targets and when an expensive operation is warranted. Explain the effect of the proposed change on the selected build. Separate weapon damage, skill output, freeze, clear, single-target performance, accuracy, sustain and defenses where relevant. Be explicit about which effects can actually be calculated.

Stash input is optional. Missing currency becomes a material list. No trade purchases, resale assumptions or farming guide are required. An ultra-endgame trade item can define a target without becoming the minimum starting point for an SSF recommendation.

## 7. Keep the engine independent of builds and equipment classes

The same model must power reverse engineering, forward planning, recovery and discovery.

| Layer | Responsibility |
| --- | --- |
| Versioned game knowledge | Bases, modifier pools, tiers, groups, currencies, evidence and patch history |
| Crafting rules | Item state, eligibility, ordered actions, outcomes and irreversible changes |
| Search and probability | Reverse candidates, forward replay, competing paths, resource costs, risks and stopping decisions |
| Item evaluation | Compare outcomes with a baseline using explicit assumptions |
| Build profiles | Define which outcomes matter and how to value them for a particular character |

The crafting rules must work without a selected build. Adding a new build should require a profile and any missing game data. Adding an equipment class should reuse the same search with the appropriate class rules. Neither should require rewriting the planner.

The first release must support bows and quivers in depth and demonstrate the same underlying engine on unrelated equipment such as rings, gloves and boots. Universal coverage of every item and mechanic is the longer-term objective. Publish actual coverage and identify unsupported cases before a player spends currency.

## Release decision

The first release is ready only when a player can complete these tasks in the local app.

- [ ] Paste a desirable finished item and understand its affixes, base requirements and ambiguous contributions.
- [ ] Design a multi-affix objective and obtain realistic complete-item strategies or a specific, well-supported explanation of the constraint preventing one.
- [ ] Compare starting bases, item levels, crafting orders, material requirements, likely outcomes and risks.
- [ ] Follow a recipe through a meaningful miss, paste the result and obtain a revised plan or a justified stop.
- [ ] Compare an SSF upgrade against current gear with or without a stash.
- [ ] Use the same planner on bows, quivers and unrelated equipment without encoding a build into the crafting rules.
- [ ] Inspect a useful independently discovered strategy, its evidence, its advantage and its failure case.

Each major player-facing checkpoint requires independent Claude Fable and Neon swarm review. Resolve material objections or withhold the affected recommendation. Demonstrate the workflows on actual item examples and document limitations. **Progress is measured by decisions a player can now make.** Tests and verification support those decisions. Their volume is not a release milestone.
