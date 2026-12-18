from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from core.db import get_session
from core.schemas import SearchResults
from core.services import search

router = APIRouter(tags=["search"])


@router.get("/search")
async def search_all(
    q: str | None = None,
    tags: list[str] | None = Query(default=None),
    date_from: date | None = None,
    date_to: date | None = None,
    session: AsyncSession = Depends(get_session),
) -> SearchResults:
    # §4 also lists a `source` filter on this endpoint, but `source_type` lives on
    # `photos`, not `posts` — there's no clean way to filter posts by it without a
    # join whose semantics (any photo from that source? all of them?) the spec
    # doesn't define. Deliberately omitted rather than guessing; revisit if a real
    # UI need for it shows up.
    #
    # Posts and photos are searched independently and returned side by side
    # (not merged/ranked against each other) — `tags` filters both the same
    # way, `q` matches post FTS (title/sections/tags) and photo camera
    # metadata/tags respectively. See search.search_photos's docstring for why
    # photos don't have their own FTS vector.
    posts = await search.search_posts(
        session, query=q, tags=tags, date_from=date_from, date_to=date_to
    )
    photos = await search.search_photos(
        session, query=q, tags=tags, date_from=date_from, date_to=date_to
    )
    return SearchResults(posts=posts, photos=photos)
