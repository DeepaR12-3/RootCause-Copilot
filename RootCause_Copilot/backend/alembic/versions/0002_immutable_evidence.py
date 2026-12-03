"""Make evidence immutable: analysis results stay reproducible and auditable.

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION reject_evidence_change() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'incident_evidence is immutable';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER evidence_immutable BEFORE UPDATE OR DELETE ON incident_evidence
        FOR EACH ROW EXECUTE FUNCTION reject_evidence_change();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER evidence_immutable ON incident_evidence")
    op.execute("DROP FUNCTION reject_evidence_change()")
