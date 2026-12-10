"""Feedback repositories with PostgreSQL persistence and a safe memory fallback."""

from datetime import datetime, timezone
from threading import RLock
from uuid import UUID, uuid4

from sqlalchemy import DateTime, String, Text, create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.config import Settings, get_settings
from app.schemas import FeedbackCreate, FeedbackRecord, FeedbackStatus


class StorageUnavailable(RuntimeError):
    """Raised when configured persistent storage cannot fulfill an operation."""


class Base(DeclarativeBase):
    """SQLAlchemy declarative base."""


class FeedbackRow(Base):
    """PostgreSQL feedback table."""

    __tablename__ = "feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    feedback_type: Mapped[str] = mapped_column(String(32), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    page_or_context: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)


def _record_from_row(row: FeedbackRow) -> FeedbackRecord:
    """Convert a database row to a validated API record."""
    return FeedbackRecord(
        id=UUID(row.id),
        name=row.name,
        email=row.email,
        feedback_type=row.feedback_type,
        message=row.message,
        page_or_context=row.page_or_context,
        created_at=row.created_at,
        status=row.status,
    )


class MemoryFeedbackRepository:
    """Thread-safe in-process fallback for local development and tests."""

    backend = "memory"

    def __init__(self) -> None:
        self._items: dict[UUID, FeedbackRecord] = {}
        self._lock = RLock()

    def create(self, submission: FeedbackCreate) -> FeedbackRecord:
        """Store a new feedback item in memory."""
        record = FeedbackRecord(
            id=uuid4(),
            **submission.model_dump(),
            created_at=datetime.now(timezone.utc),
            status="new",
        )
        with self._lock:
            self._items[record.id] = record
        return record

    def list(self) -> list[FeedbackRecord]:
        """Return feedback newest-first."""
        with self._lock:
            return sorted(self._items.values(), key=lambda item: item.created_at, reverse=True)

    def update_status(self, feedback_id: UUID, status: FeedbackStatus) -> FeedbackRecord | None:
        """Update a record status or return None if it does not exist."""
        with self._lock:
            record = self._items.get(feedback_id)
            if record is None:
                return None
            updated = record.model_copy(update={"status": status})
            self._items[feedback_id] = updated
            return updated

    def check(self) -> bool:
        """Memory storage is always available."""
        return True


class PostgresFeedbackRepository:
    """SQLAlchemy-backed repository for Render PostgreSQL deployments."""

    backend = "postgresql"

    def __init__(self, database_url: str) -> None:
        normalized_url = database_url
        if normalized_url.startswith("postgres://"):
            normalized_url = normalized_url.replace("postgres://", "postgresql+psycopg://", 1)
        elif normalized_url.startswith("postgresql://"):
            normalized_url = normalized_url.replace("postgresql://", "postgresql+psycopg://", 1)
        self._engine = create_engine(normalized_url, pool_pre_ping=True)
        self._health_engine = create_engine(
            normalized_url,
            connect_args={
                "connect_timeout": 2,
                "options": "-c statement_timeout=2000",
            },
        )
        self._sessions = sessionmaker(bind=self._engine, expire_on_commit=False)

    def _ensure_schema(self) -> None:
        """Create the feedback table idempotently when the service first uses storage."""
        Base.metadata.create_all(self._engine)

    @staticmethod
    def _raise_storage_error(exc: SQLAlchemyError) -> None:
        raise StorageUnavailable("PostgreSQL storage is unavailable.") from exc

    def create(self, submission: FeedbackCreate) -> FeedbackRecord:
        """Persist a feedback submission."""
        try:
            self._ensure_schema()
            row = FeedbackRow(
                id=str(uuid4()),
                **submission.model_dump(),
                created_at=datetime.now(timezone.utc),
                status="new",
            )
            with self._sessions.begin() as session:
                session.add(row)
            return _record_from_row(row)
        except SQLAlchemyError as exc:
            self._raise_storage_error(exc)

    def list(self) -> list[FeedbackRecord]:
        """Fetch all feedback items newest-first."""
        try:
            self._ensure_schema()
            with self._sessions() as session:
                rows = session.scalars(
                    select(FeedbackRow).order_by(FeedbackRow.created_at.desc())
                ).all()
            return [_record_from_row(row) for row in rows]
        except SQLAlchemyError as exc:
            self._raise_storage_error(exc)

    def update_status(self, feedback_id: UUID, status: FeedbackStatus) -> FeedbackRecord | None:
        """Persist a feedback status update."""
        try:
            self._ensure_schema()
            with self._sessions.begin() as session:
                row = session.get(FeedbackRow, str(feedback_id))
                if row is None:
                    return None
                row.status = status
                session.flush()
                return _record_from_row(row)
        except SQLAlchemyError as exc:
            self._raise_storage_error(exc)

    def check(self) -> bool:
        """Return whether the configured PostgreSQL connection is responsive."""
        try:
            with self._health_engine.connect() as connection:
                connection.exec_driver_sql("SELECT 1")
            return True
        except SQLAlchemyError:
            return False


def create_feedback_repository(settings: Settings | None = None):
    """Choose PostgreSQL when configured; otherwise use an in-memory repository."""
    settings = settings or get_settings()
    if settings.database_url:
        return PostgresFeedbackRepository(settings.database_url)
    return MemoryFeedbackRepository()
