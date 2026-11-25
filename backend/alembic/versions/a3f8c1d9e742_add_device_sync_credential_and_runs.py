"""add device sync credentials and runs

手机侧自动同步（C 方案）：加密凭据表 + 同步运行记录表。
与 devices / device_metrics 解耦，不影响 ZIP 导入与 band_inbox 兜底。

Revision ID: a3f8c1d9e742
Revises: 52132e8f1a18
Create Date: 2026-11-25 14:20:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a3f8c1d9e742'
down_revision: Union[str, Sequence[str], None] = '52132e8f1a18'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'device_sync_credentials',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('device_id', sa.Integer(), nullable=True),
        sa.Column('provider', sa.String(length=30), nullable=False,
                  server_default='apple_health'),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('token_mask', sa.String(length=40), nullable=False),
        sa.Column('secret_enc', sa.Text(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=True),
        sa.Column('renew_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('last_used_at', sa.DateTime(), nullable=True),
        sa.Column('enabled', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['device_id'], ['devices.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_device_sync_credentials_user_id',
                    'device_sync_credentials', ['user_id'], unique=False)
    op.create_index('ix_device_sync_credentials_device_id',
                    'device_sync_credentials', ['device_id'], unique=False)
    op.create_index('ix_device_sync_credentials_token_hash',
                    'device_sync_credentials', ['token_hash'], unique=True)

    op.create_table(
        'device_sync_runs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('device_id', sa.Integer(), nullable=True),
        sa.Column('credential_id', sa.Integer(), nullable=True),
        sa.Column('source', sa.String(length=30), nullable=False,
                  server_default='apple_health'),
        sa.Column('status', sa.String(length=16), nullable=False, server_default='success'),
        sa.Column('items', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('message', sa.Text(), nullable=True),
        sa.Column('duration_ms', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['credential_id'], ['device_sync_credentials.id']),
        sa.ForeignKeyConstraint(['device_id'], ['devices.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_sync_run_user_created', 'device_sync_runs',
                    ['user_id', 'created_at'], unique=False)
    op.create_index('ix_device_sync_runs_user_id', 'device_sync_runs',
                    ['user_id'], unique=False)
    op.create_index('ix_device_sync_runs_created_at', 'device_sync_runs',
                    ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_device_sync_runs_created_at', table_name='device_sync_runs')
    op.drop_index('ix_device_sync_runs_user_id', table_name='device_sync_runs')
    op.drop_index('ix_sync_run_user_created', table_name='device_sync_runs')
    op.drop_table('device_sync_runs')
    op.drop_index('ix_device_sync_credentials_token_hash',
                  table_name='device_sync_credentials')
    op.drop_index('ix_device_sync_credentials_device_id',
                  table_name='device_sync_credentials')
    op.drop_index('ix_device_sync_credentials_user_id',
                  table_name='device_sync_credentials')
    op.drop_table('device_sync_credentials')
