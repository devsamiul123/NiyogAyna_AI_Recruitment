"""Allow separate invitations per interview and cascade session-owned mail."""
from alembic import op
import sqlalchemy as sa

revision = "0024_repeat_interview_sessions"
down_revision = "0023_invitation_sessions"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("interview_invitations") as batch:
        batch.drop_constraint("uq_interview_invitations_cv_id", type_="unique")
        batch.drop_constraint("fk_invitation_interview", type_="foreignkey")
        batch.create_unique_constraint("uq_interview_invitations_interview_id", ["interview_id"])
        batch.create_foreign_key("fk_invitation_interview", "interviews", ["interview_id"], ["id"], ondelete="CASCADE")


def downgrade():
    repeated = op.get_bind().scalar(sa.text("SELECT 1 FROM interview_invitations GROUP BY cv_id, job_version HAVING COUNT(*) > 1 LIMIT 1"))
    if repeated:
        raise RuntimeError("Cannot downgrade while repeat-round invitations exist; no data was removed")
    with op.batch_alter_table("interview_invitations") as batch:
        batch.drop_constraint("uq_interview_invitations_interview_id", type_="unique")
        batch.drop_constraint("fk_invitation_interview", type_="foreignkey")
        batch.create_unique_constraint("uq_interview_invitations_cv_id", ["cv_id", "job_version"])
        batch.create_foreign_key("fk_invitation_interview", "interviews", ["interview_id"], ["id"], ondelete="SET NULL")
