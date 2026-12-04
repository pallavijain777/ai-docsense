"""Phase 3: document visibility by group (enforced by RLS), agent runs, tender checklists, security flags.

Visibility: documents.visibility is NULL/empty (everyone in the workspace) or a list of groups, e.g. {legal}.
The API sets app.user_groups per request ('*' = all groups, for owners and internal jobs). Every table that
hangs off a document only shows rows whose document the caller can see, so a restricted contract's pages,
chunks, extracted values and checks disappear together.

Revision ID: 0004
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

APP = "docsense_app"
DOC_CHILD_TABLES = ["document_pages", "chunks", "extraction_runs", "extracted_values", "document_checks"]
NEW_DOC_TABLES = ["agent_runs", "checklist_items", "tender_deadlines", "security_flags"]


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE documents ADD COLUMN visibility text[];

        CREATE FUNCTION app_can_see(vis text[]) RETURNS boolean LANGUAGE sql STABLE AS $$
          SELECT vis IS NULL OR cardinality(vis) = 0
              OR current_setting('app.user_groups', true) = '*'
              OR vis && string_to_array(NULLIF(current_setting('app.user_groups', true), ''), ',')
        $$;
        GRANT EXECUTE ON FUNCTION app_can_see(text[]) TO docsense_app;

        DROP POLICY workspace_isolation ON documents;
        CREATE POLICY workspace_isolation ON documents
          USING (workspace_id = app_current_workspace() AND app_can_see(visibility))
          WITH CHECK (workspace_id = app_current_workspace());

        CREATE TABLE agent_runs (
          id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
          document_id  uuid REFERENCES documents(id) ON DELETE CASCADE,
          agent        text NOT NULL,
          status       text NOT NULL CHECK (status IN ('running', 'done', 'failed', 'blocked')),
          steps        jsonb NOT NULL DEFAULT '[]'::jsonb,
          summary      jsonb NOT NULL DEFAULT '{}'::jsonb,
          cost_usd     numeric(12, 6) NOT NULL DEFAULT 0,
          error        text,
          created_at   timestamptz NOT NULL DEFAULT now(),
          finished_at  timestamptz
        );

        CREATE TABLE checklist_items (
          id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          workspace_id  uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
          document_id   uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
          run_id        uuid REFERENCES agent_runs(id) ON DELETE SET NULL,
          req_ref       text,
          level         text NOT NULL CHECK (level IN ('mandatory', 'desirable', 'info')),
          category      text NOT NULL DEFAULT 'General',
          text          text NOT NULL,
          quote         text,
          page          integer,
          char_start    integer,
          char_end      integer,
          verified      boolean NOT NULL DEFAULT false,
          status        text NOT NULL DEFAULT 'todo' CHECK (status IN ('todo', 'in_progress', 'done', 'not_applicable')),
          owner         text,
          response_note text,
          position      integer NOT NULL DEFAULT 0,
          created_at    timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX checklist_items_doc_idx ON checklist_items (workspace_id, document_id, position);

        CREATE TABLE tender_deadlines (
          id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
          document_id  uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
          run_id       uuid REFERENCES agent_runs(id) ON DELETE SET NULL,
          kind         text NOT NULL,
          due_at       timestamp,
          raw          text,
          quote        text,
          page         integer,
          char_start   integer,
          char_end     integer,
          verified     boolean NOT NULL DEFAULT false
        );

        CREATE TABLE security_flags (
          id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
          document_id  uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
          kind         text NOT NULL,
          excerpt      text NOT NULL,
          page         integer,
          char_start   integer,
          char_end     integer,
          created_at   timestamptz NOT NULL DEFAULT now()
        );
        """
    )
    for t in DOC_CHILD_TABLES + NEW_DOC_TABLES:
        if t in NEW_DOC_TABLES:
            op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        else:
            op.execute(f"DROP POLICY workspace_isolation ON {t}")
        visible_doc = (f"EXISTS (SELECT 1 FROM documents d WHERE d.id = {t}.document_id)"
                       if t != "agent_runs" else
                       f"({t}.document_id IS NULL OR EXISTS (SELECT 1 FROM documents d WHERE d.id = {t}.document_id))")
        op.execute(
            f"CREATE POLICY workspace_isolation ON {t} "
            f"USING (workspace_id = app_current_workspace() AND {visible_doc}) "
            f"WITH CHECK (workspace_id = app_current_workspace())"
        )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(NEW_DOC_TABLES)} TO {APP}")


def downgrade() -> None:
    for t in reversed(NEW_DOC_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {t}")
    for t in DOC_CHILD_TABLES:
        op.execute(f"DROP POLICY workspace_isolation ON {t}")
        op.execute(f"CREATE POLICY workspace_isolation ON {t} USING (workspace_id = app_current_workspace()) "
                   f"WITH CHECK (workspace_id = app_current_workspace())")
    op.execute("DROP POLICY workspace_isolation ON documents")
    op.execute("CREATE POLICY workspace_isolation ON documents USING (workspace_id = app_current_workspace()) "
               "WITH CHECK (workspace_id = app_current_workspace())")
    op.execute("DROP FUNCTION IF EXISTS app_can_see(text[])")
    op.execute("ALTER TABLE documents DROP COLUMN visibility")
