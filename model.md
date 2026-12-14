# Model, evidence and limits

## The ladder signal

Poe.ninja’s latest displayed snapshot was sampled on December 14. Deadeye and Ice Shot were selected together. The public [SSF](https://poe.ninja/poe2/builds/conquerorsofwraeclastssf?class=Deadeye&skills=Ice+Shot) and [trade](https://poe.ninja/poe2/builds/conquerorsofwraeclast?class=Deadeye&skills=Ice+Shot) cohorts had 81 and 6,224 indexed characters. Filter by league before interpreting either. [Full captured facets with source URLs](data/meta.json).

| Cohort | n | Rare bow | Rare quiver | Snipe as a main skill | Ice Shot tagged No Crit |
|---|---:|---:|---:|---:|---:|
| [SSF 70–79](https://poe.ninja/poe2/builds/conquerorsofwraeclastssf?class=Deadeye&skills=Ice+Shot&min-level=70&max-level=79) | 9 | 100% | 100% | 100% | 100% |
| [Trade 70–79](https://poe.ninja/poe2/builds/conquerorsofwraeclast?class=Deadeye&skills=Ice+Shot&min-level=70&max-level=79) | 1,619 | 91% | 80% | 96% | 99% |
| [SSF 80+](https://poe.ninja/poe2/builds/conquerorsofwraeclastssf?class=Deadeye&skills=Ice+Shot&min-level=80) | 28 | 96% | 93% | 100% | 100% |
| [Trade 80+](https://poe.ninja/poe2/builds/conquerorsofwraeclast?class=Deadeye&skills=Ice+Shot&min-level=80) | 4,079 | 94% | 51% | 97% | 99% |

**Interpretation.** At 80+ the trade quiver panel also showed 30% Asphyxia’s Wrath and 17% Cadiro’s Gambit. In the SSF sample it showed 7% Cadiro’s Gambit alongside 93% rare. Treat an excellent rare quiver as a long-lived target. Prioritize non-crit physical/cold and retain freeze into Snipe. The No Crit tag is the site's classification, not evidence that characters cannot crit. Main skill and all-skill panels are distinct. Percentages are rounded and items can include swaps. Profiles are a selected, changing sample. They do not estimate drop odds, prove a crafting sequence or settle the best damage setup.

[All nine SSF 70–79 equipment pairs](data/gear.json) include anonymized item tooltips. Four Heavy Bows, two Ironwood Shortbows, one each of Greatbow, Zealot and Double Limb. Three Primed and three Broadhead quivers. One level 72 wears an ilvl 64 Heavy showing 248 physical DPS. One level 75 has a 311 total DPS Ironwood with just 213 physical. The same player’s ilvl 53 Primed combines +1 projectile skills and projectile speed. These are examples of viable-looking states, not minimums or reasons to assume how they were made. Verify character level again on revisit. Snapshots can change between the list and profile.

## Craft of Exile

The [PoE 2 calculator](https://www.craftofexile.com/?game=poe2) declared Conquerors 1.0.0. The original audit examined its [main public data](https://www.craftofexile.com/json/poe2/main/poec_data.json?v=1797218034), English labels and common tables. [Hashes and URLs](data/coe/manifest.json). The raw source files are excluded from this checkout. The audit examined 19,255 base-specific tier entries with their native IDs, including 1,539 under six unresolved base IDs. Never default those to a known slot. Socket and corruption rows can carry the Base category. Require the prefix or suffix type too. The table includes 1,833 item bases, 95 essence/alloy records, 287 socketable records, 13 catalysts and 1,463 modifiers. Existence is not proof of current obtainability.

Cross-check [241 standard bow and quiver rows](data/bow-quiver-audit.csv) by class, side, family, tier level and numeric endpoints against PoE2DB. The endpoints match as multisets, allowing reordered descriptions. All 16 raw differences in primary versus main calculator fields are suffixes, covering bow crit chance, projectile levels, extra frenzy charge, movement penalty, ailment magnitude and quiver extra projectiles. Neither source supplies official weights. The [Craft of Exile methodology](https://www.craftofexile.com/weightings?game=poe2) describes indirect inference and normalized samples. [PoE2DB](https://poe2db.tw/us/weightings) also references community estimates, so matching weights need not be independent.

**Concrete stale entry.** The downloaded Double Limb Bow shows 42–63 physical, 833 ms and no implicit. [Current game data](https://poe2db.tw/us/Double_Limb_Bow) and [PoB 0.26.0](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/v0.26.0/src/Data/Bases/bow.lua) show 37–55, 1.15 APS, and 20–25% repeat chance. An SSF sample shows a 23% repeat implicit. [GGG](https://pathofexile2.com/community/post/683) confirms the change. Avoid importing unvalidated simulator base damage into a decision.

## Probability experiments

See [weight provenance](Weights.md) for the three-source recheck. The original seventh scenario was withdrawn. The simulator reads primary PoE2DB values only. For the ladder, use Weapon and Quiver facets by tier. Some ITEMS lists were collapsed and missing rows never mean zero.

[Python model](tools/model.py) samples a single ordinary roll on a specified side with eligible groups removed. Weight fraction = eligible target weights divided by eligible pool weight. The geometric statistics require an independent reset to the identical starting state after every trial. No such reset is free. The true worst case is unbounded for a non-guaranteed outcome. The Monte Carlo check validates implementation against the assumed model, never the live server. The [six retained prefix scenarios](data/scenarios.csv) include the model mean, median, 90th percentile, 100,000 seeded samples each, and disagreement counts.

Example of a **hypothesis**, conditional on a normal prefix draw. A top cold quiver roll has modeled weight 300 out of 30,600 at 65 and 300 out of 33,100 at 82. At 82 with projectile speed and bow damage already present, those blocked groups reduce the denominator to 25,100. The last scenario assumes the ordinary third prefix, not a Well reveal. This small modeled edge rarely justifies sacrificing other top affixes. No transfer to multi-slam, minimum-level orbs, Forgemarks, Bloodmarks, fracture selection or desecration. The simulator's steering logic for those procedures is unverified.

## Local access

Read the generated offline index or open the generated SQLite file read-only. The game-data snapshot has 8,120 rows across 24 class and attribute tables, including repeated rows where separate variants share text. Do not count rows as equally probable. Run these commands from the library folder.

```powershell
python tools/find.py --state Bow rare 2 1
python tools/find.py --state Quiver rare 1 2
python tools/find.py --slot Gloves_dex --side P --ilvl 75 "cold damage"
python tools/find.py --slot Rings --pool essence "Thawing"
python tools/find.py "Jawbone"
```

The state lookup is a shortlist. Its text conditions still need checking. `game_data`, `compared`, `gear`, `meta`, `recipes`, `video_events`, `patches`, `creators` and `sources` are the main tables. Optional imports can add `coe_tiers`. `search` indexes equipment, modifier text, events and recipe language. `trials` is reserved for recorded personal attempts. Rebuilding derived data preserves trials. [PoB cross-check](data/pob-check.json) used published source files pinned to 0.26.0. No personal build was imported and no full PoB simulation is claimed.
