import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.models import AddedBy, PostStatus, SourceType, TagKind

# --- Tags ---


class TagCreate(BaseModel):
    name: str
    kind: TagKind


class TagRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    kind: TagKind


class PhotoTagRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tag: TagRead
    added_by: AddedBy
    confidence: float | None = None


# --- Photos ---


class PhotoCreate(BaseModel):
    source_type: SourceType
    source_ref: str
    storage_path: str | None = None
    checksum_sha256: str
    mime_type: str
    width: int
    height: int
    taken_at: datetime | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    lens: str | None = None
    focal_length_mm: float | None = None
    aperture: float | None = None
    shutter_speed: str | None = None
    iso: int | None = None
    gps_lat: float | None = None
    gps_lng: float | None = None
    thumb_path: str | None = None
    medium_path: str | None = None
    lqip_base64: str | None = None


class PhotoPostSummary(BaseModel):
    """Minimal post identity for PhotoRead.posts — just enough to link back to
    the post from a photo view, not the full PostRead (sections/tags/etc.)."""

    id: uuid.UUID
    title: str


class PhotoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_type: SourceType
    source_ref: str
    storage_path: str | None
    checksum_sha256: str
    mime_type: str
    width: int
    height: int
    taken_at: datetime | None
    camera_make: str | None
    camera_model: str | None
    lens: str | None
    focal_length_mm: float | None
    aperture: float | None
    shutter_speed: str | None
    iso: int | None
    gps_lat: float | None
    gps_lng: float | None
    rating: float | None
    critique_markdown: str | None = None
    critique_title: str | None = None
    short_code: str
    thumb_path: str | None
    medium_path: str | None
    lqip_base64: str | None
    imported_at: datetime
    created_at: datetime
    updated_at: datetime
    # Not populated by a plain `PhotoRead.model_validate(photo_orm_row)` — these
    # come from separate joins (see photos.py::_enrich) and default to empty for
    # call sites that don't need them (create_photo, find_photo_by_checksum).
    tags: list[str] = []
    posts: list[PhotoPostSummary] = []
    # The original file's absolute path on the host machine's own filesystem
    # (not the API container's internal mount) — e.g. so the Library UI can
    # show/copy a path to open in Finder. Same mechanism as MCP's
    # medium_local_path (see mcp_server/tools.py); null when
    # PHOTO_LIBRARY_HOST_ABSOLUTE_PATH isn't configured for this process.
    original_local_path: str | None = None


class PhotoUpdate(BaseModel):
    taken_at: datetime | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    # 0-10, one decimal place by convention — see core/models.py::Photo.rating.
    rating: float | None = Field(default=None, ge=0, le=10)
    critique_markdown: str | None = None
    critique_title: str | None = None


class ImportInboxResult(BaseModel):
    imported: list[PhotoRead]
    skipped_duplicates: int
    # RAW files (see images.RAW_EXTENSIONS) never get their own photo row —
    # they're archived to an external folder instead. See
    # ingestion/local.py::_archive_raw_file for what each outcome means.
    raw_backed_up: int = 0
    raw_skipped_existing: int = 0
    raw_skipped_unconfigured: int = 0


# --- Section templates ---


class SectionTemplateCreate(BaseModel):
    key: str
    label: str
    position: int = 0
    is_default: bool = False


class SectionTemplateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    key: str
    label: str
    position: int
    is_default: bool


class SectionTemplateUpdate(BaseModel):
    label: str | None = None
    position: int | None = None


# --- Post sections ---


class PostSectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    section_template_id: uuid.UUID
    content_markdown: str
    updated_at: datetime


# --- Posts ---


class PostCreate(BaseModel):
    title: str
    post_date: date
    photo_ids: list[str] = []
    sections: dict[str, str] = {}
    tags: list[str] = []


class PostUpdate(BaseModel):
    title: str | None = None
    post_date: date | None = None
    status: PostStatus | None = None


class PostRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    slug: str
    post_date: date
    status: PostStatus
    created_at: datetime
    updated_at: datetime


class PostDetailRead(PostRead):
    sections: list[PostSectionRead] = []
    photos: list[PhotoRead] = []
    tags: list[TagRead] = []


class PostSearchResult(BaseModel):
    id: uuid.UUID
    title: str
    post_date: date
    snippet: str
    tags: list[str] = []


class SearchResults(BaseModel):
    """GET /search's response shape — posts and photos are different enough
    (snippet/FTS-highlighted title vs. thumbnail/camera metadata) that one
    flat mixed-type list would need a discriminator field for no real benefit;
    the frontend renders them as two separate sections anyway."""

    posts: list[PostSearchResult] = []
    photos: list[PhotoRead] = []


# --- API request bodies (thin wrappers, reused by MCP tool args in Phase 4) ---


class AddTagsRequest(BaseModel):
    tags: list[str]


class RenameTagRequest(BaseModel):
    name: str


class AddPhotosToPostRequest(BaseModel):
    photo_ids: list[str]


class UpdateSectionRequest(BaseModel):
    content_markdown: str
    mode: Literal["replace", "append"] = "replace"


class ImportLocalRequest(BaseModel):
    path: str


class ImportDriveRequest(BaseModel):
    file_id: str
    cache_full_copy: bool = True


class PickerSessionRead(BaseModel):
    id: str
    picker_uri: str
    media_items_set: bool = False
    photos: list[PhotoRead] = []


class WrappedMonth(BaseModel):
    month: int  # 1-12
    photo_count: int
    rated_count: int
    average_rating: float | None  # null when nothing was rated, never 0


class WrappedGear(BaseModel):
    camera: str
    lens: str | None
    photo_count: int  # taken with this camera and lens together
    focal_length_mm: int | None
    aperture: float | None


class WrappedTag(BaseModel):
    name: str
    photo_count: int


class WrappedPhoto(BaseModel):
    """Deliberately has no GPS fields — see the year-wrapped design spec."""

    id: uuid.UUID
    short_code: str
    width: int
    height: int
    thumb_path: str | None
    medium_path: str | None
    lqip_base64: str | None
    rating: float | None
    title: str | None
    quote: str | None


class YearWrapped(BaseModel):
    year: int
    in_progress: bool
    photo_count: int
    days_out: int
    # Across the whole library: a photo with no capture date belongs to no year.
    undated_count: int
    months: list[WrappedMonth]
    busiest_month: int
    longest_streak: int
    hours: list[int]  # 24 entries, camera clock
    weekdays: list[int]  # 7 entries, Monday first
    gear: WrappedGear | None
    top_tags: list[WrappedTag]
    average_rating: float | None
    previous_average_rating: float | None
    strongest_month: int | None
    top_photos: list[WrappedPhoto]  # best first
    top_rating_count: int  # photos sharing the year's highest rating
    collage: list[WrappedPhoto]
