# Finite-budget probability model

`tools/probability.py` turns a chance tree that **you supply in full, with evidence**
into exact probabilities and material counts under a finite budget.
`tools/test_probability.py` checks it against answers worked out by hand.

It contains **no Path of Exile 2 rates**. It makes no claim about any game release,
patch or mechanic. Every number in the module, its demo and its tests is synthetic
and labelled `SYNTHETIC`. The module is arithmetic; the odds are your responsibility.

Pure Python standard library (`fractions`, `collections`). No network, no files, no
randomness.

```
python tools/test_probability.py     # 18 tests, exact equality throughout
python tools/probability.py          # small synthetic demo report
```

## The model

| Piece | Meaning |
|---|---|
| `State(name, value, actions)` | A situation the item can be in. `value` is what the run is worth if it ends here (any exact number; you choose the scale). |
| `Action(name, cost, outcomes)` | One chance step. `cost` is `{material: whole units}`, at least one unit in total. |
| `Outcome(to, p, evidence)` | With probability `p`, go to state `to`. `evidence` is a required, non-empty label saying where `p` came from. |
| `Tree(start, states)` | The validated set of states. Loops are allowed (retry, recover, re-roll). |
| policy | `policy(state, remaining) -> action name or None`. `None` stops. It sees the remaining budget, so it can adapt. |
| `evaluate(tree, budget, policy)` | Returns a `Result`: the exact distribution of where runs end and what they spent. |

`table_policy({"base": "craft", "bricked": ["repair", "cheap_repair"]})` covers the
common case: one action per state, or a preference list where the first affordable
action is taken. States not in the table stop.

### How it computes

`evaluate` starts with probability 1 on (start state, full budget) and pushes mass
forward through every reachable (state, remaining budget) pair. Every action costs at
least one unit, so the total units remaining strictly falls and the walk always ends.
Nothing is sampled and nothing is rounded: all values are `Fraction`.

A run ends in one of three ways, and the result keeps them apart:

- `stopped` — the policy returned `None`.
- `unaffordable` — the policy wanted an action the remaining budget cannot pay for.
- `unknown` — the run hit probability mass that was not supplied (see below).

### What you can ask a `Result`

- `prob_at_least(threshold)` — `Interval` for P(final value ≥ threshold).
- `prob_where(predicate)` — the same for any test on the final state.
- `expected_spend()` — `{material: Interval}` of expected units consumed.
- `spend_distribution(material)` — exact `{units: probability}` plus the unknown mass.
- `terminal_distribution()` — `{(state, reason): probability}`.
- `terminals` — every ending with its exact spend vector, for anything else.
- `unknown_mass`, `evidence` (labels actually used), `synthetic`, `report()`.

## Missing probability mass

If an action's outcomes sum to less than 1, the remainder is **not** renormalised away
and **not** assumed to be failure. It becomes an explicit `unknown` ending, and every
answer is an interval:

- `lo` — the unknown mass never meets the threshold and spends nothing more.
- `hi` — the unknown mass always meets the threshold and spends all it had left.

For a threshold probability, `hi - lo` equals `unknown_mass` exactly: the chance of
ever reaching an outcome nobody supplied. If that interval is too wide to decide, the
honest conclusion is "the evidence does not settle this", and the fix is more evidence,
not a guess.

Outcomes summing to more than 1 are an error.

## Threshold uplift against a baseline

`threshold_uplift(plan, baseline, threshold)` returns the interval for
P_plan(value ≥ T) − P_baseline(value ≥ T). The baseline is whatever you choose: another
`Result` (different policy, budget or tree), an `Interval`, or an exact probability.

Bounds are combined worst-against-best (`plan.lo − baseline.hi`, `plan.hi − baseline.lo`).
That is valid however the two unknown masses relate, and it is deliberately wide. Read it
as:

- whole interval above 0 — the plan is better on the supplied evidence;
- whole interval below 0 — the baseline is better;
- straddles 0 — not decided.

The synthetic demo shows the third case: with 1/10 of the mass missing, "does 2 scrap for
recovery help?" comes out as roughly [−0.04, +0.31].

## Why `1 − (1 − p)^n` is often wrong

`naive_repeat(p, n)` is included only for comparison. It is exact when you make `n`
identical, independent attempts that are all guaranteed to happen. Crafting usually
breaks each of those conditions:

1. **A failure can change the state.** If a bad result bricks or downgrades the item,
   the later attempts do not happen, or happen with different odds. Synthetic test:
   success 1/4, brick 1/4, no change 1/2, three attempts. Exact answer 7/16 ≈ 0.44;
   the formula says 37/64 ≈ 0.58.
2. **`n` is not fixed.** The number of attempts depends on the budget, on what recovery
   costs, and on which materials run out first. Recovery often costs a *different*
   material, so "how many tries do I get" is itself random.
3. **You stop adaptively.** Stopping at "good enough" or pushing on for "great" changes
   both the success chance and the spend. Which is better depends on the threshold (see
   the `AdaptiveStop` tests: pushing on gains 3/8 at the high threshold and loses 1/4 at
   the low one).
4. **Success is often a sequence.** Needing step A then step B, where a failed B undoes
   A, is not a single `p`.
5. **Attempts differ.** Different actions have different odds and costs; one `p` cannot
   stand for them.
6. **`p` may be incomplete.** The formula silently treats everything that is not success
   as "try again". Unsupplied outcomes belong in a bound, not in the retry branch.

The first `IidCase` test confirms the module agrees with the formula when its conditions
really hold, so a disagreement elsewhere is the model, not a bug.

## What is not modelled, and why

| Not modelled | Why | What to do |
|---|---|---|
| Real drop, craft or weight rates | None are verified here; inventing them would defeat the purpose. | Supply them with an evidence label. |
| Whether the evidence is good | A label is recorded and reported, not judged. | Review `result.evidence` by hand. |
| Uncertainty in a supplied `p` (sample error) | Only *missing* mass is bounded. A wrong `p` gives an exact wrong answer. | Evaluate at the low and high end of your range and compare. |
| Actions that give materials back, or cost nothing | The finite-budget guarantee and the spend upper bound both rely on every action consuming something. | Model the net cost, or split into states. |
| Gathering materials (drops, time, trading) | The budget is a given. SSF acquisition is a separate question. | Run several budgets. |
| Hidden state and history-dependent odds | Odds depend only on the current state. | Put the history into the state name. |
| Finding the best policy | A search would hide choices; the module evaluates the policy you write. | Evaluate candidates and compare with `threshold_uplift`. |
| Fractional costs, floats | Floats are refused so results stay exact and reproducible. | Use `"1/20"`, `"0.05"` or `Fraction`. |
| Correlation between plan and baseline | Uplift treats them as separate runs. | The interval is still valid, only wider. |
| Value of leftover materials | `value` belongs to the final state only. | Read `expected_spend()` alongside it. |

Scale: the work grows with (number of states) × (product of the budget counts). It is meant
for hand-sized trees and budgets, not thousands of units across many materials.

## Minimal example (synthetic)

```python
from probability import Action, Outcome, State, Tree, evaluate, table_policy, threshold_uplift

EV = "SYNTHETIC example odds"
tree = Tree("base", [
    State("base", 0, [Action("craft", {"orb": 1}, [
        Outcome("done", "1/4", EV), Outcome("bricked", "1/4", EV), Outcome("base", "1/2", EV)])]),
    State("bricked", 0, [Action("repair", {"scrap": 2}, [Outcome("base", 1, EV)])]),
    State("done", 10),
])
policy = table_policy({"base": "craft", "bricked": "repair"})
plan = evaluate(tree, {"orb": 2, "scrap": 2}, policy)
base = evaluate(tree, {"orb": 2}, policy)

plan.prob_at_least(10)             # Interval(7/16, 7/16)
plan.expected_spend()              # orb 7/4, scrap 3/4
threshold_uplift(plan, base, 10)   # Interval(1/16, 1/16)
```
