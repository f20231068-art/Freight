from fastapi import FastAPI
from sqlalchemy import text

from app.db import make_engine
from app.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="Invoice-to-Decision")
    engine = make_engine(settings.database_url)
    app.state.engine = engine

    @app.get("/api/health")
    def health():
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok", "external_calls": settings.external_calls}

    return app
