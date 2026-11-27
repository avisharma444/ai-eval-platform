import pytest

from app.persistence import models  # noqa: F401  (registers tables on Base.metadata)
from app.persistence.database import Base, make_engine, make_session_factory


@pytest.fixture
def session():
    """A fresh in-memory SQLite database per test, with the immutability guard active."""
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    with factory() as db:
        yield db
    engine.dispose()
