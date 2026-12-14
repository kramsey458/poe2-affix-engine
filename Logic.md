# The bounded solver

**Contract and limits · [tools/logic.py](tools/logic.py) · tests in [tools/test_logic.py](tools/test_logic.py)**

The solver answers one question about a finite set of supplied transitions. From this state, with this stock and this many clicks, can the target happen, and must it happen? It holds no game rule. Every test uses synthetic fixtures. Nothing here is a recipe, a probability or a release.

## What goes in

- **`Move(before, action, after, cost, exhaustive, evidence, patch)`**. `after` is a tuple of distinct state names that are each known to be reachable. `cost` is one nonnegative integer per resource, paid up front. `exhaustive` says that `after` is the full outcome list.
- **`Model(patch, resources, moves, trusted=, closed=, states=)`**. `trusted` maps each exact `Move` to `'verified'` or `'observed'`. The grades are copied when the model is built. `closed` maps a state to the audit reference for its complete action list. `states` names states that no move mentions, such as a closed dead end.
- **`solve(start, goal, budget, steps, allowed, limit=256, work=200000)`**. `goal` and `allowed` are pure predicates on a state name. Each is called once per state.

Malformed input raises `ValueError`. That covers a generator, list, set or bare string where a tuple is required, a boolean where a count is required, blank names and evidence, duplicate outcomes, a subclass of `Move`, a closed state the model does not know, and a string or mixed collection passed as reverse targets.

## What a move may prove

| Record | Can enter a plan | Effect on the answer |
|---|---|---|
| Verified and exhaustive | Yes | The only kind of move a plan may contain. |
| Verified or observed, not exhaustive | No | Keeps both questions open. If a listed outcome is forbidden, the move is unsafe. If a listed outcome can no longer be guaranteed, the move cannot give a guarantee. |
| Observed and exhaustive | Rejected | An observation cannot certify a complete outcome list. |
| Not in the trust map | Rejected | If one is forced into the model after construction, it is ignored as a proof and reported as `untrusted move`. |

An observed move never produces `POSSIBLE`. Its listed outcome may be the target, but the unlisted outcomes may be unsafe. It stays a lead.

## What comes out

`Result.status` keeps the four original labels. Two further fields carry the two questions separately. Each is `YES`, `NO` or `UNKNOWN`.

| `can` | `must` | `status` | Meaning |
|---|---|---|---|
| YES | YES | GUARANTEED | A safe policy reaches the target on every branch. |
| YES | NO | POSSIBLE | A safe favourable path exists. No policy can force it within the bounds. |
| YES | UNKNOWN | POSSIBLE | A safe favourable path exists. A missing fact could still give a guarantee. |
| UNKNOWN | NO | UNKNOWN | No proven path. A guarantee is already refuted. |
| UNKNOWN | UNKNOWN | UNKNOWN | Nothing proven either way. |
| NO | NO | IMPOSSIBLE | No safe policy under the returned bounds and the trusted rules. |

Other fields:

- **`guaranteed`** and **`possible`** list every nondominated `Option(need, steps, plan, toward)`. For a guarantee, `need` is the stock that covers the worst branch at every step. For a favourable path, `need` is the spend along that path and `toward` is the outcome it relies on. Two routes that use different materials are both kept. No exchange rate is applied.
- **`plan`** is the plan of the first option, in the order the resources were declared. It states no preference. It is `'stop'` at the target, otherwise `(Move, Branches)`. `Branches` is a read-only table from each outcome to its own `Result`, computed with the stock actually left. An unknown or failed branch keeps its own status, reasons and notes.
- **`notes`** are `(state, action or None, reason)` records. They name the exact state or move behind each reason. `reasons` is the same list without attribution.
- **`complete`** is `False` when a cap was hit.

Reasons: `forbidden state`, `depth limit`, `budget`, `open action list`, `incomplete outcomes`, `possible forbidden outcome`, `closed with no moves`, `untrusted move`, `no trusted route at any depth or budget`, `search truncated`, `work limit`, and on `POSSIBLE` the reminder `safe witness only, no odds or guarantee inferred`.

A `NO` is always relative to the trusted rules and the allowed states. If the reasons include `budget` or `depth limit`, it is also relative to those bounds. If they include neither, a larger budget or depth cannot change it. Reasons and notes cover every alternative that was searched, so a `GUARANTEED` result can still carry notes about routes it did not take.

## Choices the solver makes

- **Cost.** A route that needs more of one material and no less of any other is dropped. The result does not depend on the order in which moves were supplied. The alternatives available at a smaller stock are exactly those at a larger stock that still fit.
- **Cycles.** A sure plan never returns to a state it has left. A favourable path never repeats a state. A retry appears as one click, with the same state shown again as a fresh decision at the reduced stock.
- **Consistency.** Following `plan` from a sure option stays inside that option's `need`. Each branch is pointed at its own alternative that fits.
- **Dead regions.** Before the search, the solver finds states from which the trusted rules reach neither a target nor an unknown. Those return `IMPOSSIBLE` with `no trusted route at any depth or budget`, and a closed loop is not reported as a depth problem.
- **Caps.** `limit` caps each internal list of alternatives. `work` caps the number of state, stock and depth records. If either is hit, every `NO` in the affected search becomes `UNKNOWN`. A positive answer found under a cap is still a real plan. The list of alternatives may then be incomplete.

## Reverse leads

`predecessors(targets, steps)` returns `Leads`. `pairs` is unchanged: `(target, move)` for each known incoming edge, nearest first. `leads` adds, per edge, `distance`, the trust `grade`, `proof` (whether the move could ever enter a forward plan) and `detour` (the edge starts in a state already at least as near). `bare` lists explored states with no known incoming edge. `cut` lists states found but not expanded because of the step bound. `coverage` is always `'UNKNOWN'`.

A lead is one edge. Leads ignore budget, allowed states and the start, and a set of leads within the step bound can describe a route that is longer than the bound. Only a forward `solve` confirms a route. An empty result never means that no last move exists.

## Changes to the interface

Existing calls keep working. All new `Result` and `Leads` fields have defaults. Three behaviours changed:

1. Outcome tables in a plan are read-only `Branches` objects, not dictionaries. Indexing and iteration are the same.
2. A plan shows the cheapest nondominated first move, not the first move that happened to pass. `reasons` now covers all searched alternatives.
3. Input that used to slip through now raises `ValueError`: duplicate outcomes, a subclass of `Move`, a non-dictionary `closed` or `trusted`, a generator of moves, blank target names.

## Residual limits

1. **No game knowledge.** The model contains only what the caller supplies. Trust is an allowlist by value, not authentication. A wrong `verified` record gives a wrong proof.
2. **Safe stop everywhere.** Every allowed state is treated as an acceptable place to stop. A state that is tolerable only if a funded repair follows cannot be expressed. Forbidding it rejects the funded repair route. Allowing it accepts an unfunded gamble as safe.
3. **Fixed upfront costs.** No branch-dependent cost, refund, salvage credit or shared reserve. `need` on a favourable path is the best case. The miss floor is read from the branch results, not summarised.
4. **No odds.** Listing an outcome says it can occur. Nothing about frequency is inferred, and duplicate outcomes are rejected so that multiplicity cannot be read as weight.
5. **Display order is not a preference.** `plan` follows the declared resource order. Incomparable alternatives need a decision from the player. Steps are a tie-break only, so a faster route that costs more is not listed.
6. **Favourable paths that become certain.** When the relied-on branch of a favourable path is itself guaranteed with the stock left, the display continues with that sure policy. Its worst case can exceed the option's best-case `need`.
7. **`depth limit` is local.** It marks a state where the search ran out of steps and the rules do not rule out progress. It does not promise that one more step succeeds.
8. **Reverse search has no closure.** There is no audit of incoming edges, so a negative reverse conclusion cannot be certified. Leads carry no route, budget or safety check.
9. **Size.** The search keeps one record per state, stock and depth. Many resources with large budgets can reach the `work` cap. The answer is then `UNKNOWN`, never a false negative. Depth is capped at 80.
10. **Purity is assumed.** `goal` and `allowed` are called once per state within one solve. The solver cannot detect a predicate that depends on history.
11. **Tampering is out of scope.** A move appended to the model's tables after construction is caught when it lacks a grade. Deliberate mutation of frozen records is not defended against.

Reviews that these changes respond to are kept with the private project record. This page claims no review status for the solver. [Blueprint](Blueprint.md) · [Progression](Progression.md)
