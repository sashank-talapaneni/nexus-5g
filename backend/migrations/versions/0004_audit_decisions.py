"""audit decisions table

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('audit_decisions',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('timestamp', sa.DateTime(), nullable=False),
    sa.Column('incident_id', sa.String(length=16), nullable=False),
    sa.Column('fault_type', sa.String(length=32), nullable=True),
    sa.Column('node_id', sa.String(length=32), nullable=False),
    sa.Column('action', sa.String(length=32), nullable=False),
    sa.Column('decision', sa.String(length=16), nullable=False),
    sa.Column('document', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['incident_id'], ['incidents.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_audit_decisions_timestamp'), 'audit_decisions', ['timestamp'], unique=False)
    op.create_index(op.f('ix_audit_decisions_incident_id'), 'audit_decisions', ['incident_id'], unique=False)
    op.create_index(op.f('ix_audit_decisions_decision'), 'audit_decisions', ['decision'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_audit_decisions_decision'), table_name='audit_decisions')
    op.drop_index(op.f('ix_audit_decisions_incident_id'), table_name='audit_decisions')
    op.drop_index(op.f('ix_audit_decisions_timestamp'), table_name='audit_decisions')
    op.drop_table('audit_decisions')
