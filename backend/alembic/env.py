"""Alembic environment.

The URL comes from `run_migrations()` (sqlalchemy.url), `-x db_url=...` on the CLI, or Settings.
Logging is not reconfigured here: fileConfig would disable the app's loggers when migrations
run inside the application lifespan.
"""

from alembic import context

from app.core.db import make_engine
from app.core.settings import Settings
from app.models.tables import Base

config = context.config
target_metadata = Base.metadata


def _database_url() -> str:
    url = config.get_main_option("sqlalchemy.url")
    if url:
        return url
    x_args = context.get_x_argument(as_dictionary=True)
    url = x_args.get("db_url") or Settings().database_url
    assert url is not None  # Settings always derives one
    return url


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = make_engine(_database_url())
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, render_as_batch=True
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
