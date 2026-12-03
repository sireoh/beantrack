from fastapi import APIRouter, Response, status

from app.api.deps import CurrentSession, CurrentUser, DbSession, Omdb
from app.core.errors import NotFoundError
from app.repositories import search_results as search_results_repo
from app.schemas.common import ImdbId, StatusUpdateRequest
from app.schemas.movielist import MovieData, MovieListAddRequest, MovieListEntryOut, MovieListOut
from app.schemas.search import MediaType
from app.services import lists as list_service

router = APIRouter(prefix="/movielist", tags=["movielist"])


@router.get("", response_model=MovieListOut)
def get_movielist(user: CurrentUser, db: DbSession) -> MovieListOut:
    """The logged-in user's full movie list."""
    return MovieListOut.model_validate(list_service.get_movielist(db, user))


@router.post("/add", response_model=MovieListEntryOut, status_code=status.HTTP_201_CREATED)
def add_to_movielist(
    body: MovieListAddRequest,
    user: CurrentUser,
    session: CurrentSession,
    db: DbSession,
    omdb: Omdb,
) -> MovieListEntryOut:
    """Add a movie found in the current login session's movie search results."""
    result = search_results_repo.get_for_add(
        db, session_id=session.session_id, media_type=MediaType.MOVIE, imdb=body.imdb
    )
    if result is None:
        raise NotFoundError("SEARCH_RESULTS_EXPIRED")
    entry = list_service.add_movie(
        db,
        omdb=omdb,
        user=user,
        imdb=body.imdb,
        status=body.status,
        search_data=MovieData(imdb=body.imdb, title=result.title, image=result.image),
    )
    return MovieListEntryOut.model_validate(entry)


@router.patch("/{imdb}/status", response_model=MovieListEntryOut)
def update_status(
    imdb: ImdbId, body: StatusUpdateRequest, user: CurrentUser, db: DbSession
) -> MovieListEntryOut:
    """Change the watch status of a movie in the logged-in user's movie list."""
    entry = list_service.update_movie_status(db, user=user, imdb=imdb, status=body.status)
    return MovieListEntryOut.model_validate(entry)


@router.delete("/{imdb}", status_code=status.HTTP_204_NO_CONTENT)
def delete_from_movielist(imdb: ImdbId, user: CurrentUser, db: DbSession) -> Response:
    """Remove a movie from the logged-in user's movie list."""
    list_service.delete_movie(db, user=user, imdb=imdb)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
