from alembic import op
import sqlalchemy as sa

revision = "0020_audio_provider"
down_revision = "0019_interview_identity"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("interview_audio_chunks") as batch:
        batch.add_column(sa.Column("transcription_provider", sa.String(10), nullable=False, server_default="local"))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM interview_audio_chunks WHERE transcription_provider <> 'local' AND audio IS NOT NULL")):
        raise RuntimeError("Cannot discard the provider choice for unprocessed cloud audio")
    with op.batch_alter_table("interview_audio_chunks") as batch:
        batch.drop_column("transcription_provider")
