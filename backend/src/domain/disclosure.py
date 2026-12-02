"""Single-session disclosure control across published combined reports.

Every published combined report is a vector of session weights (1 if the report
pools that survey session, 0 otherwise). Several reports observed together let a
downstream party solve a linear system over their counts. A single session is
"separable" (its count can be isolated) exactly when that session's unit vector
lies in the row space of the incidence matrix formed by all published reports.

Counts are integers and incidence weights are 0/1, so the check is performed
over exact rationals (:class:`fractions.Fraction`) rather than floating point.
Gaussian elimination yields the reduced row echelon form; a unit column (exactly
one value equal to 1 and every other value 0) marks a separable session.
"""
from fractions import Fraction


def _rational_rref(matrix):
    """Return the reduced row echelon form of a 0/1 matrix using exact rationals."""
    rows = [[Fraction(value) for value in row] for row in matrix]
    if not rows:
        return rows, 0
    columns = len(rows[0])
    rank = 0
    for pivot_column in range(columns):
        pivot_row = next((index for index in range(rank, len(rows))
                          if rows[index][pivot_column] != 0), None)
        if pivot_row is None:
            continue
        rows[rank], rows[pivot_row] = rows[pivot_row], rows[rank]
        pivot = rows[rank][pivot_column]
        rows[rank] = [value / pivot for value in rows[rank]]
        for index in range(len(rows)):
            if index != rank and rows[index][pivot_column] != 0:
                factor = rows[index][pivot_column]
                rows[index] = [value - factor * basis
                               for value, basis in zip(rows[index], rows[rank])]
        rank += 1
    return rows, rank


def separable_sessions(sessions, published_scopes, candidate_scope):
    """Return the session codes that the candidate would allow to be isolated.

    ``sessions`` is the ordered universe of session codes. ``published_scopes``
    is a list of sets of codes already published. ``candidate_scope`` is the set
    of codes that the new report would publish. The candidate's own incidence row
    is appended before evaluating the combined row space, matching how the report
    will look to a downstream observer once released.
    """
    universe = list(sessions)
    position = {code: index for index, code in enumerate(universe)}
    scopes = [set(scope) for scope in published_scopes] + [set(candidate_scope)]
    matrix = [
        [1 if code in scope else 0 for code in universe]
        for scope in scopes
        if scope
    ]
    rref, _rank = _rational_rref(matrix)
    separable = []
    for column, code in enumerate(universe):
        if any(row[column] == 1 and all(other == 0 for other_index, other in enumerate(row)
                                        if other_index != column) for row in rref):
            separable.append(code)
    return separable


def evaluate(sessions, published_scopes, candidate_scope):
    """Validate a combined scope against the no-single-session rule.

    Raises ``ValueError`` when the scope covers fewer than two sessions on its
    own, or when adding it to the published set makes any single session
    separable. Returns ``{"separable": [], "session_count": n}`` on success.
    """
    candidate = set(candidate_scope)
    missing = candidate - set(sessions)
    if missing:
        raise ValueError(f"Unknown survey sessions: {sorted(missing)}.")
    if len(candidate) < 2:
        raise ValueError("A combined report must pool at least two survey sessions.")
    separable = separable_sessions(sessions, published_scopes, candidate)
    if separable:
        raise ValueError(
            "Publishing this scope would isolate single-session counts: "
            f"{sorted(separable)}. Change the combined scope, recompute and resubmit."
        )
    return {"separable": separable, "session_count": len(candidate)}
