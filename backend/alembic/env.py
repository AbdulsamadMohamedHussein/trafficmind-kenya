from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app import models  # noqa: F401  # registers all tables on Base.metadata
from app.core.config import settings
from app.database import Base

config = context.config
config.set_main_option("sqlalchemy.url", settings.database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

MANAGED_TABLES = set(Base.metadata.tables)


def include_object(object_: object, name: str, type_: str, reflected: bool, compare_to: object) -> bool:
    """Ignore PostGIS extension objects (spatial_ref_sys, tiger, topology) during autogenerate."""
    if type_ == "table":
        return getattr(object_, "schema", None) in (None, "public") and name in MANAGED_TABLES
    if type_ in {"index", "unique_constraint", "foreign_key_constraint", "check_constraint"}:
        table = getattr(object_, "table", None)
        return (
            table is not None
            and getattr(table, "schema", None) in (None, "public")
            and table.name in MANAGED_TABLES
        )
    return True


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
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
            include_object=include_object,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
