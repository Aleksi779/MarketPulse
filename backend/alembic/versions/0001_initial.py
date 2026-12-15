"""Initial MarketPulse schema with Supabase Data API lockdown.

Revision ID: 0001_marketpulse
Revises:
"""
from alembic import op

from app.db.models import Base

revision = "0001_marketpulse"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    Base.metadata.create_all(bind=connection)
    if connection.dialect.name == "postgresql":
        for table_name in Base.metadata.tables:
            op.execute(f'ALTER TABLE public."{table_name}" ENABLE ROW LEVEL SECURITY')
        op.execute("""
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon';
            EXECUTE 'REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM authenticated';
            EXECUTE 'REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM authenticated';
          END IF;
        END $$;
        """)
        op.execute("""
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT ALL ON ALL TABLES IN SCHEMA public TO service_role';
            EXECUTE 'GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO service_role';
          END IF;
        END $$;
        """)


def downgrade() -> None:
    connection = op.get_bind()
    Base.metadata.drop_all(bind=connection)

