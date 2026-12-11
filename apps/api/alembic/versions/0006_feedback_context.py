"""Answer feedback (thumbs up/down) and a context line for every search chunk.

- answer_feedback: one rating per person per answer, so a shared sample answer collects everyone's view.
- chunks.context: what the chunk is part of ("Acme Distributor Agreement, section 9 Governing Law"). It is embedded
  with the chunk and included in keyword search, so a chunk that doesn't name its document can still be found.

Revision ID: 0006
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

APP = "docsense_app"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE answer_feedback (
          id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
          answer_id    uuid NOT NULL REFERENCES answers(id) ON DELETE CASCADE,
          user_id      uuid REFERENCES users(id) ON DELETE CASCADE,
          rating       text NOT NULL CHECK (rating IN ('up', 'down')),
          comment      text CHECK (length(comment) <= 1000),
          created_at   timestamptz NOT NULL DEFAULT now(),
          updated_at   timestamptz NOT NULL DEFAULT now(),
          UNIQUE (answer_id, user_id)
        );
        CREATE INDEX answer_feedback_ws_idx ON answer_feedback (workspace_id, created_at DESC);
        ALTER TABLE answer_feedback ENABLE ROW LEVEL SECURITY;
        ALTER TABLE answer_feedback FORCE ROW LEVEL SECURITY;
        CREATE POLICY workspace_isolation ON answer_feedback
          USING (workspace_id = app_current_workspace()) WITH CHECK (workspace_id = app_current_workspace());

        ALTER TABLE chunks ADD COLUMN context text;
        DROP INDEX chunks_tsv_idx;
        ALTER TABLE chunks DROP COLUMN tsv;
        ALTER TABLE chunks ADD COLUMN tsv tsvector
          GENERATED ALWAYS AS (to_tsvector('english', coalesce(context, '') || ' ' || text)) STORED;
        CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv);

        ALTER TABLE ai_calls DROP CONSTRAINT IF EXISTS ai_calls_purpose_check;
        ALTER TABLE ai_calls ADD CONSTRAINT ai_calls_purpose_check
          CHECK (purpose IN ('answer', 'extract', 'judge', 'plan', 'context', 'other'));
        """
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON answer_feedback TO {APP}")


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE ai_calls DROP CONSTRAINT IF EXISTS ai_calls_purpose_check;
        ALTER TABLE ai_calls ADD CONSTRAINT ai_calls_purpose_check
          CHECK (purpose IN ('answer', 'extract', 'judge', 'plan', 'other'));
        DROP INDEX chunks_tsv_idx;
        ALTER TABLE chunks DROP COLUMN tsv;
        ALTER TABLE chunks DROP COLUMN context;
        ALTER TABLE chunks ADD COLUMN tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED;
        CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv);
        DROP TABLE answer_feedback;
        """
    )
