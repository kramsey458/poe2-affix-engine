# PoE2 Affix Engine

A research engine for crafting in Path of Exile 2, starting with **Solo Self-Found Ice Shot Deadeye**. The central question is whether changing a base, item level or crafting order can make a desired modifier easier to reach while keeping the lines that matter.

**Research snapshot · Conquerors · 1.0.0b · 14 December 2026.** The catalogue and lookup tools are usable offline. All 14 recipe candidates are on hold. Read the [review ledger](review.md) before spending currency. No full-item success rate or DPS upgrade is certified.

## Try it online (GitHub Pages)

Open the **[Affix Workbench on GitHub Pages](https://kramsey458.github.io/poe2-affix-engine/)** to run the full Python crafting engine directly in your browser (via Pyodide + SQLite WebAssembly, nothing sent to any server), or browse the instant-load **[Affix Catalogue](https://kramsey458.github.io/poe2-affix-engine/Affix-index.html)**.

## Try the development workbench

Run `python tools/build.py` and then `python tools/desktop.py`. Open [the local workbench](http://127.0.0.1:8765/).

* **The [craft guide](CraftGuide.md)** shows the best next click for your item, then the next one after whatever you rolled. It plans repairs, fracturing and starting over, and it only uses the currency you switch on. Its odds are estimates from database weights.
* **Recreate an item** accepts an English item, the text from poe.ninja's Copy button or a Path of Building character export. An item made before patch 1.0.0 is read with the [pre-1.0 tables](Reconstruction.md#items-made-before-patch-100) and says so. Choose a rare or magic item to inspect alternative tier readings, source tags, possible order, and unresolved steps. A PoB export is unpacked in the browser. A finished item cannot reveal its actual click history.
* **Design an item** lets you choose a base, level and one to six targets. The craft guide opens first. Switch to **Fixed routes** to compare hit-or-stop orders: load the physical bow with three prefixes and two suffixes, open **View crafting loop & odds** to step through hits, and compare spending on the same starting item in **Compare orbs, roll order and recovery**.
* **Continue a craft** reads your pasted item and continues the guide from there. Keep the original if a restart is suggested.

Already have part of a craft? In Design, lock the matching modifiers and set your item rarity. In Recreate, lock through a successful step to recalculate remaining odds and currency. See [progress locks and risk](Desktop.md#start-with-the-item-you-own).

See [mixed-source starts and retry costs](RetryBudget.md) for worked examples, trial inputs and the assumptions behind each estimate.

Read [how probabilities and experiments work](CraftingModel.md) before using estimates. See [equipment coverage](ExpandedPools.md), [roll limits](RollTargets.md) and [action replay](RouteReplay.md). This is a development branch. A modelled hit, a reading and a verified craft are separate claims.

## [First release · Scope and acceptance criteria](FIRST_RELEASE.md)

The first release must solve complete item goals. A player should be able to reconstruct a finished item, plan three to six affixes together, compare SSF costs and recover after a miss. The same rules must work across builds and produce at least one useful independently derived strategy that survives review.

[First-release status and remaining work](RELEASE_STATUS.md)

## Run the local prototype

On Windows, install Python 3.11 or newer and double-click **[Start Workbench.cmd](Start%20Workbench.cmd)**. It builds the offline database on first use and opens the workbench in your browser. On other platforms, run these commands from the repository root.

```sh
python tools/build.py
python tools/desktop.py --port 0 --open
```

Try **Design an item** with the four-affix bow and follow the craft guide. Under **Fixed routes**, compare which two affixes must already be on the magic base and which line is left to chance. Under **Continue a craft**, load the four-affix scenario. The extra mana suffix changes how much room remains. **Recreate an item** separates possible sources from substitutes. **Upgrade my bow** compares a bow with candidate replacements under an item-level ceiling.

This is a research prototype. The craft guide counts failed bases and repeated misses. Fixed routes assume the specified starting item already exists, and their material counts exclude finding it and repeated misses. The program has no game account connection. See [the workbench guide](Desktop.md) for formats and limits.

## Try it offline

Use Python 3.11 or newer with SQLite FTS5. Run from the repository root. The build needs no API key, game installation or network connection.

```sh
python tools/build.py
python tools/find.py --base "Primed Quiver"
python tools/find.py --slot Bows --ilvl 70 --side P "physical damage" --limit 3
```

Open the generated **Affix-index.html** locally to filter the catalogue. **ice-shot.sqlite** holds the searchable tables and local trial records. Both files stay out of Git.

### Work backward from a target

```sh
python tools/reverse.py Rings "+74 to maximum Life" --ilvl 71
```

This matches an individual English modifier line to candidate families, levels and sources. A displayed total can combine multiple effects. Match each contribution before inferring a crafting history.

### Work forward from a magic base

```sh
python tools/starts.py --base "Ironwood Shortbow" --ilvl 70 --line LocalPhysicalDamagePercent 60
python tools/find.py --state Quiver rare 1 2
```

In the first command, 70 is the actual item level and 60 is the modifier level. In the second, 1 and 2 count explicit prefixes and suffixes. Check the item’s existing families, locks and crafted status before using any candidate. A state match alone cannot establish legality.

## What is covered

| Question | Start here |
| --- | --- |
| How do reverse engineering and progression share rules? | [Blueprint](Blueprint.md) and [plan](Plan.md) |
| Which bases and modifiers fit? | [Base audit](data/base-audit.csv), [modifier catalogue](data/mods.csv) and [lookup examples](model.md) |
| What changes between map tiers? | [T1–T16 research coverage](Progression.md) |
| How do marks and magic starts affect order? | [Conquerors](Conquerors.md) and [rule register](data/rules.json) |
| Which ideas still need tests? | [Review ledger](review.md), [candidate routes](routes.md), [discovery](discovery.md), [mechanics](mechanics.md) and [SSF tradeoffs](scarcity.md) |
| What should I click next, and after a miss? | [Craft guide](CraftGuide.md): model, worked example, evidence and limits |
| How are probabilities handled? | [Weight policy](Weights.md), [finite budgets](Probability.md) and [bounded solver](tools/logic.py) |
| Where did an observation come from? | [Evidence notes](evidence.md), [video events](data/events.json), [community leads](data/community.json) and [patch index](data/patch-index.json) |

The snapshot indexes 8,120 modifier rows across 24 equipment tables. The detailed tier comparison covers 241 ordinary bow and quiver rows. Coverage varies by slot. The longer-term goal is a planner that compares routes for an actual item, including recovery after misses and materials still needed in SSF.

## Check the snapshot

```sh
python -m unittest discover -s tools
node tools/test-index.cjs
node tools/test-structure.cjs
node tools/test-recreate.cjs
```

Run the build first. Node.js 18+ is optional for the index test. Tests check the software against recorded data and synthetic cases. They cannot verify the live game server. Separate network refresh scripts may require Python's `requests` package and may change the snapshot. Run them in a separate checkout when comparing patches.

## Sources and scope

The patch boundary comes from [GGG’s launch notes](https://pathofexile2.com/community/post/683) and [1.0.0b notes](https://pathofexile2.com/community/post/8442). [PoE2DB bows](https://poe2db.tw/us/Bows) and [quivers](https://poe2db.tw/us/Quivers) take precedence over [Craft of Exile](https://www.craftofexile.com/?game=poe2) in data disputes. A database weight alone does not establish a currency’s odds. [Path of Building Community](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/tree/v0.26.0), [RePoE](https://repoe-fork.github.io/poe2/) and [poe.ninja](https://poe.ninja/poe2/builds) provide cross-checks and build context.

This independent fan project is unaffiliated with Grinding Gear Games or the listed services. Game content and third-party works belong to their respective owners. The public snapshot contains normalized research data, source links and original analysis. Source media, full transcripts, private notes and account-specific records are excluded.
