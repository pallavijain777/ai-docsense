"""Business-rule checks per document (totals add up, dates in order, duplicates, outliers...).

Revision ID: 0003
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE document_checks (
          id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          workspace_id        uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
          document_id         uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
          rule                text NOT NULL,
          label               text NOT NULL,
          status              text NOT NULL CHECK (status IN ('pass', 'fail', 'skipped')),
          message             text NOT NULL DEFAULT '',
          fields              jsonb NOT NULL DEFAULT '[]'::jsonb,
          related_document_id uuid REFERENCES documents(id) ON DELETE SET NULL,
          created_at          timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX document_checks_doc_idx ON document_checks (workspace_id, document_id);
        ALTER TABLE document_checks ENABLE ROW LEVEL SECURITY;
        ALTER TABLE document_checks FORCE ROW LEVEL SECURITY;
        CREATE POLICY workspace_isolation ON document_checks
          USING (workspace_id = app_current_workspace()) WITH CHECK (workspace_id = app_current_workspace());
        GRANT SELECT, INSERT, UPDATE, DELETE ON document_checks TO docsense_app;
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS document_checks")
