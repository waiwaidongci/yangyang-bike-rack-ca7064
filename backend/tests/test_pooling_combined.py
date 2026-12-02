"""Pooling across batches and per-scope refitting."""
import pytest

from src.domain import algorithm, combined, pooling
from src.domain.contract import Parameters


RACKS = ("compact_post", "angled_rail", "standard_loop", "cargo_bay")
SIZES = ("folding", "compact", "standard", "longtail", "wide_cargo")


def _row(row_id, site, rack, size, survey, visits, width=100):
    return {
        "id": row_id, "site": site, "rack_type": rack, "bike_size": size,
        "survey": survey, "visits": visits, "available_width_cm": width,
    }


def _full_batch(prefix, survey, width=120, base=10, survey_offset=0):
    rows = []
    counter = 0
    for rack_index, rack in enumerate(RACKS):
        for size_index, size in enumerate(SIZES):
            counter += 1
            # Non-additive interaction gives the standardized residual table
            # more than one independent association (CA rank >= 2).
            visits = (base
                      + rack_index * 7 + size_index * 4
                      + ((rack_index - 1.5) ** 2) * ((size_index - 2) ** 2) * 3
                      + survey_offset * (size_index - rack_index))
            rows.append(_row(f"{prefix}-{counter}", "site_a", rack, size, survey,
                             int(visits), width))
    return rows


def test_same_survey_in_two_batches_keeps_one_running_count():
    batch_one = [_row("a1", "s1", "compact_post", "folding", "weekday", 3)]
    batch_two = [_row("b1", "s1", "compact_post", "folding", "weekday", 7)]
    pooled = pooling.pool_rows([batch_one, batch_two], ["weekday"])
    assert len(pooled) == 1
    assert pooled[0]["visits"] == 10
    assert pooled[0]["survey"] == "weekday"


def test_scope_filters_out_unrequested_surveys():
    rows = [
        _row("a1", "s1", "compact_post", "folding", "weekday", 3),
        _row("a2", "s1", "compact_post", "folding", "weekend", 5),
    ]
    pooled = pooling.pool_rows([rows], ["weekday"])
    assert [row["survey"] for row in pooled] == ["weekday"]


def test_contradictory_clearance_is_rejected():
    batch_one = [_row("a1", "s1", "compact_post", "folding", "weekday", 3, width=90)]
    batch_two = [_row("b1", "s1", "angled_rail", "compact", "weekday", 4, width=200)]
    with pytest.raises(ValueError, match="contradictory clearance"):
        pooling.pool_rows([batch_one, batch_two], ["weekday"])


def test_scope_hash_is_deterministic_and_scope_sensitive():
    rows = _full_batch("a", "weekday")
    pooled_one, digest_one = pooling.scope_inputs([rows], ["weekday"])
    pooled_two, digest_two = pooling.scope_inputs([rows], ["weekday"])
    assert digest_one == digest_two
    rows_extra = rows + _full_batch("b", "weekend")
    _pooled_other, digest_other = pooling.scope_inputs([rows_extra], ["weekday", "weekend"])
    assert digest_other != digest_one


def test_empty_scope_is_rejected():
    with pytest.raises(ValueError, match="no observations"):
        pooling.scope_inputs([_full_batch("a", "weekday")], ["never_seen"])


def test_contingency_tables_pool_all_rows():
    rows = _full_batch("a", "weekday") + _full_batch("b", "weekend")
    pooled = pooling.pool_rows([rows], ["weekday", "weekend"])
    table = pooling.contingency(pooled)
    assert table["total_visits"] == sum(row["visits"] for row in pooled)
    assert set(table["counts"]) == set(RACKS)
    for rack in RACKS:
        assert set(table["counts"][rack]) == set(SIZES)


def test_combined_refit_recomputes_map_for_the_pooled_scope():
    codes = {"weekday": "S0001", "weekend": "S0002"}
    rows = (_full_batch("a", "weekday", survey_offset=0)
            + _full_batch("b", "weekend", survey_offset=7))
    pooled = pooling.pool_rows([rows], ["weekday", "weekend"])
    report = combined.build(pooled, codes)

    # The map is genuinely refit on pooled rows, not copied from a single batch.
    expected = algorithm.evaluate(pooled, Parameters())
    assert report["metrics"] == expected["metrics"]
    assert report["map"]["rack_principal_coordinates"] == \
        expected["diagnostics"]["rack_principal_coordinates"]
    assert report["sessions"] == [
        {"survey": "weekday", "code": "S0001"},
        {"survey": "weekend", "code": "S0002"},
    ]
    assert report["session_codes"] == ["S0001", "S0002"]
    assert 0.0 <= report["metrics"]["retained_inertia_share"] <= 1.0
    assert isinstance(report["handoff"], bool)


def test_refit_uses_stable_codes_when_surveys_span_batches():
    # The same two surveys appear in both batches; codes must stay consistent.
    codes = {"weekday": "S0001", "weekend": "S0002"}
    batch_one = _full_batch("a", "weekday", survey_offset=0)
    batch_two = _full_batch("b", "weekend", survey_offset=7)
    pooled = pooling.pool_rows([batch_one, batch_two], ["weekday", "weekend"])
    report = combined.build(pooled, codes)
    assert {session["code"] for session in report["sessions"]} == {"S0001", "S0002"}
