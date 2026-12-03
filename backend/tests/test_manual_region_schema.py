"""Existing review databases gain nullable region membership without losing rows."""
from sqlalchemy import create_engine, text

from backend.persistence import database


def test_manual_region_migration_is_additive_and_repeatable(monkeypatch):
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE projects (id INTEGER PRIMARY KEY, date_created DATETIME, date_modified DATETIME)"))
        connection.execute(text("CREATE TABLE lines (id INTEGER PRIMARY KEY, line_order INTEGER)"))
        connection.execute(text("INSERT INTO projects (id) VALUES (1)"))
        connection.execute(text("INSERT INTO lines (id, line_order) VALUES (17, 2)"))
    monkeypatch.setattr(database, "engine", engine)
    try:
        database.ensure_schema()
        database.ensure_schema()
        with engine.connect() as connection:
            assert connection.execute(text("SELECT id, line_order, text_region FROM lines")).one() == (17, 2, None)
            assert connection.execute(text("SELECT id FROM projects")).scalar_one() == 1
    finally:
        engine.dispose()
