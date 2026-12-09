import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.db import make_engine, run_migrations
from app.models.tables import (
    Chunk,
    ChunkTurnSpan,
    Meeting,
    MeetingInsight,
    TranscriptTurn,
)

TABLES = {
    "meetings",
    "transcript_turns",
    "chunks",
    "chunk_turn_spans",
    "meeting_insights",
    "chat_sessions",
    "chat_messages",
    "message_citations",
}


@pytest.fixture
def db_url(tmp_path):
    url = f"sqlite:///{(tmp_path / 't.db').as_posix()}"
    run_migrations(url)
    return url


def test_migration_creates_tables(db_url):
    names = set(inspect(make_engine(db_url)).get_table_names())
    assert names >= TABLES


def _meeting(**kw) -> Meeting:
    return Meeting(title="Sprint", source_type="uploaded", raw_transcript="x", status="ready", **kw)


def test_deleting_meeting_cascades(db_url):
    session = sessionmaker(make_engine(db_url))()
    meeting = _meeting()
    session.add(meeting)
    session.flush()
    turn = TranscriptTurn(meeting_id=meeting.id, ordinal=0, speaker="A", start_ms=0, text="hi")
    chunk = Chunk(meeting_id=meeting.id, ordinal=0, index_text="A: hi", token_count=3, start_ms=0)
    session.add_all([turn, chunk, MeetingInsight(meeting_id=meeting.id, status="pending")])
    session.flush()
    session.add(
        ChunkTurnSpan(chunk_id=chunk.id, ordinal=0, turn_id=turn.id, char_start=0, char_end=2)
    )
    session.commit()

    session.delete(meeting)
    session.commit()
    for model in (TranscriptTurn, Chunk, ChunkTurnSpan, MeetingInsight):
        assert session.scalar(select(func.count()).select_from(model)) == 0


def test_status_check_constraint(db_url):
    session = sessionmaker(make_engine(db_url))()
    session.add(Meeting(title="x", source_type="uploaded", raw_transcript="x", status="bogus"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_foreign_keys_enforced(db_url):
    session = sessionmaker(make_engine(db_url))()
    session.add(TranscriptTurn(meeting_id="missing", ordinal=0, speaker="A", start_ms=0, text="x"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_db_errors_never_carry_bound_parameters(tmp_path):  # review finding 1: no PII in logs
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    from app.core.db import make_engine

    engine = make_engine(f"sqlite:///{tmp_path / 'p.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE t (id TEXT PRIMARY KEY)"))
        conn.execute(text("INSERT INTO t VALUES (:v)"), {"v": "SECRET-QUESTION"})
    with pytest.raises(IntegrityError) as exc, engine.begin() as conn:
        conn.execute(text("INSERT INTO t VALUES (:v)"), {"v": "SECRET-QUESTION"})
    assert "SECRET-QUESTION" not in str(exc.value)
    engine.dispose()
