"""The year-end wrap-up's numbers, worked out from the library on every request
(no snapshot table), so a new rating or tag shows up straight away.

`taken_at` holds the camera's own wall-clock time stored as UTC (EXIF has no
timezone — see images.py::extract_exif), so every bound and date part here is
explicitly UTC. Naive datetimes would be read in the server's local timezone
and move New Year's Eve photos into the wrong year."""

import re
import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.errors import NotFoundError
from core.models import Photo, PhotoTag, Tag
from core.schemas import WrappedGear, WrappedMonth, WrappedPhoto, WrappedTag, YearWrapped

_TOP_PHOTOS = 5
_TOP_TAGS = 5
_COLLAGE_PHOTOS = 15
_MIN_RATED_FOR_STRONGEST_MONTH = 5
_QUOTE_MAX = 200

_WHAT_WORKS = re.compile(r"what works\W*[:.]\W*", re.IGNORECASE)
_SHORT_CODE = re.compile(r"\b[A-Z0-9]{4}\b")

# Titles cite other photos in a few set phrasings. Only those are matched, because
# titles also quote signs in capitals ("OPEN LATE TEAS").
_CODE = r"(?=[A-Z0-9]*[A-Z])[A-Z0-9]{4}\b"
_TITLE_CODE = re.compile(rf"\s+(?:from|as)\s+{_CODE}")
_TITLE_CODE_CLAUSE = re.compile(rf"(?:,| —)\s[^,—]*\b(?:of|to|after|before)\s+{_CODE}.*$")
_TITLE_CODE_LEFT = re.compile(rf"\b(?:of|to|after|before)\s+{_CODE}")


@dataclass(frozen=True)
class WrappedRow:
    """The light per-photo columns the statistics need."""

    taken_at: datetime
    rating: float | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    lens: str | None = None
    focal_length_mm: float | None = None
    aperture: float | None = None
    id: uuid.UUID = field(default_factory=uuid.uuid4)


def longest_streak(days: set[date]) -> int:
    longest = 0
    for day in days:
        if day - timedelta(days=1) in days:
            continue
        length = 1
        while day + timedelta(days=length) in days:
            length += 1
        longest = max(longest, length)
    return longest


def _average(values: Sequence[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def summarize_months(rows: Iterable[WrappedRow]) -> list[WrappedMonth]:
    by_month: dict[int, list[WrappedRow]] = {month: [] for month in range(1, 13)}
    for row in rows:
        by_month[row.taken_at.month].append(row)
    result = []
    for month, month_rows in by_month.items():
        ratings = [r.rating for r in month_rows if r.rating is not None]
        result.append(
            WrappedMonth(
                month=month,
                photo_count=len(month_rows),
                rated_count=len(ratings),
                average_rating=_average(ratings),
            )
        )
    return result


def _strongest_month(months: Sequence[WrappedMonth]) -> int | None:
    comparable = [
        (m.average_rating, m.month)
        for m in months
        if m.average_rating is not None and m.rated_count >= _MIN_RATED_FOR_STRONGEST_MONTH
    ]
    return max(comparable)[1] if len(comparable) >= 2 else None


def pick_top(rows: Iterable[WrappedRow], limit: int) -> list[WrappedRow]:
    """Highest rated first. Ratings tie often, and tied photos are often near-repeats
    from one outing, so within a tie the least-represented day goes first."""
    remaining = sorted(
        (r for r in rows if r.rating is not None),
        key=lambda r: (-(r.rating or 0), r.taken_at, str(r.id)),
    )
    picked: list[WrappedRow] = []
    days: Counter[date] = Counter()
    while remaining and len(picked) < limit:
        tied = [r for r in remaining if r.rating == remaining[0].rating]
        choice = min(tied, key=lambda r: days[r.taken_at.date()])
        picked.append(choice)
        days[choice.taken_at.date()] += 1
        remaining.remove(choice)
    return picked


def quote_from_critique(critique: str | None) -> str | None:
    """The first sentence after "What works:", the critiques' usual label for praise.
    Critiques without it open with a scene description, which makes a poor quote."""
    parts = _WHAT_WORKS.split(critique or "", maxsplit=1)
    if len(parts) < 2:
        return None
    text = re.sub(r"[*_`#>]", "", parts[1]).strip()
    sentence = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    sentence = re.sub(r"\s+", " ", sentence).strip()
    # Short codes point at other photos, which means nothing on this slide.
    if not sentence or _SHORT_CODE.search(sentence):
        return None
    if len(sentence) > _QUOTE_MAX:
        head, _, _ = sentence.partition(" — ")
        # A lone dash starts an afterthought that can go. A pair wraps an aside, and
        # cutting at either one leaves a fragment.
        if sentence.count(" — ") == 1 and 30 <= len(head) <= _QUOTE_MAX:
            sentence = f"{head}."
        else:
            sentence = sentence[:_QUOTE_MAX].rpartition(" ")[0].rstrip(" ,;:—") + "…"
    return sentence[0].upper() + sentence[1:]


def clean_title(title: str | None) -> str | None:
    """The critique title without references to photos by short code."""
    text = _TITLE_CODE_CLAUSE.sub("", _TITLE_CODE.sub("", title or "")).strip()
    return None if not text or _TITLE_CODE_LEFT.search(text) else text


def camera_name(make: str | None, model: str | None) -> str | None:
    if not model:
        return make
    if not make:
        return model
    brand = make.split()[0]
    if model.lower().startswith(brand.lower()) or brand == "Apple":
        return model
    return f"{brand.capitalize() if brand.isupper() and len(brand) > 3 else brand} {model}"


def _gear(rows: Sequence[WrappedRow]) -> WrappedGear | None:
    kits = Counter(
        (name, r.lens) for r in rows if (name := camera_name(r.camera_make, r.camera_model))
    )
    if not kits:
        return None
    (camera, lens), count = kits.most_common(1)[0]
    # Zooms and phones report fractions (6.7649…), so round before grouping.
    settings = Counter(
        (round(r.focal_length_mm), round(r.aperture, 1))
        for r in rows
        if r.focal_length_mm is not None and r.aperture is not None
    )
    focal, aperture = settings.most_common(1)[0][0] if settings else (None, None)
    return WrappedGear(
        camera=camera, lens=lens, photo_count=count, focal_length_mm=focal, aperture=aperture
    )


def _spread(rows: Sequence[WrappedRow], limit: int) -> list[WrappedRow]:
    """Evenly spaced through the year."""
    if len(rows) <= limit:
        return list(rows)
    return [rows[i * len(rows) // limit] for i in range(limit)]


def _year_bounds(year: int) -> tuple[datetime, datetime]:
    return datetime(year, 1, 1, tzinfo=UTC), datetime(year + 1, 1, 1, tzinfo=UTC)


async def _load_photos(
    session: AsyncSession, rows: Sequence[WrappedRow]
) -> dict[uuid.UUID, WrappedPhoto]:
    found = await session.scalars(select(Photo).where(Photo.id.in_([r.id for r in rows])))
    return {
        p.id: WrappedPhoto(
            id=p.id,
            short_code=p.short_code,
            width=p.width,
            height=p.height,
            thumb_path=p.thumb_path,
            medium_path=p.medium_path,
            lqip_base64=p.lqip_base64,
            rating=p.rating,
            title=clean_title(p.critique_title),
            quote=quote_from_critique(p.critique_markdown),
        )
        for p in found
    }


async def list_wrapped_years(session: AsyncSession) -> list[int]:
    """Years that have at least one dated photo, latest first."""
    year = func.extract("year", func.timezone("UTC", Photo.taken_at))
    found = await session.scalars(select(year).where(Photo.taken_at.is_not(None)).distinct())
    return sorted((int(y) for y in found), reverse=True)


async def get_year_wrapped(
    session: AsyncSession, year: int, *, today: date | None = None
) -> YearWrapped:
    start, end = _year_bounds(year)
    in_year = (Photo.taken_at >= start, Photo.taken_at < end)
    found = await session.execute(
        select(
            Photo.id,
            Photo.taken_at,
            Photo.rating,
            Photo.camera_make,
            Photo.camera_model,
            Photo.lens,
            Photo.focal_length_mm,
            Photo.aperture,
        )
        .where(*in_year)
        .order_by(Photo.taken_at, Photo.id)
    )
    rows = [
        WrappedRow(
            id=r.id,
            taken_at=r.taken_at.astimezone(UTC),
            rating=r.rating,
            camera_make=r.camera_make,
            camera_model=r.camera_model,
            lens=r.lens,
            focal_length_mm=r.focal_length_mm,
            aperture=r.aperture,
        )
        for r in found
    ]
    if not rows:
        raise NotFoundError(f"No photos were taken in {year}")

    undated = await session.scalar(
        select(func.count()).select_from(Photo).where(Photo.taken_at.is_(None))
    )
    previous_start, previous_end = _year_bounds(year - 1) if year > 1 else (start, start)
    previous_average = await session.scalar(
        select(func.avg(Photo.rating)).where(
            Photo.taken_at >= previous_start, Photo.taken_at < previous_end
        )
    )
    tag_count = func.count()
    tag_rows = await session.execute(
        select(Tag.name, tag_count)
        .join(PhotoTag, PhotoTag.tag_id == Tag.id)
        .join(Photo, Photo.id == PhotoTag.photo_id)
        .where(*in_year)
        .group_by(Tag.id, Tag.name)
        .order_by(tag_count.desc(), Tag.name)
        .limit(_TOP_TAGS)
    )

    days = {r.taken_at.date() for r in rows}
    hours = Counter(r.taken_at.hour for r in rows)
    weekdays = Counter(r.taken_at.weekday() for r in rows)
    months = summarize_months(rows)
    ratings = [r.rating for r in rows if r.rating is not None]
    top = pick_top(rows, _TOP_PHOTOS)
    collage = _spread(rows, _COLLAGE_PHOTOS)
    loaded = await _load_photos(session, [*top, *collage])

    return YearWrapped(
        year=year,
        in_progress=(today or date.today()).year == year,
        photo_count=len(rows),
        days_out=len(days),
        undated_count=undated or 0,
        months=months,
        busiest_month=max(months, key=lambda m: m.photo_count).month,
        longest_streak=longest_streak(days),
        hours=[hours[h] for h in range(24)],
        weekdays=[weekdays[d] for d in range(7)],
        gear=_gear(rows),
        top_tags=[WrappedTag(name=name, photo_count=count) for name, count in tag_rows],
        average_rating=_average(ratings),
        previous_average_rating=(
            round(previous_average, 2) if previous_average is not None else None
        ),
        strongest_month=_strongest_month(months),
        top_photos=[loaded[r.id] for r in top],
        top_rating_count=ratings.count(max(ratings)) if ratings else 0,
        collage=[loaded[r.id] for r in collage],
    )
