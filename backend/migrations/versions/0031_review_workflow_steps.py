from alembic import op
import sqlalchemy as sa

revision = "0031_review_workflow_steps"
down_revision = "0030_processing_settings"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("review_items", sa.Column("steps", sa.JSON(), nullable=False, server_default="{}"))


def downgrade():
    op.drop_column("review_items", "steps")
