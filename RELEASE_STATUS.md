# First-release status

**Open · Research prototype · 1.0.0b**
The [agreed minimum](FIRST_RELEASE.md) defines completion. Running the workbench, publishing a branch or passing software checks does not establish that the underlying craft works. The [evidence ledger](review.md) governs which routes can be recommended.

## Reconstruction and retry budgets

Recreate can price the remaining steps from a confirmed checkpoint, compare an existing special-source rare or an ordinary-tag equivalent with the proposed full order, price opening magic starts from normal bases, budget repeated Well attempts, and evaluate branch-dependent spend quantiles (p50, p90, p95) and finite currency budgets via seeded Monte Carlo. Read [how the inputs and limits work](RetryBudget.md). The saved sample covers 100 SSF Deadeye exports and 1,423 distinct rare and magic item texts. These are projected orders, including unverified outcomes.

| Best available explanation | Distinct items |
| --- | ---: |
| Equipment order from its stated start | 916 |
| Flask, charm or jewel path, including conditional outcomes | 447 |
| Conditional source order (multi-Forgemark, below-drop-level, special base, historical pre-1.0 rune, or over-level special source) | 33 |
| Equipment requiring survival through corruption | 19 |
| Alternative target or catalyst quality hypothesis required | 7 |
| Finish only from an existing rare with the special affixes (mixed Bloodmark + ordinary fracture) | 1 |

Actual server rates for unresolved pools, repeatable acquisition of starting items and universal reconstruction remain open. Explicit-only alternatives and held starts do not count as full reproductions of the pasted item.

## Craft guide

Design and Continue open with a [click-by-click guide](CraftGuide.md) (`tools/craft_policy.py`, `tools/craft_guide.py`, `POST /api/guide`). It solves the whole craft from a normal base or a pasted item: additions, Chaos, Annulment, directional Omens, Whittling, fracturing, matching Essences and starting over. It reports averages, cost drivers, replays against a limited stash, and a stress test of two unpublished rules.

The odds are calculated from snapshot weights, with Craft of Exile beta values where the main source has none. No result has been tested in game. Desecration, Forgemarks and exact rolls are not modelled.

## Strategy discovery and empirical observations

- **Strategy discovery (`tools/mdp_planner.py`, `POST /api/discover`)**: Automatically evaluates item-level windows, lower-grade vs higher-grade Exalted Orb dominance (under both `'highest'` and `'all'` floor-exception rules), capacity manipulation (deliberate opposite-side filler to eliminate directional Omens), and single/compound family blocking across any supported equipment slot.
- **Empirical observation framework (`tools/observations.py`, `POST /api/observations`)**: Evaluates aggregate crafting trials and 3-choice reveal window logs with patch-compatibility provenance, Wilson 95% and Beta credible intervals, Plackett-Luce MM weight inference with bootstrap 95% CIs, uniformity goodness-of-fit diagnostics, and the documented pre-1.0 563-window ring desecration study (explicitly marked uncalibrated for 1.0.0b).

## Earlier milestone

| Player decision | Available at e487b6f | Work required for acceptance |
| --- | --- | --- |
| Recreate a finished item | Supported English bow and quiver tooltips can yield tier-equivalent routes. | Turn alternative readings into editable objectives. Show the unresolved lines, minimum levels and tradeoffs of each interpretation. |
| Design a full item | Pick three to six ordinary tier targets and optional goals. | Support roll thresholds and alternatives. Show the constraints on starts and all consequential misses. |
| Choose between strategies | Compare base requirements, ordinary tiers, conditional mark floors and no-miss material counts. | Replay steps against a common state. Compare material use by branch, include starting-item difficulty and distinguish unknown weights from verified outcomes. |
| Continue after a miss | The craft guide gives a next click after every modelled outcome, from a normal base or a pasted item. Checked against replays, not in game. | Demonstrate a complete run with a meaningful miss. Explicitly distinguish safe stops, replacement risk and restart on a spare. |
| Progress through maps | Compare Ice Shot weapon inputs, keeping the current bow and gathering finishers. | Compare realistic starts across the mapping progression. Explain omitted gear effects and preserve alternatives that a scarce inventory changes. |
| Transfer to other slots | The design engine has bow, quiver, ring, boot and glove examples. | Demonstrate unrelated item workflows through the same state transitions. Surface unsupported classes and special pools. |
| Discover a better method | Full-slot side-control deduction exists in the planner. | Show one reproducible advantage, a simpler baseline, a failure case, evidence, prior-art search and independent challenges. |

## Candidate decisions under review

- [When to spend a directional Omen](SideChoices.md) compares waiting with choosing a fixed side on the same rare item. The five-affix bow example shows both a saving and a branch with no saving. No probability or novelty claim is attached.

## Work in progress after the redesign

1. Connect the finished item to the editable target and let a player carry that goal into recovery.
2. Show how an action changes available slots and useful next moves. Compare fixed orders with choices made after seeing the roll.
3. Audit the action wording and allowed outcomes against the pinned patch. Hold plans that depend on unsupported rules.
4. Run independent Fable and Neon challenges on the integrated candidate. Address material objections or withhold affected paths. Record each accepted decision with a reproducible example before checking off the release agreement.

This page tracks scope. It is not a live agent dashboard.
