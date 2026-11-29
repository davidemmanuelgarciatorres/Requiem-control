"""Origen de las importaciones (para actualizar desde Google Sheets), actualización programada y conteo
anónimo de visitas a las páginas públicas (sin cookies ni IPs).

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-29
"""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

APP_ROLE = "requiem_app"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE uploaded_files ADD COLUMN source jsonb;
    ALTER TABLE automations ADD COLUMN refresh_source boolean NOT NULL DEFAULT false;

    -- Visitas agregadas por día, página pública y sitio de origen. Sin cookies, IPs ni identificadores.
    CREATE TABLE page_visits (
        day date NOT NULL,
        path varchar(40) NOT NULL,
        referrer varchar(120) NOT NULL DEFAULT '',
        count integer NOT NULL DEFAULT 0,
        PRIMARY KEY (day, path, referrer)
    );

    -- Registros por día (solo cifras) para el panel de la plataforma.
    CREATE FUNCTION platform_signups(p_days integer) RETURNS TABLE (day date, signups bigint)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
        SELECT created_at::date, count(*) FROM users
        WHERE created_at >= now() - make_interval(days => p_days) GROUP BY 1 ORDER BY 1;
    $$;
    REVOKE ALL ON FUNCTION platform_signups(integer) FROM PUBLIC;
    """)
    op.execute(f"""
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
        GRANT SELECT, INSERT, UPDATE ON page_visits TO {APP_ROLE};
        GRANT EXECUTE ON FUNCTION platform_signups(integer) TO {APP_ROLE};
      END IF;
    END $$;
    """)


def downgrade() -> None:
    op.execute("""
    DROP FUNCTION IF EXISTS platform_signups(integer);
    DROP TABLE IF EXISTS page_visits;
    ALTER TABLE automations DROP COLUMN IF EXISTS refresh_source;
    ALTER TABLE uploaded_files DROP COLUMN IF EXISTS source;
    """)
