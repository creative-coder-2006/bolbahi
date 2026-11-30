import pytest

from bolbahi import db
from bolbahi.dialog import Dialog, Utterance


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    yield c
    c.close()


@pytest.fixture
def dlg(conn):
    return Dialog(conn)


@pytest.fixture
def say(dlg):
    """say("text") -> Turn; say("text", confidence=0.6) for a noisy room."""
    def _say(text, **kw):
        return dlg.handle(Utterance(text=text, **kw))
    return _say


@pytest.fixture
def members(conn):
    return db.members(conn)
