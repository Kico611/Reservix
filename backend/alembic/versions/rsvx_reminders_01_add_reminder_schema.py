"""Add opt-in salon reminder settings and one-per-appointment ledger."""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_reminders_01"
down_revision = '50fbea66ec69'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "salon_reminder_settings",
        sa.Column("salon_id", sa.Uuid(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("lead_minutes", sa.Integer(), server_default=sa.text("1440"), nullable=False),
        sa.CheckConstraint("lead_minutes BETWEEN 60 AND 10080", name=op.f("ck_salon_reminder_settings_lead_minutes")),
        sa.ForeignKeyConstraint(["salon_id"], ["salons.id"], name=op.f("fk_salon_reminder_settings_salon_id_salons"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("salon_id", name=op.f("pk_salon_reminder_settings")),
    )
    op.create_table(
        "appointment_reminders",
        sa.Column("appointment_id", sa.Uuid(), nullable=False),
        sa.Column("channel_id", sa.Uuid(), nullable=False),
        sa.Column("outbox_message_id", sa.BigInteger(), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("enqueued_at", sa.DateTime(timezone=True), server_default=sa.func.clock_timestamp(), nullable=False),
        sa.ForeignKeyConstraint(["appointment_id"], ["appointments.id"], name=op.f("fk_appointment_reminders_appointment_id_appointments"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["channel_id"], ["whatsapp_channels.id"], name=op.f("fk_appointment_reminders_channel_id_whatsapp_channels"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["outbox_message_id"], ["outbound_messages.id"], name=op.f("fk_appointment_reminders_outbox_message_id_outbound_messages"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("appointment_id", name=op.f("pk_appointment_reminders")),
        sa.UniqueConstraint("outbox_message_id", name=op.f("uq_appointment_reminders_outbox_message_id")),
    )


def downgrade():
    op.drop_table("appointment_reminders")
    op.drop_table("salon_reminder_settings")
