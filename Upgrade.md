# Bow upgrade comparison

**Research candidate · 1.0.0b · 14 December 2026 · offline.** [tools/upgrade.py](tools/upgrade.py) compares a current bow with a candidate bow on weapon-level numbers. It does not rank items, forecast character DPS or recommend a craft. Every crafting candidate stays on hold in the [review ledger](review.md).

## Three numbers, kept apart

| Number | What it is | Metric names |
|---|---|---|
| Displayed weapon DPS | Average of a displayed damage range × displayed attacks per second. Physical, cold, elemental, chaos and total are separate. | `weapon_pdps`, `weapon_cold_dps`, `weapon_elemental_dps`, `weapon_chaos_dps`, `weapon_total_dps` |
| Ice Shot input per attack | Physical `P` and cold `C` entering one hit, after the skill's conversion. Arrow cold is `0.8P + C`. One shard's cold is `P + C`. | `ice_shot_arrow_cold_input_per_attack`, `ice_shot_arrow_residual_physical_per_attack`, `ice_shot_shard_cold_input_per_attack`, `ice_shot_total_input_per_attack` |
| Input per second | Input per attack × a rate. Either the weapon's own attacks per second, or a scenario rate you supply. | `…_per_second_at_weapon_aps`, `scenario_…_per_second` |

None of these is character DPS. The attack coefficient, global increases, supports, crits, accuracy, enemy defences, freeze buildup, mana, implicits, suffixes, repeat chance and the number of shards that hit are all outside the model. Every result carries `not_character_dps: true` and the full `excluded` list. Shards are never multiplied by seven.

## How a comparison is decided

Every value is an exact fraction interval. The interval has width for two reasons only.

- **Tooltip rounding.** A displayed `134–214` at `1.15` hides the true values. `rounding: "any"` (default) allows ±1 damage and ±0.01 attacks per second, which covers any rounding rule. `"nearest"` allows ±0.5 and ±0.005. It fits all nine sampled bows but the rule is not verified. `"exact"` is for arithmetic checks.
- **Open rolls.** A modifier given as a range or a pinned tier contributes its whole range.

A metric verdict is `HIGHER` only if the candidate's lowest value is above the current bow's highest value. `LOWER` is the mirror. Anything else is `UNRESOLVED`. There are no midpoints, weights, distributions or odds anywhere in the module.

The summary is `CANDIDATE_HIGHER_ON_EVERY_REPORTED_METRIC`, `CANDIDATE_LOWER_ON_EVERY_REPORTED_METRIC`, `EQUAL_ON_EVERY_REPORTED_METRIC`, `TRADEOFF` (some higher, some lower) or `UNRESOLVED`. It covers the reported metrics only.

## Use it

```sh
python tools/upgrade.py --examples        # three example requests
python tools/upgrade.py --run display     # run one: display, scenario, threshold
python tools/upgrade.py --describe        # metrics, rules, stopping criteria
python tools/upgrade.py request.json      # or "-" to read stdin
python -m unittest discover -s tools -p "test_upgrade.py"
```

```python
import upgrade
result = upgrade.run(request)   # dict in, JSON-serializable dict out, never raises on bad input
```

`status` is `OK` or `STOP`. A `STOP` has `stops: [{code, detail}]` and no numbers. Numbers come back as `{"lo": float, "hi": float, "exact": ["a/b", "c/d"]}`.

### Request

```json
{
  "op": "compare",
  "patch": "1.0.0b",
  "rounding": "any",
  "current":   {"label": "…", "display": {"physical": [134, 214], "cold": [14, 24], "aps": "1.15"}},
  "candidate": {"label": "…", "build": {
      "base": "Heavy Bow",
      "quality_pct": 20,
      "increased_physical_pct": [18, {"family": "LocalPhysicalDamagePercent", "level": 60}],
      "increased_attack_speed_pct": [{"range": [8, 10]}],
      "flat": [{"type": "physical", "min": [16, 24], "max": [28, 42]}]}},
  "scenario": {
      "name": "my quiver",
      "skill": "Ice Shot",
      "added_to_attacks": [{"type": "cold", "family": "ColdDamage", "level": 65}],
      "attack_speed": {"increased_pct_total": 24},
      "type_multipliers": {"physical": "1.4", "cold": "3.2"}},
  "candidate_scenario": {"skill": "Ice Shot"}
}
```

- **`patch`** is required and must equal the pinned patch.
- **A bow** is either `display` (what the tooltip shows) or `build` (base plus lines). `display` accepts `physical`, `cold`, `fire`, `lightning`, `chaos`, `aps` and `elemental_unassigned` for a combined elemental line whose types you have not assigned.
- **A base** is a pinned name, `{"base_id": …}`, or your own `{"physical": [45, 75], "aps": "1.15"}`. Pinned attacks per second are rounded, so they carry rounding width. `attack_time_ms` removes it.
- **A one-number line** is a number, `{"range": [low, high]}` or a pinned tier `{"family", "level"}`. `level` is the modifier level, not the item level. A bare list is a list of lines.
- **A flat line** is `{"type", "min", "max"}` with numbers or `[low, high]`, or a pinned tier.
- **`unmodeled`** on a bow lists lines the model ignores. A pinned base's implicit is added automatically.
- **`scenario`** applies to both bows. `candidate_scenario` replaces it for the candidate, for example when the quiver changes too. `added_to_attacks` looks up quiver tiers by default.
- **`attack_speed.increased_pct_total`** is the sum of every increased attack speed source on the character, quiver included. You supply it. Local bow speed is already in the bow.
- **`type_multipliers`** are your own per-type multipliers. They produce `scenario_weighted_…` metrics and a limit note. The module supplies none.

### Thresholds

```json
{"op": "threshold", "patch": "1.0.0b", "current": {…}, "candidate": {"build": {…}},
 "solve": {"stat": "increased_physical_pct",
           "roll": {"family": "LocalPhysicalDamagePercent", "level": 46},
           "metrics": ["weapon_pdps"]}}
```

Leave the open line out of the build. `stat` is one of `increased_physical_pct`, `increased_attack_speed_pct`, `quality_pct`, `flat_physical_sum`, `flat_cold_sum`. The two sums are minimum plus maximum of one local line, because every metric uses the average. Each metric returns:

- `certainly_higher_above`. The candidate beats the current bow on this metric at every value above it, with all other open inputs at their worst.
- `certainly_lower_below`. The candidate loses at every value below it, with all other open inputs at their best.
- `unresolved_band`. Between the two, rounding or other open rolls decide.
- With `roll`: `EVERY_ROLL_CERTAINLY_HIGHER`, `EVERY_ROLL_CERTAINLY_LOWER`, `DEPENDS_ON_ROLL` or `UNRESOLVED_AT_EVERY_ROLL`, plus the first integer roll that certainly wins and the last that certainly loses.

A threshold says which rolls are enough. It says nothing about how likely they are.

## Worked examples

Inputs are two sampled SSF tooltips from [gear.json](data/gear.json) and pinned tiers.

**`display`.** Beast Rain (159–272 at 1.15) against Empyrean Thirst (54–90, fire 29–50, cold 33–54, lightning 10–198, at 1.15).

| Metric | Current | Candidate | Verdict |
|---|---:|---:|---|
| `weapon_total_dps` | 244.5–251.1 | 290.7–305.1 | HIGHER |
| `weapon_pdps` | 244.5–251.1 | 80.9–84.7 | LOWER |
| `ice_shot_arrow_cold_input_per_attack` | 171.6–173.2 | 99.3–102.9 | LOWER |
| `ice_shot_shard_cold_input_per_attack` | 214.5–216.5 | 113.5–117.5 | LOWER |

Summary `TRADEOFF`. The bow with the higher tooltip DPS feeds less cold into every Ice Shot hit.

**`scenario`.** Agony Breeze (134–214 at 1.15) against a Heavy Bow at 20% quality with the level 60 physical tier (135–154%) and a 16–24 to 28–42 flat line, both with an open Polar quiver line. Candidate `weapon_pdps` is 263.6–328.8 against 197.2–203.0. Arrow cold input per attack is 205.5–252.3 against 158.9–165.5. Every reported metric is `HIGHER` at the worst rolls. `unmodeled_present` is true because the pinned base carries an implicit.

**`threshold`.** Beast Rain against a Heavy Bow at 20% quality with 21–33 flat physical and one physical prefix open. `weapon_pdps` is certainly higher above 111.01% (exactly 56950/513) and certainly lower below 101.92%. For the level 46 tier (110–134) that is `DEPENDS_ON_ROLL`, first certain roll 112. For the level 75 tier (155–169) every roll is certainly higher.

## Rules the arithmetic rests on

| Rule | Grade | Local evidence |
|---|---|---|
| Displayed physical = (base + local flat) × (1 + Σ local increased) × (1 + quality) | Observed, consistent | Agony Breeze, Vortex Bane and Empyrean Thirst in [gear.json](data/gear.json). 335–490 in [evidence.md](evidence.md). |
| Local elemental and base chaos ignore quality and local physical | Observed, consistent | Empyrean Thirst: 54–90 from 45–75 at 20%, elemental lines unscaled. |
| Displayed attacks per second = base × (1 + Σ local increased speed) | Observed, consistent | Vortex Bane 1.15 × 1.07 = 1.23. Video bow 1.20 × 1.19 = 1.43. |
| Ice Shot converts 80% on the arrow and 100% on shards | Verified text | [mechanics.md](mechanics.md), [pob-check.json](data/pob-check.json). |
| Quiver flat "to Attacks" is not multiplied by the bow's local lines | Derived | [mechanics.md](mechanics.md). |
| Scenario rate = weapon rate × 0.9 × (1 + supplied increased speed) | Derived | [mechanics.md](mechanics.md), PoB pin. Other multipliers not modelled. |
| True value lies inside the rounding half-width | Bounded assumption | 870 ms is shown as 1.15. The game's internal arithmetic is not established. |

"Observed, consistent" means the rule reproduces every local sample. It has not been confirmed from game text or a controlled test. `python tools/upgrade.py --describe` returns the same register.

## Counterexamples

Each is a test in [tools/test_upgrade.py](tools/test_upgrade.py).

1. **Higher tooltip DPS, lower cold input.** The `display` example above.
2. **Higher physical DPS, lower cold input.** 54–90 with cold 33–54 against 70–110 with none, both at 1.15. Physical DPS rises. Arrow cold input falls from 101.1 to 72.
3. **Higher per second, lower per attack.** 100–200 at 1.10 against 90–180 at 1.40. Matters wherever one hit must do the work.
4. **Arrow and shard disagree.** +10 physical and −9 cold per hit: one shard gains 1, the arrow loses 1.
5. **Flat physical against flat cold.** Greater Abrasion and Greater Ice midpoints tie at 59.09% local physical for a shard and 98.86% for the arrow. Between the two the parts disagree.
6. **Rounding decides.** 100–200 at 1.50 against 101–201 at 1.49 is 225 against 224.995 if read literally. Under either rounding mode it is `UNRESOLVED`. Two identical tooltips are also `UNRESOLVED`, never equal.
7. **The quiver changes the ranking.** 100 at 1.0 and 50 at 2.0 tie on shard cold input per second with no quiver. A 16–25 flat cold line makes the faster bow higher.
8. **Supplied multipliers flip the arrow.** Case 4 with cold weighted 3:1 is lower. With physical weighted 3:1 it is higher.
9. **An implicit sits outside the verdict.** A Double Limb build reports its repeat implicit under `unmodeled`.

## Stopping criteria

Stop and do not act on a result when any of these holds.

1. The request patch differs from the pinned patch. Re-pin, then rerun.
2. A base name matches more than one pinned base. Give `base_id`.
3. A combined elemental line is unassigned. Cold metrics are withheld.
4. A verdict is `UNRESOLVED`. Do not break the tie with midpoints. Read exact values in game or narrow an open roll.
5. `summary.unmodeled_present` is true. The verdict covers the metrics, not the items.
6. The summary is `TRADEOFF`. No ranking exists without the character.
7. Another conversion, damage gained as extra, or a speed multiplier applies. The scenario formulas no longer hold. `scenario` rejects unknown keys for this reason.
8. A threshold needs a roll outside the tier's range.
9. A result is never grounds to spend currency.

## Limits

- Only Ice Shot has pinned rules. Snipe and other skills are refused.
- Reductions and negative values are refused.
- Tier lookups cover ordinary bow physical, flat, and attack speed tiers and ordinary quiver flat tiers in the [241-row audit](data/bow-quiver-audit.csv). Essence, desecrated and Bloodmark values must be typed in.
- Reported bounds are the true-value bounds, not a rounded tooltip prediction.
- `scenario_attacks_per_second` is reported and compared but left out of the summary.
- The tests check arithmetic against recorded data and synthetic cases. They do not verify the live game.
- Not yet challenged by the independent reviews the project requires before any usable release.
