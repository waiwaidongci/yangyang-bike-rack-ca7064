"""Refit the rack-type x bicycle-size correspondence map for a combined scope.

A combined publication never reuses a single-batch result: the pooled rows are
re-analysed with the same correspondence analysis so the low-dimensional map and
the handoff inertia describe exactly the released scope.
"""
from src.domain import algorithm, decision, pooling
from src.domain.contract import Parameters


def build(pooled_rows, session_codes, parameters=None):
    """Return the combined report payload for already-pooled rows."""
    parameters = parameters or Parameters()
    result = algorithm.evaluate(pooled_rows, parameters)
    sessions = sorted({row["survey"] for row in pooled_rows})
    table = pooling.contingency(pooled_rows)
    threshold = decision.RULE["threshold"]
    return {
        "metrics": result["metrics"],
        "diagnostics": result["diagnostics"],
        "handoff": result["metrics"]["retained_inertia_share"] >= threshold,
        "handoff_threshold": threshold,
        "map": {
            "rack_principal_coordinates": result["diagnostics"]["rack_principal_coordinates"],
            "size_principal_coordinates": result["diagnostics"]["size_principal_coordinates"],
            "inertia_by_axis": result["diagnostics"]["inertia_by_axis"],
        },
        "contingency": table,
        "sessions": [
            {"survey": survey, "code": session_codes[survey]}
            for survey in sessions
        ],
        "session_codes": [session_codes[survey] for survey in sessions],
        "dimensions": parameters.dimensions,
    }
