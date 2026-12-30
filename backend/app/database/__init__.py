import os
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from ..services.storage import STORAGE_DIR, ensure_storage
from .portable import migrate_paths

ensure_storage()
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{STORAGE_DIR / 'karaoke.db'}")
_is_sqlite = DATABASE_URL.startswith("sqlite")
_is_memory_sqlite = _is_sqlite and (":memory:" in DATABASE_URL)
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30} if _is_sqlite else {},
    poolclass=NullPool if (_is_sqlite and not _is_memory_sqlite) else None,
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def initialize_database() -> None:
    Base.metadata.create_all(bind=engine)
    if engine.dialect.name != "sqlite":
        return
    with engine.begin() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
        connection.exec_driver_sql("PRAGMA busy_timeout=5000")
    additions = {
        "recordings": {
            "video_id": "VARCHAR(32)",
            "thumbnail_url": "TEXT",
            "download_allowed": "BOOLEAN DEFAULT 0",
            "normalized_path": "TEXT",
            "vocals_path": "TEXT",
            "instrumental_path": "TEXT",
            "sample_rate": "INTEGER",
            "channels": "INTEGER",
            "model_name": "VARCHAR(100)",
            "model_version": "VARCHAR(100)",
        },
        "processing_jobs": {
            "metrics": "JSON",
            "started_at": "DATETIME",
            "cancel_requested": "BOOLEAN DEFAULT 0",
            "kind": "VARCHAR(24) NOT NULL DEFAULT 'separation'",
            "asr_language": "VARCHAR(8)",
            "alignment_model": "VARCHAR(64)",
            "lyrics_engine": "VARCHAR(24)",
            "lyrics_attribution": "TEXT",
            "lyric_reference": "TEXT",
            "cloud_task_id": "VARCHAR(100)",
            "replace_lyrics": "BOOLEAN NOT NULL DEFAULT 0",
            "download_video": "BOOLEAN NOT NULL DEFAULT 0",
        },
    }
    with engine.begin() as connection:
        for table, columns in additions.items():
            existing = {row[1] for row in connection.exec_driver_sql(f"PRAGMA table_info({table})")}
            for name, declaration in columns.items():
                if name not in existing:
                    connection.exec_driver_sql(
                        f"ALTER TABLE {table} ADD COLUMN {name} {declaration}"
                    )

    migrate_paths(engine)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
