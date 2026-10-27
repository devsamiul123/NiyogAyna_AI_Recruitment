"""Use every job applicant in the requirement advisor."""
from alembic import op
import sqlalchemy as sa

revision = "0036_unified_advisor_applicants"
down_revision = "0035_requirement_feasibility"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("feasibility_runs") as batch:
        batch.drop_column("pool")


def downgrade():
    with op.batch_alter_table("feasibility_runs") as batch:
        batch.add_column(sa.Column("pool", sa.String(20), nullable=False, server_default="live"))
    with op.batch_alter_table("feasibility_runs") as batch:
        batch.alter_column("pool", server_default=None)
