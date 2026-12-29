"""Optional manual publication of salon weeks; existing salons remain automatic."""
from alembic import op
import sqlalchemy as sa
revision = 'rsvx_schedule_publish_01'
down_revision = 'rsvx_schedule_multi_01'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('salons', sa.Column('manual_schedule_publication', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table('schedule_publications',
        sa.Column('salon_id', sa.Uuid(), nullable=False),
        sa.Column('week_start', sa.Date(), nullable=False),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('salon_id','week_start', name=op.f('pk_schedule_publications')),
        sa.ForeignKeyConstraint(['salon_id'],['salons.id'], ondelete='CASCADE', name=op.f('fk_schedule_publications_salon_id_salons')),
        sa.CheckConstraint('EXTRACT(ISODOW FROM week_start) = 1', name=op.f('ck_schedule_publications_monday_start')))

def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM salons WHERE manual_schedule_publication) OR EXISTS (SELECT 1 FROM schedule_publications) THEN RAISE EXCEPTION 'Disable manual publication and review published weeks before downgrade'; END IF; END $$""")
    op.drop_table('schedule_publications')
    op.drop_column('salons','manual_schedule_publication')
