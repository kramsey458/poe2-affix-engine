# Source priority and weight audit

PoE2DB is the primary database. Use it for bases, tier ranges, modifier levels, tags, groups and disputed weights. Consult [GGG](https://pathofexile2.com/community/post/683) and dated in-game evidence for changes and actual behavior. A disagreement with direct 1.0 evidence opens an investigation. Keep Craft of Exile as a secondary check. Never average disputed weights.

On 14 December 2026 I matched ordinary [bows](https://poe2db.tw/us/Bows#ModifiersCalc) and [quivers](https://poe2db.tw/us/Quivers#ModifiersCalc) by class, affix side, family and modifier level against both [main](https://www.craftofexile.com/json/poe2/main/poec_data.json?v=1797218034) and [beta](https://beta.craftofexile.com/json/poe2/1.0.0.1/data.json?v=1797119469) datasets. [241-row audit](data/weight-audit.csv) · [reproduction script](tools/weights.py).

- 225 rows agree numerically across all three. The underlying community research overlaps.
- Four bow projectile skill tiers have PoE2DB and beta values of 750, 500, 250 and 100. Main gives 1000, 750, 500 and 250. Use the PoE2DB sequence. A weight is relative to the eligible pool on a particular action.
- Twelve other suffix rows have PoE2DB DropChance 1 and larger values on both calculators. The [display code](https://cdn.poe2db.tw/js/ModsView.78d376a1be48ba05.js) uses it numerically. An example shows weapon 1 and default 0 in spawn tags. That does not tell us whether 1 is calibrated. Store 1 verbatim. Withhold a numerical estimate if one of these unresolved values enters the denominator. Never substitute calculator values implicitly.

The main [changelog](https://www.craftofexile.com/changelog?game=poe2) records a 1.0.0 dataset update on 13 December 2026. Its latest explicit general PoE2 weight refresh I found was 20 December 2025. Carryover is plausible. No specific field's measurement date is proven by this. [PoE2DB](https://poe2db.tw/us/weightings) and [Craft of Exile](https://www.craftofexile.com/weightings?game=poe2) describe indirect inference. A current snapshot and a newly measured probability are different claims.

The original seventh simulation for a quiver suffix included two unresolved entries. Withdrawn. The remaining six are hypothetical one-prefix draws and use primary data. Do not use them as recipe odds. A simulation can verify arithmetic under assumptions. Only evidence of actual behavior can validate the assumptions.
