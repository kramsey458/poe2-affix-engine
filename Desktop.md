# Affix Workbench

A local browser interface for the affix engine. **Internal candidate, first prototype.** It shows what the reader and the catalogue already say. It adds no game claims of its own.

No view here is a released recipe, a success rate or a complete reconstruction of how an item was made. Read the [review ledger](review.md) before spending currency.

## Run it

```sh
python tools/desktop.py
```

The command prints an address such as `http://127.0.0.1:8765/`. Open it in a browser on the same machine. Press Ctrl+C to stop. Use `--port 0` to let the system pick a free port. Pass --open to launch the default browser. On Windows, Start Workbench.cmd prepares a missing index and starts the app on a free port.

It needs Python 3.11 or newer and the local `ice-shot.sqlite` built by `python tools/build.py`. It uses the standard library only.

## Find your way around

Choose **Design**, **Recreate**, **Continue**, or **Upgrade** in the top navigation. **Tools** opens the item reader, modifier browser and bow comparison. On a small screen open **Menu**. Your pasted text and choices are local to this page and clear on reload.

### Follow the craft guide

**Design** and **Continue** open on the [craft guide](CraftGuide.md). Make the click it shows, press what you rolled, and it picks the next click for that exact item. **Your item** follows along and can be corrected by hand. **Toolbox and scarcity** controls which currency it may use. Those settings last until you reload.

Choose **Fixed routes** above the plan for the hit-or-stop comparisons described below. **Optional** targets, minimum rolls and **My materials** apply to fixed routes only.

### Recreate a more attainable item

1. Paste the English item text, the text from poe.ninja's Copy button or a Path of Building export into **Recreate**. Pick the correct reading when the same values fit more than one tier. Check the advanced tooltip before choosing.
2. In a supported crafting order, choose **Aim for** on the step you want to change. The default matches the pasted tier exactly. A minimum of T4 accepts eligible T1, T2, T3 and T4 in that same modifier family, on that side, with the same stat wording. A T4 hybrid still needs both of its stats. The exact values inside a tier can vary.
3. Compare the revised target, materials and odds with the original. **Original or better** accepts stronger ordinary tiers. **Lower all by 1** steps down to the next available options. **Reset exact** restores the pasted targets. When a matching Essence grade exists, its currency and fixed effect change together. A fixed source has no interchangeable tier in this plan.
4. Select the actual tier under **I rolled** for the displayed modifier, or **On my base** for a starting requirement. A lower roll can still meet your chosen minimum. A different family, source, or side cannot pass just because its tier is high. Stop and reassess any other outcome. These controls record your choice and do not read the game.

A suggested change compares the total accepted weight for one additional tier of flexibility on each eligible random step. The largest ratio is shown. It measures the change on that step with the same earlier modifier families. It does not optimize across all starting items or recipes, model the price of finding the start, or establish in-game rates. A bound stays a bound. If the chance of getting a prefix is unknown, the chance given a prefix is only part of the calculation.

The editor covers complete source orders on ordinary equipment and clean magic flasks and charms with identifiable tiers. A Well choice can have adjustable tier requirements even when its reveal odds are unknown. Incomplete readings, locked items, unsupported fracture sequences and special effects without a tier ladder keep their limits. Switching the target never changes the original item text or moves the modifier to a different step.

### Start with the item you own

In **Design**, choose **Lock** beside every ordinary target already present at the selected tier or better, then set **Magic** or **Rare**. A magic start has at most one modifier on each side. For any extra affixes, special sources, or exact values, paste the entire current item in **Continue**. A manual start assumes no other occupied slots. Editing a locked affix or changing the base clears the affected lock.

**Recreate** offers **I have this start** and **Lock through step N** on supported complete orders. Confirm all requirements through that step, including disposable lines and source tags. For a two-line magic item, choose the first actual hit before locking. A failed tier check stops the forecast. Change the roll, change the target or reset progress to continue. Locks belong to one route in this tab. They neither alter the game nor protect an affix.

**From here** removes earlier costs. It separates the no-miss shopping list, average spend before the first miss on this item, and any hypothetical cost over repeated identical starts. If a reveal has no distribution, check the cost of reaching it. Sockets and finding replacement bases are extra.

**Estimate retry costs** lets you enter observations or what-if chances for unmeasured steps. **Budget Well retries** adds bounded repeats, optional Echoes and removals between rounds. See [retry budgets](RetryBudget.md). If a route starts with a rare already carrying the special lines, its budget excludes the entire cost of acquiring those lines.

**Bricks this path** means the required additions no longer fit, a family is blocked, or a reserved removal is compromised. It does not establish that the item is worthless. A spare means the target still fits by slot and family. Reassess the actual result. Destructive actions and irreversible locks carry separate warnings.

Under **Optimize & compare strategies**, open **Optimize each roll from the rare item**. Where floor assumptions differ, select one. Follow each hit or unrelated roll that fits a spare slot. This separate experiment changes the Exalt grade and side as the pool changes. See [the model](CraftingModel.md) for limits.

## What it shows

| View | State | Source |
| --- | --- | --- |
| Inspect an item | available | `item_reader.inspect(c, text, base_id)` |
| Compare bows | available | [Weapon input model](Upgrade.md) |
| Browse modifiers | available | one parameterized query on `game_data`, ordinary pool only |
| Craft guide | prototype | [Solver](tools/craft_policy.py) and [guide](tools/craft_guide.py) |
| Fixed routes and upgrades | prototype | [Complete targets](tools/whole_item.py), [source replay](tools/recipe_backwards.py) and [SSF bow comparisons](tools/progression.py) |

The top bar shows the local patch. Open the patch information for the snapshot date, review status and catalogue size. If the local patch data cannot be verified, the workbench pauses planning.

### Planner

- **Design an item** accepts one to six ordinary affix families and minimum tiers. Mark an affix optional and choose **Skip optional modifiers** to compare a shorter target when a fallback exists. A magic item may already satisfy the required modifiers. The starting lines must exist together. Materials cover a single attempt from that start. Stop and replan on a miss. Side control leaves the family, tier and roll uncertain.
- **Continue a craft** reuses the objective. The plan shows the actual modifier values you pasted if it can read them. Match the base and actual item level and paste a complete English game tooltip with separators and explicit implicit tags, or PoB item text with an accurate Implicits count. Use the bow sample to see the impact of an unwanted suffix. Expand **Try a quiver before and after a Regal** and switch between the hit and miss to see why preserving a sole removable prefix changes the next decision. These are synthetic states. Ambiguous tiers, special items and many unusual tags can stop the planner.
- **Recreate an item** accepts ordinary bow or quiver tooltips and English PoB text. Preserve the crafted tag when available. Partial reconstructions leave specific lines outstanding. A tier substitute may have a different source or roll.
- **Upgrade my bow** accepts the displayed bow damage and attack speed. Set the actual item level available separately from the map tier. Comparisons cover the modeled weapon contribution only. Stock is optional. A route can require materials you do not own.

Expand **Compare bases and item levels** to see which requirement sets the ordinary item-level floor and what each alternative gains or loses. **Compare Forgemarks** considers each family separately under the two recorded replacement floors. The same grade can exclude low rolls in one family and leave another family unresolved. It makes no prediction of which family appears.

**When can you skip side control?** Suppose the remaining goals fill every open prefix and suffix. Every available side contains a needed slot. Each successful addition consumes one slot and one target on the same side, so the equality survives. A plain addition can never land on an entirely unwanted side along that path. An unwanted family or too-low tier still breaks the full target. In contrast, at two prefixes and two suffixes with just one suffix desired, an unwanted prefix remains possible. The planner handles these states differently. This deduction concerns slot eligibility only. It does not compare family odds or establish an optimal strategy.

**Projected path** includes steps outside the pinned action model. **Held experiment** hides an irreversible hypothesis behind a separate disclosure. Neither is an instruction to spend currency. The first route can have fewer random additions but a much harder starting item. No drop rate, expected spend or market value is inferred. The prototype omits many mechanics, including automated Forgemark sequences. Check the [scope](FIRST_RELEASE.md) for the full release criteria.

### Compare bows

Paste two English weapon headers with the full displayed damage and attacks per second above Item Level. The [comparison model](Upgrade.md) uses the displayed ranges. It treats absent damage types as zero, so truncated headers may mislead. It does not infer elemental types from an unlabelled combined line. The synthetic example illustrates how a bow can gain total weapon DPS while losing cold input. The arrow and single-shard rows are separate. No hit count or character DPS is assumed.

### Item reader

Paste one item in English, from the game clipboard or from Path of Building. The view shows:

- the base, its audit status, item level, rarity, affix table and metadata ID
- blockers and checks: every reader warning, each unresolved line, each line with several candidate records, and each floor check that is not a plain pass
- each identified line with its source tags, and for each candidate record the level gate, source pool, side, modifier level, name, family, catalogue range, modifier tags and a PoE2DB link
- a tier ambiguity note when one line matches more than one record
- structural hypotheses from the reader, with their status and warnings
- Iron and mark floor checks (`mark_checks`, or `iron_checks` if that is all the reader returns)

**Load synthetic sample** fills the box with a hand-written item. It is not a real or observed item. It carries one fractured line, one ambiguous line and one line that matches nothing, so each part of the view has something to show.

If the reader reports an ambiguous base, paste one of the listed metadata IDs into the optional field and read again.

### Gear search

Pick an equipment table, a side, an item level and optional literal text. The text matches a modifier name, effect, family or tag exactly as typed. `%` and `_` are ordinary characters. Results list ordinary rows at or below the item level, grouped by family, capped at 200 rows. A chip counts matching rows that need a higher item level.

## What it does not do

- It does not save items, searches or settings. There is no storage in the browser and no write to disk.
- It does not log request content.
- It makes no outbound request. Reference links to PoE2DB open only when you click them.
- It does not show the reader's `magic_start` record. That record carries next-step leads, and held candidates are not presented here. The view says when one was withheld.
- The planner sorts candidate finishes by the number of random additions, then shortfall and material units. This ordering does not estimate acquisition cost or expected value.

## Safety model

| Concern | Control |
| --- | --- |
| LAN exposure | The bind address is the constant `127.0.0.1`. There is no host option. Address reuse is off. |
| DNS rebinding | The `Host` header must be `127.0.0.1:port` or `localhost:port`. |
| Cross-site calls | `Origin`, when sent, must be the app's own. POST requires it. `Sec-Fetch-Site`, when sent, must be `same-origin` (or `none` for opening a page). Every API call needs the `X-Workbench: 1` header, which a foreign page cannot send without a preflight, and preflights are refused. No CORS header is ever sent. |
| Large or slow requests | POST needs `Content-Length` of at most 64 KiB and `application/json`. Chunked bodies are refused. Each socket read times out after 5 seconds. |
| File access | Assets come from the fixed `ASSETS` table of files in `desktop/`. A request path is only ever a dictionary key. |
| Database | Opened per request through `starts.connect()` in `mode=ro`, with `PRAGMA query_only=ON`. All queries are parameterized. |
| Script injection | No `innerHTML`, `eval` or inline script. All text enters the page as text nodes. The content security policy is `default-src 'none'` with scripts, styles, images and connections from the app's own origin only. |
| Links | Only `https` links to `poe2db.tw` or `craftofexile.com` become links, checked on the server and again in the page. |

Recreate shows where each part of the item comes from: every modifier with its source, then base, sockets, socketed items, quality and corruption. An item made before patch 1.0.0 is read with the pre-1.0 tables and says so in one block. See [what stops a reading and what does not](Reconstruction.md#what-stops-a-reading-and-what-does-not).

## Layout

```
tools/desktop.py        server, guards and API functions
tools/craft_guide.py    craft guide requests and wording
tools/craft_policy.py   craft guide solver and replays
tools/test_desktop.py   request tests through the real handler, no socket
desktop/index.html      shell
desktop/app.css         theme
desktop/app.js          status, tabs, panel registry
desktop/api.js          the only fetch call
desktop/dom.js          text-safe DOM helpers
desktop/planner.js      design, recreate, continue and upgrade
desktop/guide.js        craft guide
desktop/guide.css       craft guide theme
desktop/item.js         item reader view
desktop/search.js       gear search view
desktop/compare.js      compare two bow tooltips
desktop/icon.svg        icon
```

API routes include `POST /api/guide` with `{slot, base, ilvl, goals, toolbox, item or text}`, `POST /api/compare` with `{current, candidate}`, `GET /api/status`, `GET /api/options`, `POST /api/inspect` with `{text, base_id}`, `POST /api/search` with `{slot, side, ilvl, query}`. Errors return `{error}` with a 4xx status.

## Add a view

1. Write the server function `api_name(c, payload)` in `tools/desktop.py`. Validate every field. Add it to `POST_ROUTES`.
2. Set the panel's `state` to `available` in `PANELS`.
3. Write `desktop/name.js` that exports `mount(root, ctx)`. Build the page with `h()` from `dom.js`.
4. Add the module to `MOUNTS` in `desktop/app.js`, its path to `PATHS` in `desktop/api.js` and its file to `ASSETS` in `tools/desktop.py`.

A pending view needs no code and no import.

## Tests

```sh
python -m unittest discover -s tools -p "test_desktop.py"
```

`node tools/test-recreate.cjs` renders the Recreate readout against a DOM stub and counts its warning boxes.

Run from the repository root with `discover`. The tests feed raw requests to the real handler through an in-memory socket. They open no port and start no server. They cover the asset table, path traversal, host, origin and fetch-site checks, methods, body bounds, read-only access, input validation, the synthetic sample, agreement with `item_reader.inspect`, literal search and the status panel list.

## Limits

- The interface has been exercised in headless Chromium. Real game execution is a separate question.
- English item text only. The reader's own limits apply: merged totals, advanced text and special effects can stay unresolved.
- Any program running on this machine as you can call the loopback API. It is read only, so it can learn nothing beyond what the repository already holds.
- One thread per request and no rate limit. Fine for one local user.
- The planner can copy an individual route. The app has no saved sessions.
- The structural hypotheses card depends on the shape `reconstruct` returns today. Fields it does not know are ignored.
