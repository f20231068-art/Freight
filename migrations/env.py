from alembic import context

from app.db import make_engine
from app.models import Base
from app.settings import get_settings
from app.types import DecimalText, Money, UTCDateTime

target_metadata = Base.metadata

# Migrations are written with plain SQLAlchemy types so they never depend on app code.
PLAIN_TYPES = {
    Money: "sa.BigInteger()",
    DecimalText: "sa.String(length=40)",
    UTCDateTime: "sa.DateTime()",
}


def render_item(type_, obj, autogen_context):
    if type_ == "type" and type(obj) in PLAIN_TYPES:
        return PLAIN_TYPES[type(obj)]
    return False


def run() -> None:
    url = context.config.get_main_option("sqlalchemy.url") or get_settings().database_url
    engine = make_engine(url)
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_item=render_item,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run()
