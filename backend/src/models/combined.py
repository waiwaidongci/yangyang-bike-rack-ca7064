"""Persistence for survey sessions and combined multi-session publications."""
from uuid import uuid4

from psycopg.types.json import Jsonb


SUMMARY = (
    "id, publication_no, created_by, state, scope_surveys, scope_dataset_ids, "
    "input_sha256, survey_counts, dataset_count, pooled_visits, request_key, "
    "review_note, reviewed_by, reviewed_at, published_at, created_at"
)


def ensure_survey_codes(conn, surveys):
    """Assign a stable public code to each new survey, reusing existing codes.

    Each survey is upserted independently with ``ON CONFLICT DO NOTHING`` so two
    concurrent transactions can never bind one survey to two codes; a race loser
    simply re-reads the winner's code on the final selection.
    """
    for survey in sorted(set(surveys)):
        existing = conn.execute(
            "SELECT code FROM survey_registry WHERE survey=%s", (survey,),
        ).fetchone()
        if existing is not None:
            continue
        number = conn.execute("SELECT nextval('survey_code_seq')").fetchone()["nextval"]
        conn.execute(
            "INSERT INTO survey_registry(survey, code) VALUES (%s,%s) "
            "ON CONFLICT (survey) DO NOTHING",
            (survey, f"S{number:04d}"),
        )
    return survey_codes(conn, surveys)


def survey_codes(conn, surveys):
    rows = conn.execute(
        "SELECT survey, code FROM survey_registry WHERE survey = ANY(%s)", (list(surveys),)
    ).fetchall()
    return {row["survey"]: row["code"] for row in rows}


def create(conn, *, scope_surveys, scope_dataset_ids, input_sha256, pooled_visits,
           report, actor_id, request_key):
    number = conn.execute("SELECT nextval('combined_publication_no_seq')").fetchone()["nextval"]
    record = conn.execute(
        f"""INSERT INTO combined_publications
        (id, publication_no, created_by, state, scope_surveys, scope_dataset_ids,
         input_sha256, survey_counts, dataset_count, pooled_visits, report, request_key)
        VALUES (%s,%s,%s,'pending_review',%s,%s,%s,%s,%s,%s,%s,%s)
        RETURNING {SUMMARY}""",
        (uuid4(), number, actor_id, Jsonb(scope_surveys), Jsonb(scope_dataset_ids),
         input_sha256, len(scope_surveys), len(scope_dataset_ids), pooled_visits,
         Jsonb(report), request_key),
    ).fetchone()
    return record


def by_key(conn, actor_id, request_key):
    if not request_key:
        return None
    return conn.execute(
        f"SELECT {SUMMARY} FROM combined_publications WHERE created_by=%s AND request_key=%s",
        (actor_id, request_key),
    ).fetchone()


def retrieve(conn, publication_id, lock=False):
    statement = "SELECT * FROM combined_publications WHERE id=%s"
    if lock:
        statement += " FOR UPDATE"
    return conn.execute(statement, (publication_id,)).fetchone()


def latest(conn, state, limit, offset):
    if state is None:
        query = f"SELECT {SUMMARY} FROM combined_publications"
        args = ()
    else:
        query = f"SELECT {SUMMARY} FROM combined_publications WHERE state=%s"
        args = (state,)
    return conn.execute(
        query + " ORDER BY publication_no DESC LIMIT %s OFFSET %s", (*args, limit, offset)
    ).fetchall()


def published_scopes(conn):
    """Surveys covered by every already-published combined report."""
    rows = conn.execute(
        "SELECT scope_surveys FROM combined_publications WHERE state='published' ORDER BY publication_no"
    ).fetchall()
    return [set(row["scope_surveys"]) for row in rows]


def mark_reviewed(conn, publication_id, state, reviewer_id, note):
    return conn.execute(
        """UPDATE combined_publications
        SET state=%s, reviewed_by=%s, review_note=%s, reviewed_at=now()
        WHERE id=%s RETURNING *""",
        (state, reviewer_id, note, publication_id),
    ).fetchone()


def mark_published(conn, publication_id):
    return conn.execute(
        """UPDATE combined_publications SET state='published', published_at=now()
        WHERE id=%s RETURNING *""",
        (publication_id,),
    ).fetchone()
