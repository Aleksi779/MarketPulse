"""Add expiring tokens for one-click Telegram account linking.

Revision ID: 0011_telegram_deep_link_tokens
Revises: 0010_archive_legacy_alerts
"""
from alembic import op
import sqlalchemy as sa


revision = "0011_telegram_deep_link_tokens"
down_revision = "0010_archive_legacy_alerts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    schema = "public" if bind.dialect.name == "postgresql" else None
    if not sa.inspect(bind).has_table("telegram_link_tokens", schema=schema):
        op.create_table(
            "telegram_link_tokens",
            sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
            sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("token_hash", name="uq_telegram_link_tokens_hash"),
            schema=schema,
        )
        op.create_index("ix_telegram_link_tokens_user_id", "telegram_link_tokens", ["user_id"], schema=schema)
        op.create_index("ix_telegram_link_tokens_expires_at", "telegram_link_tokens", ["expires_at"], schema=schema)
        op.create_index("ix_telegram_link_tokens_user_expiry", "telegram_link_tokens", ["user_id", "expires_at"], schema=schema)

    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE public.telegram_link_tokens ENABLE ROW LEVEL SECURITY")
        op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL ON public.telegram_link_tokens FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL ON public.telegram_link_tokens FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT ALL ON public.telegram_link_tokens TO service_role';
          END IF;
        END $$;
        """)


def downgrade() -> None:
    bind = op.get_bind()
    schema = "public" if bind.dialect.name == "postgresql" else None
    if sa.inspect(bind).has_table("telegram_link_tokens", schema=schema):
        op.drop_table("telegram_link_tokens", schema=schema)
