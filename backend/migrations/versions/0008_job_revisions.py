from alembic import op
import sqlalchemy as sa

revision = "0008_job_revisions"
down_revision = "0007_job_generation"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("jobs") as batch:
        batch.add_column(sa.Column("score_weights", sa.JSON()))
        batch.add_column(sa.Column("approved_version", sa.Integer()))
        batch.add_column(sa.Column("approved_at", sa.DateTime(timezone=True)))
    with op.batch_alter_table("ai_jobs") as batch:
        batch.add_column(sa.Column("base_version", sa.Integer()))
        batch.add_column(sa.Column("input_title", sa.String(200)))
        batch.add_column(sa.Column("input_description", sa.Text()))
    with op.batch_alter_table("ai_job_events") as batch:
        batch.add_column(sa.Column("error_code", sa.String(40)))
        batch.add_column(sa.Column("error_message", sa.String(300)))
        batch.add_column(sa.Column("output_chars", sa.Integer(), nullable=False, server_default="0"))
    with op.batch_alter_table("job_versions") as batch:
        batch.add_column(sa.Column("description", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("prompt", sa.Text()))
        batch.add_column(sa.Column("kind", sa.String(20), nullable=False, server_default="generation"))
        batch.add_column(sa.Column("status", sa.String(20), nullable=False, server_default="accepted"))
        batch.add_column(sa.Column("base_version", sa.Integer()))
        batch.add_column(sa.Column("ai_job_id", sa.Uuid()))
        batch.add_column(sa.Column("score_weights", sa.JSON()))
        batch.alter_column("sections", existing_type=sa.JSON(), nullable=True)
        batch.alter_column("provider", existing_type=sa.String(20), nullable=True)
        batch.alter_column("model", existing_type=sa.String(200), nullable=True)
        batch.create_foreign_key("fk_job_versions_ai_job_id_ai_jobs", "ai_jobs", ["ai_job_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_job_versions_ai_job_id", ["ai_job_id"])
    op.execute("UPDATE job_versions SET description = (SELECT description FROM jobs WHERE jobs.id = job_versions.job_id), prompt = requirements")
    op.execute("UPDATE job_versions SET ai_job_id = (SELECT id FROM ai_jobs WHERE ai_jobs.target_job_id = job_versions.job_id AND workflow = 'job_description' ORDER BY created_at DESC, id DESC LIMIT 1)")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM job_versions WHERE kind != 'generation'")):
        raise RuntimeError("Cannot downgrade while Feature 2.3 versions exist; preserve or export them before changing schema")
    with op.batch_alter_table("job_versions") as batch:
        batch.drop_index("ix_job_versions_ai_job_id")
        batch.drop_constraint("fk_job_versions_ai_job_id_ai_jobs", type_="foreignkey")
        for name in ["description", "prompt", "kind", "status", "base_version", "ai_job_id", "score_weights"]:
            batch.drop_column(name)
        batch.alter_column("sections", existing_type=sa.JSON(), nullable=False)
        batch.alter_column("provider", existing_type=sa.String(20), nullable=False)
        batch.alter_column("model", existing_type=sa.String(200), nullable=False)
    with op.batch_alter_table("ai_job_events") as batch:
        for name in ["error_code", "error_message", "output_chars"]:
            batch.drop_column(name)
    with op.batch_alter_table("ai_jobs") as batch:
        for name in ["base_version", "input_title", "input_description"]:
            batch.drop_column(name)
    with op.batch_alter_table("jobs") as batch:
        for name in ["score_weights", "approved_version", "approved_at"]:
            batch.drop_column(name)
