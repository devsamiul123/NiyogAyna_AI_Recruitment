from alembic import op
import sqlalchemy as sa

revision = "0011_jd_manual_history"
down_revision = "0010_jd_request_history"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("job_manual_updates",
                    sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("version", sa.Integer(), nullable=False),
                    sa.Column("base_version", sa.Integer(), nullable=False),
                    sa.Column("message", sa.String(40), nullable=False),
                    sa.Column("id", sa.Uuid(), primary_key=True),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
                    sa.UniqueConstraint("job_id", "version"))
    op.create_index("ix_job_manual_updates_job_id", "job_manual_updates", ["job_id"])
    op.execute("INSERT INTO job_manual_updates (id, job_id, version, base_version, message, created_at) SELECT id, job_id, version, COALESCE(base_version, 0), 'Manual update', created_at FROM job_versions WHERE kind = 'edit'")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM job_manual_updates WHERE NOT EXISTS (SELECT 1 FROM job_versions WHERE job_versions.id = job_manual_updates.id AND job_versions.kind = 'edit')")):
        raise RuntimeError("Cannot downgrade while new manual update history exists; preserve these entries")
    op.drop_index("ix_job_manual_updates_job_id", table_name="job_manual_updates")
    op.drop_table("job_manual_updates")
