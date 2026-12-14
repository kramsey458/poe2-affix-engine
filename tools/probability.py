"""Exact finite-budget probabilities from fully supplied, evidenced chance trees.

Pure standard library. No game data lives here: every probability is supplied
by the caller together with an evidence label, and all arithmetic is done with
``fractions.Fraction`` so results are exact and reproducible.

Model in one paragraph
----------------------
A ``Tree`` is a set of named ``State`` objects. A state has a numeric ``value``
(what the item is worth if the run ends there) and zero or more ``Action``
objects. An action costs whole units of one or more materials and has
``Outcome`` objects, each with a probability, a target state and an evidence
label. A *policy* looks at the current state and the remaining budget and names
the action to take, or returns ``None`` to stop. ``evaluate`` pushes probability
mass forward through every reachable (state, remaining budget) pair and returns
the exact distribution of where runs end and what they spent.

Missing probability mass
------------------------
If an action's outcome probabilities sum to less than 1, the remainder is NOT
spread over the known outcomes and NOT assumed to be failure. It ends the run in
an explicit ``unknown`` terminal. Every query then returns an ``Interval``:
``lo`` assumes the unknown mass is as bad as possible, ``hi`` as good as
possible. The interval width is exactly the probability of ever reaching an
unmodelled outcome.

See Probability.md for what is and is not modelled.
"""

from collections import namedtuple
from fractions import Fraction

__all__ = [
    "ModelError", "Interval", "Outcome", "Action", "State", "Tree", "Terminal",
    "Result", "evaluate", "table_policy", "uplift", "threshold_uplift",
    "naive_repeat", "exact", "STOPPED", "UNAFFORDABLE", "UNKNOWN",
]

STOPPED = "stopped"            # the policy chose to stop here
UNAFFORDABLE = "unaffordable"  # the policy wanted an action the budget cannot pay for
UNKNOWN = "unknown"            # the action's unmodelled (missing) probability mass


class ModelError(ValueError):
    """The supplied tree, budget or policy is not a valid, fully evidenced model."""


def exact(x, what="number"):
    """Convert ``x`` to an exact Fraction. Floats are refused, not rounded.

    Accepts int, Fraction, or a string such as "1/3" or "0.25".
    """
    if isinstance(x, bool) or isinstance(x, float):
        raise ModelError(
            "%s must be exact (int, Fraction or a string like '1/20' or '0.05'), got %r"
            % (what, x))
    if isinstance(x, (int, Fraction)):
        return Fraction(x)
    if isinstance(x, str):
        try:
            return Fraction(x.strip())
        except (ValueError, ZeroDivisionError):
            raise ModelError("%s is not a valid exact number: %r" % (what, x))
    raise ModelError("%s must be int, Fraction or str, got %r" % (what, x))


def _name(x, what):
    if not isinstance(x, str) or not x.strip():
        raise ModelError("%s must be a non-empty string, got %r" % (what, x))
    return x


def _counts(mapping, what):
    out = {}
    for material, n in dict(mapping).items():
        _name(material, what + " material")
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            raise ModelError("%s of %r must be a whole number >= 0, got %r" % (what, material, n))
        out[material] = n
    return out


class Interval(namedtuple("Interval", "lo hi")):
    """A closed bound [lo, hi] on a quantity. lo == hi when nothing is unknown."""
    __slots__ = ()

    @property
    def width(self):
        return self.hi - self.lo

    @property
    def is_exact(self):
        return self.lo == self.hi

    def __str__(self):
        if self.is_exact:
            return _fmt(self.lo)
        return "[%s, %s]" % (_fmt(self.lo), _fmt(self.hi))


def _fmt(f):
    if f.denominator == 1:
        return str(f.numerator)
    return "%s (~%.6g)" % (f, float(f))


class Outcome:
    """One evidenced branch of an action: go to state ``to`` with probability ``p``."""
    __slots__ = ("to", "p", "evidence")

    def __init__(self, to, p, evidence):
        self.to = _name(to, "outcome target")
        self.p = exact(p, "probability")
        if not 0 <= self.p <= 1:
            raise ModelError("probability must be within [0, 1], got %s" % self.p)
        if not isinstance(evidence, str) or not evidence.strip():
            raise ModelError(
                "outcome -> %r has no evidence label; unevidenced odds are refused" % to)
        self.evidence = evidence.strip()


class Action:
    """A chance step. ``cost`` maps material -> whole units; at least one unit in total.

    ``missing`` is 1 - sum(outcome probabilities): mass the caller did not supply.
    """
    __slots__ = ("name", "cost", "outcomes", "missing")

    def __init__(self, name, cost, outcomes):
        self.name = _name(name, "action name")
        self.cost = {m: n for m, n in _counts(cost, "cost").items() if n}
        if not self.cost:
            raise ModelError(
                "action %r must cost at least one unit of some material "
                "(free actions would make a finite budget meaningless)" % name)
        self.outcomes = tuple(outcomes)
        if not self.outcomes or not all(isinstance(o, Outcome) for o in self.outcomes):
            raise ModelError("action %r needs at least one Outcome" % name)
        total = sum((o.p for o in self.outcomes), Fraction(0))
        if total > 1:
            raise ModelError("action %r outcome probabilities sum to %s > 1" % (name, total))
        self.missing = 1 - total

    def affordable(self, remaining):
        return all(remaining.get(m, 0) >= n for m, n in self.cost.items())


class State:
    """A named situation. ``value`` is what the run is worth if it ends here."""
    __slots__ = ("name", "value", "actions")

    def __init__(self, name, value, actions=()):
        self.name = _name(name, "state name")
        self.value = exact(value, "state value")
        self.actions = {}
        for a in actions:
            if not isinstance(a, Action):
                raise ModelError("state %r: actions must be Action objects" % name)
            if a.name in self.actions:
                raise ModelError("state %r: duplicate action %r" % (name, a.name))
            self.actions[a.name] = a

    def action(self, name):
        try:
            return self.actions[name]
        except (KeyError, TypeError):
            raise ModelError("state %r has no action %r" % (self.name, name))


class Tree:
    """A validated set of states. Cycles (retry, recovery) are allowed."""

    def __init__(self, start, states):
        self.states = {}
        for s in states:
            if not isinstance(s, State):
                raise ModelError("states must be State objects")
            if s.name in self.states:
                raise ModelError("duplicate state %r" % s.name)
            self.states[s.name] = s
        if start not in self.states:
            raise ModelError("start state %r is not defined" % (start,))
        self.start = start
        self.materials = set()
        for s in self.states.values():
            for a in s.actions.values():
                self.materials.update(a.cost)
                for o in a.outcomes:
                    if o.to not in self.states:
                        raise ModelError(
                            "state %r action %r leads to undefined state %r"
                            % (s.name, a.name, o.to))


def table_policy(table):
    """Policy from a dict: state name -> action name, or a list in preference order.

    The first affordable action in the list is taken (this is how a recovery or
    cheaper fallback is expressed). States absent from the table stop. If none
    of a state's listed actions is affordable the run ends there as
    ``unaffordable``.
    """
    table = {k: ([v] if isinstance(v, str) else list(v)) for k, v in table.items()}

    def policy(state, remaining):
        names = table.get(state.name)
        if not names:
            return None
        for n in names:
            if state.action(n).affordable(remaining):
                return n
        return names[0]
    return policy


Terminal = namedtuple("Terminal", "state reason action spent p")
Terminal.__doc__ = (
    "Where a run ended. ``spent`` is a tuple aligned with Result.materials. "
    "For reason 'unknown', ``state``/``action`` say where the unmodelled mass "
    "was hit and ``spent`` includes that action's cost.")


def evaluate(tree, budget, policy):
    """Exact outcome distribution of running ``policy`` on ``tree`` within ``budget``.

    ``budget`` maps material -> whole units; a material not listed has 0.
    ``policy(state, remaining)`` gets a State and a dict of remaining units and
    returns an action name or None to stop. It must be deterministic.

    Terminates because every action costs at least one unit and the budget is
    finite.
    """
    if not isinstance(tree, Tree):
        raise ModelError("tree must be a Tree")
    budget = _counts(budget, "budget")
    materials = tuple(sorted(set(budget) | tree.materials))
    full = tuple(budget.get(m, 0) for m in materials)

    buckets = {sum(full): {(tree.start, full): Fraction(1)}}
    terminals = {}
    evidence = set()

    def end(state, reason, action, rem, p):
        key = (state, reason, action, tuple(b - r for b, r in zip(full, rem)))
        terminals[key] = terminals.get(key, Fraction(0)) + p

    # Every action strictly lowers the total units remaining, so visiting
    # totals from high to low sees each (state, remaining) after all its mass
    # has arrived.
    for total in range(sum(full), -1, -1):
        for (name, rem), p in sorted(buckets.pop(total, {}).items()):
            state = tree.states[name]
            choice = policy(state, dict(zip(materials, rem)))
            if choice is None:
                end(name, STOPPED, None, rem, p)
                continue
            act = state.action(choice)
            new = tuple(r - act.cost.get(m, 0) for m, r in zip(materials, rem))
            if any(r < 0 for r in new):
                end(name, UNAFFORDABLE, act.name, rem, p)
                continue
            if act.missing:
                end(name, UNKNOWN, act.name, new, p * act.missing)
            bucket = buckets.setdefault(sum(new), {})
            for o in act.outcomes:
                if o.p:
                    evidence.add(o.evidence)
                    key = (o.to, new)
                    bucket[key] = bucket.get(key, Fraction(0)) + p * o.p

    terms = tuple(Terminal(s, r, a, sp, p) for (s, r, a, sp), p in sorted(
        terminals.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2] or "", kv[0][3])))
    return Result(tree, materials, full, terms, tuple(sorted(evidence)))


class Result:
    """Exact terminal distribution of one (tree, budget, policy) evaluation."""

    def __init__(self, tree, materials, budget, terminals, evidence):
        self.tree = tree
        self.materials = materials
        self.budget = budget
        self.terminals = terminals
        self.evidence = evidence
        assert sum((t.p for t in terminals), Fraction(0)) == 1, "probability mass leaked"

    @property
    def unknown_mass(self):
        """Probability that the run hits an outcome the caller did not supply."""
        return sum((t.p for t in self.terminals if t.reason == UNKNOWN), Fraction(0))

    @property
    def synthetic(self):
        """True if any evidence label used is marked SYNTHETIC."""
        return any(e.upper().startswith("SYNTHETIC") for e in self.evidence)

    def _known(self):
        return [t for t in self.terminals if t.reason != UNKNOWN]

    def prob_where(self, predicate):
        """Interval for P(run ends in a state satisfying ``predicate(State)``)."""
        lo = sum((t.p for t in self._known() if predicate(self.tree.states[t.state])),
                 Fraction(0))
        return Interval(lo, lo + self.unknown_mass)

    def prob_at_least(self, threshold):
        """Interval for P(final state value >= threshold)."""
        t = exact(threshold, "threshold")
        return self.prob_where(lambda s: s.value >= t)

    def expected_spend(self):
        """material -> Interval of expected units consumed.

        ``hi`` assumes a run that hit unknown mass goes on to spend everything
        it had left; ``lo`` assumes it spends nothing more.
        """
        out = {}
        for i, m in enumerate(self.materials):
            lo = sum((t.p * t.spent[i] for t in self.terminals), Fraction(0))
            extra = sum((t.p * (self.budget[i] - t.spent[i])
                         for t in self.terminals if t.reason == UNKNOWN), Fraction(0))
            out[m] = Interval(lo, lo + extra)
        return out

    def spend_distribution(self, material):
        """({units spent: probability} over modelled endings, unknown mass)."""
        i = self.materials.index(material)
        dist = {}
        for t in self._known():
            dist[t.spent[i]] = dist.get(t.spent[i], Fraction(0)) + t.p
        return dict(sorted(dist.items())), self.unknown_mass

    def terminal_distribution(self):
        """{(state, reason): probability}, summed over spend."""
        out = {}
        for t in self.terminals:
            key = (t.state, t.reason)
            out[key] = out.get(key, Fraction(0)) + t.p
        return out

    def report(self, threshold=None):
        """Plain-text summary. Every number is an exact fraction."""
        lines = []
        if self.synthetic:
            lines.append("NOTE: uses SYNTHETIC labelled odds - not game data.")
        lines.append("budget: " + (", ".join(
            "%s=%d" % mb for mb in zip(self.materials, self.budget)) or "(none)"))
        lines.append("unknown (unmodelled) mass: %s" % _fmt(self.unknown_mass))
        if threshold is not None:
            lines.append("P(value >= %s): %s"
                         % (exact(threshold), str(self.prob_at_least(threshold))))
        lines.append("endings:")
        for (state, reason), p in sorted(self.terminal_distribution().items()):
            lines.append("  %-20s %-12s %s" % (state, reason, _fmt(p)))
        lines.append("expected spend:")
        for m, iv in self.expected_spend().items():
            lines.append("  %-20s %s" % (m, iv))
        lines.append("evidence used:")
        for e in self.evidence:
            lines.append("  - " + e)
        return "\n".join(lines)


def _as_interval(x, threshold):
    if isinstance(x, Result):
        return x.prob_at_least(threshold)
    if isinstance(x, Interval):
        return Interval(exact(x.lo), exact(x.hi))
    v = exact(x, "baseline probability")
    return Interval(v, v)


def uplift(plan, baseline):
    """Interval for plan - baseline, given an Interval for each.

    The bounds are combined worst-against-best, so the result is valid no
    matter how the two unknown masses relate, at the price of being wide.
    If it straddles 0, the supplied evidence does not settle which is better.
    """
    return Interval(plan.lo - baseline.hi, plan.hi - baseline.lo)


def threshold_uplift(plan, baseline, threshold):
    """Uplift in P(value >= threshold) of ``plan`` over ``baseline``.

    Each may be a Result, an Interval, or an exact probability.
    """
    return uplift(_as_interval(plan, threshold), _as_interval(baseline, threshold))


def naive_repeat(p, n):
    """1 - (1 - p)^n, exact. Only correct for n identical, independent,
    always-available attempts. Provided for comparison; see the docs."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ModelError("n must be a whole number >= 0")
    return 1 - (1 - exact(p, "probability")) ** n


def _demo():
    ev = "SYNTHETIC demo odds, invented for illustration"
    tree = Tree("base", [
        State("base", 0, [Action("craft", {"orb": 1}, [
            Outcome("done", "1/4", ev), Outcome("bricked", "1/4", ev),
            Outcome("base", "2/5", ev)])]),          # 1/10 deliberately not supplied
        State("bricked", 0, [Action("repair", {"scrap": 2}, [Outcome("base", 1, ev)])]),
        State("done", 10),
    ])
    policy = table_policy({"base": "craft", "bricked": "repair"})
    plan = evaluate(tree, {"orb": 3, "scrap": 2}, policy)
    base = evaluate(tree, {"orb": 3}, policy)
    print(plan.report(threshold=10))
    print("naive 1-(1-p)^n with p=1/4, n=3: %s" % _fmt(naive_repeat("1/4", 3)))
    print("uplift of having 2 scrap for recovery: %s" % (threshold_uplift(plan, base, 10),))


if __name__ == "__main__":
    _demo()
