# Ice Shot Deadeye SSF · project plan

**The aim is to discover a better craft from the rules, explain why it works and know exactly where it stops working.** A database of guides is useful evidence. The product is a local, inspectable crafting engine with a searchable reference and a way to ask questions in plain English.

## The single model

A state records patch, item class and exact base ID, natural statistics and implicit rolls, item level, rarity, quality, sockets, all explicit lines with source, family, tags, tier and values, remaining capacity, pending effects, protection and terminal flags. Never merge states if the difference could change legality, value or a later outcome. Distinguish base drop level, actual item level, modifier level, equip requirements and map tier.

An action specifies eligible states, cost by currency, ordered operations, removal choices, addition pool, exceptional cases and resulting states. Annotate each assertion with a source, applicable version, evidence strength and counterexample. Model failures and irreversible losses alongside desirable outcomes. Search backwards from a target and replay forwards from each start using these same rules. Only the objective and constraints change between questions.

Keep three questions distinct. Can the game do this? Does it help this character? Is it a good use of SSF resources? Missing currency is a shortfall, not a prohibition. The default is a practical path and a stronger option worth gathering materials for. Keep a working item equipped while developing a spare. Risking a required line must never be hidden inside a success rate.

## Planned workflows

1. **Inspect a drop.** Paste advanced text, submit a screenshot or provide a PoB or ladder item. See the exact base, ambiguities, rollable ceilings, impossible combinations within the checked scope and which finished items can grow from it. Identify which affix makes it worth keeping.
2. **Reconstruct a finished item.** Get compatible explanations of the visible stats, the hardest prerequisites, possible starting states, action orders and achievable substitutes. Show when a unique, implicit or legacy property cannot be supplied by an ordinary craft. Never pretend to know an owner's actual sequence.
3. **Choose a progression upgrade.** Input current gear, skill setup and problem. Tier and stash are optional context. Compare doing nothing, spending now, or collecting a short material list. State the minimum useful change, what the scarce input displaces, what to stop on, and the approximate or bounded chance of beating the current setup if defensible. Distinguish weapon damage, clear, freeze, boss damage, hit chance, sustain and survival.
4. **Run a recipe one click at a time.** Check exact input, material count and before state, give expected outcome classes, explain what is forced and what is random, show a safe stop or recovery for each miss. Recalculate from the actual result. Preserve successful and failed attempts.
5. **Discover methods.** Search across slots and builds for underused bases, level windows, constrained removal, order effects, family conflicts and cheaper substitutes for rare materials. Ask what changes if one affix, level, currency or operation order changes. Show the proof, smallest failure case, alternatives and evidence of practical value.

## How work proceeds

| Stage | Work | Pass condition |
|---|---|---|
| 1. Evidence | Snapshot the 1.0 league and hotfixes. Collect base and modifier data, source IDs, timestamps and negative results. Prioritize bows and quivers. | Any claim traces to versioned evidence. Unknowns remain visible. No silent pre-1.0 imports. |
| 2. Rules | Encode ordinary crafting, tiers, classes, tags, currency eligibility, slot limits, transformations and locks, then league interactions. Verify applicability of each system. | Test both a valid state and a state one change away that fails. Reject an unsupported rule, missing outcome, or unsafe removal. |
| 3. Search | Generate candidate paths, compare both orders, prune unaffordable options under a fixed budget, show extra-material options separately, and replay all branches. | Recover a known craft from the final state without using the recorded recipe. Explain alternate ways to reach the same stats. |
| 4. Value and probability | Compare to current character with pinned PoB where supported. Compute branch costs, success within budget, risk and recovery. Vary uncertain weights. | A hand calculation and independent tests agree. No precise hit rate from a winner montage, unknown denominator or synthetic test. |
| 5. Discovery challenge | Find a bow technique independently, search for prior art across languages, and compare to a simpler conventional alternative. | Show a favorable case, counterexample, explicit SSF benefit and a reproducible 1.0 check. If it only works on implausible starts, label it niche. “No matching prior guide found” is the strongest novelty claim. |
| 6. Progression and breadth | Build a T1–T16 recipe library around common bottlenecks, starting with weapon and quiver, then jewellery, armour, belt, jewels, utility and alternate setups. | Every covered stage offers practical starts, upgrades, fallbacks and stopping points. Coverage is measured by tested decisions. A populated table alone does not count. |
| 7. Release and maintenance | Provide local reference, query tools and conversational access. Retest after changes to data or patch. | Independent reviewers independently challenge each major candidate. Resolve objections, rerun checks and retain revision and evidence. Freeze disputed paths. |

## Research operations

Capture the patch, data source, original terminology and evidence for each interaction. Search across languages and builds. Keep a record of unsuccessful attempts, order dependencies and conflicting results. Test material changes against independent evidence and review major decisions before publishing a recipe.

## Current boundary

The working library, data checks, provisional examples, finite decision logic and probability tests exist. There is no certified end-to-end planner, fully verified recipe set or proven original discovery yet. The first usable release is gated by correct **base selection → legal moves → forward replay → alternatives and risks → benefit on the build** on bows and quivers. The ten best discoveries will be a view of that system, ranked by SSF usefulness and evidence.

[Blueprint](Blueprint.md) · [Progression](Progression.md) · [Source policy](Weights.md) · [Review record](review.md) · [Library](README.md)


[Magic starts and Conquerors crafting](Conquerors.md) ? Include the cost of the starting state, alternatives from either magic side and the option to use league materials before an irreversible fracture. Recheck live rules before promoting any candidate.
