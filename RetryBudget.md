# Recreate an item and budget retries

Open **Recreate an item** and paste an English item or a Path of Building character export. Choose the item and reading, then check the base, item level and named tiers. Set a lower acceptable tier wherever the step offers a choice. A finished tooltip can have several valid explanations.

## Choose the starting point

- **Possible crafting order** shows prerequisites and a sequence of required outcomes. A named tier can roll a range of values. The listed rate applies to the accepted tiers in that order.
- **Finish an existing rare** requires exactly the listed affixes on an uncorrupted rare. This includes all crafted, fractured and desecrated lines shown in the start. If only one special line exists, the start includes an ordinary target too. Acquisition is excluded. Among clean orders of the remaining ordinary additions the engine minimizes directional Omen count. This choice makes no claim about the cheapest start or highest overall success rate.
- **Explicit affixes only** can require a different item level or a confirmed base and can omit unresolved socket or built-in effects. A ring quality hypothesis lists examples consistent with a common elemental multiplier and rounding down. Only the hypothetical pre-quality tiers are costed. These alternatives leave the original reading unresolved.
- **Corruption experiment** assumes a separate uncorrupted spare and requires every target to survive. The chance of the result is unknown. An upgraded enchantment needs a separate explanation and may involve losing a modifier. See [corruption currencies](https://poe2db.tw/Corrupted_Items). The extra jewel modifier and above-cap flask quality are [community-reported outcomes](https://mobalytics.gg/poe-2/guides/vaal-corrupting) held as hypotheses.

Use **Lock through step** after confirming the exact state. The remaining bill excludes earlier rolls. A lock records progress in this view and has no effect in game. If a roll occupies a required family below your minimum or consumes the last required slot, stop and reassess. A different useful hit may need a different order. Do not lock a failed step.

## Read the estimate

Open **Estimate retry costs** or **Budget Well retries**. Each input is conditional on reaching its step with the listed state. The local API rebuilds the route before calculating. The app clears inputs on a route, tier or checkpoint change.

| Input | Interpretation |
| --- | --- |
| Model | Conditional on the selected order and pool assumptions. A bound of zero to one is displayed as unknown. |
| Scenario | An explicit assumption such as equal selection, alternative weights or a percentage you enter. |
| Observed hits / attempts | Enter consecutive attempts under matching conditions. Count misses too. A 95% Wilson interval replaces the model for that step in this calculation only. The original stays visible. The interval can extend beyond the model. Combined ranges have no joint confidence guarantee. |

[Modifier weights](https://poe2db.tw/us/weightings) are not fully available from client data. The snapshot cannot calibrate flask, charm, jewel, fracture or Well rates. The engine leaves these uncertain. An unpriced upper cost is displayed as a lower bound only. Individual roll values, quality, sockets, initial affix acquisition and finding replacement bases are outside the estimate.

## What gets charged

**On this item** charges each step only when reached. **Per finish** assumes identical replacement starts after a failure. The mean spend of a material paid at step i is its quantity divided by the probability of completing step i and everything after it. Add contributions for repeated materials. The two possible opening orders of a magic pair are combined before pricing replacement starts.

For a Well reveal let p be the probability that at least one offered choice works in a round. With [Abyssal Echoes](https://poe2db.tw/us/Omen_of_Abyssal_Echoes) include its reroll in that same round and enter a rate measured or assumed with the reroll. Each new round requires the same open slot and state. Between rounds only, budget [Omen of Light](https://poe2db.tw/us/Omen_of_Light) and an Orb of Annulment. Stop if the desecrated line cannot be removed safely. The calculator assumes independent rounds and a successful reset.

With a hypothetical 25% chance and three rounds, the chance of a hit is 1 − 0.75³ = **57.8125%**. The mean is 1 + 0.75 + 0.75² = **2.3125 bones** and **1.3125 removals** on this item. There is no reset charge after a hit or the final miss. Replacing the starting item after three misses would use four bones per finish on average.

## Reproduce coverage locally

Run `python tools/replay_corpus.py PATH_TO_EXPORT_FOLDER` against numbered JSON files with a PoB export in the `code` field. The command reads local files, deduplicates exact rare and magic item text across the Items list, and reports aggregate categories only. A source order means an order was generated from its stated starting conditions. Utility includes conditional and irreversible outcomes. A special start or different target is a separate category. These counts measure coverage of that input set and cannot establish a universal recipe or the original sequence of clicks.
