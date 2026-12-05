"""felhasznalo es modositasi naplo

A 11-12. alkalom sémája. A felhasználó e-mail-címet és Argon2-jelszóhasht kap, így a
belépés az adatbázisból megy, nem a .env egyetlen demófelhasználójával. Felhasználót nem
törlünk (a naplók hivatkozzák), csak letiltunk. Az eszköz adatmódosításai az asset_edit
naplóba kerülnek, amely a többi naplóhoz hasonlóan csak bővülhet.

Revision ID: d2a7c5e19f04
Revises: b4e8f2a91c37
Create Date: 2026-12-05 12:00:00

"""

# ruff: noqa: E501
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d2a7c5e19f04"
down_revision: str | Sequence[str] | None = "b4e8f2a91c37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: ugyanez a lista a leltariv_contracts.assets.EditField-ben
EDIT_FIELDS = "('name', 'quantity', 'serial_number', 'activated_on', 'gross_value')"


def upgrade() -> None:
    # --- felhasználó: e-mail és jelszóhash; törlés helyett letiltás -----------------------
    op.add_column("app_user", sa.Column("email", sa.Text(), nullable=True))
    op.add_column("app_user", sa.Column("password_hash", sa.Text(), nullable=True))
    op.create_index("uq_app_user_email", "app_user", [sa.text("lower(email)")], unique=True)
    op.execute("""
        CREATE TRIGGER app_user_no_delete BEFORE DELETE ON app_user
          FOR EACH ROW EXECUTE FUNCTION history_is_permanent();
    """)

    # --- az eszköz adatmódosításainak naplója, csak hozzáírható ---------------------------
    op.create_table(
        "asset_edit",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("asset_id", sa.Uuid(), sa.ForeignKey("asset.id"), nullable=False),
        sa.Column("field", sa.Text(), nullable=False),
        sa.Column("old_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=True),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("changed_by", sa.Uuid(), sa.ForeignKey("app_user.id"), nullable=True),
        sa.CheckConstraint(f"field IN {EDIT_FIELDS}", name="ck_asset_edit_field"),
        sa.CheckConstraint("old_value IS DISTINCT FROM new_value", name="ck_asset_edit_differs"),
    )
    op.create_index("ix_asset_edit_asset", "asset_edit", ["asset_id", "changed_at"])
    op.execute("""
        CREATE TRIGGER asset_edit_no_update_delete
          BEFORE UPDATE OR DELETE ON asset_edit
          FOR EACH ROW EXECUTE FUNCTION history_is_permanent();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS asset_edit_no_update_delete ON asset_edit")
    op.drop_index("ix_asset_edit_asset", table_name="asset_edit")
    op.drop_table("asset_edit")
    op.execute("DROP TRIGGER IF EXISTS app_user_no_delete ON app_user")
    op.drop_index("uq_app_user_email", table_name="app_user")
    op.drop_column("app_user", "password_hash")
    op.drop_column("app_user", "email")
