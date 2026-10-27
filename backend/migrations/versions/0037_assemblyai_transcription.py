"""Use AssemblyAI for new audio without relabelling historical consent or audio."""
from alembic import op
import sqlalchemy as sa

revision = "0037_assemblyai_transcription"
down_revision = "0036_unified_advisor_applicants"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("interview_audio_chunks") as batch:
        batch.alter_column("transcription_provider", existing_type=sa.String(10), server_default="assemblyai")


def downgrade():
    with op.batch_alter_table("interview_audio_chunks") as batch:
        batch.alter_column("transcription_provider", existing_type=sa.String(10), server_default="local")
