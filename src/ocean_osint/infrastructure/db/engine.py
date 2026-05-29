from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine, RowMapping

from ocean_osint.settings import AppSettings, get_settings


def build_engine(settings: AppSettings | None = None) -> Engine:
    settings = settings or get_settings()
    return create_engine(
        settings.sqlalchemy_url,
        future=True,
        pool_pre_ping=True,
        pool_recycle=1800,
    )


@contextmanager
def connect(engine: Engine | None = None, settings: AppSettings | None = None) -> Iterator[Connection]:
    engine = engine or build_engine(settings=settings)
    with engine.begin() as connection:
        yield connection


def apply_schema(engine: Engine | None = None, settings: AppSettings | None = None) -> None:
    settings = settings or get_settings()
    engine = engine or build_engine(settings=settings)
    schema_sql = settings.schema_path.read_text(encoding="utf-8")
    statements = [statement.strip() for statement in schema_sql.split(";\n") if statement.strip()]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))


def query_rows(sql: str, *, engine: Engine | None = None, settings: AppSettings | None = None) -> list[RowMapping]:
    engine = engine or build_engine(settings=settings)
    with engine.begin() as connection:
        result = connection.execute(text(sql))
        return list(result.mappings())


def schema_path(settings: AppSettings | None = None) -> Path:
    settings = settings or get_settings()
    return settings.schema_path
