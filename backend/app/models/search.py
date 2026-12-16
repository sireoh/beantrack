"""Temporary provider search results scoped to one authenticated login session."""

from sqlalchemy import CheckConstraint, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.ids import new_id
from app.db.base import Base


class SessionSearchResult(Base):
    __tablename__ = "search_results"
    __table_args__ = (
        CheckConstraint("media_type IN ('tv', 'movie')", name="ck_search_results_media_type"),
        Index("ix_search_results_lookup", "session_id", "media_type", "imdb"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("sessions.session_id", ondelete="CASCADE"), nullable=False
    )
    media_type: Mapped[str] = mapped_column(String(5), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    imdb: Mapped[str | None] = mapped_column(String(16))
    tvmaze_id: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    year: Mapped[str | None] = mapped_column(String(32))
    image: Mapped[str | None] = mapped_column(String(512))
    score: Mapped[float | None] = mapped_column(Float)
