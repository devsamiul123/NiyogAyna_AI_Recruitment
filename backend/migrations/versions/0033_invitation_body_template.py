"""Store reviewed invitation body templates."""
from alembic import op
import sqlalchemy as sa

revision = "0033_invitation_body_template"
down_revision = "0032_cv_workflow_runs"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("interview_invitations", sa.Column("body_template", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("interview_invitations", "body_template")
