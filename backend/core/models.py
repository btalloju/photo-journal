import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import CITEXT, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class SourceType(enum.StrEnum):
    local = "local"
    google_drive = "google_drive"
    google_photos = "google_photos"


class TagKind(enum.StrEnum):
    subject = "subject"
    technique = "technique"
    mood = "mood"
    custom = "custom"


class AddedBy(enum.StrEnum):
    agent = "agent"
    user = "user"


class PostStatus(enum.StrEnum):
    draft = "draft"
    published = "published"


class Photo(Base):
    __tablename__ = "photos"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    source_type: Mapped[SourceType] = mapped_column(
        Enum(SourceType, name="source_type", native_enum=True), nullable=False
    )
    source_ref: Mapped[str] = mapped_column(Text, nullable=False)
    storage_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(String(127), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    camera_make: Mapped[str | None] = mapped_column(String(255), nullable=True)
    camera_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    lens: Mapped[str | None] = mapped_column(String(255), nullable=True)
    focal_length_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    aperture: Mapped[float | None] = mapped_column(Float, nullable=True)
    shutter_speed: Mapped[str | None] = mapped_column(String(31), nullable=True)
    iso: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gps_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    # 0-10, one decimal place by convention (matches how ratings already read in
    # critique prose, e.g. "7.5/10") — enforced in PhotoUpdate/RatePhotoRequest,
    # not a DB constraint, consistent with how the rest of this table validates
    # at the Pydantic layer rather than in SQL. Settable by the MCP rate_photo
    # tool (Claude) or manually in the Lightbox.
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Freeform critique text for this photo, independent of any Post — lets a
    # photo be critiqued/rated/tagged without attaching it to a publication.
    # Settable by the MCP critique_photo tool or manually on the photo detail
    # page. Separate from Post section content (post_sections.content_markdown)
    # — this field never appears in a Post's AI Notes/My Notes.
    critique_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Short caption from the photo's critique heading (e.g. "cat statue, tight
    # portrait crop") — was folded into a post's "### CODE — description"
    # heading before critique moved to live on the photo directly (see
    # scripts/migrate_critique_to_photos.py). Settable via critique_photo or
    # manually on the photo detail page.
    critique_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    short_code: Mapped[str] = mapped_column(String(16), nullable=False, unique=True)
    thumb_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    medium_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    lqip_base64: Mapped[str | None] = mapped_column(Text, nullable=True)
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    photo_tags: Mapped[list["PhotoTag"]] = relationship(
        back_populates="photo", cascade="all, delete-orphan"
    )


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    name: Mapped[str] = mapped_column(CITEXT, nullable=False, unique=True)
    kind: Mapped[TagKind] = mapped_column(Enum(TagKind, name="tag_kind", native_enum=True))


class PhotoTag(Base):
    __tablename__ = "photo_tags"

    photo_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("photos.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )
    added_by: Mapped[AddedBy] = mapped_column(Enum(AddedBy, name="added_by", native_enum=True))
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    photo: Mapped[Photo] = relationship(back_populates="photo_tags")
    tag: Mapped[Tag] = relationship()


class Post(Base):
    __tablename__ = "posts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    title: Mapped[str] = mapped_column(String(511), nullable=False)
    slug: Mapped[str] = mapped_column(String(511), nullable=False, unique=True)
    post_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[PostStatus] = mapped_column(
        Enum(PostStatus, name="post_status", native_enum=True),
        nullable=False,
        server_default=PostStatus.draft.value,
    )
    search_vector: Mapped[str | None] = mapped_column(TSVECTOR, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    sections: Mapped[list["PostSection"]] = relationship(
        back_populates="post", cascade="all, delete-orphan"
    )
    post_photos: Mapped[list["PostPhoto"]] = relationship(
        back_populates="post", cascade="all, delete-orphan", order_by="PostPhoto.position"
    )
    post_tags: Mapped[list["PostTag"]] = relationship(
        back_populates="post", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_posts_post_date", "post_date"),)


class PostPhoto(Base):
    __tablename__ = "post_photos"

    post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True
    )
    photo_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("photos.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    post: Mapped[Post] = relationship(back_populates="post_photos")
    photo: Mapped[Photo] = relationship()


class PostTag(Base):
    __tablename__ = "post_tags"

    post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )

    post: Mapped[Post] = relationship(back_populates="post_tags")
    tag: Mapped[Tag] = relationship()


class SectionTemplate(Base):
    __tablename__ = "section_templates"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    key: Mapped[str] = mapped_column(String(127), nullable=False, unique=True)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_default: Mapped[bool] = mapped_column(nullable=False, default=False)


class PostSection(Base):
    __tablename__ = "post_sections"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("posts.id", ondelete="CASCADE"), nullable=False
    )
    section_template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("section_templates.id", ondelete="RESTRICT"), nullable=False
    )
    content_markdown: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    post: Mapped[Post] = relationship(back_populates="sections")
    section_template: Mapped[SectionTemplate] = relationship()

    __table_args__ = (
        UniqueConstraint("post_id", "section_template_id", name="uq_post_section_template"),
    )


class OAuthToken(Base):
    """Additive to §3 — needed for Google Drive's encrypted refresh-token storage (Phase 3)."""

    __tablename__ = "oauth_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    provider: Mapped[str] = mapped_column(String(63), nullable=False, unique=True)
    encrypted_refresh_token: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
