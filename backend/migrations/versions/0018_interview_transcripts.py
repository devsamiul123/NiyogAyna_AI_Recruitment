from alembic import op
import sqlalchemy as sa

revision = "0018_interview_transcripts"
down_revision = "0017_interview_sessions"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("interviews") as batch:
        batch.add_column(sa.Column("transcription_consent", sa.JSON(), nullable=False, server_default='{}'))
    op.create_table("interview_audio_chunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("interview_id", sa.Uuid(), sa.ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False),
        sa.Column("speaker", sa.String(20), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("offset_ms", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("audio", sa.LargeBinary()),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.String(300)),
        sa.Column("result", sa.JSON()),
        sa.UniqueConstraint("interview_id", "speaker", "client_id"))
    for name in ["interview_id", "status"]:
        op.create_index("ix_interview_audio_chunks_" + name, "interview_audio_chunks", [name])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM interview_audio_chunks")):
        raise RuntimeError("Cannot downgrade while interview transcripts exist")
    op.drop_table("interview_audio_chunks")
    with op.batch_alter_table("interviews") as batch:
        batch.drop_column("transcription_consent")
