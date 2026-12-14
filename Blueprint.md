# How to discover an SSF craft

**Working blueprint · Path of Exile 2 · Ice Shot Deadeye · 1.0**
One question drives the library. Given the gear and currency already available, which change gets us a meaningful upgrade while leaving the most useful options open? A recipe is one answer generated from this knowledge.

## Work backward from the result

1. **Define a useful finish.** Choose the bottleneck, minimum acceptable result, substitutes, hard constraints and the point where further spending stops. Separate clear, sustained boss damage, burst, freeze, survivability and ability to pay skill costs. Check the whole loadout, including displaced passives and supports. Do not assume the trade setup, level or skill variant.
2. **List every source for each desired effect.** Search every eligible pool, side, item class, base restriction, tier, group and tag. Include equivalent effects on other slots, passives and sockets. Keep natural roll requirements separate from currency requirements and equip requirements. Ask which target is hardest to add later. Prefer to start with that one already present when possible.
3. **Find all legal last moves.** For each move that could supply the missing effect, write the exact state it requires one click earlier. Work backward again until a reachable starting state appears. Bound retries. Compare a route affordable now with an improvement requiring additional materials. Quantify each shortage. Keep alternatives that end slightly weaker with substantially fewer scarce inputs.
4. **Test forward from the actual item.** Track rarity, capacity on each side, every explicit modifier with its group, source and protections, pending effects, allowed transformations and irreversible changes. Preserve a separate inventory of spare items and currency reserves. Unknown state means inspect before acting.
5. **Enumerate every outcome.** First compute what can be removed. For each legal removal, recompute available space and conflicts at the stage specified by the action. Then enumerate what can be added, including lower tiers, returning junk and individually bad rolls. If the evaluation order is unknown, keep the interaction experimental. Include legal failure, rejection and incomplete outcome data. A button accepting an input does not establish the result.
6. **Compare sequences.** Try both orders for each pair. Does one order isolate a disposable modifier, protect a valuable one, exclude a family, preserve a free side, or leave a recovery move available? Does the other order invalidate a step? Save the counterexample. Repeat on other item classes only after validating their own rules.
7. **Decide on the next click.** Include doing nothing. Exclude routes risking a required line. Separate affordable and additional-material paths. Among the rest prefer the least scarce spend that meets the target, with the strongest floor on a miss. Show competing choices if they use different scarce materials. Report separate costs for success, miss and salvage. Record the actual result and recompute before continuing.

## What counts as forcing something?

| Claim | Test that must pass |
|---|---|
| Protected | Every legal branch retains every required property, including equipability. |
| Forced removal | The action must remove a line and exactly one eligible line remains after restrictions. |
| Forced side | Every addition lands on the requested side. No identity or tier follows from that alone. |
| Forced family | Every complete, legal outcome includes the desired family. |
| Forced minimum | Even the worst legal tier and roll satisfies the threshold. |
| Improved odds | Compare matched pools and actions with defensible weights. Merely shrinking a pool may also remove the target. |
| Recoverable | There is a legal, affordable next action for each named failure. Identify what it restores and what is still lost. |

A guarantee requires a nonempty, exhaustive set of outcomes and proven preconditions. A single counterexample defeats it. Unknown branches prevent certification. A deterministic step can be part of a random plan. A deterministic plan from an exceptionally rare starting state must disclose the prerequisite.

### A generic test of the method

Suppose a verified operation removes one eligible modifier from a chosen side and adds a named family. There is one disposable line on that side and two valuable lines on the other. Check that removal and addition are both legal, and that the family fits after removal. If an extra roll adds a valuable line to the removal side first, there are now two candidates. The same operation could destroy the new line. If the lone line was valuable all along, the original sequence guarantees a loss. This is a logic test, not evidence that any particular currency supports the operation.

## How new knowledge enters the library

- **Discover.** Search by interaction, action name, failure message, modifier group and synonyms across languages and builds. Pull from videos, small channels, streams, comments, community experiments and patch notes. Capture failures, cuts, before and after text, timestamp, version, source language and what was actually inspected. Dedupe cross-posts and shared footage.
- **Separate the jobs of the sources.** Official changes set version boundaries. Game data supplies candidates. Craft of Exile supplies a second model to challenge. Evidence of a click tests behavior. PoE Ninja shows actual loadouts by league, level and variant. Path of Building estimates the change to the character when supported. None can substitute for all the others.
- **Codify.** Store one falsifiable claim per rule. Keep scope, preconditions, effect, exceptions, evidence, unknowns, counterexamples, dependents and next test together. Separate observed results, applicable text, deductions, tentative hypotheses and rejected methods. Distinguish evidence from repeated commentary on the same source.
- **Stress test.** Try a full side, an empty side, a protected line, one and two removal candidates, a duplicate family, an item level on either side of a breakpoint, reversed order, missing resources and the cheapest near miss. Test on an expendable state first. Leave uncertain results open.
- **Review and maintain.** At each major release Independent reviewers independently challenge evidence, legality, branch coverage and SSF value. Address objections and recheck material changes. Save the reviewed revision and scope. A changed patch, conflicting observation or altered dependency reopens every affected recommendation. Earlier patches remain discovery leads only.

## Economics without trade

Charge each currency, base and recovery item separately. Reserve scarce inputs for alternative slots where relevant. Compare usable upgrades, preservation of the current loadout and cost of another attempt. Do not invent an exchange rate. For random routes report known branch costs and unknown odds explicitly. Only compute repeated-attempt statistics when the full distribution and restart state are justified. A montage supplies neither. Keep an attempt log including failures.

## What a future answer should look like

**Keep / improve / set aside** and the reason. **Starting checks** with exact requirements and missing information. **Next action** and the currency consumed. **What is forced** and what can miss. **Branches** for success, acceptable miss, recovery and stop. **Remaining spend** by resource. **Evidence** with revision, sources, limitations and review status. If the evidence cannot support a safe action, explain exactly which missing test would change the decision.

[Research library](README.md) · [Review ledger](review.md) · [Rule register](data/rules.json) · [Offline setup](README.md)

## One core, many questions

The durable object is a versioned model of item changes. Every operation takes a complete relevant state and produces a set of possible successor states, with material use, evidence, restrictions and unresolved behavior attached. The same rule is indexed by input and output. A reverse query asks which legal actions could have produced this result. A forward query asks what those same actions make reachable. Reverse lookup never implies that an action can be undone in the game.

Keep game legality separate from evidence confidence, character utility and personal inventory. A missing currency changes which route we can afford. It does not change the underlying game rule. An aspirational item is one target state. A progression goal is a set of states satisfying the character's needs. Other queries include which bases to keep, whether order matters, when to stop and which new experiment would eliminate uncertainty.

The most important distinction is between **can happen**, **must happen**, **cannot happen** and **unknown**. Every positive route needs a valid forward replay. Every guarantee needs all possible branches to pass. A negative conclusion needs an exhaustive search in a stated scope or a rule proving a conflict. Missing data never counts as impossibility.

[Applications and T1–T16 progression](Progression.md)


[Magic starts and Conquerors crafting](Conquerors.md) ? Include the cost of the starting state, alternatives from either magic side and the option to use league materials before an irreversible fracture. Recheck live rules before promoting any candidate.
