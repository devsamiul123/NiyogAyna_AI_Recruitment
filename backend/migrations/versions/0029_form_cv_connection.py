from alembic import op
import sqlalchemy as sa

revision = "0029_form_cv_connection"
down_revision = "0028_drive_intake_links"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cv_drive_syncs", sa.Column("form_details", sa.JSON()))


def downgrade():
    op.drop_column("cv_drive_syncs", "form_details")
