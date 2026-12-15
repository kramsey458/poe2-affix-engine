> **Held research tool.** Consult [review](review.md). Nothing here is a recipe, a recommendation or a probability. A replay explains a route the planner already built. It never changes the route's grade.

# Route replay · click-by-click state for complete plans · 1.0.0b

[tools/route_replay.py](tools/route_replay.py) rebuilds a [complete()](tools/whole_item.py) plan as one structured step per click. It derives every statement from the base, the goals and the item state. It never reads the prose a route carries, and it never assigns odds.

It answers one question for each click: **what must be true before it, what can come out of it, and what should the player do in each case?** Each step says what the click controls, which side order is correct and why, which outcomes leave the full target reachable, and which outcome ends the route.

The same slot model serves every ordinary equipment class. Nothing in it names a build.

## Call it

```python
import route_replay
replay = route_replay.explain(base, level, goals, held, used, rarity, essence, acquired)
route['replay'] = route_replay.reconcile(replay, route)
```

`explain` takes the arguments of `complete()` without `stock`, in the same shapes. It mutates none of them. `used` may be a `Counter` or a plain dict. It reads [the patch snapshot](data/conquerors-1.0.0b.json), its patch index and [the rule register](data/rules.json), once per process. It opens no database.

`reconcile(replay, route)` returns the replay when it agrees with the finished route. Otherwise it returns an explicit `unsupported` result. Call it on the route `plan()` finally returns, because `plan()` edits some routes after `complete()` has run. `mismatches(replay, route)` returns the same findings as a list of text.

| Argument | Shape |
|---|---|
| `base` | Catalogue base: `name`, `drop`, `implicit`, `verified` |
| `level` | Actual item level, an integer |
| `goals` | `{family: {level, name, effect, side}}` in target order |
| `held` | `{family: modifier level}` for every explicit line on the item. For a start not yet owned, the target lines it must carry |
| `used` | `{'P': prefixes, 'S': suffixes}` occupied |
| `rarity` | `'magic'` or `'rare'` |
| `essence` | The class essence pool row `{name, family, side, effect, level}`, or `None` |
| `acquired` | `True` for a pasted item, `False` for a start still to be found |

## What comes back

`{'status', 'steps', 'limits'}`, safe for `json.dumps`.

| Status | Meaning |
|---|---|
| `stop` | Nothing to spend. One step: keep the item, or find the magic base |
| `determinate` | Every click adds a known line. Side, family and tier are fixed. The numeric roll is free |
| `projection` | At least one random addition. The steps follow the no-miss branch and name every other branch |
| `unsupported` | No replay. `steps` is empty and `limits` gives the reason |

Each step has exactly these keys. All are text except `materials` and `evidence`.

| Key | Content |
|---|---|
| `action` | The click, with its omen first when one is used |
| `before` | The state the click needs. Step 1 spells out the start and every missing target. Later steps list each state the no-miss branch can be in |
| `after` | The state after the click, by side |
| `requires` | What to verify before spending |
| `on_hit` | Each hit branch by side: the new occupancy, the targets still missing and the open slots on their side. Then continue or stop |
| `on_miss` | Each miss class: whether the full target still fits, and whether to replan, keep the partial or restart |
| `control` | What the click forces and what stays random. Side-order reasoning. The standing of its evidence |
| `materials` | `{name: count}` spent by this click. The sum over steps equals the route's `materials` |
| `evidence` | PoE2DB reference links for this click. Together they cover the route's `links` |

`limits` is a list of text: the patch and review status, the no-odds statement, which steps rest on held and which on unpinned evidence, and the scope the replay assumes.

## How a step is derived

A position on the no-miss branch is four numbers: prefixes and suffixes on the item, and targets still missing on each side. A rare holds three of each side. One explicit line per family.

`explain` first takes the same decisions as `complete()`, as data. Then it walks every state the no-miss branch can reach and describes each click from the counts.

| Click | When `complete()` uses it | What the replay derives |
|---|---|---|
| Essence, forced | Magic start and an essence for a missing target | Fixed side, family and tier. No miss branch. It must be the first click because it needs a magic item |
| Regal Orb | Magic start, no essence | Two branches, prefix or suffix. Each gives the next occupancy and what is still missing |
| Exalted Orb, tight | Open slots equal missing targets on both sides | No omen. Every open slot is needed, so no side is a wasted side. Any miss ends the route |
| Exalted Orb, adaptive | After a Regal Orb, with spare room on a side | The side needed depends on earlier results. Each reachable state says whether both sides are needed, whether capacity fixes the side, or which optional omen would fix it |
| Exalted Orb, directed | Rare item or after an essence, with spare room on a side | The side is fixed by an omen, or by a full opposite side with no omen. The order is chosen to spend the fewest omens |

**Side order.** For directed additions the replay compares every distinct side order. If one side reaches three lines during the plan, that side goes first. Each later addition on the other side is then fixed by capacity and needs no omen. The first directed step states the omen count of the chosen order and of the opposite order. When neither side fills, it says the order is free.

**Hit branches.** A hit is a missing family at its target tier or a higher one. After each hit the step lists the targets still missing with the open slots on their side. A random-side click lists a branch per side and per reachable state.

**Miss classes.** The replay separates four.

| Miss | Test | Decision |
|---|---|---|
| A line on a side that needs nothing | No target is missing on that side | The full target still fits. The click is spent. Replan |
| An unwanted line on a side with spare room | Open slots after the line are at least the missing targets on that side | The full target still fits. The listed materials no longer cover the path. Replan |
| An unwanted line on a side with no spare room | Open slots after the line are fewer than the missing targets | The full target no longer fits by additions. Keep the partial or restart on a spare |
| A lower tier of a missing family | The family now holds its only line | An addition cannot overwrite it. Stop and paste the result |

**Evidence.** `control` ends with one of three fixed phrases.

| Phrase | Meaning |
|---|---|
| `Evidence: held.` | The snapshot pins text for the action, or the click is an essence whose line is a pinned class pool row. The pinned tooltip is quoted when one exists. Still under review |
| `Evidence: unpinned.` | The snapshot pins no text and no replay rule for the action. Exalted Orbs and Exaltation omens are in this group. Side claims are slot-count deductions or assumptions of the route |
| `Evidence: none needed.` | A stop step. Nothing is rolled |

This follows the planner's own grading: a route with an Exalted Orb is a projected path outside the pinned replay rules.

## A short example

Four-affix physical bow, magic Ironwood Shortbow at item level 70 holding the percentage physical prefix and the attack speed suffix. The route is a Regal Orb and one Exalted Orb.

| Step | Derived |
|---|---|
| 1 · Regal Orb | A prefix hit ("Razor-sharp") gives 2P / 1S and leaves "of the Marksman" missing, with two open suffix slots. A suffix hit gives 1P / 2S and leaves "Razor-sharp" missing. An unwanted line on either side still leaves one slot for the missing target there, so the full target still fits and the player should replan. Evidence held |
| 2 · Exalted Orb | At 2P / 1S only a suffix is needed but a prefix slot is open. A plain orb can land on either side. Omen of Dextral Exaltation would force the suffix and is outside the listed materials. At 1P / 2S the mirror case holds. Evidence unpinned |

The six-affix bow differs. Every open slot is needed after the Regal Orb, so the replay lists no omen at any step and says that any unwanted line ends the route.

## When no replay is given

`explain` returns `unsupported` when it cannot match what `complete()` does, or when `plan()` would never send that state.

- A target family is already present below its minimum. An addition cannot overwrite it, and `complete()` would count it as done.
- A missing target needs a higher item level, or the missing targets need more slots than a side has open.
- An essence whose line is not a missing target, an essence on a rare item, an essence on the wrong side, or an essence line listed above the item level.
- A base with an unconfirmed drop gate or nonstandard affix limits, or an item level below the base's drop level.
- A start that is not owned and not magic. Slot counts that disagree with the lines held. Arguments in other shapes.
- Local patch data that cannot be verified.

`reconcile` adds one more case: the route lists other materials, another number of random additions or other sources than the replay. The recovery candidate is the present example. `plan()` puts an annulment in front of an add-only finish, so that route carries no replay.

Routes that `complete()` does not build have no replay: rare replacements, precursor builds, tagged-source replays and upgrade comparisons.

## What the tests establish

```sh
python -m unittest discover -s tools -p "test_route_replay.py"
```

The tests compare the replay with what the planner computes. They cannot verify the live game.

- **Agreement with `complete()`.** A fixed sweep builds target sets of two to six affixes in every catalogue class (17 in this snapshot), with fresh magic starts, every matching essence, and owned magic and rare states with unrelated lines. Each replay must give the route's materials, random-addition count and sources, or be `unsupported` exactly where `limits()` blocks the state or `complete()` returns nothing.
- **Agreement after a hit.** The sweep follows one no-miss path per case. After each hit it calls `complete()` on the new state. The materials must equal the remaining steps. On adaptive steps the replan may add omens. Each one must be named as optional in the replay.
- **Agreement after a miss.** At each step the sweep adds one unwanted line on each side the click can reach and asks `limits()` whether the full target still fits. The answer must match the miss class in the replay.
- **Agreement with the pinned rules.** For bow and quiver starts, [order_search](OrderSearch.md) applies the Regal Orb or the essence to the same state. The sides that can hit, the resulting occupancy, the forced crafted line and the evidence grade must match the replay.
- **Hand-checked cases** cover the Regal branches, the tight six-affix plan, both side-order results, capacity-fixed sides, essence evidence with and without a pinned tooltip, both stop states and every unsupported reason.

## Limits

- The replay is add-only and follows `complete()`. It does not search for a better order than the planner chose. It explains the order chosen and the alternative it was compared with.
- It reasons about slots and families. It does not know which families a click can roll, so a hit is described by the target and never by a pool. It gives no rate, count of outcomes or expected cost.
- On adaptive steps it follows the route and lists a plain Exalted Orb. It names the optional omen only where one side needs nothing and is still open.
- A miss is classified by whether the full target still fits. The replay does not value a partial item or the unrelated lines an item already holds.
- Numeric rolls inside a tier and minimum-roll thresholds are not checked.
- Fractured, desecrated, corrupted and marked lines, sockets, bases with altered affix limits and exclusions between different families are outside the model.
- Evidence standing is read from the local snapshot. An action with no pinned text and no pinned pool row is unpinned here even if its reference page describes it.
- A step names a family by its target tier name. Step 1 gives each name with its effect, side and minimum level. When two targets share a tier name, the effect text is used instead.
