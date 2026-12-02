"""Exact-rational single-session disclosure control.

The reference linear algebra (sessions A,B,C,D):
* {A,B} alone cannot isolate A or B (one equation, two unknowns).
* Disjoint pairs {A,B} and {C,D} never isolate a session.
* {A,B} followed by {A,B,C} isolates C, because count(C) is the difference.
* After {A,B} and {A,C}, the full union {A,B,C} makes every session separable.
"""
from fractions import Fraction

import pytest

from src.domain import disclosure


def test_rref_uses_exact_rationals_not_floats():
    rref, rank = disclosure._rational_rref([[1, 1, 0], [0, 1, 1], [1, 0, 1]])
    assert rank == 3
    for row in rref:
        assert all(isinstance(value, Fraction) for value in row)


def test_single_pair_is_not_separable():
    assert disclosure.separable_sessions("AB", [], {"A", "B"}) == []
    assert disclosure.evaluate(list("AB"), [], set("AB")) == {"separable": [], "session_count": 2}


def test_disjoint_pairs_remain_protected():
    published = [{"A", "B"}]
    assert disclosure.evaluate(list("ABCD"), published, {"C", "D"})["separable"] == []


def test_overlapping_scope_that_differences_out_a_session_is_blocked():
    # total(A,B,C) - total(A,B) = count(C): C becomes isolable.
    with pytest.raises(ValueError, match="isolate single-session counts"):
        disclosure.evaluate(list("ABCD"), [{"A", "B"}], {"A", "B", "C"})
    separable = disclosure.separable_sessions(list("ABCD"), [{"A", "B"}], {"A", "B", "C"})
    assert separable == ["C"]


def test_full_union_after_two_pairs_is_blocked():
    published = [{"A", "B"}, {"A", "C"}]
    with pytest.raises(ValueError):
        disclosure.evaluate(list("ABC"), published, {"A", "B", "C"})
    separable = disclosure.separable_sessions(list("ABC"), published, {"A", "B", "C"})
    assert set(separable) == {"A", "B", "C"}


def test_republishing_an_identical_scope_adds_no_information():
    published = [{"A", "B"}, {"A", "B"}]
    assert disclosure.evaluate(list("AB"), published, {"A", "B"})["separable"] == []


def test_chain_that_keeps_every_session_blended_is_allowed():
    # Rolling pairs where each new report still leaves two unknowns per equation.
    published = [{"A", "B"}]
    assert disclosure.evaluate(list("ABC"), published, {"B", "C"})["separable"] == []
    published.append({"B", "C"})
    assert disclosure.evaluate(list("ABCD"), published, {"C", "D"})["separable"] == []


def test_scope_must_pool_at_least_two_sessions():
    with pytest.raises(ValueError, match="at least two survey sessions"):
        disclosure.evaluate(["A"], [], {"A"})


def test_unknown_sessions_are_rejected():
    with pytest.raises(ValueError, match="Unknown survey sessions"):
        disclosure.evaluate(["A"], [], {"A", "B"})
