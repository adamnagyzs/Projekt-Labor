import os
from logging.config import fileConfig

import leltariv_infrastructure.db.models  # noqa: F401
from alembic import context
from dotenv import load_dotenv
from leltariv_infrastructure.db.base import Base
from sqlalchemy import engine_from_config, pool

load_dotenv()

config = context.config

# A futó szerverből hívva ne írja felül a szerver naplózási beállításait.
if config.config_file_name is not None and "database_url" not in config.attributes:
    fileConfig(config.config_file_name)

# A pillanatkép-adatbázis sémáját a szerver programból hozza naprakészre (lásd
# leltariv_infrastructure.db.snapshot_db), és a címét így adja át; egyébként a .env-ből jön.
database_url = config.attributes.get("database_url") or os.environ["DATABASE_URL"]
# A configparser a %-ot behelyettesítésnek venné (a host-listában %3A áll), ezért duplázzuk.
config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Futtassa a migrációkat kapcsolat nélküli, SQL-generáló módban."""
    url = config.get_main_option("sqlalchemy.url")

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Futtassa a migrációkat élő adatbázis-kapcsolaton keresztül."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
