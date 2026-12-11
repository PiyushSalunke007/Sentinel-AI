from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


def _sqlite_connect_args(url: str) -> dict:
    if url.startswith("sqlite"):
        return {"check_same_thread": False}
    return {}


def sqlite_file_path(url: str) -> Path | None:
    if not url.startswith("sqlite"):
        return None
    if url in {"sqlite://", "sqlite:///:memory:"}:
        return None
    raw = url.removeprefix("sqlite:///")
    return Path(raw)


connect_args = _sqlite_connect_args(settings.database_url)
engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Declarative base for ORM models."""


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    db_path = sqlite_file_path(settings.database_url)
    if db_path is not None:
        db_path.parent.mkdir(parents=True, exist_ok=True)

    from app.models import camera as _camera  # noqa: F401
    from app.models import incident as _incident  # noqa: F401

    Base.metadata.create_all(bind=engine)
    from app.models.camera import CameraConfiguration

    with SessionLocal() as db:
        if db.get(CameraConfiguration, 1) is None:
            db.add(CameraConfiguration(id=1, stream_url=settings.camera_stream_url))
            db.commit()


def ping_database() -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
