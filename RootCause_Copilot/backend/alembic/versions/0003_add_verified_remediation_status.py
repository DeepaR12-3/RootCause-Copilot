"""Add verified remediation status.

Revision ID: 0003
Revises: 0002
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE remediation_actions
        DROP CONSTRAINT IF EXISTS ck_action_status;
        """
    )
    op.execute(
        """
        ALTER TABLE remediation_actions
        ADD CONSTRAINT ck_action_status
        CHECK (status IN ('proposed','approved','rejected','executed','verified','failed'))
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM remediation_actions
                WHERE status = 'verified'
            ) THEN
                RAISE EXCEPTION 'Cannot downgrade: remediation_actions still contains verified status rows. Revert manual data cleanup first.';
            END IF;
        END $$;
        """
    )
    op.execute(
        """
        ALTER TABLE remediation_actions
        DROP CONSTRAINT IF EXISTS ck_action_status;
        """
    )
    op.execute(
        """
        ALTER TABLE remediation_actions
        ADD CONSTRAINT ck_action_status
        CHECK (status IN ('proposed','approved','rejected','executed','failed'))
        """
    )
