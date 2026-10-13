"""Mark fictional test interviews explicitly."""
from alembic import op
import sqlalchemy as sa

revision = "0022_dummy_interviews"
down_revision = "0021_interview_analysis"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("interviews", sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("interviews", "synthetic")
