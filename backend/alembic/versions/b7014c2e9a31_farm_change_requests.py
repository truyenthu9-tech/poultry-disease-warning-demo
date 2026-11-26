"""Support reviewable create/update/delete requests for farms."""
from alembic import op
import sqlalchemy as sa

revision = "b7014c2e9a31"
down_revision = "f52ce109bc71"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_farm_registrations_farm_id", "farm_registrations", type_="unique")
    op.add_column("farm_registrations", sa.Column("operation", sa.String(length=20), server_default="create", nullable=False))
    op.create_check_constraint(
        "ck_farm_registration_operation",
        "farm_registrations",
        "operation IN ('create', 'update', 'delete')",
    )
    op.create_index("ix_farm_registrations_farm_id", "farm_registrations", ["farm_id"])


def downgrade() -> None:
    op.drop_index("ix_farm_registrations_farm_id", table_name="farm_registrations")
    op.drop_constraint("ck_farm_registration_operation", "farm_registrations", type_="check")
    op.drop_column("farm_registrations", "operation")
    op.create_unique_constraint("uq_farm_registrations_farm_id", "farm_registrations", ["farm_id"])
