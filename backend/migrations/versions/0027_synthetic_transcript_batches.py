from alembic import op
import sqlalchemy as sa

revision = "0027_synthetic_transcripts"
down_revision = "0026_office_review_batches"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("synthetic_transcript_batches",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False), sa.Column("status", sa.String(20), nullable=False))
    op.create_index("ix_synthetic_transcript_batches_job_id", "synthetic_transcript_batches", ["job_id"])
    op.create_table("synthetic_transcript_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("synthetic_transcript_batches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cv_id", sa.Uuid(), sa.ForeignKey("application_cvs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("round_number", sa.Integer(), nullable=False), sa.Column("scenario", sa.JSON(), nullable=False),
        sa.Column("source", sa.JSON(), nullable=False), sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False), sa.Column("stage", sa.String(20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("interview_id", sa.Uuid(), sa.ForeignKey("interviews.id", ondelete="SET NULL"), nullable=True),
        sa.Column("error_message", sa.String(300), nullable=True), sa.UniqueConstraint("batch_id", "cv_id", "round_number"))
    op.create_index("ix_synthetic_transcript_items_batch_id", "synthetic_transcript_items", ["batch_id"])
    op.create_index("ix_synthetic_transcript_items_cv_id", "synthetic_transcript_items", ["cv_id"])


def downgrade():
    op.drop_table("synthetic_transcript_items")
    op.drop_table("synthetic_transcript_batches")
