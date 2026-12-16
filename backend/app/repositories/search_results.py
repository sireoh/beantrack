from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import SessionSearchResult
from app.schemas.search import MediaType, SearchResult


def replace_for_session(
    db: Session,
    *,
    session_id: str,
    media_type: MediaType,
    results: list[SearchResult],
) -> None:
    db.execute(
        delete(SessionSearchResult).where(
            SessionSearchResult.session_id == session_id,
            SessionSearchResult.media_type == media_type.value,
        )
    )
    db.add_all(
        [
            SessionSearchResult(
                session_id=session_id,
                media_type=media_type.value,
                position=position,
                imdb=result.imdb,
                tvmaze_id=result.tvmaze_id,
                title=result.title,
                year=result.year,
                image=result.image,
                score=result.score,
            )
            for position, result in enumerate(results)
        ]
    )
    db.commit()


def get_for_add(
    db: Session, *, session_id: str, media_type: MediaType, imdb: str
) -> SessionSearchResult | None:
    return db.scalars(
        select(SessionSearchResult)
        .where(
            SessionSearchResult.session_id == session_id,
            SessionSearchResult.media_type == media_type.value,
            SessionSearchResult.imdb == imdb,
        )
        .order_by(SessionSearchResult.position, SessionSearchResult.id)
        .limit(1)
    ).first()
