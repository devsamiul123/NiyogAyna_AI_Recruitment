"""Link newly scheduled invitations to their interview sessions."""
from alembic import op
import sqlalchemy as sa

revision = "0023_invitation_sessions"
down_revision = "0022_dummy_interviews"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("interview_invitations") as batch:
        batch.add_column(sa.Column("interview_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key("fk_invitation_interview", "interviews", ["interview_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_interview_invitations_interview_id", ["interview_id"])


def downgrade():
    with op.batch_alter_table("interview_invitations") as batch:
        batch.drop_index("ix_interview_invitations_interview_id")
        batch.drop_constraint("fk_invitation_interview", type_="foreignkey")
        batch.drop_column("interview_id")
