-- Combined (multi-survey) publications of the rack-type x bicycle-size map.
-- A combined report pools several survey sessions (which may span batches),
-- refits the correspondence analysis on that scope, is gated by the same review
-- threshold, and is only published once it cannot isolate any single session
-- when combined with every previously published report.

CREATE SEQUENCE IF NOT EXISTS combined_publication_no_seq;
CREATE SEQUENCE IF NOT EXISTS survey_code_seq;

-- Stable public code for a survey session regardless of the batch it arrived in.
CREATE TABLE survey_registry (
    survey text PRIMARY KEY,
    code text NOT NULL UNIQUE,
    first_seen_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE combined_publications (
    id uuid PRIMARY KEY,
    publication_no bigint NOT NULL UNIQUE
        CHECK (publication_no >= 1),
    created_by uuid NOT NULL REFERENCES users(id),
    state text NOT NULL DEFAULT 'pending_review'
        CHECK (state IN ('pending_review','approved','published','rejected')),
    -- Ordered distinct survey strings covered by the combined scope.
    scope_surveys jsonb NOT NULL CHECK (jsonb_typeof(scope_surveys) = 'array'),
    -- Ordered distinct source datasets pooled by this report.
    scope_dataset_ids jsonb NOT NULL CHECK (jsonb_typeof(scope_dataset_ids) = 'array'),
    input_sha256 char(64) NOT NULL,
    survey_counts integer NOT NULL CHECK (survey_counts >= 2),
    dataset_count integer NOT NULL CHECK (dataset_count >= 1),
    pooled_visits integer NOT NULL,
    report jsonb,
    request_key text,
    review_note text CHECK (review_note IS NULL OR char_length(review_note) BETWEEN 8 AND 600),
    reviewed_by uuid REFERENCES users(id),
    reviewed_at timestamptz,
    published_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (created_by, request_key)
);

CREATE INDEX combined_publications_dispatch
    ON combined_publications (state, created_at, id);
