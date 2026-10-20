from alembic import op
import sqlalchemy as sa

revision = "0028_drive_intake_links"
down_revision = "0027_synthetic_transcripts"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("jobs", sa.Column("google_form_url", sa.String(500)))
    op.add_column("jobs", sa.Column("application_base_url", sa.String(200)))
    op.add_column("job_postings", sa.Column("google_form_url", sa.String(500)))
    op.create_table("cv_drive_syncs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("folder_id", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True)),
        sa.Column("result", sa.JSON()), sa.Column("error_message", sa.String(300)))
    op.create_table("cv_drive_imports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_id", sa.String(200), nullable=False),
        sa.Column("cv_id", sa.Uuid(), sa.ForeignKey("application_cvs.id", ondelete="SET NULL")),
        sa.UniqueConstraint("job_id", "file_id"))


def downgrade():
    op.drop_table("cv_drive_imports")
    op.drop_table("cv_drive_syncs")
    op.drop_column("job_postings", "google_form_url")
    op.drop_column("jobs", "application_base_url")
    op.drop_column("jobs", "google_form_url")
