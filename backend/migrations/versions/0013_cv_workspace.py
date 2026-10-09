from alembic import op
import sqlalchemy as sa

revision = "0013_cv_workspace"
down_revision = "0012_posting_applications"
branch_labels = None
depends_on = None


def records():
    return [sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())]


def upgrade():
    with op.batch_alter_table("application_cvs") as batch:
        batch.add_column(sa.Column("job_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("file_type", sa.String(10), nullable=False, server_default="pdf"))
        batch.add_column(sa.Column("source", sa.String(20), nullable=False, server_default="candidate"))
        batch.add_column(sa.Column("uploaded_by", sa.Uuid()))
        batch.add_column(sa.Column("content_hash", sa.String(64)))
        batch.add_column(sa.Column("import_hash", sa.String(64)))
        batch.add_column(sa.Column("profile", sa.JSON()))
        batch.add_column(sa.Column("stage", sa.String(20), nullable=False, server_default="stored"))
    op.execute("UPDATE application_cvs SET job_id = (SELECT job_id FROM job_applications WHERE job_applications.id = application_cvs.application_id), uploaded_by = (SELECT user_id FROM job_applications WHERE job_applications.id = application_cvs.application_id)")
    op.execute("UPDATE application_cvs SET status = 'stored', progress = 0 WHERE status IN ('queued', 'running', 'ready')")
    op.execute("UPDATE application_cvs SET stage = 'complete' WHERE status = 'ready'")
    op.execute("UPDATE application_cvs SET stage = 'failed' WHERE status = 'failed'")
    op.execute("UPDATE job_applications SET status = 'submitted', submitted_at = COALESCE(submitted_at, CURRENT_TIMESTAMP) WHERE id IN (SELECT application_id FROM application_cvs)")
    with op.batch_alter_table("application_cvs") as batch:
        batch.alter_column("application_id", existing_type=sa.Uuid(), nullable=True)
        batch.alter_column("job_id", existing_type=sa.Uuid(), nullable=False)
        batch.create_foreign_key("fk_application_cvs_job_id_jobs", "jobs", ["job_id"], ["id"], ondelete="CASCADE")
        batch.create_foreign_key("fk_application_cvs_uploaded_by_users", "users", ["uploaded_by"], ["id"], ondelete="SET NULL")
        batch.create_unique_constraint("uq_application_cvs_job_id", ["job_id", "import_hash"])
        batch.create_index("ix_application_cvs_job_id", ["job_id"])
    op.create_table("cv_extraction_batches", *records(),
                    sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("sequence", sa.Integer(), nullable=False), sa.Column("job_version", sa.Integer(), nullable=False),
                    sa.Column("provider", sa.String(30), nullable=False), sa.Column("model", sa.String(200), nullable=False),
                    sa.Column("status", sa.String(30), nullable=False), sa.Column("started_at", sa.DateTime(timezone=True)),
                    sa.Column("completed_at", sa.DateTime(timezone=True)), sa.UniqueConstraint("job_id", "sequence"))
    op.create_index("ix_cv_extraction_batches_job_id", "cv_extraction_batches", ["job_id"])
    op.create_table("cv_extraction_items", *records(),
                    sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("cv_extraction_batches.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("cv_id", sa.Uuid(), sa.ForeignKey("application_cvs.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("status", sa.String(20), nullable=False), sa.Column("stage", sa.String(20), nullable=False),
                    sa.Column("progress", sa.Integer(), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False),
                    sa.Column("error_message", sa.String(300)), sa.UniqueConstraint("batch_id", "cv_id"))
    op.create_index("ix_cv_extraction_items_batch_id", "cv_extraction_items", ["batch_id"])
    op.create_index("ix_cv_extraction_items_cv_id", "cv_extraction_items", ["cv_id"])


def downgrade():
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT COUNT(*) FROM cv_extraction_batches")) or connection.scalar(sa.text("SELECT COUNT(*) FROM application_cvs WHERE application_id IS NULL OR file_type <> 'pdf' OR profile IS NOT NULL OR status = 'stored'")):
        raise RuntimeError("Cannot downgrade while CV workspace data exists")
    op.drop_table("cv_extraction_items")
    op.drop_table("cv_extraction_batches")
    with op.batch_alter_table("application_cvs") as batch:
        batch.drop_index("ix_application_cvs_job_id")
        batch.drop_constraint("uq_application_cvs_job_id", type_="unique")
        batch.drop_constraint("fk_application_cvs_job_id_jobs", type_="foreignkey")
        batch.drop_constraint("fk_application_cvs_uploaded_by_users", type_="foreignkey")
        batch.alter_column("application_id", existing_type=sa.Uuid(), nullable=False)
        for column in ["job_id", "file_type", "source", "uploaded_by", "content_hash", "import_hash", "profile", "stage"]:
            batch.drop_column(column)
