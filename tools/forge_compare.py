"""Compare replacement floors for a joint target. Never a recipe or an odds model."""
from floor_audit import catalog, evaluate, RULE_URL, MARK_URL


def compare(c, slot, ilvl, goals):
    families, marks = catalog(c, slot)
    if not marks:
        return None
    rows, differences = [], []
    for family, target in goals.items():
        levels = families.get((target['side'], family), ())
        if target['level'] not in levels or target['level'] > ilvl:
            continue
        cells, controlled = [], []
        for name, floor, source in marks:
            status, kept = evaluate(levels, ilvl, floor)
            if not kept:
                value = ('Family exception. Exact tiers unresolved.' if status == 'family exception unresolved'
                         else 'Item level below minimum.')
            else:
                passes = min(kept) >= target['level']
                value = ('Meets minimum' if passes else 'Can fall short') + ' · levels ' + ', '.join(map(str, kept))
                if passes:
                    controlled.append(name)
            cells.append(value)
        if 0 < len(controlled) < len(marks):
            differences.append(f"{target['name']} or better · only {', '.join(controlled)} clears the requested minimum without relying on an exception.")
        rows.append(dict(label=target['effect'], cells=cells))
    if not rows:
        return None
    return dict(title='Forgemark comparison', columns=[f'{name} · floor {floor}' for name, floor, _ in marks],
                rows=rows, differences=differences,
                sources=[RULE_URL, MARK_URL]+[url for _, _, url in marks],
                note='Each row is a separate question. Cells show ordinary modifier levels if that family appears. No mark forces that family. A family with every tier below the floor has unresolved tier selection. This comparison cannot establish that several targets can be forced together.',
                caution='Research only. Reforging fractures the results and blocks further marks. Replacement side on partial items and protection of unmarked lines are unresolved. No mark spend is recommended here.')
