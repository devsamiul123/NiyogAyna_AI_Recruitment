from alembic import op
import sqlalchemy as sa

revision = "0007_job_generation"
down_revision = "0006_company_documents"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("jobs") as batch:
        batch.add_column(sa.Column("requirements", sa.Text()))
        batch.add_column(sa.Column("document_ids", sa.JSON()))
        batch.add_column(sa.Column("generation_status", sa.String(20), nullable=False, server_default="manual"))
        batch.add_column(sa.Column("generation_stage", sa.String(30), nullable=False, server_default="complete"))
        batch.add_column(sa.Column("generation_progress", sa.Integer(), nullable=False, server_default="100"))
        batch.add_column(sa.Column("generation_error", sa.String(300)))
        batch.add_column(sa.Column("current_version", sa.Integer(), nullable=False, server_default="0"))
    with op.batch_alter_table("ai_jobs") as batch:
        batch.add_column(sa.Column("workflow", sa.String(30), nullable=False, server_default="text"))
        batch.add_column(sa.Column("target_job_id", sa.Uuid()))
        batch.add_column(sa.Column("output_chars", sa.Integer(), nullable=False, server_default="0"))
        batch.create_foreign_key("fk_ai_jobs_target_job_id_jobs", "jobs", ["target_job_id"], ["id"], ondelete="CASCADE")
        batch.create_index("ix_ai_jobs_target_job_id", ["target_job_id"])
    op.create_table("unavailable_models",
                    sa.Column("credential_scope", sa.String(64), primary_key=True),
                    sa.Column("provider", sa.String(20), primary_key=True),
                    sa.Column("model", sa.String(200), primary_key=True),
                    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("job_versions",
                    sa.Column("id", sa.Uuid(), primary_key=True),
                    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
                    sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("version", sa.Integer(), nullable=False),
                    sa.Column("title", sa.String(200), nullable=False),
                    sa.Column("requirements", sa.Text(), nullable=False),
                    sa.Column("sections", sa.JSON(), nullable=False),
                    sa.Column("sources", sa.JSON(), nullable=False),
                    sa.Column("provider", sa.String(20), nullable=False),
                    sa.Column("model", sa.String(200), nullable=False),
                    sa.Column("schema_version", sa.Integer(), nullable=False),
                    sa.UniqueConstraint("job_id", "version"))
    op.create_index("ix_job_versions_job_id", "job_versions", ["job_id"])


def downgrade():
    op.drop_table("job_versions")
    op.drop_table("unavailable_models")
    with op.batch_alter_table("ai_jobs") as batch:
        batch.drop_index("ix_ai_jobs_target_job_id")
        batch.drop_constraint("fk_ai_jobs_target_job_id_jobs", type_="foreignkey")
        for name in ["workflow", "target_job_id", "output_chars"]:
            batch.drop_column(name)
    with op.batch_alter_table("jobs") as batch:
        for name in ["requirements", "document_ids", "generation_status", "generation_stage", "generation_progress", "generation_error", "current_version"]:
            batch.drop_column(name)
