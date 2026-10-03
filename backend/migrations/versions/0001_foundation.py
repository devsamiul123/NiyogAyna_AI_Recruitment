from alembic import op
import sqlalchemy as sa

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def record_columns():
    return [sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())]


def upgrade():
    op.create_table("jobs", *record_columns(), sa.Column("title", sa.String(200), nullable=False), sa.Column("description", sa.Text(), nullable=False))
    op.create_table(
        "candidates", *record_columns(),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.UniqueConstraint("id", "job_id", name="uq_candidates_id_job_id"),
    )
    op.create_index("ix_candidates_job_id", "candidates", ["job_id"])
    op.create_table(
        "interviews", *record_columns(),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id", "job_id"], ["candidates.id", "candidates.job_id"], name="fk_interviews_candidate_job"),
    )
    op.create_index("ix_interviews_job_id", "interviews", ["job_id"])
    op.create_index("ix_interviews_candidate_id_job_id", "interviews", ["candidate_id", "job_id"])


def downgrade():
    op.drop_table("interviews")
    op.drop_table("candidates")
    op.drop_table("jobs")
