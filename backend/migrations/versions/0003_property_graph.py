"""property graph tables

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('graph_nodes',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('node_type', sa.String(length=16), nullable=False),
    sa.Column('slice_id', sa.String(length=32), nullable=False),
    sa.Column('props', sa.JSON(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('graph_edges',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('source', sa.String(length=32), nullable=False),
    sa.Column('target', sa.String(length=32), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('directed', sa.Boolean(), nullable=False),
    sa.Column('props', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['source'], ['graph_nodes.id'], ),
    sa.ForeignKeyConstraint(['target'], ['graph_nodes.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_graph_edges_source'), 'graph_edges', ['source'], unique=False)
    op.create_index(op.f('ix_graph_edges_target'), 'graph_edges', ['target'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_graph_edges_target'), table_name='graph_edges')
    op.drop_index(op.f('ix_graph_edges_source'), table_name='graph_edges')
    op.drop_table('graph_edges')
    op.drop_table('graph_nodes')
