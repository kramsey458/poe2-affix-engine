> **Held research notes.** Consult [review](review.md). No subsequent crafted addition assumed after an Essence. Plan all marks before a reforge producing a fracture. No recommendation approved.

# Independent discovery notes · Ice Shot SSF

Checked 14 December 2026. Scope is Conquerors of Wraeclast. This notebook audits a guide, records cross-build leads, and separates item text from hypotheses. No in-game testing by this researcher. Video evidence here comes from indexed descriptions or third-party chapter markers. Any direct caption checks are in the main project.

## What survived a guide audit

The [Fubgun guide, Crafting Guide section](https://mobalytics.gg/poe-2/profile/fubgun/builds/0-5-fubgun-ice-shot-deadeye) was labeled 1.0 at review. Its recommended Deadeye setup is one example. The following conclusions assume no ascendancy.

| Claim or choice | Evidence and SSF consequence |
|---|---|
| Start with an ilvl 75 Warmonger or Obliterator | [Warmonger](https://poe2db.tw/Warmonger_Bow) has drop level 77 and [Obliterator](https://poe2db.tw/us/Obliterator_Bow) has 78. Interpret 75 as an affix threshold. Do not hunt those specific normal drops at exactly 75. |
| The two bases are interchangeable | [Bows](https://poe2db.tw/us/Bows) show both average 70 physical per hit, with 1.20 and 1.15 attacks per second respectively. With comparable gear and continuous attacks, Warmonger has 4.35% more base attack throughput. Obliterator's rain implicit does nothing for [Ice Shot](https://poe2db.tw/us/Ice_Shot), which has the Repeatable tag. Keep a better-rolled Obliterator. |
| Start with high local percentage physical damage, augment, then add a Greater Essence | Sound on a compatible magic bow. With a suffix already present, [Abrasion](https://poe2db.tw/us/Greater_Essence_of_Abrasion) gives 2 prefixes and 1 suffix, adding (16–24) to (28–42) physical damage. [Seeking](https://poe2db.tw/us/Greater_Essence_of_Seeking) instead gives 1 prefix and 2 suffixes if local critical chance is free. Its 37–46% increase takes 5% base crit to 6.85–7.30% before rounding, or 6.5% to 8.905–9.49%. Compare the weapon damage cost of the higher crit base. |
| Sinistral Necromancy and a Jawbone for missing flat damage | A [side restriction](https://poe2db.tw/us/Omen) cannot force flat damage. A successful reveal leaves Abrasion at 3P/1S, Seeking at 2P/2S. A double Exalt can only fill suffixes in the first case, and must fill one of each in the second on an ordinary six-mod rare. After the reveal a worthwhile four-mod weapon is a valid stopping point. No evidence of guaranteed quality on either roll. |
| Hope for +2 projectile levels on a quiver | Obsolete. The [0.5.0 change](https://poe2db.tw/us/Version_0.5.0) is corroborated by [current tag data](https://poe2db.tw/us/Projectile) and the [quiver table](https://wikily.gg/path-of-exile-2/modifiers/quivers). The eligible natural suffix is +1 at ilvl 5. The ilvl 41 +2 row has zero quiver eligibility and positive amulet eligibility. Quiver-effect scaling is a separate calculation. |
| Force a 1-in-3 fracture by adding a desecrated fourth mod | Invalid under [1.0.0](https://poe2db.tw/us/Version_1.0.0). A [Fracturing Orb](https://poe2db.tw/us/Modifiers) needs four fracture-eligible affixes. A desecrated fourth fails that test. Even a successful fracture blocks later [Forgemarking](https://poe2db.tw/us/Forgemarks). |
| Greater Chaos on a three-mod rescue | The familiar two-thirds figure describes removal of either of two keepers under uniform removal. It does not measure the chance the final item is useless. If the third mod is bad, choose it with Iron while unfractured to preserve both keepers. Accept that the replacement locks. |

## Three useful transfers

### A suffix-heavy quiver can skip the fracture

**Derived from item text.** Example input is a rare ilvl 75+ Primed Quiver with two valued suffixes such as attack speed and +1 projectiles, exactly one disposable ordinary prefix, no crafted or locked mod, and no existing increased damage with bow skills. Check the advanced item details first. A cheap improvement with a normal Exalt is still possible, but adding another prefix first breaks the isolation.

1. Activate one [Omen of Sinistral Crystallisation](https://poe2db.tw/us/Omen). Leave the affixes unchanged.
2. Use one [Essence of Hysteria](https://poe2db.tw/us/Essence_of_Hysteria). The prefix restriction leaves a single removable candidate. On a compatible item the replacement gives 36–40% increased damage with bow skills and retains the two suffixes. This is a conditional deduction, with no direct in-client test here.
3. Stop with a 1P/2S rare or try one additional prefix through Sinistral Necromancy and a Preserved or Ancient Jawbone. Skip this if the result already beats your current quiver. [Jawbone limits](https://poe2db.tw/us/Quivers) give a cap of 64 for Gnawed and a modifier floor of 40 for Ancient.

If two removable prefixes survive, stop before the Essence unless either loss is acceptable. The 36–40% range matches ordinary T2 at ilvl 60. T1 requires 81, with 41–45%. Hysteria also competes with the 30% movement-speed option on boots. Save the essence on an interim quiver. An [older quiver discussion](https://www.reddit.com/r/PathOfExile2/comments/1uceoc3/how_should_i_go_forward_with_this_quiver_i_dont/) reports taking a prefix gamble. It offers no 1.0 guarantee.

### Treat off-element weapons differently before and after forging

**Verified rule with a conditional application.** On a spare uncorrupted Warmonger Bow, ilvl 77+, keep high ordinary fire or lightning flat if you already have [Breath of Aldur](https://poe2db.tw/us/Breath_of_Aldur) from the [Expedition rune system](https://poe2db.tw/us/Runes_of_Aldur). Leave the target line unfractured. Resolve other changes first and socket the rune once you're satisfied. It binds to the socket. The extra 25% cold modifier is labeled Bonded, so exclude it unless enabled.

The mapping table pairs (35–44) to (56–71) fire and (1–6) to (85–107) lightning with (31–38) to (47–59) cold. For these ranges the average hit at endpoint midpoints falls from 51.5 fire or 49.75 lightning to 43.75 cold. Without other differences it takes about 17.7% or 13.7% higher effective scaling on cold, respectively, to offset that decline. This illustration excludes the lost socket alternative, roll percentile, freeze utility and resistance differences. Avoid automatic conversion.

Historical lead only. The 0.5.1 [GGG hotfix](https://www.pathofexile.com/forum/view-thread/3956720) prevents the rune from transforming a fractured line. Current behaviour requires a 1.0 test. The [older quarterstaff report](https://www.reddit.com/r/PathOfExile2/comments/1u3xkna/cold_pipe_for_shattering_monk_build/) describes a fractured cold line with two *other* lines converted. This is distinct from converting a fractured line itself. Independent 1.0 bow confirmation of triple stacking remains open.

### Batch campaign upgrades and test tier boundaries

**Verified basic move.** On a spare rare Dualstring Bow ilvl 28–35 with good ordinary flat physical and local physical percentage, use one Crimson Copper on each eligible desired line before one bench action. Each Upgrading Forgemark raises its marked line by one tier. Check equipment requirements before retiring the old bow. [Forgemark rules](https://poe2db.tw/us/Forgemarks) and [community failure reports](https://www.reddit.com/r/PathOfExile2/comments/1yjgeqn/psa_forgemarking_from_act_3_onwards_is_the/) explain why Crimson Iron should instead target an unwanted line. Save scarce Copper for dual-use items with room to improve.

**Experiment.** A [sceptre crafter](https://www.reddit.com/r/Poe2BudgetCraftGuide/comments/1ykdr0u/how_to_craft_a_minion3_sceptre_with_good_modifiers/) reports stacking multiple Copper marks before benching. Test whether a bow with the [ilvl 18 +1 projectile suffix](https://poe2db.tw/us/Projectile) can advance to the ilvl 36 +2 tier at ilvl 35. Record mark availability and before/after required character level. This is a bow test only. Do not count on the result in progression.

## Search leads and limitations

- [Mr9Lives](https://www.youtube.com/watch?v=pG2oSKHesAE), 13 Dec, 594 views in the search snapshot. Indexed chapters cover [essences and slams](https://www.youtube.com/watch?v=pG2oSKHesAE&t=45s), [Well](https://www.youtube.com/watch?v=pG2oSKHesAE&t=86s), [claimed equipment-level change](https://www.youtube.com/watch?v=pG2oSKHesAE&t=123s), [finished trap](https://www.youtube.com/watch?v=pG2oSKHesAE&t=177s). A change from 48 to 33 is visible on one Spike Trap. Bow transfer is unresolved.
- [MySpaceGuide](https://www.youtube.com/watch?v=Q0xcw9aHcdY), 12 Dec, 15 views at indexing. Copper introduction. [Arkk](https://www.youtube.com/watch?v=DHJ4cakTrwQ&t=384s), [secondary timestamp index](https://poexile.com/news/2026-12-08-arkk-crafting-changes/), 06:24 fracture, 23:31 local weapon crit.
- Korean [act run](https://www.youtube.com/watch?v=ReIwtenQJQ0) and [starter](https://www.youtube.com/watch?v=frUHsq4t8kE) are gearing leads. Korean, Russian, Chinese, Japanese and French searches using bow, quiver and crafting terms surfaced no independently verified new 1.0 bow recipe in those languages in this pass.
- [Hotfix 9](https://poecaddy.com/blog/1-0-0-hotfix-9) concerns copied returns from two tornado sources. It does not establish blanket behaviour for Ice Shot. The [1.0.0b community link](https://www.reddit.com/r/PathOfExile2/comments/1ykxj9a/100b_patch_notes_restartless/) pointed to [GGG](https://pathofexile2.com/community/post/8442), whose body required JavaScript in the web reader. Defer to the main report for the latest checked build.
