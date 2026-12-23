"""merge: 手环同步凭据表 + 今日体检表（融合双头收拢）

融合 feat/merge-local 与 origin/main(bba9010) 后：
- a3f8c1d9e742（本地：device_sync 凭据/运行记录）
- b3f7c2d91e05（远端：health_checkups 体检报告）
两者都挂在同一父节点 52132e8f1a18 上，形成 Alembic 双头，
`alembic upgrade head` 会拒绝执行。这里补一个空操作的 merge 迁移，
把两条分支收成单一 head，不改动任何表结构。

Revision ID: c9e4a1b7d230
Revises: a3f8c1d9e742, b3f7c2d91e05
Create Date: 2026-12-09 18:10:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c9e4a1b7d230'
down_revision: Union[str, Sequence[str], None] = ('a3f8c1d9e742', 'b3f7c2d91e05')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
