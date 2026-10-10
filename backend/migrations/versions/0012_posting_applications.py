from alembic import op
import sqlalchemy as sa

revision = "0012_posting_applications"
down_revision = "0011_jd_manual_history"
branch_labels = None
depends_on = None


def record_columns():
    return [sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())]


def upgrade():
    op.add_column("jobs", sa.Column("intake_status", sa.String(20), nullable=False, server_default="draft"))
    op.create_table("job_postings", *record_columns(),
                    sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("platform", sa.String(20), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
                    sa.Column("status", sa.String(20), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False),
                    sa.Column("max_attempts", sa.Integer(), nullable=False), sa.Column("remote_sent", sa.Boolean(), nullable=False),
                    sa.Column("remote_id", sa.String(500)), sa.Column("post_url", sa.String(2000)),
                    sa.Column("destination", sa.String(500), nullable=False), sa.Column("service_url", sa.String(500), nullable=False),
                    sa.Column("application_url", sa.String(500), nullable=False), sa.Column("input_title", sa.String(200)),
                    sa.Column("input_body", sa.Text()), sa.Column("error_message", sa.String(300)),
                    sa.Column("next_retry_at", sa.DateTime(timezone=True)), sa.UniqueConstraint("job_id", "platform", "version"))
    op.create_index("ix_job_postings_job_id", "job_postings", ["job_id"])
    op.create_table("posting_cleanup", *record_columns(),
                    sa.Column("platform", sa.String(20), nullable=False), sa.Column("destination", sa.String(500), nullable=False),
                    sa.Column("service_url", sa.String(500), nullable=False), sa.Column("posting_key", sa.String(40), nullable=False, unique=True),
                    sa.Column("error_message", sa.String(300)))
    op.create_table("job_applications", *record_columns(),
                    sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("candidate_id", sa.Uuid(), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, unique=True),
                    sa.Column("job_version", sa.Integer(), nullable=False), sa.Column("status", sa.String(20), nullable=False),
                    sa.Column("submitted_at", sa.DateTime(timezone=True)), sa.UniqueConstraint("job_id", "user_id"))
    op.create_index("ix_job_applications_job_id", "job_applications", ["job_id"])
    op.create_index("ix_job_applications_user_id", "job_applications", ["user_id"])
    op.create_table("application_cvs", *record_columns(),
                    sa.Column("application_id", sa.Uuid(), sa.ForeignKey("job_applications.id", ondelete="CASCADE"), nullable=False, unique=True),
                    sa.Column("filename", sa.String(180), nullable=False), sa.Column("size_bytes", sa.Integer(), nullable=False),
                    sa.Column("status", sa.String(20), nullable=False), sa.Column("progress", sa.Integer(), nullable=False),
                    sa.Column("attempts", sa.Integer(), nullable=False), sa.Column("error_message", sa.String(300)), sa.Column("sections", sa.JSON()))
    op.create_table("cv_file_cleanup", *record_columns(), sa.Column("file_id", sa.Uuid(), nullable=False, unique=True))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM jobs WHERE intake_status <> 'draft'")):
        raise RuntimeError("Cannot downgrade while job intake states exist")
    for table in ["job_postings", "job_applications", "cv_file_cleanup", "posting_cleanup"]:
        if op.get_bind().scalar(sa.text(f"SELECT COUNT(*) FROM {table}")):
            raise RuntimeError("Cannot downgrade while publication, application or cleanup records exist")
    for table in ["cv_file_cleanup", "application_cvs", "job_applications", "posting_cleanup", "job_postings"]:
        op.drop_table(table)
    with op.batch_alter_table("jobs") as batch:
        batch.drop_column("intake_status")
