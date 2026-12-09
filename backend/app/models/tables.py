"""SQLite schema (Backend Schema §3, minus the MVP cuts listed in the build plan).

SQLite is canonical; Qdrant is derived from `chunks` and can be rebuilt from these rows.
"""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def new_id() -> str:
    return str(uuid4())


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


MEETING_STATUSES = ("indexing", "ready", "failed", "deleting")
SOURCE_TYPES = ("uploaded", "recorded", "audio_upload", "demo")
INSIGHT_STATUSES = ("pending", "generating", "ready", "partial", "failed")
MESSAGE_STATUSES = ("ready", "redacted")
ANSWER_STATUSES = ("answered", "partial", "insufficient_evidence")


class Base(DeclarativeBase):
    pass


class Meeting(Base):
    __tablename__ = "meetings"
    __table_args__ = (
        CheckConstraint(_in("status", MEETING_STATUSES), name="ck_meetings_status"),
        CheckConstraint(_in("source_type", SOURCE_TYPES), name="ck_meetings_source_type"),
        Index("ix_meetings_created", "created_at", "id"),
        Index("ix_meetings_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(200))
    meeting_date: Mapped[str | None] = mapped_column(String(10))
    source_type: Mapped[str] = mapped_column(String(20))
    source_filename: Mapped[str | None] = mapped_column(String(255))
    demo_key: Mapped[str | None] = mapped_column(String(50), unique=True)
    raw_transcript: Mapped[str] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    error_code: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[str] = mapped_column(String(32), default=utc_now)
    updated_at: Mapped[str] = mapped_column(String(32), default=utc_now, onupdate=utc_now)


class TranscriptTurn(Base):
    __tablename__ = "transcript_turns"
    __table_args__ = (
        UniqueConstraint("meeting_id", "ordinal", name="uq_turns_meeting_ordinal"),
        Index("ix_turns_meeting_start", "meeting_id", "start_ms"),
        CheckConstraint("start_ms >= 0", name="ck_turns_start"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"))
    ordinal: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(120))
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (UniqueConstraint("meeting_id", "ordinal", name="uq_chunks_meeting_ordinal"),)

    # uuid5(meeting_id, ordinal) when written by the indexer; equals the Qdrant point ID.
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"))
    ordinal: Mapped[int] = mapped_column(Integer)
    index_text: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer)
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int | None] = mapped_column(Integer)


class ChunkTurnSpan(Base):
    __tablename__ = "chunk_turn_spans"
    __table_args__ = (
        CheckConstraint("char_start >= 0 AND char_end > char_start", name="ck_spans_range"),
        Index("ix_spans_turn", "turn_id"),
    )

    chunk_id: Mapped[str] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True
    )
    ordinal: Mapped[int] = mapped_column(Integer, primary_key=True)
    turn_id: Mapped[str] = mapped_column(ForeignKey("transcript_turns.id", ondelete="CASCADE"))
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)


class MeetingInsight(Base):
    __tablename__ = "meeting_insights"
    __table_args__ = (CheckConstraint(_in("status", INSIGHT_STATUSES), name="ck_insights_status"),)

    meeting_id: Mapped[str] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(String(20), default="pending")
    content_json: Mapped[str | None] = mapped_column(Text)
    model_id: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(50))
    generated_at: Mapped[str | None] = mapped_column(String(32))
    error_code: Mapped[str | None] = mapped_column(String(50))
    updated_at: Mapped[str] = mapped_column(String(32), default=utc_now, onupdate=utc_now)


class ChatSession(Base):
    __tablename__ = "chat_sessions"
    __table_args__ = (
        CheckConstraint(_in("scope_type", ("all", "selected")), name="ck_sessions_scope"),
        Index("ix_sessions_updated", "updated_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(200), default="New conversation")
    scope_type: Mapped[str] = mapped_column(String(10))
    meeting_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[str] = mapped_column(String(32), default=utc_now)
    updated_at: Mapped[str] = mapped_column(String(32), default=utc_now, onupdate=utc_now)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        UniqueConstraint("session_id", "ordinal", name="uq_messages_session_ordinal"),
        UniqueConstraint("session_id", "client_message_id", name="uq_messages_client_id"),
        CheckConstraint(_in("role", ("user", "assistant")), name="ck_messages_role"),
        CheckConstraint(_in("status", MESSAGE_STATUSES), name="ck_messages_status"),
        CheckConstraint(
            f"answer_status IS NULL OR {_in('answer_status', ANSWER_STATUSES)}",
            name="ck_messages_answer_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"))
    ordinal: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="ready")
    client_message_id: Mapped[str | None] = mapped_column(String(36))
    reply_to_id: Mapped[str | None] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="CASCADE"), unique=True
    )
    answer_status: Mapped[str | None] = mapped_column(String(30))
    model_id: Mapped[str | None] = mapped_column(String(100))
    diagnostics_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(32), default=utc_now)
    updated_at: Mapped[str] = mapped_column(String(32), default=utc_now, onupdate=utc_now)


class MessageCitation(Base):
    __tablename__ = "message_citations"
    __table_args__ = (
        CheckConstraint("char_start >= 0 AND char_end > char_start", name="ck_citations_range"),
        Index("ix_citations_turn", "turn_id"),
    )

    message_id: Mapped[str] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="CASCADE"), primary_key=True
    )
    citation_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    turn_id: Mapped[str] = mapped_column(ForeignKey("transcript_turns.id", ondelete="CASCADE"))
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
