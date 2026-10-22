"""Application FastAPI DevSupport AI."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from app.api.routes import router
from app.core.config import Settings, get_settings
from app.core.database import create_database, initialize_database
from app.services.rag_pipeline import RagPipeline

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, pipeline: RagPipeline | None = None) -> FastAPI:
    config = settings or get_settings()
    rag_pipeline = pipeline or RagPipeline(config)
    engine, session_factory = create_database(config.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        upload_dir = Path(config.upload_dir)
        upload_dir.mkdir(parents=True, exist_ok=True)
        initialize_database(engine)
        for document_path in sorted(upload_dir.iterdir()):
            is_supported = document_path.suffix.lower().lstrip(".") in config.allowed_extension_set
            if document_path.is_file() and is_supported:
                try:
                    rag_pipeline.ingest(document_path)
                except Exception as exc:
                    # Un document invalide ne doit pas empêcher le démarrage de l'API.
                    logger.warning("Document %s ignoré au démarrage : %s", document_path.name, exc)
                    continue
        yield
        engine.dispose()

    application = FastAPI(title="DevSupport AI", version="0.1.0", lifespan=lifespan)
    application.state.settings = config
    application.state.pipeline = rag_pipeline
    application.state.session_factory = session_factory
    application.include_router(router, prefix="/api/v1")
    return application


app = create_app()
