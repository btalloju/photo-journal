from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from api.main import app
from core.db import get_session
from core.errors import NotFoundError
from core.models import SourceType
from core.schemas import PhotoCreate, PhotoRead, PhotoUpdate
from core.services import photos, tags, wrapped

pytestmark = pytest.mark.asyncio

_counter = iter(range(1, 10_000))


async def _photo(
    session: AsyncSession,
    taken_at: datetime | None,
    rating: float | None = None,
    critique: str | None = None,
    **overrides: object,
) -> PhotoRead:
    checksum = f"{next(_counter):064d}"
    fields: dict[str, object] = dict(
        source_type=SourceType.local,
        source_ref=f"inbox/{checksum}.jpg",
        checksum_sha256=checksum,
        mime_type="image/jpeg",
        width=400,
        height=300,
        taken_at=taken_at,
    )
    fields.update(overrides)
    created = await photos.create_photo(session, PhotoCreate(**fields))
    if rating is not None or critique is not None:
        return await photos.update_photo(
            session, str(created.id), PhotoUpdate(rating=rating, critique_markdown=critique)
        )
    return created


async def test_full_year(db_session: AsyncSession) -> None:
    gear = dict(
        camera_make="FUJIFILM",
        camera_model="X-T5",
        lens="XF35mm",
        focal_length_mm=34.98,
        aperture=5.6,
    )
    first = await _photo(
        db_session,
        datetime(2026, 7, 4, 17, 30, tzinfo=UTC),
        8.0,
        "What works: strong light.",
        **gear,
    )
    await _photo(db_session, datetime(2026, 7, 5, 18, 0, tzinfo=UTC), 6.0, **gear)
    await _photo(db_session, datetime(2026, 7, 11, 9, 0, tzinfo=UTC), camera_model="Other")
    await _photo(db_session, datetime(2025, 7, 1, 9, 0, tzinfo=UTC), 5.0)
    await _photo(db_session, None, 10.0)
    await tags.add_tags(db_session, "photo", str(first.id), ["night"])

    result = await wrapped.get_year_wrapped(db_session, 2026, today=date(2026, 12, 28))

    assert result.in_progress is True
    assert (result.photo_count, result.days_out, result.undated_count) == (3, 3, 1)
    assert (result.busiest_month, result.longest_streak) == (7, 2)
    assert (result.hours[17], result.hours[18], result.hours[9]) == (1, 1, 1)
    assert result.weekdays[5] == 2  # 4 and 11 July 2026 are Saturdays
    assert result.gear is not None
    assert (result.gear.camera, result.gear.lens) == ("Fujifilm X-T5", "XF35mm")
    assert result.gear.photo_count == 2
    assert (result.gear.focal_length_mm, result.gear.aperture) == (35, 5.6)
    assert [(t.name, t.photo_count) for t in result.top_tags] == [("night", 1)]
    assert (result.average_rating, result.previous_average_rating) == (7.0, 5.0)
    assert result.strongest_month is None  # under 5 rated photos proves nothing
    assert [p.id for p in result.top_photos][0] == first.id
    assert result.top_photos[0].quote == "Strong light."
    assert result.top_rating_count == 1
    assert len(result.collage) == 3
    assert "gps_lat" not in result.model_dump_json()


async def test_new_years_eve_stays_in_its_own_year(db_session: AsyncSession) -> None:
    await _photo(db_session, datetime(2025, 12, 31, 23, 30, tzinfo=UTC))
    await _photo(db_session, datetime(2026, 1, 1, 0, 0, tzinfo=UTC))

    assert await wrapped.list_wrapped_years(db_session) == [2026, 2025]
    old = await wrapped.get_year_wrapped(db_session, 2025, today=date(2026, 6, 1))
    assert (old.photo_count, old.hours[23], old.in_progress) == (1, 1, False)


async def test_one_bare_photo(db_session: AsyncSession) -> None:
    await _photo(db_session, datetime(2026, 5, 1, 12, 0, tzinfo=UTC))
    result = await wrapped.get_year_wrapped(db_session, 2026)
    assert result.photo_count == 1
    assert result.gear is None
    assert result.average_rating is None
    assert result.top_photos == []
    assert result.top_rating_count == 0


async def test_strongest_month_needs_two_comparable_months(db_session: AsyncSession) -> None:
    for month, rating in ((3, 6.0), (4, 7.0)):
        for day in range(1, 6):
            await _photo(db_session, datetime(2026, month, day, tzinfo=UTC), rating)
    result = await wrapped.get_year_wrapped(db_session, 2026)
    assert result.strongest_month == 4


async def test_empty_year_raises(db_session: AsyncSession) -> None:
    assert await wrapped.list_wrapped_years(db_session) == []
    with pytest.raises(NotFoundError):
        await wrapped.get_year_wrapped(db_session, 1999)


@pytest_asyncio.fixture
async def client(
    engine: AsyncEngine, db_session: AsyncSession
) -> AsyncGenerator[AsyncClient, None]:
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def test_routes(client: AsyncClient, db_session: AsyncSession) -> None:
    await _photo(db_session, datetime(2026, 5, 1, 12, 0, tzinfo=UTC))
    assert (await client.get("/api/v1/wrapped/years")).json() == [2026]
    assert (await client.get("/api/v1/wrapped/2026")).json()["photo_count"] == 1
    assert (await client.get("/api/v1/wrapped/2020")).status_code == 404
    assert (await client.get("/api/v1/wrapped/0")).status_code == 422
