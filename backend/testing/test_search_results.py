from datetime import timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import hash_session_token
from app.db.types import utcnow
from app.models import Movie, SessionSearchResult, UserSession
from app.services import session_cleanup
from testing.conftest import LoginAs


def test_snapshot_replacement_is_scoped_by_media_type(alice: TestClient) -> None:
    assert alice.get("/api/search", params={"type": "tv", "q": "breaking"}).status_code == 200
    assert alice.get("/api/search", params={"type": "movie", "q": "matrix"}).status_code == 200
    assert alice.get("/api/search", params={"type": "tv", "q": "wire"}).status_code == 200

    assert alice.post("/api/tvlist/add", json={"imdb": "tt0903747"}).status_code == 404
    assert alice.post("/api/tvlist/add", json={"imdb": "tt0306414"}).status_code == 201
    assert alice.post("/api/movielist/add", json={"imdb": "tt0133093"}).status_code == 201


def test_movie_add_does_not_match_a_tv_snapshot_row(
    alice: TestClient, db: Session, settings: Settings
) -> None:
    session_id = hash_session_token(alice.cookies[settings.session_cookie_name])
    db.execute(
        delete(SessionSearchResult).where(
            SessionSearchResult.session_id == session_id,
            SessionSearchResult.media_type == "movie",
        )
    )
    db.add(
        SessionSearchResult(
            session_id=session_id,
            media_type="tv",
            position=0,
            imdb="tt0133093",
            tvmaze_id=123,
            title="Wrong media type",
        )
    )
    db.commit()

    response = alice.post("/api/movielist/add", json={"imdb": "tt0133093"})

    assert response.status_code == 404
    assert response.json()["detail"] == "SEARCH_RESULTS_EXPIRED"


def test_add_uses_provider_order_when_imdb_ids_repeat(
    alice: TestClient, db: Session, settings: Settings
) -> None:
    session_id = hash_session_token(alice.cookies[settings.session_cookie_name])
    db.execute(
        delete(SessionSearchResult).where(
            SessionSearchResult.session_id == session_id,
            SessionSearchResult.media_type == "movie",
        )
    )
    db.add_all(
        [
            SessionSearchResult(
                session_id=session_id,
                media_type="movie",
                position=1,
                imdb="tt0133093",
                title="Later provider result",
            ),
            SessionSearchResult(
                session_id=session_id,
                media_type="movie",
                position=0,
                imdb="tt0133093",
                title="First provider result",
            ),
        ]
    )
    db.commit()

    response = alice.post("/api/movielist/add", json={"imdb": "tt0133093"})

    assert response.status_code == 201
    movie = db.get(Movie, "tt0133093")
    assert movie is not None
    assert movie.title == "First provider result"


def test_search_snapshot_isolated_between_sessions_of_same_user(
    login_as: LoginAs, db: Session, settings: Settings
) -> None:
    first = login_as("333333333333333333", "same")
    second = login_as("333333333333333333", "same")
    db.execute(
        delete(SessionSearchResult).where(
            SessionSearchResult.session_id.in_(
                [
                    hash_session_token(first.cookies[settings.session_cookie_name]),
                    hash_session_token(second.cookies[settings.session_cookie_name]),
                ]
            )
        )
    )
    db.commit()

    assert first.get("/api/search", params={"type": "tv", "q": "breaking"}).status_code == 200

    response = second.post("/api/tvlist/add", json={"imdb": "tt0903747"})

    assert response.status_code == 404
    assert response.json()["detail"] == "SEARCH_RESULTS_EXPIRED"
    assert first.post("/api/tvlist/add", json={"imdb": "tt0903747"}).status_code == 201


def test_logout_cascades_only_the_current_session_snapshot(
    login_as: LoginAs, db: Session, settings: Settings
) -> None:
    first = login_as("444444444444444444", "same")
    second = login_as("444444444444444444", "same")
    first_id = hash_session_token(first.cookies[settings.session_cookie_name])
    second_id = hash_session_token(second.cookies[settings.session_cookie_name])
    assert first.get("/api/search", params={"type": "movie", "q": "matrix"}).status_code == 200

    assert first.post("/api/auth/logout").status_code == 204
    db.expire_all()

    assert db.scalar(
        select(func.count()).select_from(SessionSearchResult).where(
            SessionSearchResult.session_id == first_id
        )
    ) == 0
    assert db.scalar(
        select(func.count()).select_from(SessionSearchResult).where(
            SessionSearchResult.session_id == second_id
        )
    ) == 4
    assert second.get("/api/movielist").status_code == 200


def test_scheduled_cleanup_removes_expired_sessions_and_cascades_cache(
    app: FastAPI, alice: TestClient, db: Session
) -> None:
    assert alice.get("/api/search", params={"type": "tv", "q": "breaking"}).status_code == 200
    session = db.scalars(select(UserSession)).one()
    session.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()

    deleted = session_cleanup.run_once(app.state.sessionmaker)
    db.expire_all()

    assert deleted == 1
    assert db.scalar(select(func.count()).select_from(UserSession)) == 0
    assert db.scalar(select(func.count()).select_from(SessionSearchResult)) == 0
    assert alice.get("/api/tvlist").status_code == 401
