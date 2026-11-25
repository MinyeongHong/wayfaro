"""Independent request-frequency events and conservatively charged LLM attempts."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "call_limits"
down_revision = "cv_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("request_rate_events",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("subject_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_request_rate_events_subject_hash", "request_rate_events", ["subject_hash"])
    op.create_index("ix_request_rate_events_created_at", "request_rate_events", ["created_at"])
    op.create_table("llm_call_reservations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("operation", sa.String(40), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("reserved_output_tokens", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(20), nullable=False, server_default="reserved"),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("reserved_output_tokens > 0", name="ck_llm_reserved_tokens_positive"),
        sa.CheckConstraint("state IN ('reserved', 'responded', 'unknown')", name="ck_llm_reservation_state"))
    op.create_index("ix_llm_call_reservations_created_at", "llm_call_reservations", ["created_at"])


def downgrade():
    op.drop_table("llm_call_reservations")
    op.drop_table("request_rate_events")
