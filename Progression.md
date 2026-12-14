# Two ways to use the same crafting knowledge

**Design and coverage plan · 1.0.0b · SSF Ice Shot Deadeye**

## A. Reverse engineer any target

Accept advanced item text, a screenshot, a ladder snapshot or a PoB item. Keep the original. Distinguish observed values from inferred values. The exact historical sequence is usually unknowable. The useful result is a set of reproducible paths to the same outcome, with cheaper substitutions when exact reproduction fails.

1. Separate the base and its implicit effects from quality, sockets, enchantments, explicit modifiers, derived display statistics and build effects. Check special, unique, drop-only and transformed states first. Some items can only be obtained or modified in part. A legacy or impossible combination requires proof before calling it impossible.
2. Decompose each displayed line into compatible source records. Keep competing explanations. A hybrid can explain two lines. Several mods can contribute to one displayed total. Test the numbers and the underlying groups together. Never assign an implicit to an explicit slot simply because its text matches.
3. Construct a consistent affix layout with no duplicated exclusive groups and enough slots. Reconcile the displayed totals. Separate the lowest **ordinary roll** level from special sources, equip requirements and actual base availability. Mark every unmatched portion.
4. For each explanation, enumerate plausible final operations and their required prior states. Work backwards to attainable precursors, then replay forwards with every risk and cost. Label results **exact**, **same function**, **partial**, **incompatible with a named rule**, or **unresolved**. Exact includes roll values. A range covering the desired value is insufficient to guarantee it.
5. Value the marginal effect on this character. Remove a line at a time, test a cheaper tier, move a function to another slot, drop a luxury stat, or substitute a utility effect. Record what is lost. Recalculate after freeing a passive, changing supports or displacing another item.

## B. Progress from T1 through T16

Map tier is context. Read item level directly on each candidate. Character level, item level, map area level, modifier level and required level are separate fields. [Waystone table](https://poe2db.tw/us/Waystones) supplies the standard area levels. The bands below are planning choices. A player can skip any stage or use an earlier solution at any tier.

| Planning window | Question for the character | Recipe families to develop | When to leave the item alone |
|---|---|---|---|
| T1–4 · establish a baseline | What actually stalls a map? Separate clearing, boss damage, resource loss and deaths. | Keep a good existing line, complete a missing function with minimal spend, repair one requirement without breaking another. | The current setup already clears comfortably or the change shifts the same problem to another slot. |
| T5–8 · address the limiting encounter | Which gain changes a meaningful threshold? Compare sustained firing, freeze, movement and defence against the same encounters. | Compare cheap direct additions, controlled replacements and a second item with a better start. Budget for misses. | A rare input would buy only a small gain, or losing a required line makes the swap unusable. |
| T9–12 · preserve valuable starts | Which combination is difficult to recreate? Which slot can supply a substitute? | Sequence before filling, isolate removals, compare pools around actual level breakpoints, preserve a recovery branch. | The next step closes the only route to a required affix, or the reserve for recovery would be spent. |
| T13–15 · prepare durable upgrades | What survives a full-loadout comparison against today's gear? | Develop multi-step finishes on spare items, compare terminal actions, record usable intermediate stopping states. | The projected benefit relies on an unverified interaction or a change the character cannot support. |
| T16 · sustain and refine | What still fails in repeated maps and boss fights? | Reproduce attainable parts of aspirational gear and spend scarce inputs only where the entire setup improves. | Further work buys tooltip gain alone, risks the only working setup, or has no justified upside. |

For each tier record the useful minimum, stronger target, acceptable misses, hard prerequisites, accessible alternatives, material counts, reserve, fallback and next reassessment. Include a zero-spend choice. The local SQLite register has 16 tier entries and a coverage queue. Coverage marks research work to do, not recipes ready for use.

## The common input

- Character level, current tier and next obstacle. Actual Ice Shot links, secondary damage source, relevant passives and resource constraints. Use PoB if available and supported.
- Equipped item, candidate items, optional target and the stats that must survive a swap. Keep alternate weapon sets distinct.
- Currency on hand, amounts reserved, willingness to risk a spare and minimum worthwhile improvement.

A target alone supports structural analysis. A stash alone supports a menu of feasible operations. Character and encounter context determine which upgrade is worth making.

## Current implementation boundary

[Reverse lookup](tools/reverse.py) matches uncombined English lines to possible families, pools and ranges across the indexed classes. It surfaces unknowns and ordinary level conflicts. It cannot solve combined totals or certify a full item. [Logic checks](tools/logic.py) test finite supplied branches, not game behavior. The backward search, full character scoring, coverage of all bases and tier-specific reviewed recipes remain research work. [Blueprint](Blueprint.md) · [Review](review.md)
