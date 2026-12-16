# Craft guide

The guide answers one question: **what is the best next click for the item in my hand?** Then you tell it what rolled, and it answers again. Misses, repairs, Fracturing Orbs and starting over are all part of the same plan.

It opens by default in **Design** and **Continue**. Switch to **Fixed routes** for the older view, which compares hit-or-stop orders.

Every percentage here is a **calculated estimate** from database weights. None is a verified server rate.

## Use it

1. Choose a base, its item level and one to six targets. Or paste your item in **Continue**.
2. Open **Toolbox and scarcity**. Switch off what you do not have, and say how much you mind spending each currency.
3. Make the click under **Next click**. Press the result you got. **Undo** steps back.
4. If the item in your hand differs from **Your item**, correct it there. The advice follows.

| Tool | What it tells you |
| --- | --- |
| Other clicks compared | How much more each alternative costs. A difference under 1% is marked as a close call. |
| Ways to work | The same item made by adding only, by repairing without Omens, and with your whole toolbox. |
| Cost drivers | The saving from taking one target a tier lower, or leaving it out. |
| My stash | How often replayed crafts finish with the amounts you enter. |
| Stress test | Whether the advice changes under two other readings of unpublished rules. |

## What the numbers mean

**Clicks and currency** are averages until one item is finished, including the bases that fail on the way. A single craft can take several times as much.

**Effort** is a weighted total. Each currency counts by the scarcity you gave it, and a Common orb counts 1. The starting values follow orb grade and listed drop level. They are placeholders, not market prices or drop rates. Change them and the best plan can change too. The separate count of every currency is always shown.

**Out of reach** means the best plan costs more than two million uses of your cheapest repair orb (or two million bases if you allow no repair). The guide then gives no figure.

## Worked example

The four-affix physical bow: Ironwood Shortbow, item level 70, area level 80, default scarcity.

| Way of working | Effort | Bases | Clicks |
| --- | ---: | ---: | ---: |
| Add only, start over on a miss | 22,301 | 3,480 | 4,006 |
| Repair with Chaos and Annulment, no Omens or fracturing | 15,483 | 2,240 | 2,837 |
| Whole toolbox | 3,838 | 165 | 1,676 |

Two things in that plan are easy to miss by hand:

- **The first unwanted suffix is worth keeping.** A magic item holds one prefix and one suffix. With the suffix slot taken, the next Orb of Augmentation can only add a prefix.
- **Fracture early.** The Fracturing Orb needs four modifiers. The plan spends it on a four-modifier item with one unwanted line, despite the 25% chance that the unwanted line is the one locked. Without the Fracturing Orb the same bow costs 11,637.

The area level matters more than any trick. Perfect orbs and several Omens are listed from area level 75 to 80. At area level 70 the whole-toolbox figure is 46,522.

### Where it does not help

- With one or two targets, all three ways of working cost the same in the cases checked (one life roll on a ring, two ring resistances, +3 projectile levels on a bow). Open bases and start over.
- On the three-affix ring, Omens and fracturing add nothing at default scarcity. Plain repair saves about 6% over adding only.
- On the boots and gloves examples, the Fracturing Orb saves 1% or less.

## Evidence

| Part | Grade |
| --- | --- |
| What each orb and Omen does, minimum modifier levels, listed drop levels | **Published.** Read from PoE2DB for 1.0.0b on 15 December 2026 and stored with links in [currency.json](data/currency.json). |
| Roll chances | **Calculated.** Snapshot weights, normalized over what can still roll. |
| Weights missing from the main source | **Weaker.** Filled from the Craft of Exile beta. The guide counts them under **How sure is this?** |
| A new modifier picks its side by total pool weight | **Assumed.** The stress test tries an even split. |
| A family wholly below a minimum modifier level keeps only its highest tier | **Assumed.** The stress test lets every tier through. |
| Chaos and Annulment pick each removable modifier with equal chance | **Assumed.** |
| Scarcity | **Your preference.** |

The second assumption matters most. Under the other reading the next click stays the same in all six examples tested, but expected effort moves between −1% and +58%. With an even side split, effort moves between −4% and +6%, and the quiver's first click changes.

## How it works

[craft_policy.py](tools/craft_policy.py) treats the craft as a shortest-path problem with random steps. Each state is an item, each action is one click, and the goal is the smallest expected effort to a finished item. Starting over is an action like any other, so the plan also says when an item is no longer worth repairing.

A state records each target as missing, present, too low, crafted or fractured. Unwanted modifiers are counted per side, not by name. That keeps a four-target item to a few thousand states.

The solver works with what an item **saves** compared with starting over. Finish chances can be below one in a thousand, and the difference between two large costs would lose precision.

[craft_guide.py](tools/craft_guide.py) turns the solution into instructions. Every sentence it shows is computed from the solved model, the currency text or your request.

### Checks

- A second, simpler solver in the tests reaches the same cost for small items.
- Replays follow every modifier family by name, without the per-side shortcut. Over 22 combinations of example, toolbox and side rule, the replayed mean was 0.96 to 1.06 times the solved one, with replay noise of 2 to 5%. Two very long crafts could only be replayed 60 times and agree within their much wider noise.
- In the tests, adding a currency to the toolbox never raises the cost under the same limit on unwanted modifiers.

These checks show that the arithmetic matches the model. They do not show that the model matches the game.

## Limits

- Not modelled: desecration, Forgemarks, Orb of Alchemy, annulling a magic item, corruption, sockets and the exact roll inside a tier.
- An unwanted fractured modifier counts as a lost item. If yours is already fractured, add it as a target.
- Essences are used only when their guaranteed text equals an ordinary tier of a target.
- Items with five or six targets are planned with a limit on unwanted modifiers. The guide shows the limit.
- Omen of Whittling starts switched off while the Erasure Omens are on. Next to them it saved at most 8% in the examples, and you would have to check the level of every unwanted modifier. Without them it saved up to 53%.
- Classes without usable weights are refused: three shield classes in this snapshot. Use Fixed routes for those.
- Optional targets and minimum rolls are left out of the odds.

## Use it from Python

```python
import sys; sys.path.insert(0, 'tools')
from starts import connect
from craft_guide import guide

out = guide(connect(), dict(slot='Rings', base=BASE_ID, ilvl=70,
                            goals=[dict(family='IncreasedLife', level=54), dict(family='ColdResistance', level=60)]))
print(out['best']['names'], out['cost'], out['route'])
```

The workbench calls the same function through `POST /api/guide`. Optional fields are `item` or `text` (the current item), `toolbox`, `assume`, and `view` with `variant` or `stash`. See [test_craft_guide.py](tools/test_craft_guide.py) for examples of each.
