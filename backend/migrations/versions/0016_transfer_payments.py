"""Pagos por transferencia (SPEI): solicitudes con referencia única que confirma quien opera la plataforma.

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-29
"""

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

APP_ROLE = "requiem_app"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE payment_requests (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
        requested_by uuid REFERENCES users(id) ON DELETE SET NULL,
        plan_code varchar(32) NOT NULL,
        months integer NOT NULL CHECK (months IN (1, 3, 6, 12)),
        amount_cents integer NOT NULL CHECK (amount_cents > 0),
        currency varchar(3) NOT NULL,
        reference varchar(16) NOT NULL UNIQUE,
        status varchar(16) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'cancelled')),
        confirmed_by uuid REFERENCES users(id) ON DELETE SET NULL,
        confirmed_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX ix_payment_requests_org ON payment_requests (organization_id, created_at DESC);
    -- Una sola solicitud pendiente por organización.
    CREATE UNIQUE INDEX uq_payment_requests_pending ON payment_requests (organization_id) WHERE status = 'pending';
    ALTER TABLE payment_requests ENABLE ROW LEVEL SECURITY;
    CREATE POLICY payment_requests_tenant ON payment_requests FOR ALL
        USING (organization_id = app_current_org()) WITH CHECK (organization_id = app_current_org());

    -- Panel de la plataforma: lista de solicitudes (sin datos de negocio).
    CREATE FUNCTION platform_payments()
    RETURNS TABLE (id uuid, organization_id uuid, organization text, months integer, amount_cents integer,
                   currency text, reference text, status text, created_at timestamptz, confirmed_at timestamptz)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
        SELECT p.id, p.organization_id, o.name::text, p.months, p.amount_cents, p.currency::text, p.reference::text,
               p.status::text, p.created_at, p.confirmed_at
        FROM payment_requests p JOIN organizations o ON o.id = p.organization_id
        ORDER BY (p.status = 'pending') DESC, p.created_at DESC
        LIMIT 200;
    $$;

    -- Confirmar o cancelar (atómico: solo una vez). Devuelve organización, meses y estado previo.
    CREATE FUNCTION platform_payment_decide(p_id uuid, p_user uuid, p_confirm boolean)
    RETURNS TABLE (organization_id uuid, months integer, plan_code text)
    LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
        UPDATE payment_requests SET
            status = CASE WHEN p_confirm THEN 'confirmed' ELSE 'cancelled' END,
            confirmed_by = p_user, confirmed_at = now()
        WHERE id = p_id AND status = 'pending'
        RETURNING payment_requests.organization_id, payment_requests.months, payment_requests.plan_code::text;
    $$;

    -- Fin del periodo pagado actual (para sumar meses sin perder días ya pagados).
    CREATE FUNCTION subscription_period_end(p_org uuid) RETURNS timestamptz
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
        SELECT current_period_end FROM subscriptions WHERE organization_id = p_org AND provider = 'transfer'
            AND status = 'active';
    $$;
    REVOKE ALL ON FUNCTION platform_payments() FROM PUBLIC;
    REVOKE ALL ON FUNCTION platform_payment_decide(uuid, uuid, boolean) FROM PUBLIC;
    REVOKE ALL ON FUNCTION subscription_period_end(uuid) FROM PUBLIC;
    """)
    op.execute(f"""
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
        GRANT SELECT, INSERT, UPDATE ON payment_requests TO {APP_ROLE};
        GRANT EXECUTE ON FUNCTION platform_payments() TO {APP_ROLE};
        GRANT EXECUTE ON FUNCTION platform_payment_decide(uuid, uuid, boolean) TO {APP_ROLE};
        GRANT EXECUTE ON FUNCTION subscription_period_end(uuid) TO {APP_ROLE};
      END IF;
    END $$;
    """)


def downgrade() -> None:
    op.execute("""
    DROP FUNCTION IF EXISTS subscription_period_end(uuid);
    DROP FUNCTION IF EXISTS platform_payment_decide(uuid, uuid, boolean);
    DROP FUNCTION IF EXISTS platform_payments();
    DROP TABLE IF EXISTS payment_requests;
    """)
