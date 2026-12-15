"""General-purpose MDP / Stochastic Shortest Path & unintuitive crafting strategy discovery engine.

Works across any supported PoE2 1.0.0b equipment slot using real SQLite modifier pools.
Discovers and quantifies:
  1. Item-level windows that exclude unwanted high-level modifiers.
  2. Cases where lower currency grades (Plain/Greater) outperform higher grades (Greater/Perfect).
  3. Capacity manipulation / deliberate opposite-side filler strategies that eliminate directional Omens.
  4. Single-family and compound-family (A/B) blocking levers.
  5. Branch-dependent expected spend, median/p90/p95 quantiles, and finite-budget success/abandonment.

Uses PoE2DB primary weights; when unresolved raw=1 rows enter a pool, explicitly labels whether
Craft of Exile beta sensitivity weights were used. Never presents unverified weights as server truth.
"""
from collections import Counter, defaultdict
from fractions import Fraction as Q
from functools import lru_cache
import json
import math
import random

from base_pools import equipment as equipment_bases, excludes
from craft_loop import OMENS, load_pool, trials
from sensitivity import inputs as beta_inputs

ORBS = {0: 'Exalted Orb', 35: 'Greater Exalted Orb', 50: 'Perfect Exalted Orb'}
SIDE_NAME = {'P': 'prefix', 'S': 'suffix'}

QUANTILE_MIN_P = 0.005
QUANTILE_MAX_ATTEMPTS_PER_SIM = 2000
BUDGET_MAX_ATTEMPTS_PER_SIM = 500
MAX_TOTAL_ATTEMPTS = 200_000


def _validate_slot(c, slot):
    """Verify slot exists in game_data normal pool; raise ValueError otherwise."""
    if not slot or not isinstance(slot, str):
        raise ValueError(f'Unknown equipment slot: {slot!r}')
    found = c.execute(
        "select 1 from game_data where pool='normal' and slot=? limit 1", (slot,)
    ).fetchone()
    if not found:
        raise ValueError(f'Unknown equipment slot: {slot!r}')


def _resolve_base_drop_level(c, base_id):
    """Validate base_id against equipment-bases.json and base_records, returning its drop_level (>= 1)."""
    if base_id is None or base_id == '':
        return 1
    if not isinstance(base_id, str):
        raise ValueError(f'Unknown base_id: {base_id!r}')
    eq = equipment_bases()
    if base_id in eq:
        dl = eq[base_id].get('drop_level')
        return max(1, int(float(dl))) if dl is not None else 1
    row = None
    try:
        row = c.execute(
            'select base_id, requirements from base_records where base_id=?', (base_id,)
        ).fetchone()
    except Exception:
        row = None
    if row is None:
        raise ValueError(f'Unknown base_id: {base_id!r}')
    try:
        arow = c.execute(
            'select db_drop_level, db_req_level from base_audit where base_id=?', (base_id,)
        ).fetchone()
    except Exception:
        arow = None
    if arow and arow[0] not in (None, ''):
        try:
            return max(1, int(float(arow[0])))
        except (TypeError, ValueError):
            pass
    try:
        reqs = json.loads(row[1] or '{}')
        if reqs.get('level') is not None:
            return max(1, int(float(reqs['level'])))
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    return 1


def _load_weighted_pool(c, slot, base_id, ilvl):
    """Load normal pool rows for (slot, base_id, ilvl) with primary weights and optional CoE beta sensitivity."""
    _validate_slot(c, slot)
    _resolve_base_drop_level(c, base_id)
    excluded = excludes(base_id) if base_id else set()
    raw_rows = [r for r in load_pool(c, slot, ilvl) if r[:4] not in excluded]
    if slot in ('Bows', 'Quivers'):
        beta = {
            (s, f, l): int(w)
            for s, f, l, w in c.execute(
                'select side,family,level,coe_beta from weight_audit where slot=? and poe2db_raw=1', (slot,)
            )
            if w and int(w) > 1
        }
    else:
        beta = beta_inputs(slot)

    rows = []
    used_beta = []
    unresolved = []
    for side, family, ml, name, effect, w in raw_rows:
        if w is not None:
            rows.append((side, family, ml, name, effect, int(w), 'primary'))
        elif (side, family, ml) in beta:
            rows.append((side, family, ml, name, effect, int(beta[(side, family, ml)]), 'coe_beta'))
            used_beta.append(f'{family} (L{ml})')
        else:
            unresolved.append(f'{family} (L{ml})')
    return rows, sorted(set(used_beta)), sorted(set(unresolved))


def _filter_by_floor(rows, side, floor, rule='highest'):
    """Apply Minimum Modifier Level floor with whole-family exception ('highest' or 'all')."""
    side_rows = [r for r in rows if r[0] == side]
    max_lvl = defaultdict(int)
    for _, fam, ml, *_ in side_rows:
        if ml > max_lvl[fam]:
            max_lvl[fam] = ml
    out = []
    exceptions = set()
    for r in side_rows:
        _, fam, ml, *_ = r
        if ml >= floor:
            out.append(r)
        elif max_lvl[fam] < floor:
            exceptions.add(fam)
            if rule == 'all' or ml == max_lvl[fam]:
                out.append(r)
    return out, sorted(exceptions)


def _atomic_tokens(family):
    return frozenset(t for t in str(family).split('/') if t)


def discover_ilvl_windows(c, slot, base_id, targets, held=(), baseline_ilvl=None, floor=0, rule='highest'):
    """Scan item-level breakpoints from max(min_required_ilvl, drop_level) to baseline_ilvl
    to find ilvl windows that improve target hit share (or prefix x suffix hit product).
    """
    _validate_slot(c, slot)
    drop_level = _resolve_base_drop_level(c, base_id)
    if not targets:
        return []
    max_ilvl = 82 if baseline_ilvl is None else int(baseline_ilvl)
    min_ilvl = max(max(int(t['level']) for t in targets), drop_level)
    if min_ilvl >= max_ilvl:
        return []
    held_tokens = frozenset(tok for fam in held for tok in _atomic_tokens(fam))
    breakpoints = sorted({
        min_ilvl,
        max_ilvl,
        *[
            int(r[0])
            for r in c.execute(
                "select distinct level from game_data where pool='normal' and slot=? and level>=? and level<=?",
                (slot, min_ilvl, max_ilvl),
            )
            if r[0] is not None
        ],
    })

    def evaluate_at(lvl):
        rows, used_beta, unresolved = _load_weighted_pool(c, slot, base_id, lvl)
        if unresolved:
            return None
        per_side = {}
        joint = Q(1)
        for side in ('P', 'S'):
            side_targets = [t for t in targets if t['side'] == side]
            if not side_targets:
                continue
            filt, _ = _filter_by_floor(rows, side, floor, rule=rule)
            elig = [r for r in filt if held_tokens.isdisjoint(_atomic_tokens(r[1]))]
            total_w = sum(r[5] for r in elig)
            if not total_w:
                return None
            hit_w = sum(
                r[5]
                for r in elig
                if any(r[1] == t['family'] and r[2] >= int(t['level']) for t in side_targets)
            )
            if not hit_w:
                return None
            p = Q(hit_w, total_w)
            per_side[side] = {'hit_weight': hit_w, 'total_weight': total_w, 'prob': float(p)}
            joint *= p
        return {'ilvl': lvl, 'joint_hit': float(joint), 'per_side': per_side, 'used_beta': bool(used_beta)}

    baseline = evaluate_at(max_ilvl)
    if not baseline or baseline['joint_hit'] <= 0:
        return []
    best = baseline
    for lvl in breakpoints:
        if lvl == max_ilvl:
            continue
        cand = evaluate_at(lvl)
        if cand and cand['joint_hit'] > best['joint_hit'] + 1e-12:
            best = cand
    if best['ilvl'] == max_ilvl:
        return []

    # Identify the exact high-level rows excluded by stopping at best['ilvl'] under (floor, rule)
    rows_max, _, _ = _load_weighted_pool(c, slot, base_id, max_ilvl)
    target_sides = {t['side'] for t in targets}
    pruned_set = set()
    for side in target_sides:
        filt_max, _ = _filter_by_floor(rows_max, side, floor, rule=rule)
        for r in filt_max:
            if r[2] > best['ilvl'] and held_tokens.isdisjoint(_atomic_tokens(r[1])):
                pruned_set.add(f"{r[1]} L{r[2]} ({r[3]})")
    pruned = sorted(pruned_set)
    gain = best['joint_hit'] / baseline['joint_hit']
    used_beta_sensitivity = bool(best['used_beta'] or baseline['used_beta'])
    metric_label = 'prefix × suffix hit product' if len(target_sides) > 1 else 'target hit share'
    return [{
        'kind': 'ilvl_window',
        'optimal_ilvl': best['ilvl'],
        'baseline_ilvl': max_ilvl,
        'drop_level_floor': drop_level,
        'floor': floor,
        'exception_rule': rule,
        'optimal_hit': best['joint_hit'],
        'baseline_hit': baseline['joint_hit'],
        'relative_gain': gain,
        'pruned_modifiers_count': len(pruned),
        'pruned_examples': pruned[:8],
        'used_beta_sensitivity': used_beta_sensitivity,
        'summary': (
            f"Capping item level at {best['ilvl']} instead of {max_ilvl} increases {metric_label} "
            f"by {gain:.2f}x ({best['joint_hit']*100:.2f}% vs {baseline['joint_hit']*100:.2f}%) by excluding "
            f"{len(pruned)} higher-level modifier tiers."
        ),
    }]


def discover_grade_dominance(c, slot, base_id, ilvl, targets, held=()):
    """Detect cases where a lower Exalted Orb grade (0 or 35) strictly outperforms a higher grade (35 or 50)."""
    rows, used_beta, unresolved = _load_weighted_pool(c, slot, base_id, ilvl)
    if unresolved:
        return []
    held_tokens = frozenset(tok for fam in held for tok in _atomic_tokens(fam))
    discoveries = []
    for side in ('P', 'S'):
        side_targets = [t for t in targets if t['side'] == side]
        if not side_targets:
            continue
        for rule in ('highest', 'all'):
            rates = {}
            for floor in (0, 35, 50):
                if floor > ilvl:
                    continue
                filt, exceptions = _filter_by_floor(rows, side, floor, rule=rule)
                elig = [r for r in filt if held_tokens.isdisjoint(_atomic_tokens(r[1]))]
                total_w = sum(r[5] for r in elig)
                if not total_w:
                    continue
                hit_w = sum(
                    r[5]
                    for r in elig
                    if any(r[1] == t['family'] and r[2] >= int(t['level']) for t in side_targets)
                )
                rates[floor] = {
                    'prob': Q(hit_w, total_w),
                    'hit_w': hit_w,
                    'total_w': total_w,
                    'exceptions': exceptions,
                }
            for lo_f, hi_f in ((0, 35), (0, 50), (35, 50)):
                if lo_f not in rates or hi_f not in rates:
                    continue
                if rates[lo_f]['prob'] > rates[hi_f]['prob']:
                    discoveries.append({
                        'kind': 'lower_grade_dominance',
                        'side': SIDE_NAME[side],
                        'exception_rule': rule,
                        'lower_orb': ORBS[lo_f],
                        'lower_floor': lo_f,
                        'higher_orb': ORBS[hi_f],
                        'higher_floor': hi_f,
                        'lower_hit': float(rates[lo_f]['prob']),
                        'higher_hit': float(rates[hi_f]['prob']),
                        'used_beta_sensitivity': bool(used_beta),
                        'summary': (
                            f"On {SIDE_NAME[side]}es (under '{rule}' floor-exception rule), {ORBS[lo_f]} "
                            f"({float(rates[lo_f]['prob'])*100:.2f}%) strictly beats {ORBS[hi_f]} "
                            f"({float(rates[hi_f]['prob'])*100:.2f}%) while also using a cheaper orb."
                        ),
                    })
    return discoveries


def discover_family_blocking(c, slot, base_id, ilvl, targets, held=()):
    """Rank single and compound (A/B) disposable families by how much unwanted weight they block."""
    rows, used_beta, unresolved = _load_weighted_pool(c, slot, base_id, ilvl)
    if unresolved:
        return []
    held_tokens = frozenset(tok for fam in held for tok in _atomic_tokens(fam))
    target_tokens = frozenset(tok for t in targets for tok in _atomic_tokens(t['family']))
    results = []
    for side in ('P', 'S'):
        side_targets = [t for t in targets if t['side'] == side]
        if not side_targets:
            continue
        elig = [r for r in rows if r[0] == side and held_tokens.isdisjoint(_atomic_tokens(r[1]))]
        total_w = sum(r[5] for r in elig)
        hit_w = sum(
            r[5]
            for r in elig
            if any(r[1] == t['family'] and r[2] >= int(t['level']) for t in side_targets)
        )
        if not total_w or not hit_w:
            continue
        base_p = Q(hit_w, total_w)
        # Group candidate filler families (must not conflict with held or target atomic tokens)
        candidate_fams = sorted({
            r[1] for r in elig if target_tokens.isdisjoint(_atomic_tokens(r[1]))
        })
        ranked = []
        for fam in candidate_fams:
            ftoks = _atomic_tokens(fam)
            blocked_w = sum(r[5] for r in elig if not ftoks.isdisjoint(_atomic_tokens(r[1])))
            rem_w = total_w - blocked_w
            if rem_w <= 0:
                continue
            new_p = Q(hit_w, rem_w)
            ranked.append({
                'family': fam,
                'compound': '/' in fam,
                'blocked_weight': blocked_w,
                'weight_share_removed': float(Q(blocked_w, total_w)),
                'hit_before': float(base_p),
                'hit_after': float(new_p),
                'relative_gain': float(new_p / base_p),
            })
        ranked.sort(key=lambda x: (-x['blocked_weight'], x['family']))
        if ranked:
            results.append({
                'kind': 'family_blocking',
                'side': SIDE_NAME[side],
                'used_beta_sensitivity': bool(used_beta),
                'top_blockers': ranked[:5],
                'compound_blockers': [x for x in ranked if x['compound']][:3],
            })
    return results


def _solve_filler_side(rows, t_side, targets, held_tokens, used_counts, rule='highest', floor=0):
    """Exact Bellman DP on target_side plus click-level transition model.

    Any filler that conflicts with a needed target's atomic tokens (including compound A/B families)
    is treated as an immediate BRICK so no further clicks are spent on a dead branch.
    """
    filt, _ = _filter_by_floor(rows, t_side, floor, rule=rule)
    t_map = {t['family']: int(t['level']) for t in targets}
    needed_fams = tuple(sorted(t_map))
    spare_t = 3 - used_counts[t_side] - len(targets)

    @lru_cache(None)
    def solve_side(blocked_toks, missing, spares_left):
        """Returns (finish_prob, expected_clicks_on_one_attempt) as exact Fractions."""
        if not missing:
            return Q(1), Q(0)
        elig = [r for r in filt if blocked_toks.isdisjoint(_atomic_tokens(r[1]))]
        total_w = sum(r[5] for r in elig)
        if not total_w:
            return Q(0), Q(0)
        by_fam = defaultdict(lambda: [0, 0])  # [total_w, hit_w]
        for _, fam, ml, _, _, w, _ in elig:
            by_fam[fam][0] += w
            if fam in missing and ml >= t_map[fam]:
                by_fam[fam][1] += w
        win = Q(0)
        clicks = Q(1)
        for fam, (fw, hw) in by_fam.items():
            ftoks = _atomic_tokens(fam)
            if fam in missing:
                if hw > 0:
                    next_missing = tuple(x for x in missing if x != fam)
                    if not any(not ftoks.isdisjoint(_atomic_tokens(m)) for m in next_missing):
                        cw, cc = solve_side(blocked_toks | ftoks, next_missing, spares_left)
                        p_branch = Q(hw, total_w)
                        win += p_branch * cw
                        clicks += p_branch * cc
            elif spares_left > 0 and not any(not ftoks.isdisjoint(_atomic_tokens(m)) for m in missing):
                cw, cc = solve_side(blocked_toks | ftoks, missing, spares_left - 1)
                p_branch = Q(fw, total_w)
                win += p_branch * cw
                clicks += p_branch * cc
        return win, clicks

    p_finish, e_clicks = solve_side(held_tokens, needed_fams, spare_t)
    if p_finish <= 0:
        return p_finish, e_clicks, None

    state_ids = {}
    transitions = []

    def build_transitions(blocked_toks, missing, spares_left):
        if not missing:
            return -1
        key = (blocked_toks, missing, spares_left)
        if key in state_ids:
            return state_ids[key]
        sid = len(transitions)
        state_ids[key] = sid
        transitions.append([])
        elig = [r for r in filt if blocked_toks.isdisjoint(_atomic_tokens(r[1]))]
        total_w = sum(r[5] for r in elig)
        if not total_w:
            return sid
        by_fam = defaultdict(lambda: [0, 0])
        for _, fam, ml, _, _, w, _ in elig:
            by_fam[fam][0] += w
            if fam in missing and ml >= t_map[fam]:
                by_fam[fam][1] += w
        cum = 0.0
        edges = []
        for fam, (fw, hw) in by_fam.items():
            ftoks = _atomic_tokens(fam)
            if fam in missing:
                if hw > 0:
                    next_missing = tuple(x for x in missing if x != fam)
                    if not any(not ftoks.isdisjoint(_atomic_tokens(m)) for m in next_missing):
                        nxt = build_transitions(blocked_toks | ftoks, next_missing, spares_left)
                        cum += hw / total_w
                        edges.append((cum, nxt))
            elif spares_left > 0 and not any(not ftoks.isdisjoint(_atomic_tokens(m)) for m in missing):
                nxt = build_transitions(blocked_toks | ftoks, missing, spares_left - 1)
                cum += fw / total_w
                edges.append((cum, nxt))
        transitions[sid] = edges
        return sid

    build_transitions(held_tokens, needed_fams, spare_t)
    return p_finish, e_clicks, transitions


def _filler_with_click_model(c, slot, base_id, ilvl, targets, held=(), used=None, rule='highest', floor=0):
    rows, used_beta, unresolved = _load_weighted_pool(c, slot, base_id, ilvl)
    if unresolved or not targets:
        return None, None
    used_counts = Counter(used or {})
    held_tokens = frozenset(tok for fam in held for tok in _atomic_tokens(fam))
    target_sides = {t['side'] for t in targets}
    if len(target_sides) != 1:
        return None, None
    t_side = next(iter(target_sides))
    o_side = 'P' if t_side == 'S' else 'S'
    open_other = 3 - used_counts[o_side]
    if open_other <= 0:
        return None, None
    if used_counts[t_side] + len(targets) > 3:
        return None, None

    p_finish, e_clicks, click_model = _solve_filler_side(
        rows, t_side, targets, held_tokens, used_counts, rule=rule, floor=floor
    )
    if p_finish <= 0:
        return None, None

    direct_clicks_per_finish = e_clicks / p_finish
    direct_omens_per_finish = direct_clicks_per_finish

    filler_omens_per_attempt = Q(open_other)
    filler_omens_per_finish = filler_omens_per_attempt / p_finish
    filler_extra_exalts_per_finish = Q(open_other) / p_finish

    saved_target_omens = direct_omens_per_finish
    net_omen_delta = direct_omens_per_finish - filler_omens_per_finish

    tradeoff_note = (
        f"Trades {float(filler_omens_per_finish):.2f} {OMENS[o_side]} + "
        f"{float(filler_extra_exalts_per_finish):.2f} plain Exalted Orbs to save "
        f"{float(saved_target_omens):.2f} {OMENS[t_side]}; not a strict dominance "
        f"unless {OMENS[t_side]} is scarcer."
    )

    result = {
        'kind': 'capacity_manipulation_filler',
        'target_side': SIDE_NAME[t_side],
        'opposite_side': SIDE_NAME[o_side],
        'open_opposite_slots': open_other,
        'orb_used': ORBS[floor],
        'exception_rule': rule,
        'used_beta_sensitivity': bool(used_beta),
        'finish_prob_one_attempt': float(p_finish),
        'expected_target_clicks_per_attempt': float(e_clicks),
        'direct_baseline': {
            'target_omen': OMENS[t_side],
            'omens_per_finish': float(direct_omens_per_finish),
            'target_orbs_per_finish': float(direct_clicks_per_finish),
        },
        'fill_opposite_first': {
            'filler_omen': OMENS[o_side],
            'filler_omens_per_finish': float(filler_omens_per_finish),
            'target_omens_per_finish': 0.0,
            'extra_plain_exalts_per_finish': float(filler_extra_exalts_per_finish),
            'target_orbs_per_finish': float(direct_clicks_per_finish),
        },
        'saves_target_omens': True,
        'net_omen_count_delta': float(net_omen_delta),
        'saved_target_side_omens_per_finish': float(saved_target_omens),
        'tradeoff_note': tradeoff_note,
        'summary': (
            f"Filling the {open_other} open {SIDE_NAME[o_side]} slot(s) to 3/3 first trades "
            f"{float(filler_omens_per_finish):.2f} {OMENS[o_side]} + "
            f"{float(filler_extra_exalts_per_finish):.2f} plain Exalted Orbs to save "
            f"{float(saved_target_omens):.2f} {OMENS[t_side]} per finish "
            f"(net Omen count delta: {float(net_omen_delta):+.2f}/finish; not a strict dominance "
            f"unless {OMENS[t_side]} is scarcer)."
        ),
    }
    return result, click_model


def discover_filler_omen_savings(c, slot, base_id, ilvl, targets, held=(), used=None, rule='highest', floor=0):
    """Exact Bellman SSP comparison: direct Omen-guided Exalts vs deliberately filling the opposite side to 3/3.

    Reports the exact tradeoff between two distinct Omen types plus extra plain Exalted Orbs;
    never treats different Omens or extra Exalted Orbs as equivalent currencies in SSF.
    """
    result, _ = _filler_with_click_model(
        c, slot, base_id, ilvl, targets, held=held, used=used, rule=rule, floor=floor
    )
    return result


def _build_fallback_click_model(p_finish, expected_clicks_per_attempt):
    """Construct an exact click-level transition chain matching (p_finish, expected_clicks_per_attempt)
    without rounding expected_clicks to an integer.
    """
    p = min(1.0, max(0.0, float(p_finish)))
    e = max(1.0, float(expected_clicks_per_attempt))
    if e <= 1.0 + 1e-12:
        return [[(p, -1)]]
    k = max(2, int(math.ceil(e)))
    if k == 2:
        p_cont = min(1.0, max(0.0, e - 1.0))
        if p_cont >= p:
            p2 = min(1.0, p / p_cont) if p_cont > 0 else 0.0
            return [[(p_cont, 1)], [(p2, -1)]]
        p_win1 = max(0.0, p - p_cont)
        return [[(p_win1, -1), (min(1.0, p_win1 + p_cont), 1)], [(1.0, -1)]]
    # General k >= 3: find r in (0, 1] such that 1 + r + ... + r^(k-1) == e
    lo, hi = 0.0, 1.0
    for _ in range(50):
        mid = (lo + hi) / 2.0
        val = sum(mid ** j for j in range(k))
        if val < e:
            lo = mid
        else:
            hi = mid
    r = (lo + hi) / 2.0
    reach_last = r ** (k - 1)
    transitions = []
    if reach_last >= p:
        for i in range(k - 1):
            transitions.append([(r, i + 1)])
        transitions.append([(min(1.0, p / reach_last) if reach_last > 0 else 0.0, -1)])
    else:
        p_win1 = max(0.0, p - reach_last)
        transitions.append([(p_win1, -1), (min(1.0, p_win1 + r), 1)])
        for i in range(1, k - 1):
            transitions.append([(r, i + 1)])
        transitions.append([(1.0, -1)])
    return transitions


def simulate_policy_budget(p_finish, expected_clicks_per_attempt, orb_name, omen_name=None,
                           budget=None, n_sims=2000, seed=42, click_model=None, step_probs=None,
                           max_attempts_per_sim=BUDGET_MAX_ATTEMPTS_PER_SIM):
    """Click-level seeded Monte Carlo quantiles (p50, p90, p95) and finite-budget success/abandonment.

    Enforces strict per-simulation and aggregate iteration caps so tiny probabilities never hang.
    Reports raw wins and simulation counts so UI precision (e.g. 0 / 2,000) is always explicit.
    """
    if p_finish <= 0:
        return None
    rng = random.Random(seed)
    if click_model is not None:
        transitions = click_model
    elif step_probs is not None:
        probs = [min(1.0, max(0.0, float(x))) for x in step_probs]
        transitions = [
            [(probs[i], -1 if i == len(probs) - 1 else i + 1)]
            for i in range(len(probs))
        ] if probs else [[(min(1.0, float(p_finish)), -1)]]
    else:
        transitions = _build_fallback_click_model(p_finish, expected_clicks_per_attempt)

    max_clicks_per_attempt = max(1, len(transitions) + 1)

    def run_one_attempt():
        state = 0
        clicks = 0
        for _ in range(max_clicks_per_attempt):
            clicks += 1
            u = rng.random()
            nxt = None
            for cum, target_state in transitions[state]:
                if u < cum:
                    nxt = target_state
                    break
            if nxt == -1:
                return True, clicks
            if nxt is None:
                return False, clicks
            state = nxt
        return False, clicks

    def q(arr, p):
        s = sorted(arr)
        return s[min(len(s) - 1, max(0, int(p * (len(s) - 1) + 0.999999)))]

    out = {'seed': seed, 'simulations': n_sims, 'click_level': True}
    if p_finish >= QUANTILE_MIN_P:
        orbs = []
        omens = []
        attempts_list = []
        total_q_attempts = 0
        capped_q_sims = 0
        for _ in range(n_sims):
            if total_q_attempts >= MAX_TOTAL_ATTEMPTS:
                break
            o_cnt = 0
            m_cnt = 0
            tries = 0
            finished = False
            for _try in range(QUANTILE_MAX_ATTEMPTS_PER_SIM):
                tries += 1
                total_q_attempts += 1
                ok, clicks = run_one_attempt()
                o_cnt += clicks
                if omen_name:
                    m_cnt += clicks
                if ok:
                    finished = True
                    break
            if not finished:
                capped_q_sims += 1
            attempts_list.append(tries)
            orbs.append(o_cnt)
            if omen_name:
                omens.append(m_cnt)
        out['simulations'] = len(orbs)
        out['attempts_quantiles'] = {
            'p50': q(attempts_list, 0.5),
            'p90': q(attempts_list, 0.9),
            'p95': q(attempts_list, 0.95),
        }
        out['quantiles_per_finish'] = {
            orb_name: {'p50': q(orbs, 0.5), 'p90': q(orbs, 0.9), 'p95': q(orbs, 0.95)},
        }
        if omen_name:
            out['quantiles_per_finish'][omen_name] = {'p50': q(omens, 0.5), 'p90': q(omens, 0.9), 'p95': q(omens, 0.95)}
        if capped_q_sims:
            out['quantiles_capped_sims'] = capped_q_sims
    else:
        out['attempts_quantiles'] = {
            'p50': trials(p_finish, 0.50),
            'p90': trials(p_finish, 0.90),
            'p95': trials(p_finish, 0.95),
        }
        out['attempts_quantiles_method'] = 'exact_geometric'
        out['quantiles_note'] = (
            f'Monte Carlo spend quantiles omitted because finish probability ({p_finish:.6g}) is below 0.5%; '
            'attempts quantiles are exact closed-form geometric quantiles.'
        )

    if budget:
        clean_budget = {}
        for k, v in budget.items():
            if type(v) is not int or v < 0:
                raise ValueError('Budget quantities must be non-negative integers.')
            clean_budget[k] = v

        orb_budgeted = orb_name in clean_budget
        omen_budgeted = bool(omen_name and omen_name in clean_budget)
        if not orb_budgeted and not omen_budgeted:
            exp_clicks_to_finish = float(expected_clicks_per_attempt) / float(p_finish)
            out['budget'] = {
                'limits': clean_budget,
                'wins': n_sims,
                'simulations': n_sims,
                'success_prob_within_budget': 1.0,
                'abandon_prob': 0.0,
                'expected_spend_before_abandon': {
                    orb_name: exp_clicks_to_finish,
                    **({omen_name: exp_clicks_to_finish} if omen_name else {}),
                },
                'budget_unconstrained': True,
                'note': 'Budget does not include any currency spent by this policy.',
            }
            return out

        wins = 0
        spent_orb = 0
        spent_omen = 0
        actual_sims = 0
        total_b_attempts = 0
        capped_b_sims = 0
        cap_per_sim = max(1, int(max_attempts_per_sim))

        for _ in range(n_sims):
            if total_b_attempts >= MAX_TOTAL_ATTEMPTS:
                break
            actual_sims += 1
            rem_orb = clean_budget[orb_name] if orb_budgeted else None
            rem_omen = clean_budget[omen_name] if omen_budgeted else None
            finished = False
            exhausted = False
            for _attempt in range(cap_per_sim):
                total_b_attempts += 1
                state = 0
                for _click in range(max_clicks_per_attempt):
                    if (rem_orb is not None and rem_orb < 1) or (rem_omen is not None and rem_omen < 1):
                        exhausted = True
                        break
                    if rem_orb is not None:
                        rem_orb -= 1
                    spent_orb += 1
                    if omen_name:
                        if rem_omen is not None:
                            rem_omen -= 1
                        spent_omen += 1
                    u = rng.random()
                    nxt = None
                    for cum, target_state in transitions[state]:
                        if u < cum:
                            nxt = target_state
                            break
                    if nxt == -1:
                        finished = True
                        break
                    if nxt is None:
                        break
                    state = nxt
                if finished or exhausted:
                    break
            if finished:
                wins += 1
            elif not exhausted:
                capped_b_sims += 1

        denom = max(1, actual_sims)
        budget_out = {
            'limits': clean_budget,
            'wins': wins,
            'simulations': actual_sims,
            'success_prob_within_budget': wins / denom,
            'abandon_prob': 1.0 - wins / denom,
            'expected_spend_before_abandon': {
                orb_name: spent_orb / denom,
                **({omen_name: spent_omen / denom} if omen_name else {}),
            },
        }
        if capped_b_sims:
            budget_out['capped_sims'] = capped_b_sims
            budget_out['max_attempts_per_sim'] = cap_per_sim
            budget_out['note'] = (
                f'{capped_b_sims} of {actual_sims} rollouts hit the {cap_per_sim}-attempt cap.'
            )
        out['budget'] = budget_out
    return out


def discover_strategies(c, slot, base_id, ilvl, targets, held=(), used=None, rule='highest', floor=0, budget=None):
    """Run all strategy discovery modules for an arbitrary PoE2 equipment slot and target specification."""
    _validate_slot(c, slot)
    _resolve_base_drop_level(c, base_id)
    ilvl_wins = discover_ilvl_windows(
        c, slot, base_id, targets, held=held, baseline_ilvl=ilvl, floor=floor, rule=rule
    )
    grades = discover_grade_dominance(c, slot, base_id, ilvl, targets, held=held)
    blockers = discover_family_blocking(c, slot, base_id, ilvl, targets, held=held)
    filler, click_model = _filler_with_click_model(
        c, slot, base_id, ilvl, targets, held=held, used=used, rule=rule, floor=floor
    )
    mc = None
    if filler and filler['finish_prob_one_attempt'] > 0:
        mc = simulate_policy_budget(
            filler['finish_prob_one_attempt'],
            filler['expected_target_clicks_per_attempt'],
            filler['orb_used'],
            filler['direct_baseline']['target_omen'],
            budget=budget,
            click_model=click_model,
        )
    return {
        'slot': slot,
        'base_id': base_id,
        'ilvl': ilvl,
        'patch': '1.0.0b',
        'ilvl_windows': ilvl_wins,
        'grade_dominance': grades,
        'family_blocking': blockers,
        'capacity_manipulation': filler,
        'monte_carlo': mc,
    }
