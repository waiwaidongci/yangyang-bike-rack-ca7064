"""Pool observation batches into one combined multi-session scope.

A combined report merges several datasets, keeps only the requested survey
sessions, and sums the parking counts. The same survey session keeps a single
running count even when its rows arrive in different batches. Per-site clearance
readings must agree across every pooled batch.
"""
import hashlib
import json
from collections import Counter, defaultdict

from src.domain.algorithm import BIKE_SIZES, RACK_WIDTH


def pool_rows(datasets_rows, scope_surveys):
    """Merge dataset rows restricted to ``scope_surveys`` into pooled rows.

    ``datasets_rows`` is a list of dataset ``rows`` arrays. Output rows use a
    synthetic unique ``id`` and aggregate ``visits`` per
    (site, rack_type, bike_size, survey). Surveys are global sessions, so the
    same survey in two batches contributes to one count.
    """
    wanted = set(scope_surveys)
    counts = Counter()
    clearance = {}
    for rows in datasets_rows:
        for row in rows:
            if row["survey"] not in wanted:
                continue
            rack, size = row["rack_type"], row["bike_size"]
            if rack not in RACK_WIDTH or size not in BIKE_SIZES:
                raise ValueError("Rack type or bicycle size is outside the survey catalog.")
            key = (row["site"], rack, size, row["survey"])
            counts[key] += row["visits"]
            width = clearance.setdefault(row["site"], row["available_width_cm"])
            if width != row["available_width_cm"]:
                raise ValueError(f"Site {row['site']} has contradictory clearance readings.")
    pooled = []
    for index, (key, visits) in enumerate(sorted(counts.items()), start=1):
        site, rack, size, survey = key
        pooled.append({
            "id": f"combined:{site}:{rack}:{size}:{survey}",
            "site": site, "rack_type": rack, "bike_size": size, "survey": survey,
            "visits": visits, "available_width_cm": clearance[site],
        })
    return pooled


def scope_inputs(datasets_rows, scope_surveys):
    """Deterministically hash the exact pooled input used for a refit."""
    pooled = pool_rows(datasets_rows, scope_surveys)
    if not pooled:
        raise ValueError("The selected combined scope contains no observations.")
    digest = hashlib.sha256(
        json.dumps(
            {"scope_surveys": sorted(scope_surveys), "rows": pooled},
            sort_keys=True, separators=(",", ":"), allow_nan=False,
        ).encode(),
    ).hexdigest()
    return pooled, digest


def contingency(pooled_rows):
    """Build the rack-type x bicycle-size count table for the pooled scope."""
    counts = Counter()
    for row in pooled_rows:
        counts[row["rack_type"], row["bike_size"]] += row["visits"]
    table = {
        rack: {size: counts[rack, size] for size in BIKE_SIZES}
        for rack in RACK_WIDTH
    }
    total = sum(counts.values())
    return {"rack_types": list(RACK_WIDTH), "bike_sizes": list(BIKE_SIZES),
            "counts": table, "total_visits": total}
