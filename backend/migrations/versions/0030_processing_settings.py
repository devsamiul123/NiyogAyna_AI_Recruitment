from alembic import op
import sqlalchemy as sa

revision = "0030_processing_settings"
down_revision = "0029_form_cv_connection"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("processing_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.CheckConstraint("id = 1", name="singleton"),
        sa.CheckConstraint("timeout_seconds BETWEEN 5 AND 600", name="timeout_range"),
        sa.CheckConstraint("max_attempts BETWEEN 1 AND 5", name="attempts_range"))
    op.add_column("ai_jobs", sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="120"))


def downgrade():
    op.drop_column("ai_jobs", "timeout_seconds")
    op.drop_table("processing_settings")
