"""AI call scope: 'public' (website visitors) vs 'admin' (eval runs and maintenance from the CLI).

Revision ID: 0002
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE ai_calls ADD COLUMN scope text NOT NULL DEFAULT 'public' "
        "CHECK (scope IN ('public', 'admin'))"
    )
    op.execute("CREATE INDEX ai_calls_scope_created_idx ON ai_calls (scope, created_at)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ai_calls_scope_created_idx")
    op.execute("ALTER TABLE ai_calls DROP COLUMN scope")
