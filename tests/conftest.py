"""Shared pytest fixtures."""

import pytest

from ebs_llm.db import init_db
from ebs_llm.queue import init_queue


@pytest.fixture
def tmp_db(tmp_path):
    """Initialised temporary SQLite DB + queue. Returns the db_path string."""
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    init_queue(db_path)
    return db_path
