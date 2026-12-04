"""Free accounts: email + password (Argon2id hash), case-insensitive unique email.

Revision ID: 0005
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE users ADD COLUMN password_hash text;
        ALTER TABLE users ADD COLUMN last_login_at timestamptz;
        ALTER TABLE users DROP CONSTRAINT IF EXISTS users_email_key;
        CREATE UNIQUE INDEX users_email_lower_idx ON users (lower(email)) WHERE email IS NOT NULL;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP INDEX IF EXISTS users_email_lower_idx;
        ALTER TABLE users ADD CONSTRAINT users_email_key UNIQUE (email);
        ALTER TABLE users DROP COLUMN last_login_at;
        ALTER TABLE users DROP COLUMN password_hash;
        """
    )
