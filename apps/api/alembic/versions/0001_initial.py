"""Initial schema with row-level security per workspace.

Revision ID: 0001
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

APP_ROLE = "docsense_app"

# Tables that hold workspace data. Each gets RLS keyed on app.workspace_id.
WORKSPACE_TABLES = [
    "field_definitions",
    "documents",
    "document_pages",
    "chunks",
    "answers",
    "extraction_runs",
    "extracted_values",
    "reviews",
    "eval_sets",
    "eval_items",
    "eval_runs",
    "eval_results",
]

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;

-- The workspace the current transaction is allowed to see. NULL (no rows) when unset.
CREATE FUNCTION app_current_workspace() RETURNS uuid
LANGUAGE sql STABLE AS $$ SELECT NULLIF(current_setting('app.workspace_id', true), '')::uuid $$;

-- ---------- platform tables (no RLS; access checked in the API) ----------
CREATE TABLE workspaces (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  slug           text NOT NULL UNIQUE,
  name           text NOT NULL,
  doc_type       text NOT NULL,
  description    text NOT NULL DEFAULT '',
  is_public_demo boolean NOT NULL DEFAULT true,
  settings       jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE users (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email        text UNIQUE,
  display_name text NOT NULL,
  is_demo      boolean NOT NULL DEFAULT true,
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE memberships (
  user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  role         text NOT NULL CHECK (role IN ('owner', 'editor', 'viewer')),
  created_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, workspace_id)
);

CREATE TABLE ai_calls (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id  uuid REFERENCES workspaces(id) ON DELETE SET NULL,
  user_id       uuid REFERENCES users(id) ON DELETE SET NULL,
  purpose       text NOT NULL CHECK (purpose IN ('answer', 'extract', 'judge', 'plan', 'other')),
  provider      text NOT NULL,
  model         text NOT NULL,
  input_tokens  integer NOT NULL DEFAULT 0,
  output_tokens integer NOT NULL DEFAULT 0,
  cost_usd      numeric(12, 6) NOT NULL DEFAULT 0,
  latency_ms    integer NOT NULL DEFAULT 0,
  status        text NOT NULL CHECK (status IN ('ok', 'error', 'blocked')),
  error         text,
  request_id    text,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ai_calls_created_idx ON ai_calls (created_at);
CREATE INDEX ai_calls_user_created_idx ON ai_calls (user_id, created_at);

CREATE TABLE audit_log (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid REFERENCES workspaces(id) ON DELETE SET NULL,
  actor_id     uuid REFERENCES users(id) ON DELETE SET NULL,
  action       text NOT NULL,
  entity_type  text,
  entity_id    uuid,
  details      jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_created_idx ON audit_log (created_at);

-- ---------- workspace tables (RLS) ----------
CREATE TABLE field_definitions (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  key          text NOT NULL,
  label        text NOT NULL,
  type         text NOT NULL CHECK (type IN ('text', 'date', 'money', 'number', 'boolean', 'enum', 'duration')),
  instructions text NOT NULL DEFAULT '',
  required     boolean NOT NULL DEFAULT false,
  enum_values  jsonb,
  meta         jsonb NOT NULL DEFAULT '{}'::jsonb,
  position     integer NOT NULL DEFAULT 0,
  UNIQUE (workspace_id, key)
);

CREATE TABLE documents (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  title        text NOT NULL,
  filename     text NOT NULL,
  mime         text NOT NULL,
  sha256       text NOT NULL,
  page_count   integer NOT NULL DEFAULT 0,
  status       text NOT NULL DEFAULT 'uploaded' CHECK (status IN ('uploaded', 'processing', 'ready', 'failed')),
  error        text,
  source       text,
  licence      text,
  uploaded_by  uuid REFERENCES users(id) ON DELETE SET NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, sha256)
);

CREATE TABLE document_pages (
  document_id  uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  page_no      integer NOT NULL,
  char_offset  integer NOT NULL,
  text         text NOT NULL,
  PRIMARY KEY (document_id, page_no)
);

CREATE TABLE chunks (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  document_id  uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  parent_id    uuid REFERENCES chunks(id) ON DELETE CASCADE,
  kind         text NOT NULL CHECK (kind IN ('parent', 'child')),
  ordinal      integer NOT NULL,
  page_start   integer NOT NULL,
  page_end     integer NOT NULL,
  char_start   integer NOT NULL,
  char_end     integer NOT NULL,
  text         text NOT NULL,
  token_count  integer NOT NULL,
  tsv          tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
  embedding    vector(384)
);
CREATE INDEX chunks_doc_idx ON chunks (workspace_id, document_id, kind, ordinal);
CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv);
CREATE INDEX chunks_embedding_idx ON chunks USING hnsw (embedding vector_cosine_ops) WHERE kind = 'child';

CREATE TABLE answers (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  user_id      uuid REFERENCES users(id) ON DELETE SET NULL,
  question     text NOT NULL,
  answer_text  text NOT NULL DEFAULT '',
  status       text NOT NULL CHECK (status IN ('answered', 'not_found', 'blocked', 'error')),
  citations    jsonb NOT NULL DEFAULT '[]'::jsonb,
  timings      jsonb NOT NULL DEFAULT '{}'::jsonb,
  provider     text,
  model        text,
  cost_usd     numeric(12, 6) NOT NULL DEFAULT 0,
  is_featured  boolean NOT NULL DEFAULT false,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX answers_ws_created_idx ON answers (workspace_id, created_at DESC);

CREATE TABLE extraction_runs (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  document_id  uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  status       text NOT NULL CHECK (status IN ('running', 'done', 'failed', 'blocked')),
  provider     text,
  model        text,
  cost_usd     numeric(12, 6) NOT NULL DEFAULT 0,
  error        text,
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE extracted_values (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id       uuid NOT NULL REFERENCES extraction_runs(id) ON DELETE CASCADE,
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  document_id  uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  field_id     uuid NOT NULL REFERENCES field_definitions(id) ON DELETE CASCADE,
  value        jsonb,
  confidence   real NOT NULL DEFAULT 0,
  page         integer,
  quote        text,
  char_start   integer,
  char_end     integer,
  status       text NOT NULL CHECK (status IN ('auto_accepted', 'needs_review', 'approved', 'corrected', 'rejected', 'not_found')),
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX extracted_values_doc_idx ON extracted_values (workspace_id, document_id);

CREATE TABLE reviews (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  value_id     uuid NOT NULL REFERENCES extracted_values(id) ON DELETE CASCADE,
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  reviewer_id  uuid REFERENCES users(id) ON DELETE SET NULL,
  action       text NOT NULL CHECK (action IN ('approve', 'correct', 'reject')),
  old_value    jsonb,
  new_value    jsonb,
  note         text,
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE eval_sets (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  name         text NOT NULL,
  version      integer NOT NULL DEFAULT 1,
  source       text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, name, version)
);

CREATE TABLE eval_items (
  id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  set_id               uuid NOT NULL REFERENCES eval_sets(id) ON DELETE CASCADE,
  workspace_id         uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  category             text NOT NULL CHECK (category IN ('fact', 'multi_step', 'unanswerable', 'extraction')),
  question             text,
  expected_answer      text,
  expected_document_id uuid REFERENCES documents(id) ON DELETE CASCADE,
  expected_spans       jsonb NOT NULL DEFAULT '[]'::jsonb,
  meta                 jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE eval_runs (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  set_id       uuid NOT NULL REFERENCES eval_sets(id) ON DELETE CASCADE,
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  label        text NOT NULL,
  config       jsonb NOT NULL DEFAULT '{}'::jsonb,
  metrics      jsonb NOT NULL DEFAULT '{}'::jsonb,
  cost_usd     numeric(12, 6) NOT NULL DEFAULT 0,
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE eval_results (
  run_id       uuid NOT NULL REFERENCES eval_runs(id) ON DELETE CASCADE,
  item_id      uuid NOT NULL REFERENCES eval_items(id) ON DELETE CASCADE,
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  answer       text,
  retrieved    jsonb NOT NULL DEFAULT '[]'::jsonb,
  scores       jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (run_id, item_id)
);
"""


def upgrade() -> None:
    op.execute(SCHEMA)
    for table in WORKSPACE_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY workspace_isolation ON {table} "
            f"USING (workspace_id = app_current_workspace()) "
            f"WITH CHECK (workspace_id = app_current_workspace())"
        )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}")
    op.execute(f"REVOKE ALL ON alembic_version FROM {APP_ROLE}")
    op.execute(f"GRANT EXECUTE ON FUNCTION app_current_workspace() TO {APP_ROLE}")


def downgrade() -> None:
    tables = list(reversed(WORKSPACE_TABLES)) + ["audit_log", "ai_calls", "memberships", "users", "workspaces"]
    for table in tables:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.execute("DROP FUNCTION IF EXISTS app_current_workspace()")
