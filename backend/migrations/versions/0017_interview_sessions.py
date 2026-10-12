from alembic import op
import sqlalchemy as sa

revision = "0017_interview_sessions"
down_revision = "0016_interview_invitations"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("interviews") as batch:
        batch.add_column(sa.Column("candidate_user_id", sa.Uuid()))
        batch.add_column(sa.Column("cv_id", sa.Uuid()))
        batch.add_column(sa.Column("status", sa.String(20), nullable=False, server_default="scheduled"))
        for name in ["started_at", "ended_at", "interviewer_joined_at", "candidate_joined_at"]:
            batch.add_column(sa.Column(name, sa.DateTime(timezone=True)))
        batch.create_foreign_key("fk_interviews_candidate_user_id_users", "users", ["candidate_user_id"], ["id"], ondelete="SET NULL")
        batch.create_foreign_key("fk_interviews_cv_id_application_cvs", "application_cvs", ["cv_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_interviews_candidate_user_id", ["candidate_user_id"])
    op.execute(sa.text("UPDATE interviews SET candidate_user_id = (SELECT user_id FROM candidates WHERE candidates.id = interviews.candidate_id)"))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM interviews WHERE started_at IS NOT NULL OR interviewer_joined_at IS NOT NULL OR candidate_joined_at IS NOT NULL")):
        raise RuntimeError("Cannot downgrade while interview participation data exists")
    with op.batch_alter_table("interviews") as batch:
        batch.drop_index("ix_interviews_candidate_user_id")
        batch.drop_constraint("fk_interviews_candidate_user_id_users", type_="foreignkey")
        batch.drop_constraint("fk_interviews_cv_id_application_cvs", type_="foreignkey")
        for name in ["candidate_user_id", "cv_id", "status", "started_at", "ended_at", "interviewer_joined_at", "candidate_joined_at"]:
            batch.drop_column(name)
