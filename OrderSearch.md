> **Held research tool.** Consult [review](review.md). Nothing here is a recipe, a recommendation or a probability. Every rule it uses is held. No subsequent crafted addition is assumed after an Essence.

# Order search · item states and action orders · 1.0.0b

[tools/order_search.py](tools/order_search.py) takes one exact bow or quiver state and a set of named additional modifiers. It enumerates every modelled outcome of each supported action, in each order, and reports which orders reach the targets, which stop short and why. It reads the local snapshot read-only, uses the Python standard library only and never touches the network or the game.

It answers one question: **does the order of clicks change what can happen to this item?** It does not say how likely a branch is, whether the result helps the character or whether the materials are worth spending.

## What a state holds

Patch, class, exact base ID, actual item level, rarity, corruption flag, origin and every explicit line. Each line records side, family, possible modifier levels, source (natural, observed, random, essence, perfect_essence, corrupted_essence), crafted flag, crafting material and a keep flag. Side occupancy and capacity come from the lines: magic 1P 1S, rare 3P 3S. Two states that differ in any of these are never merged.

Two ways to make a start.

- `magic_start(snap, base, ilvl, lines)` is a natural magic item with one or two lines. The base must resolve to one ordinary record, the item level must reach its drop level and each line must be one ordinary tier at or below the item level.
- `observed_rare(snap, base, ilvl, lines, evidence=...)` is the constrained alternative start: a rare the player already holds. Every line needs an explicit `keep` or `disposable` role and must be an ordinary uncrafted tier. A reference to the observation is mandatory. Fractured, desecrated, marked or crafted lines are refused. The engine does not model how the rare was obtained, what it cost or how often such a state appears, and says so in every result from it.

A target is a family, an optional minimum modifier level and an optional `via` material. Four Perfect Essences share the family `MartialWeaponGainedDamage`, so use `target_from_material` when only one exact guaranteed line counts. A line is **protected** when it is marked keep or when it meets a target. A random line added on the way is unprotected unless it meets a target.

## Actions and their evidence

| Action | Model | Evidence in the snapshot | Grade |
|---|---|---|---|
| Orb of Augmentation | Magic with one line. One class per eligible family on the empty side | Tooltip text in `league_materials` | `snapshot_text` |
| Regal Orb | Magic to rare. One class per eligible family on either side | Tooltip text, recipe Q03 | `snapshot_text` |
| Greater Essence of Abrasion, Haste, Ice on bows | Magic to rare. Adds the listed line, marked crafted | Tooltip text, recipes B01 to B03 | `snapshot_text` |
| Dextral Crystallisation + Perfect Essence of Ice on bows | Rare. Removes one suffix, adds the listed prefix, marked crafted | Recipe B06, rules `remove-side` and `crafted` | `register` |
| Sinistral or Dextral Crystallisation + Essence of Hysteria on quivers | Rare. Removes one line on the omen side, adds the listed prefix, marked crafted | Recipes Q01 and Q02 | `register` |
| Any other essence, Perfect Essence, Corrupted Essence or Alloy row. Any omen pairing without its own recipe row. No omen | Same mechanics, traced as a lead | Class pool row only | `pool_row` |

Evidence is matched exactly. A tooltip covers its own currency. A recipe row covers its own material, omen and class. Nothing transfers to a weaker essence tier, to another class or to the other omen, in line with rule `class`. A `pool_row` action is traced and returned with `status: UNSUPPORTED` and a `would_be` field. It never supports a positive status. A caller can pass `extra_evidence={action name: reference}` after recording a real observation. That grade is `caller_supplied` and is printed on the route. Pass `accept=('snapshot_text',)` to refuse register deductions too.

The register rows describe one occupancy each. Applying the same material, omen and class to other occupancies is this module's deduction from `remove-side`, capacity and family. It is held like the rows themselves.

## Why an action is refused

| Kind | Meaning | Examples |
|---|---|---|
| `ILLEGAL` | Conflict with a snapshot rule | Wrong rarity. Family already present on a line that survives. Addition side still full after removal. No line for the class in the pool |
| `CONSERVATIVE_BLOCK` | Planning rule with unobserved enforcement | Any guaranteed line on an item that already has a crafted line. Rule `crafted` |
| `MISSING_EVIDENCE` | Behaviour unknown | Listed line level above item level. Empty removal side. The removable line holds the incoming family. A material with several candidate lines. No-omen removal where only some branches leave a slot |
| `FORBIDDEN_LOSS` | A modelled branch removes a protected line | Reported with the line and the count of losing branches. One good branch never hides it |
| `UNSUPPORTED` | No evidence record at an accepted grade | Reported as a lead |
| `OUT_OF_SCOPE` | Corrupted item | No modification is modelled |

Unknown is never reported as impossible. A search with no positive route returns `UNRESOLVED` when any open kind was met and `NO_ROUTE_IN_SCOPE` only when every obstacle was a rule conflict, a forbidden loss or the step bound.

## Complete outcomes and projections

| Status | Test |
|---|---|
| `DETERMINATE_COMPLETE` | One forced chain. Every line of the final item is identified. All targets met. No protected line lost |
| `COMPLETE_ALL_BRANCHES` | A random addition or a choice among several removable lines exists. Every enumerated branch still meets the targets |
| `PROJECTION` | Some enumerated branches meet the targets. The others stop with the item intact and the missing targets listed |

Each random step returns `outcome_classes` with a `count` and its `members`. Counts are numbers of modelled family and tier-band classes. They are not odds. The output holds no weight, rate or expected cost, and a test asserts that no number in it is fractional.

## Material shortfall

Pass `stock={material: count}`. Each route then lists `materials_worst_branch` and `shortfall`. Shortfall orders routes of equal status. It never changes a status or removes a route. Owning nothing leaves every status unchanged.

## Paired counterexamples

`python tools/order_search.py --demo` prints these as JSON. Each pair changes one thing. The rare states are demonstration states, not observations.

| Pair | One change | Result |
|---|---|---|
| Ironwood Shortbow i70, flat physical prefix, target attack speed at level 30 or above | Augment before Greater Haste | Essence first is `DETERMINATE_COMPLETE`. Augment first is `PROJECTION`: of 17 classes, attack speed 1, 11 or 22 lands in one and Greater Haste is then `ILLEGAL` by family. One class rolls 30 or 37 itself |
| Same bow, local physical prefix, target flat physical 60 | Augment before Greater Abrasion | Still complete in every branch. The new line is a suffix and cannot hold the prefix family |
| Warmonger Bow i77, targets flat physical 60 and the Perfect Ice line | Flat physical crafted by Greater Abrasion instead of natural | Natural rare is `DETERMINATE_COMPLETE`. Essence then Perfect Ice is `HELD_BLOCKED` by `crafted` at step 2 |
| Rare Warmonger 2P1S, disposable suffix | Add a kept attack speed suffix | `FORBIDDEN_LOSS`. One of two removal branches destroys it |
| Same rare | Third prefix already present | `FAILS`. No prefix slot after a suffix removal |
| Same shape on Ironwood | Item level 70 instead of 77 | `UNKNOWN`. Perfect Ice lists level 72 and the gating rule is unproven |
| Rare Primed Quiver i65, junk prefix, two kept suffixes, Hysteria | Dextral instead of Sinistral | `FORBIDDEN_LOSS` in every branch |
| Same quiver | No omen | `FORBIDDEN_LOSS` in two of three branches, and unsupported as well |

The search example in the same output starts from a magic Warmonger i77 with a kept 155–169% physical prefix and a disposable suffix, and asks for flat physical 60 plus the Perfect Ice line. Greater Abrasion is legal and reaches flat physical, then cannot continue: `NO_PROGRESS`. The only positive route is a Regal `PROJECTION` in which one class of 23, a natural flat physical tier at 60 or above, leaves the crafted slot free for Dextral plus Perfect Ice. Asking for the Perfect Ice line alone gives `COMPLETE_ALL_BRANCHES` through Regal across all 22 classes, because no ordinary line can occupy that family and the magic item cannot fill the prefix side. Marking the suffix as keep turns the same request into `NO_ROUTE_IN_SCOPE`. These are statements about the model. None has been executed in 1.0.

## API

```python
from order_search import *
snap = Snapshot.load()                                   # read-only, checks the patch gate
start = magic_start(snap, 'Warmonger Bow', 77,
    [('LocalPhysicalDamagePercent', 75), ('LifeGainedFromEnemyDeath', 77, 'disposable')])
targets = [Target('PhysicalDamage', 60), target_from_material(snap, 'Bows', 'Perfect Essence of Ice')]

result = search(snap, start, targets, max_steps=4, stock={'Regal Orb': 1})   # JSON-ready dict
eng = OrderSearch(snap, targets)
one = eng.replay(start, [essence('Greater Essence of Abrasion'), rare_essence('Perfect Essence of Ice', 'dextral')])
pair = eng.compare((start, [REGAL]), (start, [essence('Greater Essence of Abrasion')]))
step = apply(snap, start, REGAL)                         # outcomes or a Refusal for one click
```

- `search` returns `schema`, `patch`, `release`, `status`, `positive`, `start`, `objective`, `bounds`, ranked `routes`, `open_questions`, `blockers`, the `rules` it cited and `caveats`. Each route carries its evidence grade and references, worst-branch steps and materials, shortfall and nested `outcome_classes`. Rejected actions carry `reason.kind`, `reason.rule` and `reason.detail`.
- `replay` applies a fixed order on every branch and returns `leaf_classes` with the result, the step, the reason and an example state. `compare` pairs two cases and lists `why_not_complete` for each.
- `logic_moves` exports one fixed order as field-compatible records for `logic.Move` with a resource order. Every move is marked non-exhaustive and no trust grade is supplied, so `logic.Model` answers `UNKNOWN` until an external trust map exists.
- Command line: `python tools/order_search.py --base "Primed Quiver" --ilvl 65 --rare "trial row 3" --line IncreasedAccuracy 58 disposable --line IncreaseSocketedGemLevel 5 keep --line IncreasedAttackSpeed 60 keep --via "Essence of Hysteria"`. Use `--target FAMILY:LEVEL`, `--stock NAME=COUNT`, `--steps N` and `--all-materials` as needed.

`Snapshot` can also be built by hand from `Tier`, `Line`, `Base` and `Evidence` records. The tests use that for synthetic edge cases.

## Caveats

- **Held.** A positive status means every modelled branch passes under held rules. It is not an admission under the five criteria in [review](review.md). No route here has been reproduced in the client or challenged by independent reviewers.
- **Bounded negatives.** `NO_ROUTE_IN_SCOPE` holds for the step bound, the listed actions and this snapshot only. Exalted Orb, Chaos, Annulment, Transmutation, Jawbones, Forgemarks, Bloodmarks, fracturing, sockets and quality are not modelled.
- **Removal model.** One outcome per removable line on the omen side. Whether crafted lines are removable never arises, because an item with a crafted line is blocked first. Uniform selection is not assumed and not needed.
- **Random additions.** One class per eligible family from the ordinary pool at or below the item level, split at each target threshold. Completeness depends on the 241-row pool snapshot. The twelve raw-1 weights and all other weights are unused.
- **Levels.** A crafted line's listed level is compared with natural tier levels of the same family for `min_level`. Roll values inside a tier are not tracked. The base implicit is not checked against explicit families.
- **Essence level gating.** A listed level above the item level stops the route as unknown. A listed level at or below the item level is treated as accepted, which is itself unproven.
- **Patch.** The loader refuses a snapshot whose review gate and material snapshot disagree. It does not fetch the live feed. Run [recheck_starts.py](tools/recheck_starts.py) before a new ingest.
- **Scale.** Depth is capped at 8 steps. Results are deterministic for a given snapshot.

## Tests

`python tools/test_order_search.py` runs 24 tests. Sixteen use the 1.0.0b snapshot: exact evidence coverage, start validation, the eight pairs above, family conflicts by surviving line, unsupported and caller-supplied evidence, exact-line targets, scope guards, JSON round trip, determinism and the `logic.Move` bridge. Eight use invented families: shortfall ordering, tier bands, one and two removal candidates, a met target becoming protected, the second guaranteed line, the depth bound, a snapshot with no evidence records and state invariants.

[Plan](Plan.md) · [Blueprint](Blueprint.md) · [Review ledger](review.md) · [Magic starts](Conquerors.md) · [Routes](routes.md)
