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
import random

from base_pools import excludes
from craft_loop import OMENS, load_pool
from sensitivity import inputs as beta_inputs

ORBS = {0: 'Exalted Orb', 35: 'Greater Exalted Orb', 50: 'Perfect Exalted Orb'}
SIDE_NAME = {'P': 'prefix', 'S': 'suffix'}


def _load_weighted_pool(c, slot, base_id, ilvl):
    """Load normal pool rows for (slot, base_id, ilvl) with primary weights and optional CoE beta sensitivity."""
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


def discover_ilvl_windows(c, slot, base_id, targets, held=()):
    """Scan item-level breakpoints from min_required_ilvl to 82 to find ilvl windows that improve odds."""
    if not targets:
        return []
    min_ilvl = max(int(t['level']) for t in targets)
    max_ilvl = 82
    if min_ilvl >= max_ilvl:
        return []
    held_tokens = frozenset(tok for fam in held for tok in _atomic_tokens(fam))
    excluded = excludes(base_id) if base_id else set()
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
            elig = [r for r in rows if r[0] == side and held_tokens.isdisjoint(_atomic_tokens(r[1]))]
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

    # Identify the exact high-level rows excluded by stopping at best['ilvl']
    rows_max, _, _ = _load_weighted_pool(c, slot, base_id, max_ilvl)
    target_sides = {t['side'] for t in targets}
    pruned = sorted({
        f"{r[1]} L{r[2]} ({r[3]})"
        for r in rows_max
        if r[0] in target_sides and r[2] > best['ilvl'] and held_tokens.isdisjoint(_atomic_tokens(r[1]))
    })
    gain = best['joint_hit'] / baseline['joint_hit']
    return [{
        'kind': 'ilvl_window',
        'optimal_ilvl': best['ilvl'],
        'baseline_ilvl': max_ilvl,
        'optimal_hit': best['joint_hit'],
        'baseline_hit': baseline['joint_hit'],
        'relative_gain': gain,
        'pruned_modifiers_count': len(pruned),
        'pruned_examples': pruned[:8],
        'used_beta_sensitivity': best['used_beta'],
        'summary': (
            f"Capping item level at {best['ilvl']} instead of {max_ilvl} increases single-step target share "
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


def discover_filler_omen_savings(c, slot, base_id, ilvl, targets, held=(), used=None, rule='highest', floor=0):
    """Exact Bellman SSP comparison: direct Omen-guided Exalts vs deliberately filling the opposite side to 3/3.

    When all remaining targets are on one side `target_side`, and `other_side` has `k = 3 - used[other_side] > 0`
    open slots (and 0 remaining targets on `other_side`), filling `other_side` with `k` plain Exalted Orbs
    (via directional Omen on `other_side` only if needed, OR when `other_side` is filled before chasing
    `target_side`) eliminates directional Omens on EVERY subsequent roll on `target_side`!

    More generally, compares exact expected directional Omens and Exalted Orbs per finish between:
      - Baseline (direct): immediately use directional Omen + Exalted Orb on `target_side` for each needed target.
      - Strategy (fill_opposite_first): if `target_side` has >= 2 targets (or low hit rate) and `other_side` has
        open slots, compare filling `other_side` to 3/3 first (using 1 directional Omen per filler slot, or 0
        if we accept a filler on either side when `target_side` has spare slots) vs paying an Omen on every
        failed/retried `target_side` click!
    """
    rows, used_beta, unresolved = _load_weighted_pool(c, slot, base_id, ilvl)
    if unresolved or not targets:
        return None
    used_counts = Counter(used or {})
    held_tokens = frozenset(tok for fam in held for tok in _atomic_tokens(fam))
    target_sides = {t['side'] for t in targets}
    if len(target_sides) != 1:
        return None
    t_side = next(iter(target_sides))
    o_side = 'P' if t_side == 'S' else 'S'
    open_other = 3 - used_counts[o_side]
    if open_other <= 0:
        return None
    if used_counts[t_side] + len(targets) > 3:
        return None

    filt, _ = _filter_by_floor(rows, t_side, floor, rule=rule)
    t_map = {t['family']: int(t['level']) for t in targets}
    needed_fams = tuple(sorted(t_map))

    # Exact Bellman DP on target_side (no misses allowed beyond spare slots on t_side)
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
                    cw, cc = solve_side(blocked_toks | ftoks, tuple(x for x in missing if x != fam), spares_left)
                    p_branch = Q(hw, total_w)
                    win += p_branch * cw
                    clicks += p_branch * cc
            elif spares_left > 0:
                cw, cc = solve_side(blocked_toks | ftoks, missing, spares_left - 1)
                p_branch = Q(fw, total_w)
                win += p_branch * cw
                clicks += p_branch * cc
        return win, clicks

    p_finish, e_clicks = solve_side(held_tokens, needed_fams, spare_t)
    if p_finish <= 0:
        return None

    # Baseline (Direct Omen on every target-side click):
    # Each click on target_side spends 1 orb + 1 directional Omen (OMENS[t_side]).
    direct_clicks_per_finish = e_clicks / p_finish
    direct_omens_per_finish = direct_clicks_per_finish

    # Strategy (Fill opposite side to 3/3 first using cheap plain Exalt + Omen[o_side],
    # OR if filling opposite side once per rare base before chasing target_side):
    # On each attempt: pay `open_other` plain Exalts + `open_other` Omen[o_side] ONCE,
    # then 0 Omen[t_side] on all `e_clicks` target-side clicks!
    # Wait: even better! If `open_other == 1` and `e_clicks > 1` (e.g. 2+ target clicks or spare slot),
    # filling the 1 opposite slot costs 1 Omen[o_side] per attempt instead of `e_clicks` Omen[t_side] per attempt!
    filler_omens_per_attempt = Q(open_other)
    filler_omens_per_finish = filler_omens_per_attempt / p_finish
    filler_extra_exalts_per_finish = Q(open_other) / p_finish

    saved_target_omens = direct_omens_per_finish  # All target-side Omens eliminated
    net_omen_saving = direct_omens_per_finish - filler_omens_per_finish

    return {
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
        'dominates_total_omens': bool(net_omen_saving > 0),
        'net_omen_saving_per_finish': float(net_omen_saving),
        'saved_target_side_omens_per_finish': float(saved_target_omens),
        'summary': (
            f"Filling the {open_other} open {SIDE_NAME[o_side]} slot(s) to 3/3 first eliminates all "
            f"{OMENS[t_side]} spend ({float(saved_target_omens):.2f} saved per finish) at a cost of "
            f"{float(filler_omens_per_finish):.2f} {OMENS[o_side]} and {float(filler_extra_exalts_per_finish):.2f} "
            f"plain Exalted Orbs per finish (net Omen change: {float(net_omen_saving):+.2f}/finish)."
        ),
    }


def simulate_policy_budget(p_finish, expected_clicks_per_attempt, orb_name, omen_name=None,
                           budget=None, n_sims=4000, seed=42):
    """Seeded Monte Carlo quantiles (p50, p90, p95) and finite-budget success/abandonment."""
    if p_finish <= 0:
        return None
    rng = random.Random(seed)
    clicks_per_attempt = max(1, round(expected_clicks_per_attempt))
    # For fast, consistent quantile estimation on multi-attempt geometric restarts:
    out = {'seed': seed, 'simulations': n_sims}
    if p_finish >= 1e-4:
        orbs = []
        omens = []
        for _ in range(n_sims):
            o_cnt = 0
            m_cnt = 0
            while True:
                o_cnt += clicks_per_attempt
                if omen_name:
                    m_cnt += clicks_per_attempt
                if rng.random() < p_finish:
                    break
            orbs.append(o_cnt)
            if omen_name:
                omens.append(m_cnt)
        def q(arr, p):
            s = sorted(arr)
            return s[min(len(s) - 1, int(p * (len(s) - 1) + 0.999999))]
        out['quantiles_per_finish'] = {
            orb_name: {'p50': q(orbs, 0.5), 'p90': q(orbs, 0.9), 'p95': q(orbs, 0.95)},
        }
        if omen_name:
            out['quantiles_per_finish'][omen_name] = {'p50': q(omens, 0.5), 'p90': q(omens, 0.9), 'p95': q(omens, 0.95)}
    if budget:
        wins = 0
        spent_orb = 0
        spent_omen = 0
        for _ in range(n_sims):
            rem_orb = budget.get(orb_name, 10**9)
            rem_omen = budget.get(omen_name, 10**9) if omen_name else 10**9
            while rem_orb >= clicks_per_attempt and (not omen_name or rem_omen >= clicks_per_attempt):
                rem_orb -= clicks_per_attempt
                spent_orb += clicks_per_attempt
                if omen_name:
                    rem_omen -= clicks_per_attempt
                    spent_omen += clicks_per_attempt
                if rng.random() < p_finish:
                    wins += 1
                    break
        out['budget'] = {
            'limits': budget,
            'success_prob_within_budget': wins / n_sims,
            'abandon_prob': 1.0 - wins / n_sims,
            'expected_spend_before_abandon': {
                orb_name: spent_orb / n_sims,
                **({omen_name: spent_omen / n_sims} if omen_name else {}),
            },
        }
    return out


def discover_strategies(c, slot, base_id, ilvl, targets, held=(), used=None, rule='highest', floor=0, budget=None):
    """Run all strategy discovery modules for an arbitrary PoE2 equipment slot and target specification."""
    ilvl_wins = discover_ilvl_windows(c, slot, base_id, targets, held=held)
    grades = discover_grade_dominance(c, slot, base_id, ilvl, targets, held=held)
    blockers = discover_family_blocking(c, slot, base_id, ilvl, targets, held=held)
    filler = discover_filler_omen_savings(c, slot, base_id, ilvl, targets, held=held, used=used, rule=rule, floor=floor)
    mc = None
    if filler and filler['finish_prob_one_attempt'] > 0:
        mc = simulate_policy_budget(
            filler['finish_prob_one_attempt'],
            filler['expected_target_clicks_per_attempt'],
            filler['orb_used'],
            filler['direct_baseline']['target_omen'],
            budget=budget,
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
