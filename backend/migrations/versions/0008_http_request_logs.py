"""Store raw HTTP request/response exchanges for local debugging."""

from alembic import op
import sqlalchemy as sa


revision = "0008_http_request_logs"
down_revision = "0007_macro_research_evidence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "http_request_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("endpoint", sa.String(length=255), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("request_type", sa.String(length=64), nullable=True),
        sa.Column("request_headers", sa.JSON(), nullable=False),
        sa.Column("request_body", sa.Text(), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column("response_headers", sa.JSON(), nullable=False),
        sa.Column("response_body", sa.Text(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
    )
    op.create_index("ix_http_request_logs_received_at", "http_request_logs", ["received_at"])
    op.create_index("ix_http_request_logs_endpoint", "http_request_logs", ["endpoint"])


def downgrade() -> None:
    op.drop_index("ix_http_request_logs_endpoint", table_name="http_request_logs")
    op.drop_index("ix_http_request_logs_received_at", table_name="http_request_logs")
    op.drop_table("http_request_logs")
