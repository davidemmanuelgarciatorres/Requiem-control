"""REQUIEM Spreadsheet — fase 3: nombres definidos.

`workbooks.names`: los nombres del libro (nombre, alcance —hoja o todo el libro—, definición y comentario).
`sheet_formulas.names`: qué nombres usa cada fórmula (también los que usan esos nombres), para recalcular solo lo
afectado cuando un nombre cambia.

Revision ID: 0021
Revises: 0020
"""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    ALTER TABLE workbooks ADD COLUMN names jsonb NOT NULL DEFAULT '[]'::jsonb;
    ALTER TABLE sheet_formulas ADD COLUMN names text[] NOT NULL DEFAULT '{}';
    CREATE INDEX ix_sheet_formulas_names ON sheet_formulas USING gin (names);
    """)


def downgrade() -> None:
    op.execute("""
    DROP INDEX IF EXISTS ix_sheet_formulas_names;
    ALTER TABLE sheet_formulas DROP COLUMN names;
    ALTER TABLE workbooks DROP COLUMN names;
    """)
