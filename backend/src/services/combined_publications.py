"""Combined multi-session publication workflow.

Creation pools the selected batches, assigns stable session codes, refits the
correspondence map for the exact scope and parks the result in review. Review
reuses the inertia gate. Publishing is serialized by a transaction-scoped
advisory lock so concurrent releases are judged in disclosure order, and it is
idempotent: a retry reads back the already-published report under its original
number instead of registering a new one.
"""
from src.database import pool
from src.domain import combined, disclosure, pooling
from src.enums import PublicationState
from src.errors import Problem
from src.models import audit, combined as combined_model, datasets


# Advisory lock key shared by every publish transaction (disclosure ordering).
PUBLISH_LOCK_KEY = 814402


def _load_batches(conn, requested_ids):
    if requested_ids:
        batches = []
        for dataset_id in requested_ids:
            dataset = datasets.retrieve(conn, dataset_id)
            if dataset is None:
                raise Problem(404, "dataset_missing", "Observation batch was not found.")
            batches.append(dataset)
        return batches
    rows = conn.execute("SELECT * FROM datasets ORDER BY id").fetchall()
    return rows


def create(data, actor_id, key):
    with pool.connection() as conn:
        existing = combined_model.by_key(conn, actor_id, key)
        if existing is not None:
            if existing["scope_surveys"] != sorted(data.surveys):
                raise Problem(409, "request_key_conflict",
                              "Use a different idempotency key for this combined scope.")
            return existing
        batches = _load_batches(conn, data.dataset_id_set())
        available_surveys = {row["survey"] for batch in batches for row in batch["rows"]}
        unknown = sorted(set(data.surveys) - available_surveys)
        if unknown:
            raise Problem(422, "unknown_survey",
                          f"Survey sessions have no observations in the selected batches: {unknown}.")
        try:
            pooled, digest = pooling.scope_inputs([batch["rows"] for batch in batches], data.surveys)
        except ValueError as error:
            raise Problem(422, "invalid_combined_scope", str(error)) from None

        with conn.transaction():
            codes = combined_model.ensure_survey_codes(conn, data.surveys)
            try:
                report = combined.build(pooled, codes, data.parameters)
            except ValueError as error:
                raise Problem(422, "combined_refit_failed", str(error)) from None
            contributing = sorted({
                str(batch["id"]) for batch in batches
                if any(row["survey"] in data.surveys for row in batch["rows"])
            })
            record = combined_model.create(
                conn, scope_surveys=sorted(data.surveys),
                scope_dataset_ids=contributing, input_sha256=digest,
                pooled_visits=report["contingency"]["total_visits"],
                report=report, actor_id=actor_id, request_key=key,
            )
            audit.record(conn, actor_id, "combined.queued", record["id"],
                         {"publication_no": record["publication_no"],
                          "surveys": record["scope_surveys"]})
    return record


def review(publication_id, actor_id, data):
    with pool.connection() as conn:
        record = combined_model.retrieve(conn, publication_id, lock=True)
        if record is None:
            raise Problem(404, "combined_missing", "Combined publication was not found.")
        if record["state"] != PublicationState.PENDING_REVIEW:
            if record["review_note"] == data.note:
                return record
            raise Problem(409, "review_finalized", "This combined report already has a final review.")
        if data.verdict == "approve" and not record["report"]["handoff"]:
            raise Problem(409, "gate_not_met", "The refit did not meet the handoff inertia rule.")
        new_state = PublicationState.APPROVED if data.verdict == "approve" else PublicationState.REJECTED
        updated = combined_model.mark_reviewed(conn, publication_id, new_state.value, actor_id, data.note)
        audit.record(conn, actor_id, "combined.reviewed", publication_id,
                     {"verdict": data.verdict, "publication_no": updated["publication_no"]})
    return updated


def publish(publication_id, actor_id):
    with pool.connection() as conn:
        # Serialize releases so concurrent publications are ordered in time.
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (PUBLISH_LOCK_KEY,))
        record = combined_model.retrieve(conn, publication_id, lock=True)
        if record is None:
            raise Problem(404, "combined_missing", "Combined publication was not found.")
        # Idempotent read-back: a retry never registers a second publication.
        if record["state"] == PublicationState.PUBLISHED:
            audit.record(conn, actor_id, "combined.publish_replayed", publication_id,
                         {"publication_no": record["publication_no"]})
            return record
        if record["state"] != PublicationState.APPROVED:
            raise Problem(409, "release_not_approved",
                          "Publishing requires an approved combined report.")
        published_scopes = combined_model.published_scopes(conn)
        candidate = set(record["scope_surveys"])
        universe = sorted(set().union(*published_scopes, candidate) if published_scopes else candidate)
        try:
            disclosure.evaluate(universe, published_scopes, candidate)
        except ValueError as error:
            # The report stays approved; the analyst changes scope, recomputes and resubmits.
            audit.record(conn, actor_id, "combined.publish_blocked", publication_id,
                         {"publication_no": record["publication_no"], "reason": str(error)[:200]})
            raise Problem(409, "single_session_disclosure", str(error)) from None
        updated = combined_model.mark_published(conn, publication_id)
        audit.record(conn, actor_id, "combined.published", publication_id,
                     {"publication_no": updated["publication_no"]})
    return updated


def detail(publication_id):
    with pool.connection() as conn:
        record = combined_model.retrieve(conn, publication_id)
    if record is None:
        raise Problem(404, "combined_missing", "Combined publication was not found.")
    return record


def list_publications(state, limit, offset):
    with pool.connection() as conn:
        return combined_model.latest(conn, state.value if state else None, limit, offset)


def released(publication_id):
    """Public read-back of a published map; never exposes a pre-publication draft."""
    record = detail(publication_id)
    if record["state"] != PublicationState.PUBLISHED:
        raise Problem(409, "release_not_approved", "Only published combined reports are available.")
    return {
        "publication_id": record["id"],
        "publication_no": record["publication_no"],
        "input_sha256": record["input_sha256"],
        "published_at": record["published_at"],
        "sessions": record["report"]["sessions"],
        "map": record["report"]["map"],
        "contingency": record["report"]["contingency"],
        "metrics": record["report"]["metrics"],
    }


def render_csv(released_payload):
    import csv
    import io

    table = released_payload["contingency"]
    buffer = io.StringIO(newline="")
    header = ["rack_type", *table["bike_sizes"], "row_total"]
    writer = csv.DictWriter(buffer, fieldnames=header)
    writer.writeheader()
    for rack in table["rack_types"]:
        row = {"rack_type": rack, **table["counts"][rack],
               "row_total": sum(table["counts"][rack].values())}
        safe = {
            key: ("'" + str(value)) if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))
            else value for key, value in row.items()
        }
        writer.writerow(safe)
    return buffer.getvalue()


def registry(limit, offset):
    with pool.connection() as conn:
        return conn.execute(
            "SELECT survey, code, first_seen_at FROM survey_registry "
            "ORDER BY code LIMIT %s OFFSET %s", (limit, offset),
        ).fetchall()
