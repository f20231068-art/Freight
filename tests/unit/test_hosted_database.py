"""A hosted database address: read as given, never shown (D-87)."""

from app.db import database
from app.scrub import scrub
from app.settings import Settings

# Made up for the test.
ADDRESS = "postgresql://owner:np_Secret%21pass@ep-x-pooler.example.neon.tech/neondb?sslmode=require"


def test_the_usual_forms_of_the_address_are_accepted():
    for given in (ADDRESS, f"{ADDRESS}\n", f"psql '{ADDRESS}'"):
        settings = Settings(_env_file=None, database_url=given)
        assert settings.database_url == ADDRESS
    assert database(ADDRESS).drivername == "postgresql+psycopg"
    assert database(ADDRESS).password == "np_Secret!pass"
    assert database("sqlite:///x.db").drivername == "sqlite"


def test_the_address_and_password_are_hidden_in_errors():
    Settings(_env_file=None, database_url=ADDRESS)
    for message in (
        f"could not connect to {ADDRESS}",
        "password np_Secret!pass was refused",
        "bad dsn postgresql+psycopg://other:abc123xyz@host/db",
    ):
        hidden = scrub(message)
        assert "np_Secret" not in hidden and "abc123xyz" not in hidden
