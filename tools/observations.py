import math
import random
from collections import Counter


# ============================================================
# Binomial intervals and special functions
# ============================================================

def _validate_counts(k, n):
    if (
        type(k) is not int
        or type(n) is not int
        or n < 0
        or not 0 <= k <= n
    ):
        raise ValueError("Require integer counts with 0 <= k <= n")


def wilson_interval(k, n, z=1.959963984540054):
    """Two-sided Wilson score interval."""
    _validate_counts(k, n)

    if not math.isfinite(z) or z <= 0:
        raise ValueError("z must be finite and positive")

    if n == 0:
        return 0.0, 1.0

    p = k / n
    z2 = z * z
    denominator = 1.0 + z2 / n

    center = (p + z2 / (2 * n)) / denominator
    half = (
        z
        * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
        / denominator
    )

    return (
        0.0 if k == 0 else max(0.0, center - half),
        1.0 if k == n else min(1.0, center + half),
    )


def _beta_fraction(a, b, x):
    """Continued fraction for the incomplete beta function."""
    tiny = 1e-300
    eps = 3e-14

    def protect(v):
        if abs(v) < tiny:
            return math.copysign(tiny, v)
        return v

    qab = a + b
    qap = a + 1.0
    qam = a - 1.0

    c = 1.0
    d = 1.0 / protect(1.0 - qab * x / qap)
    h = d

    for m in range(1, 10001):
        m2 = 2 * m

        aa = (
            m * (b - m) * x
            / ((qam + m2) * (a + m2))
        )

        d = 1.0 / protect(1.0 + aa * d)
        c = protect(1.0 + aa / c)
        h *= d * c

        aa = (
            -(a + m) * (qab + m) * x
            / ((a + m2) * (qap + m2))
        )

        d = 1.0 / protect(1.0 + aa * d)
        c = protect(1.0 + aa / c)

        delta = d * c
        h *= delta

        if abs(delta - 1.0) < eps:
            return h

    raise ArithmeticError("Incomplete beta failed to converge")


def _regularized_beta(x, a, b):
    """Regularized incomplete beta I_x(a,b)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0

    log_factor = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log1p(-x)
    )

    factor = math.exp(log_factor)

    if x < (a + 1.0) / (a + b + 2.0):
        value = factor * _beta_fraction(a, b, x) / a
    else:
        value = (
            1.0
            - factor * _beta_fraction(b, a, 1.0 - x) / b
        )

    return min(1.0, max(0.0, value))


def _beta_quantile(q, a, b):
    """Inverse beta CDF by bisection."""
    if q <= 0:
        return 0.0
    if q >= 1:
        return 1.0

    # Symmetry improves accuracy in the upper tail.
    if q > 0.5:
        return 1.0 - _beta_quantile(1.0 - q, b, a)

    lo, hi = 0.0, 1.0

    for _ in range(1100):
        mid = (lo + hi) / 2.0

        if mid == lo or mid == hi:
            break

        if _regularized_beta(mid, a, b) < q:
            lo = mid
        else:
            hi = mid

        if hi - lo <= 1e-13 * max(mid, 1e-300):
            break

    return (lo + hi) / 2.0


def beta_credible_interval(
    k, n, alpha=1.0, beta=1.0, conf=0.95
):
    """Equal-tailed posterior credible interval."""
    _validate_counts(k, n)

    if not all(
        math.isfinite(v) and v > 0
        for v in (alpha, beta)
    ):
        raise ValueError("Prior parameters must be positive")

    if not 0 < conf < 1:
        raise ValueError("conf must lie in (0, 1)")

    a = alpha + k
    b = beta + n - k
    tail = (1.0 - conf) / 2.0

    return (
        _beta_quantile(tail, a, b),
        _beta_quantile(1.0 - tail, a, b),
    )


def _percentile(values, q):
    """Linearly interpolated empirical quantile."""
    data = sorted(values)

    if not data:
        raise ValueError("Empty sample")

    position = q * (len(data) - 1)
    i = int(position)
    j = min(i + 1, len(data) - 1)
    fraction = position - i

    return data[i] + fraction * (data[j] - data[i])


def _ci95(values):
    return (
        _percentile(values, 0.025),
        _percentile(values, 0.975),
    )


# ============================================================
# Window parsing
# ============================================================

def _positive_weights(weights):
    result = {}

    for token, value in weights.items():
        value = float(value)

        if not math.isfinite(value) or value <= 0:
            raise ValueError(
                f"Invalid weight for {token!r}"
            )

        result[token] = value

    return result


def _prepare_windows(
    windows, known_weights, token_pools, families
):
    """
    token_pools maps every known token to 'U' or 'O'.
    families optionally maps tokens to blocked family IDs.

    Blocking a token ID directly is also supported.
    """
    pools = dict(token_pools or {})
    families = dict(families or {})
    raw = []

    for token, pool in pools.items():
        if pool not in ("U", "O"):
            raise ValueError(f"Invalid pool for {token!r}")

    for window in windows:
        shown = tuple(window["shown"])
        tags = tuple(window["pool_tags"])
        blocked = frozenset(window.get("blocked", ()))

        if len(shown) != 3 or len(set(shown)) != 3:
            raise ValueError(
                "Each window needs three distinct tokens"
            )

        if len(tags) != 3 or any(
            tag not in ("U", "O") for tag in tags
        ):
            raise ValueError("Invalid pool_tags")

        for token, tag in zip(shown, tags):
            if token in pools and pools[token] != tag:
                raise ValueError(
                    f"Inconsistent pool for {token!r}"
                )

            pools[token] = tag

        raw.append((shown, tags, blocked))

    if not raw:
        raise ValueError("At least one window is required")

    for token in known_weights:
        if token not in pools:
            raise ValueError(
                f"Supply token_pools for anchor {token!r}"
            )

    rosters = {
        pool: tuple(
            token for token in pools
            if pools[token] == pool
        )
        for pool in ("U", "O")
    }

    rows = []

    for shown, tags, blocked in raw:
        row = {"m": tags.count("O")}

        for pool in ("U", "O"):
            eligible = tuple(
                token for token in rosters[pool]
                if token not in blocked
                and families.get(token, token) not in blocked
            )

            selected = tuple(
                token for token, tag in zip(shown, tags)
                if tag == pool
            )

            if not set(selected).issubset(eligible):
                raise ValueError(
                    "A displayed token is blocked"
                )

            row[pool] = (eligible, selected)

        rows.append(row)

    return rows, rosters, pools


def _composition(rows):
    counts = Counter(row["m"] for row in rows)
    n = len(rows)

    return {
        m: counts[m] / n
        for m in range(4)
    }


def _composition_summary(rows):
    counts = Counter(row["m"] for row in rows)
    n = len(rows)

    return {
        m: {
            "count": counts[m],
            "probability": counts[m] / n,
            "wilson_95": wilson_interval(counts[m], n),
            "dirichlet_mean": (counts[m] + 1) / (n + 4),
            "dirichlet_95": beta_credible_interval(
                counts[m], n, alpha=1.0, beta=3.0
            ),
        }
        for m in range(4)
    }


# ============================================================
# Unordered Plackett-Luce likelihood
# ============================================================

def _permutations(items):
    """The largest possible input contains three tokens."""
    if not items:
        yield ()
        return

    for i, token in enumerate(items):
        rest = items[:i] + items[i + 1:]

        for suffix in _permutations(rest):
            yield (token,) + suffix


def _compile_pool(rows, pool, roster):
    """
    Combine repeated observations.

    A full eligible-set draw is uninformative when the
    selection order is unobserved, so omit it.
    """
    grouped = Counter()

    for row in rows:
        eligible, selected = row[pool]

        if not selected or len(selected) == len(eligible):
            continue

        selected_set = frozenset(selected)

        # Canonical order follows the fixed roster.
        chosen = tuple(
            token for token in eligible
            if token in selected_set
        )

        grouped[(eligible, chosen)] += 1

    records = []
    counts = Counter()
    adjacency = {token: set() for token in roster}
    informative = set()

    for (eligible, selected), multiplicity in grouped.items():
        for token in selected:
            counts[token] += multiplicity

        informative.update(eligible)

        root = eligible[0]

        for token in eligible[1:]:
            adjacency[root].add(token)
            adjacency[token].add(root)

        orders = []

        for order in _permutations(selected):
            remaining = list(eligible)
            stages = []

            for token in order:
                stages.append((token, tuple(remaining)))
                remaining.remove(token)

            orders.append(tuple(stages))

        records.append((multiplicity, tuple(orders)))

    # Connected comparison components.
    components = []
    visited = set()

    for token in roster:
        if token in visited:
            continue

        stack = [token]
        visited.add(token)
        component = []

        while stack:
            current = stack.pop()
            component.append(current)

            for neighbor in adjacency[current]:
                if neighbor not in visited:
                    visited.add(neighbor)
                    stack.append(neighbor)

        components.append(tuple(component))

    return records, counts, components, informative


def _expectation(records, weights, need_exposure=True):
    """Observed log likelihood and EM/MM exposures."""
    log_likelihood = 0.0
    exposure = Counter()

    for multiplicity, orders in records:
        possibilities = []

        for stages in orders:
            log_prob = 0.0
            risk_sets = []

            for chosen, remaining in stages:
                denominator = math.fsum(
                    weights[token] for token in remaining
                )

                log_prob += (
                    math.log(weights[chosen])
                    - math.log(denominator)
                )

                if need_exposure:
                    risk_sets.append(
                        (remaining, 1.0 / denominator)
                    )

            possibilities.append((log_prob, risk_sets))

        maximum = max(item[0] for item in possibilities)

        normalizer = math.fsum(
            math.exp(log_prob - maximum)
            for log_prob, _ in possibilities
        )

        log_total = maximum + math.log(normalizer)
        log_likelihood += multiplicity * log_total

        if need_exposure:
            for log_prob, risk_sets in possibilities:
                posterior = (
                    multiplicity
                    * math.exp(log_prob - maximum)
                    / normalizer
                )

                for remaining, inverse_total in risk_sets:
                    contribution = posterior * inverse_total

                    for token in remaining:
                        exposure[token] += contribution

    return log_likelihood, exposure


def _fit_pool(
    rows,
    pool,
    roster,
    known_weights,
    max_iter,
    tol,
    ridge,
):
    records, counts, components, informative = (
        _compile_pool(rows, pool, roster)
    )

    anchors = {
        token: known_weights[token]
        for token in roster
        if token in known_weights
    }

    weights = {}
    references = {}
    unanchored = []

    for component in components:
        fixed = [
            anchors[token]
            for token in component
            if token in anchors
        ]

        if fixed:
            reference = math.exp(
                math.fsum(math.log(v) for v in fixed)
                / len(fixed)
            )
        else:
            reference = 1.0
            unanchored.append(component)

        for token in component:
            references[token] = reference
            weights[token] = anchors.get(token, reference)

    converged = False

    for iteration in range(1, max_iter + 1):
        _, exposure = _expectation(records, weights)
        updated = {}

        for token in roster:
            if token in anchors:
                updated[token] = anchors[token]
            else:
                updated[token] = (
                    (counts[token] + ridge)
                    / (
                        exposure[token]
                        + ridge / references[token]
                    )
                )

        # Scale is unidentified within unanchored components.
        for component in unanchored:
            mean = (
                math.fsum(updated[t] for t in component)
                / len(component)
            )

            for token in component:
                updated[token] /= mean

        change = max(
            (
                abs(
                    math.log(updated[token])
                    - math.log(weights[token])
                )
                for token in roster
            ),
            default=0.0,
        )

        weights = updated

        if change < tol:
            converged = True
            break

    log_likelihood, _ = _expectation(
        records, weights, need_exposure=False
    )

    return {
        "weights": weights,
        "log_likelihood": log_likelihood,
        "iterations": iteration,
        "converged": converged,
        "components": components,
        "uninformative_tokens": [
            token for token in roster
            if token not in informative
        ],
        "zero_count_tokens": [
            token for token in roster
            if counts[token] == 0
        ],
        "anchors": anchors,
    }


# ============================================================
# Likelihood-ratio goodness-of-fit diagnostic
# ============================================================

def _chi2_sf_wh(statistic, df):
    """Wilson-Hilferty approximation to chi-square survival."""
    if df <= 0:
        return None

    if statistic <= 0:
        return 1.0

    z = (
        (statistic / df) ** (1.0 / 3.0)
        - (1.0 - 2.0 / (9.0 * df))
    ) / math.sqrt(2.0 / (9.0 * df))

    return 0.5 * math.erfc(z / math.sqrt(2.0))


def _uniform_test(
    rows, pool, roster, fitted, max_iter, tol, ridge
):
    records, counts, components, informative = (
        _compile_pool(rows, pool, roster)
    )

    uniform = {token: 1.0 for token in roster}

    null_ll, _ = _expectation(
        records, uniform, need_exposure=False
    )

    # Compare uniform against a freely fitted alternative.
    # Unequal fixed anchors would make the uniform null
    # incompatible with the anchored parameter space.
    if fitted["anchors"]:
        alternative = _fit_pool(
            rows, pool, roster, {},
            max_iter, tol, ridge
        )
    else:
        alternative = fitted

    alt_ll = alternative["log_likelihood"]

    statistic = max(0.0, 2.0 * (alt_ll - null_ll))
    df = sum(len(component) - 1 for component in components)

    boundary = [
        token for token in roster
        if token in informative and counts[token] == 0
    ]

    return {
        "statistic": statistic,
        "df": df,
        "p_value": _chi2_sf_wh(statistic, df),
        "null_log_likelihood": null_ll,
        "alternative_log_likelihood": alt_ll,
        "alternative_converged": alternative["converged"],
        "boundary_tokens": boundary,
        "null_hypothesis": "uniform weights within pool",
        "description": "Likelihood-ratio test of uniform (equal) weights against freely fitted Plackett-Luce weights.",
        "method": "Approximate likelihood-ratio / Wilson-Hilferty",
    }


# ============================================================
# Exact without-replacement probabilities
# ============================================================

def _validate_distribution(m_dist, maximum=3):
    if hasattr(m_dist, "items"):
        items = m_dist.items()
    else:
        items = enumerate(m_dist)

    distribution = {}

    for m, probability in items:
        probability = float(probability)

        if (
            type(m) is not int
            or not 0 <= m <= maximum
            or not math.isfinite(probability)
            or probability < 0
        ):
            raise ValueError("Invalid draw-count distribution")

        distribution[m] = probability

    total = math.fsum(distribution.values())

    if not math.isclose(
        total, 1.0, rel_tol=1e-10, abs_tol=1e-12
    ):
        raise ValueError("m_dist must sum to one")

    return {
        m: probability / total
        for m, probability in distribution.items()
        if probability > 0
    }


def _miss_probability(weights, target, blocked, draws):
    eligible = tuple(
        token for token in weights
        if token not in blocked
    )

    if draws > len(eligible):
        raise ValueError(
            "Draw count exceeds the eligible roster"
        )

    def recurse(remaining, r):
        if r == 0:
            return 1.0

        ordinary = [
            token for token in remaining
            if token not in target
        ]

        if len(ordinary) < r:
            return 0.0

        if len(ordinary) == len(remaining):
            return 1.0

        total = math.fsum(
            weights[token] for token in remaining
        )

        if r == 1:
            return (
                math.fsum(weights[t] for t in ordinary)
                / total
            )

        return math.fsum(
            (weights[token] / total)
            * recurse(
                tuple(t for t in remaining if t != token),
                r - 1,
            )
            for token in ordinary
        )

    return recurse(eligible, draws)


def _reroll(p, enabled):
    p = min(1.0, max(0.0, p))
    return p * (2.0 - p) if enabled else p


def _single_pool_hit(
    target, weights, blocked, distribution, reroll
):
    miss = math.fsum(
        probability * _miss_probability(
            weights, target, blocked, m
        )
        for m, probability in distribution.items()
    )

    return _reroll(1.0 - miss, reroll)


def window_hit_probability(
    target_tokens,
    all_weights,
    blocked_tokens,
    m_dist,
    with_reroll=False,
    *,
    bootstrap_samples=None,
):
    """
    Exact hit probability for a single weighted pool.

    bootstrap_samples, when supplied, must contain pairs:
        (replicate_weights, replicate_m_dist)

    Returns ci95=None when no uncertainty samples are supplied.
    """
    target = frozenset(target_tokens)
    blocked = frozenset(blocked_tokens)
    weights = _positive_weights(all_weights)
    distribution = _validate_distribution(m_dist)

    if not target.issubset(weights):
        raise ValueError("Target token missing from roster")

    point = _single_pool_hit(
        target, weights, blocked,
        distribution, with_reroll
    )

    samples = []

    if bootstrap_samples is not None:
        for sample_weights, sample_dist in bootstrap_samples:
            sample_weights = _positive_weights(sample_weights)

            if sample_weights.keys() != weights.keys():
                raise ValueError(
                    "Bootstrap roster differs from point roster"
                )

            samples.append(
                _single_pool_hit(
                    target,
                    sample_weights,
                    blocked,
                    _validate_distribution(sample_dist),
                    with_reroll,
                )
            )

    return {
        "probability": point,
        "ci95": _ci95(samples) if samples else None,
        "bootstrap_replicates": len(samples),
        "with_reroll": bool(with_reroll),
    }


def _two_pool_hit(
    target, weights, blocked, m_dist, with_reroll
):
    miss = math.fsum(
        probability
        * _miss_probability(
            weights["O"], target, blocked, m
        )
        * _miss_probability(
            weights["U"], target, blocked, 3 - m
        )
        for m, probability in m_dist.items()
        if probability > 0
    )

    return _reroll(1.0 - miss, with_reroll)


def two_pool_hit_probability(
    target_tokens,
    fit,
    blocked_tokens=(),
    with_reroll=False,
):
    """
    Exact mixed-pool prediction with joint bootstrap intervals.

    blocked_tokens may contain token IDs or family IDs.
    """
    target = frozenset(target_tokens)
    requested_blocks = frozenset(blocked_tokens)
    families = fit["families"]

    if not target.issubset(fit["token_pools"]):
        raise ValueError("Target token missing from roster")

    blocked = frozenset(
        token for token in fit["token_pools"]
        if token in requested_blocks
        or families.get(token, token) in requested_blocks
    )

    distribution = _validate_distribution(
        fit["m_dist"], maximum=3
    )

    point = _two_pool_hit(
        target,
        fit["weights"],
        blocked,
        distribution,
        with_reroll,
    )

    diagnostics = fit.get("diagnostics") or {}
    target_pools = sorted({fit["token_pools"][t] for t in target})
    uninformative_targets = [
        t for t in sorted(target)
        if t in (diagnostics.get(fit["token_pools"][t], {}).get("uninformative_tokens") or ())
    ]
    unseen_targets = [
        t for t in sorted(target)
        if t not in uninformative_targets
        and t in (diagnostics.get(fit["token_pools"][t], {}).get("zero_count_tokens") or ())
        and t not in (diagnostics.get(fit["token_pools"][t], {}).get("anchors") or {})
    ]
    disconnected_pools = [
        p for p in target_pools
        if len(diagnostics.get(p, {}).get("components") or ()) > 1
    ]

    reasons = []
    if uninformative_targets:
        reasons.append(
            f"target token(s) {uninformative_targets} are uninformative (no informative comparisons)"
        )
    if unseen_targets:
        reasons.append(
            f"target token(s) {unseen_targets} have 0 observed appearances"
        )
    if disconnected_pools:
        reasons.append(
            f"pool(s) {disconnected_pools} have >1 connected comparison component (relative scale unidentified)"
        )

    samples = [
        _two_pool_hit(
            target,
            replicate["weights"],
            blocked,
            replicate["m_dist"],
            with_reroll,
        )
        for replicate in fit["bootstrap_samples"]
    ]

    out = {
        "probability": point,
        "ci95": None if reasons else (_ci95(samples) if samples else None),
        "bootstrap_replicates": len(samples),
        "with_reroll": bool(with_reroll),
    }
    if reasons:
        out["identifiability_warning"] = (
            "Bootstrap CI withheld because " + "; ".join(reasons)
            + ". A bootstrap interval on unidentified or 0-count tokens would be falsely narrow."
        )
    return out


# ============================================================
# Main inference API
# ============================================================

def infer_plackett_luce_weights(
    windows,
    known_weights=None,
    max_iter=200,
    tol=1e-7,
    *,
    token_pools=None,
    families=None,
    n_boot=200,
    seed=8842,
    ridge=1e-6,
):
    """
    Estimate unordered within-pool Plackett-Luce weights.

    Parameters
    ----------
    windows:
        Iterable of dictionaries containing shown, pool_tags,
        and optionally blocked.

    known_weights:
        Dictionary {token: fixed_positive_weight}.

    token_pools:
        Optional complete roster {token: 'U' or 'O'}.
        Strongly recommended when eligible tokens can be unseen.

    families:
        Optional mapping {token: family_id}.

    n_boot:
        Number of whole-window bootstrap replicates.

    seed:
        Deterministic bootstrap seed.

    ridge:
        Small positive regularization for zero-count estimates.

    Returns
    -------
    Dictionary containing weights, intervals, composition,
    likelihood-ratio diagnostics and reusable bootstrap samples.
    """
    if type(max_iter) is not int or max_iter < 1:
        raise ValueError("max_iter must be a positive integer")

    if not math.isfinite(tol) or tol <= 0:
        raise ValueError("tol must be finite and positive")

    if type(n_boot) is not int or n_boot < 0:
        raise ValueError("n_boot must be a nonnegative integer")

    if not math.isfinite(ridge) or ridge <= 0:
        raise ValueError("ridge must be finite and positive")

    known = _positive_weights(known_weights or {})

    rows, rosters, pools = _prepare_windows(
        windows, known, token_pools, families
    )

    fitted = {}
    tests = {}

    for pool in ("U", "O"):
        fitted[pool] = _fit_pool(
            rows,
            pool,
            rosters[pool],
            known,
            max_iter,
            tol,
            ridge,
        )

        tests[pool] = _uniform_test(
            rows,
            pool,
            rosters[pool],
            fitted[pool],
            max_iter,
            tol,
            ridge,
        )

    weights = {
        pool: fitted[pool]["weights"]
        for pool in ("U", "O")
    }

    statistic = math.fsum(
        test["statistic"] for test in tests.values()
    )
    df = sum(test["df"] for test in tests.values())

    tests["combined"] = {
        "statistic": statistic,
        "df": df,
        "p_value": _chi2_sf_wh(statistic, df),
        "null_hypothesis": "uniform weights within each pool",
        "description": "Combined likelihood-ratio test of uniform weights against freely fitted Plackett-Luce weights.",
    }

    rng = random.Random(seed)
    samples = []
    failures = Counter()
    disconnected = Counter()
    n = len(rows)

    for _ in range(n_boot):
        resampled = [
            rows[rng.randrange(n)]
            for _ in range(n)
        ]

        replicate_weights = {}

        for pool in ("U", "O"):
            replicate = _fit_pool(
                resampled,
                pool,
                rosters[pool],
                known,
                max_iter,
                tol,
                ridge,
            )

            replicate_weights[pool] = replicate["weights"]

            if not replicate["converged"]:
                failures[pool] += 1

            if (
                len(replicate["components"])
                > len(fitted[pool]["components"])
            ):
                disconnected[pool] += 1

        samples.append({
            "weights": replicate_weights,
            "m_dist": _composition(resampled),
        })

    weight_intervals = {}

    for pool in ("U", "O"):
        weight_intervals[pool] = {}

        for token in rosters[pool]:
            estimates = [
                sample["weights"][pool][token]
                for sample in samples
            ]

            if token in known:
                interval = (known[token], known[token])
            elif token in fitted[pool]["uninformative_tokens"]:
                interval = None
            elif estimates:
                interval = _ci95(estimates)
            else:
                interval = None

            weight_intervals[pool][token] = interval

    return {
        "n_windows": n,
        "weights": weights,
        "weight_ci95": weight_intervals,
        "m_dist": _composition(rows),
        "composition": _composition_summary(rows),
        "uniformity_test": tests,
        "goodness_of_fit": tests,
        "diagnostics": fitted,
        "token_pools": pools,
        "families": dict(families or {}),
        "bootstrap_samples": samples,
        "bootstrap_nonconverged": {
            pool: failures[pool] for pool in ("U", "O")
        },
        "bootstrap_extra_components": {
            pool: disconnected[pool] for pool in ("U", "O")
        },
        "seed": seed,
        "ridge": ridge,
    }


# ============================================================
# Self-tests
# ============================================================

# ---------------------------------------------------------------------------
# PoE2 Empirical Observation, Provenance & Patch-Compatibility Framework
# ---------------------------------------------------------------------------

ACTIVE_PATCH = "1.0.0b"

PROVENANCE_TIERS = (
    "verified_deterministic",
    "calculated_established",
    "community_weight_estimate",
    "empirical_observation",
    "explicit_hypothetical",
    "unresolved",
)

HISTORICAL_RING_STUDY = {
    "id": "reddit-ring-desecration-563",
    "title": "Community Ring Desecration Study (563 valid windows, 1,689 choices)",
    "sources": [
        "https://www.reddit.com/r/PathOfExile2/comments/1uslcts/",
        "https://www.reddit.com/r/PathOfExile2/comments/1uva5fc/",
    ],
    "recorded_patch": "pre-1.0 (historical)",
    "active_patch": ACTIVE_PATCH,
    "calibrated_for_active_patch": False,
    "provenance_tier": "explicit_hypothetical",
    "sample_size_windows": 563,
    "sample_size_choices": 1689,
    "starting_conditions": "Rings revealed at the Well of Souls without Omen of Abyssal Echoes or lord guarantees.",
    "key_findings": [
        "Zero of 563 windows showed 0 desecrated-only options (at-least-one desecrated option rule).",
        "38.5% of individual choices (651 of 1,689) were desecrated-only and 61.5% (1,038 of 1,689) were ordinary-pool modifiers.",
        "Prefix and suffix ordinary-option counts per window differed slightly: P=(1, 37, 198), S=(4, 41, 282).",
        "Desecrated-only option weights were non-uniform, with possible shared attribute blocking.",
    ],
    "ordinary_option_counts": {
        "P": {"0": 1, "1": 37, "2": 198},
        "S": {"0": 4, "1": 41, "2": 282},
    },
}


def historical_ring_summary(side="P"):
    """Return the documented 563-window ring study with exact Wilson 95% CIs on window splits."""
    if side not in ("P", "S"):
        raise ValueError("Choose side 'P' (prefix) or 'S' (suffix).")
    counts = HISTORICAL_RING_STUDY["ordinary_option_counts"][side]
    n = sum(counts.values())
    composition = {}
    for m_str, k in counts.items():
        lo, hi = wilson_interval(k, n)
        composition[m_str] = {
            "count": k,
            "proportion": k / n,
            "wilson_ci95": {"lo": lo, "hi": hi},
        }
    return {
        **{k: v for k, v in HISTORICAL_RING_STUDY.items() if k != "ordinary_option_counts"},
        "side": side,
        "side_windows": n,
        "ordinary_options_per_window": composition,
        "warning": (
            f"Historical study ({HISTORICAL_RING_STUDY['recorded_patch']}) is NOT calibrated for patch {ACTIVE_PATCH}. "
            "Use as an explicit hypothetical scenario only, never as verified 1.0.0b rates."
        ),
    }


def evaluate_observation(payload):
    """Evaluate aggregate trial counts or full 3-choice reveal windows with provenance and CIs."""
    if not isinstance(payload, dict):
        raise ValueError("Observation payload must be a JSON object.")
    kind = payload.get("kind", "trials")
    if kind == "historical_ring_study":
        return historical_ring_summary(payload.get("side", "P"))

    raw_patch = payload.get("patch")
    patch = str(raw_patch).strip() if raw_patch is not None and str(raw_patch).strip() else "unknown"
    calibrated = patch == ACTIVE_PATCH
    source = str(payload.get("source") or "User-supplied crafting log").strip()[:200]
    slot = str(payload.get("slot") or "").strip()[:80]
    side = str(payload.get("side") or "").strip()[:16]
    conditions = str(payload.get("conditions") or "").strip()[:400]

    meta = {
        "patch": patch,
        "active_patch": ACTIVE_PATCH,
        "calibrated_for_active_patch": calibrated,
        "provenance_tier": "empirical_observation" if calibrated else "explicit_hypothetical",
        "source": source,
        "slot": slot or None,
        "side": side or None,
        "starting_conditions": conditions or "Unspecified; verify compatible item level, base, and blocked families.",
    }
    if not calibrated:
        meta["patch_warning"] = (
            f"Recorded on patch {patch}, not active patch {ACTIVE_PATCH}. Treat as an uncalibrated scenario."
        )

    if kind == "trials":
        hits = payload.get("hits")
        tries = payload.get("tries")
        if type(hits) is not int or type(tries) is not int or not (0 <= hits <= tries) or not (1 <= tries <= 10**8):
            raise ValueError("Provide integer hits (0 <= hits <= tries) and tries (1 <= tries <= 10^8).")
        w_lo, w_hi = wilson_interval(hits, tries)
        b_lo, b_hi = beta_credible_interval(hits, tries)
        return {
            **meta,
            "kind": "trials",
            "sample_size": tries,
            "hits": hits,
            "point_estimate": hits / tries,
            "wilson_ci95": {"lo": w_lo, "hi": w_hi},
            "beta_ci95": {"lo": b_lo, "hi": b_hi},
        }

    if kind == "windows":
        windows = payload.get("windows")
        if not isinstance(windows, list) or not (1 <= len(windows) <= 2000):
            raise ValueError("Provide between 1 and 2,000 reveal window records.")
        known_weights = payload.get("known_weights")
        n_boot = min(int(payload.get("n_bootstrap", 40)), 200)
        seed = int(payload.get("seed", 42))
        fit = infer_plackett_luce_weights(
            windows,
            known_weights=known_weights,
            token_pools=payload.get("token_pools"),
            families=payload.get("families"),
            n_boot=n_boot,
            seed=seed,
        )
        uninformative_tokens = {
            pool: list(fit["diagnostics"][pool]["uninformative_tokens"])
            for pool in ("U", "O")
        }
        components_by_pool = {
            pool: [list(comp) for comp in fit["diagnostics"][pool]["components"]]
            for pool in ("U", "O")
        }
        disconnected_components = {
            pool: components_by_pool[pool]
            for pool in ("U", "O")
            if len(components_by_pool[pool]) > 1
        }
        diagnostics_json = {
            pool: {
                "log_likelihood": fit["diagnostics"][pool]["log_likelihood"],
                "iterations": fit["diagnostics"][pool]["iterations"],
                "converged": fit["diagnostics"][pool]["converged"],
                "components": components_by_pool[pool],
                "component_count": len(components_by_pool[pool]),
                "uninformative_tokens": uninformative_tokens[pool],
                "zero_count_tokens": list(fit["diagnostics"][pool]["zero_count_tokens"]),
                "anchors": dict(fit["diagnostics"][pool]["anchors"]),
            }
            for pool in ("U", "O")
        }
        out = {
            **meta,
            "kind": "windows",
            "sample_size": len(windows),
            "weights": fit["weights"],
            "weight_ci95": {
                pool: {
                    tok: ({"lo": ci[0], "hi": ci[1]} if ci is not None else None)
                    for tok, ci in table.items()
                }
                for pool, table in fit["weight_ci95"].items()
            },
            "m_dist": {str(k): v for k, v in fit["m_dist"].items()},
            "composition": {str(k): v for k, v in fit["composition"].items()},
            "uniformity_test": fit["uniformity_test"],
            "goodness_of_fit": fit["uniformity_test"],
            "diagnostics": diagnostics_json,
            "uninformative_tokens": uninformative_tokens,
            "disconnected_components": disconnected_components,
            "extra_components": fit["bootstrap_extra_components"],
            "bootstrap_extra_components": fit["bootstrap_extra_components"],
            "bootstrap_nonconverged": fit["bootstrap_nonconverged"],
        }
        target_tokens = payload.get("target_tokens")
        if target_tokens:
            blocked_tokens = payload.get("blocked_tokens") or []
            with_reroll = bool(payload.get("with_reroll", False))
            pred = two_pool_hit_probability(
                target_tokens,
                fit,
                blocked_tokens=blocked_tokens,
                with_reroll=with_reroll,
            )
            out["target_prediction"] = pred
        return out

    raise ValueError("Observation kind must be 'trials', 'windows', or 'historical_ring_study'.")
