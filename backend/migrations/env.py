"""Use the application's database settings only for online migrations."""

from alembic import context

from backend.app.config import load_settings
from backend.app.database import build_engine
from backend.app.models import Base


def run_migrations() -> None:
    if context.is_offline_mode():
        context.configure(dialect_name="postgresql", literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = build_engine(load_settings())
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
