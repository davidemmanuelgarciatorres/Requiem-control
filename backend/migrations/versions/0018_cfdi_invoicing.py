"""Facturación CFDI (preparada, apagada si no hay clave del proveedor): datos fiscales y facturas.

Revision ID: 0018
Revises: 0017
"""

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

APP_ROLE = "requiem_app"


def upgrade() -> None:
    op.execute("""
    -- Datos fiscales del cliente (receptor del CFDI). Uno por organización.
    CREATE TABLE fiscal_profiles (
        organization_id uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
        rfc varchar(13) NOT NULL,
        legal_name varchar(254) NOT NULL,
        tax_system varchar(3) NOT NULL,
        zip varchar(5) NOT NULL,
        cfdi_use varchar(4) NOT NULL DEFAULT 'G03',
        email varchar(254) NOT NULL,
        updated_by uuid REFERENCES users(id) ON DELETE SET NULL,
        updated_at timestamptz NOT NULL DEFAULT now()
    );
    ALTER TABLE fiscal_profiles ENABLE ROW LEVEL SECURITY;
    CREATE POLICY fiscal_profiles_tenant ON fiscal_profiles FOR ALL
        USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

    -- Facturas emitidas por pagos confirmados (una por pago; la clave de idempotencia evita duplicados).
    CREATE TABLE invoices (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        payment_request_id uuid NOT NULL UNIQUE REFERENCES payment_requests(id) ON DELETE CASCADE,
        provider varchar(20) NOT NULL,
        provider_id varchar(64),
        sat_uuid varchar(40),
        series varchar(25),
        folio varchar(40),
        total_cents integer NOT NULL,
        currency varchar(3) NOT NULL,
        livemode boolean NOT NULL DEFAULT false,
        status varchar(12) NOT NULL CHECK (status IN ('pending', 'issued', 'failed')),
        error_code varchar(64),
        error_message varchar(500),
        attempts integer NOT NULL DEFAULT 0,
        emailed_at timestamptz,
        created_by uuid REFERENCES users(id) ON DELETE SET NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        issued_at timestamptz
    );
    CREATE INDEX ix_invoices_org ON invoices (organization_id, created_at DESC);
    ALTER TABLE invoices ENABLE ROW LEVEL SECURITY;
    CREATE POLICY invoices_tenant ON invoices FOR ALL
        USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

    -- Panel de la plataforma: estado de facturación de los pagos confirmados (sin datos fiscales).
    CREATE FUNCTION platform_payment_invoices()
    RETURNS TABLE (payment_id uuid, has_fiscal_profile boolean, status text, sat_uuid text, error_message text)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
        SELECT p.id, fp.organization_id IS NOT NULL, i.status::text, i.sat_uuid::text, i.error_message::text
        FROM payment_requests p
        LEFT JOIN fiscal_profiles fp ON fp.organization_id = p.organization_id
        LEFT JOIN invoices i ON i.payment_request_id = p.id
        WHERE p.status = 'confirmed'
        ORDER BY p.confirmed_at DESC
        LIMIT 200;
    $$;
    REVOKE ALL ON FUNCTION platform_payment_invoices() FROM PUBLIC;

    -- Organización dueña de un pago (solo el identificador).
    CREATE FUNCTION platform_payment_org(p_id uuid) RETURNS uuid
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
        SELECT organization_id FROM payment_requests WHERE id = p_id;
    $$;
    REVOKE ALL ON FUNCTION platform_payment_org(uuid) FROM PUBLIC;
    """)
    op.execute(f"""
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
        GRANT SELECT, INSERT, UPDATE ON fiscal_profiles TO {APP_ROLE};
        GRANT SELECT, INSERT, UPDATE ON invoices TO {APP_ROLE};
        GRANT EXECUTE ON FUNCTION platform_payment_invoices() TO {APP_ROLE};
        GRANT EXECUTE ON FUNCTION platform_payment_org(uuid) TO {APP_ROLE};
      END IF;
    END $$;
    """)


def downgrade() -> None:
    op.execute("""
    DROP FUNCTION IF EXISTS platform_payment_org(uuid);
    DROP FUNCTION IF EXISTS platform_payment_invoices();
    DROP TABLE IF EXISTS invoices;
    DROP TABLE IF EXISTS fiscal_profiles;
    """)
