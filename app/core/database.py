"""Création de l'engine et des sessions SQLAlchemy."""

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.base import Base


def create_database(database_url: str) -> tuple[Engine, sessionmaker]:
    options = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    if database_url.startswith("sqlite") and ":memory:" in database_url:
        engine = create_engine(database_url, connect_args=options, poolclass=StaticPool)
    else:
        engine = create_engine(database_url, connect_args=options)
    return engine, sessionmaker(bind=engine, autoflush=False, autocommit=False)


def initialize_database(engine: Engine) -> None:
    # create_all couvre le démarrage local de la phase 3.
    # Alembic prendra le relais pour gérer l'évolution du schéma.
    from app.models.incident import Incident  # noqa: F401

    Base.metadata.create_all(bind=engine)
