import uuid
from datetime import date
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP, Image

from core.config import get_settings
from core.models import AddedBy, SourceType
from core.schemas import (
    PhotoRead,
    PhotoUpdate,
    PostCreate,
    PostUpdate,
    SectionTemplateCreate,
)
from core.services import photos, posts, section_templates, storage
from core.services import search as search_service
from core.services import tags as tags_service
from core.services.storage import media_url
from mcp_server.db import session_scope


def _without_lqip(photo_data: dict[str, Any]) -> dict[str, Any]:
    """`lqip_base64` is a ~1KB base64 blur-placeholder image, purely a frontend
    rendering optimization (instant blur-up before the real thumb loads) — an
    MCP client never renders it and gets the real photo via get_photo_image or
    medium_local_path instead. Real-world impact: a 39-photo post's get_post
    response hit 88KB and overflowed a client's tool-result token limit,
    almost entirely from this one field repeated per photo."""
    photo_data.pop("lqip_base64", None)
    return photo_data


def _without_lqip_in_post(post_data: dict[str, Any]) -> dict[str, Any]:
    for photo_data in post_data.get("photos", []):
        _without_lqip(photo_data)
    return post_data


def _photo_summary(photo: PhotoRead) -> dict[str, Any]:
    return {
        "id": str(photo.id),
        "short_code": photo.short_code,
        "thumbnail_url": media_url(photo.thumb_path) if photo.thumb_path else None,
        "taken_at": photo.taken_at.isoformat() if photo.taken_at else None,
        "tags": photo.tags,
        # Without these, a critique written from list_photos/search_photos
        # alone (i.e. without a get_photo call per photo) had no way to know
        # what camera actually took the shot — Claude was seen defaulting to
        # "phone" as a generic assumption even for real Fujifilm X-T30 III
        # frames, since the summary simply never carried this data.
        "camera_make": photo.camera_make,
        "camera_model": photo.camera_model,
        "lens": photo.lens,
        "rating": photo.rating,
        "has_critique": photo.critique_markdown is not None,
    }


def register_tools(mcp: FastMCP) -> None:
    @mcp.tool()
    async def list_photos(
        untagged: bool | None = None,
        no_post: bool | None = None,
        post_id: str | None = None,
        source: SourceType | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """List library photos, optionally filtered by tag/post/source/date status.
        `post_id` scopes to one specific post's photos (e.g. re-reviewing a set
        you already wrote up), distinct from `no_post` (photos in no post at all).

        For a post with more than ~20-30 photos, don't call get_post and rely on
        its embedded `photos` list — that response scales with photo count and
        can get large enough to overflow a tool-result limit. Instead, page
        through with `list_photos(post_id=..., limit=10, offset=0)`, then
        `offset=10`, `offset=20`, etc., critiquing and rate_photo-ing ~10 at a
        time, and append each batch's writeup to AI Notes via
        `update_post_section(mode='append')` rather than writing the whole
        thing in one call at the end."""
        async with session_scope() as session:
            results = await photos.list_photos(
                session,
                untagged=untagged,
                no_post=no_post,
                post_id=uuid.UUID(post_id) if post_id else None,
                source=source,
                date_from=date_from,
                date_to=date_to,
                limit=limit,
                offset=offset,
            )
            return [_photo_summary(p) for p in results]

    @mcp.tool()
    async def get_photo(photo_id_or_short_code: str) -> dict[str, Any]:
        """Full metadata for one photo, referenced by id or short_code (e.g. 'A1B2')
        — the short_code is what a user types in chat after uploading a photo.
        Includes `medium_local_path`: an absolute path on the local machine's own
        filesystem (not inside any container) to the same JPEG get_photo_image
        returns. Use it as a fallback — read it directly via local file access —
        if get_photo_image's result doesn't actually appear as a viewable image
        in your own turn (seeing a text placeholder like '[image]' instead of a
        real photo is a known intermittent client-side issue, not a sign the
        photo failed to load; don't ask the user to retry the same tool call,
        and don't write a critique from EXIF alone when this happens)."""
        async with session_scope() as session:
            photo = await photos.get_photo(session, photo_id_or_short_code)
            data = _without_lqip(photo.model_dump(mode="json"))
            host_root = get_settings().photo_library_host_absolute_path
            data["medium_local_path"] = (
                f"{host_root}/{photo.medium_path}" if host_root and photo.medium_path else None
            )
            return data

    @mcp.tool()
    async def get_photo_image(photo_id_or_short_code: str) -> Image:
        """Returns the actual photo as viewable image content, for visual critique
        — not just metadata. Always the `medium` derivative (a JPEG re-encode,
        ~1600px), never the original: source photos are frequently HEIC (the
        default iPhone format), which most vision models can't decode, and the
        `photo://` resource — which does serve the original — isn't reliably
        surfaced as fetchable by every MCP client's chat UI, unlike a tool's
        image content, which every client renders inline in the conversation."""
        async with session_scope() as session:
            photo = await photos.get_photo(session, photo_id_or_short_code)
            if photo.medium_path is None:
                raise ValueError(f"Photo {photo_id_or_short_code} has no medium derivative on disk")
            data = (storage.library_root() / photo.medium_path).read_bytes()
            return Image(data=data, format="jpeg")

    @mcp.tool()
    async def rate_photo(photo_id_or_short_code: str, rating: float) -> dict[str, Any]:
        """Record a structured 0-10 rating (one decimal place, e.g. 7.5) on a
        photo, referenced by short_code or id — so the Library grid can sort by
        it, not just read a number out of critique prose. Call this alongside
        writing the AI Notes critique text (which should still state the same
        rating in prose, e.g. 'Rating: 7.5/10') rather than instead of it; this
        tool is the structured mirror of that number, not a replacement for
        explaining it. For a cluster of near-duplicate photos sharing one
        rating in the text, call this once per photo in the cluster with the
        same value, not just on the one kept in the sidebar."""
        async with session_scope() as session:
            result = await photos.update_photo(
                session, photo_id_or_short_code, PhotoUpdate(rating=rating)
            )
            return _without_lqip(result.model_dump(mode="json"))

    @mcp.tool()
    async def critique_photo(
        photo_id_or_short_code: str,
        critique_markdown: str,
        critique_title: str | None = None,
        replace: bool = False,
    ) -> dict[str, Any]:
        """Save a critique on a photo (referenced by short_code or id), whether
        or not it's attached to a Post. Per-photo write-ups go here, never in a
        post section. `critique_title` is an optional short caption (e.g. 'cat
        statue, tight portrait crop') shown alongside the photo in the app.

        If the photo already has a critique, the call is refused and nothing
        changes, unless `replace=True` is passed. Pass `replace=True` only when
        the user has asked for that photo's existing critique to be redone."""
        async with session_scope() as session:
            # The guard lives here, not in photos.update_photo: the REST PATCH
            # is the user's own manual edit and should never be refused. This
            # protects only against an agent silently clobbering a write-up
            # (e.g. one the user hand-edited) during a bulk critique pass.
            if not replace:
                existing = await photos.resolve_photo(session, photo_id_or_short_code)
                if (existing.critique_markdown or "").strip():
                    raise ValueError(
                        f"Photo {existing.short_code} already has a critique; nothing "
                        "was changed. Call get_photo to read it. Only if the user asked "
                        "for this photo's critique to be redone, call critique_photo "
                        "again with replace=True."
                    )
            result = await photos.update_photo(
                session,
                photo_id_or_short_code,
                PhotoUpdate(critique_markdown=critique_markdown, critique_title=critique_title),
            )
            return _without_lqip(result.model_dump(mode="json"))

    @mcp.tool()
    async def search_photos(
        query: str | None = None,
        tags: list[str] | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> list[dict[str, Any]]:
        """Search photos by camera metadata (make/model/lens) and/or tags/date range."""
        async with session_scope() as session:
            results = await search_service.search_photos(
                session, query=query, tags=tags, date_from=date_from, date_to=date_to
            )
            return [_photo_summary(p) for p in results]

    @mcp.tool()
    async def create_post(
        title: str,
        post_date: date,
        photo_ids: list[str] | None = None,
        sections: dict[str, str] | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create a post: photo_ids are short_codes or ids; sections keys are
        section_template keys (e.g. 'my_notes', 'tips_to_improve')."""
        async with session_scope() as session:
            data = PostCreate(
                title=title,
                post_date=post_date,
                photo_ids=photo_ids or [],
                sections=sections or {},
                tags=tags or [],
            )
            result = await posts.create_post(session, data)
            return _without_lqip_in_post(result.model_dump(mode="json"))

    @mcp.tool()
    async def get_post(post_id: str) -> dict[str, Any]:
        """Full post with sections, photos, and tags. Each photo includes
        `medium_local_path` — see get_photo's docstring for what it's for.
        The `photos` list here always includes every photo on the post, with no
        paging — fine for reading sections/tags/metadata, but for a post with
        many photos (100s), don't loop over this field to critique each one.
        See list_photos's docstring for the batched (10-at-a-time) pattern.

        A photo's individual critique write-up lives on the photo itself —
        `photos[].critique_markdown`/`critique_title` — not in `sections`.
        The `ai_notes` section here is only the post-level framing: an
        opening paragraph and (optionally) a closing 'looking across these
        photos' synthesis. Reading a post's full critique means combining
        both: the ai_notes section's intro, then each photo's own
        critique_markdown in `photos` order, then anything in ai_notes after
        that."""
        async with session_scope() as session:
            result = await posts.get_post(session, uuid.UUID(post_id))
            data = _without_lqip_in_post(result.model_dump(mode="json"))
            host_root = get_settings().photo_library_host_absolute_path
            for photo_data in data["photos"]:
                medium_path = photo_data.get("medium_path")
                photo_data["medium_local_path"] = (
                    f"{host_root}/{medium_path}" if host_root and medium_path else None
                )
            return data

    @mcp.tool()
    async def update_post(
        post_id: str,
        title: str | None = None,
        post_date: date | None = None,
        status: Literal["draft", "published"] | None = None,
    ) -> dict[str, Any]:
        """Patch a post's title/date/status."""
        async with session_scope() as session:
            data = PostUpdate(title=title, post_date=post_date, status=status)
            result = await posts.update_post(session, uuid.UUID(post_id), data)
            return _without_lqip_in_post(result.model_dump(mode="json"))

    @mcp.tool()
    async def update_post_section(
        post_id: str,
        section_key: str,
        content_markdown: str,
        mode: Literal["replace", "append"] = "replace",
    ) -> dict[str, Any]:
        """Write/append Markdown content into one of a post's configured sections."""
        async with session_scope() as session:
            result = await posts.update_post_section(
                session, uuid.UUID(post_id), section_key, content_markdown, mode
            )
            return result.model_dump(mode="json")

    @mcp.tool()
    async def add_photos_to_post(post_id: str, photo_ids: list[str]) -> dict[str, Any]:
        """Attach additional photos (by short_code or id) to an existing post."""
        async with session_scope() as session:
            result = await posts.add_photos_to_post(session, uuid.UUID(post_id), photo_ids)
            return _without_lqip_in_post(result.model_dump(mode="json"))

    @mcp.tool()
    async def remove_photo_from_post(post_id: str, photo_id_or_short_code: str) -> dict[str, Any]:
        """Detach a photo (by short_code or id) from a post — the photo itself
        and its rating/tags are untouched, it's just no longer part of this
        post. Use delete_photo-style caution: there's no MCP delete_photo
        tool, but this does permanently change the post's photo list."""
        async with session_scope() as session:
            photo = await photos.resolve_photo(session, photo_id_or_short_code)
            result = await posts.remove_photo_from_post(session, uuid.UUID(post_id), photo.id)
            return _without_lqip_in_post(result.model_dump(mode="json"))

    @mcp.tool()
    async def add_tags(
        target_type: Literal["photo", "post"], target_id: str, tags: list[str]
    ) -> list[dict[str, Any]]:
        """Add tags to a photo (by short_code or id) or a post (by id). Tags are
        created on first use; `added_by` is always 'agent' here (vs. 'user' for tags
        added through the web UI) so the library can show provenance."""
        async with session_scope() as session:
            result = await tags_service.add_tags(
                session, target_type, target_id, tags, added_by=AddedBy.agent
            )
            return [t.model_dump(mode="json") for t in result]

    @mcp.tool()
    async def remove_tags(
        target_type: Literal["photo", "post"], target_id: str, tags: list[str]
    ) -> None:
        """Unlink tags from a photo (by short_code or id) or a post (by id) —
        the tag itself still exists and stays attached to anything else it's
        on. A tag name that isn't actually attached is silently skipped, not
        an error. Use delete_tag instead to remove a tag everywhere at once."""
        async with session_scope() as session:
            await tags_service.remove_tags(session, target_type, target_id, tags)

    @mcp.tool()
    async def list_tags() -> list[dict[str, Any]]:
        """List every tag that exists in the library. Call this before tagging
        a batch of photos so you reuse existing tag names (e.g. 'cat') instead
        of creating near-duplicates ('cats', 'kitten') for the same thing."""
        async with session_scope() as session:
            result = await tags_service.list_tags(session)
            return [t.model_dump(mode="json") for t in result]

    @mcp.tool()
    async def rename_tag(tag_id_or_name: str, new_name: str) -> dict[str, Any]:
        """Rename a tag everywhere it's used (by id or its current name).
        Fails if another tag already has `new_name` — merge isn't supported,
        so free the name first (rename or delete the other tag) if you need to
        combine two tags that ended up meaning the same thing."""
        async with session_scope() as session:
            result = await tags_service.rename_tag(session, tag_id_or_name, new_name)
            return result.model_dump(mode="json")

    @mcp.tool()
    async def delete_tag(tag_id_or_name: str) -> None:
        """Delete a tag entirely (by id or name) — every photo/post tagged with
        it loses the tag. Unlike delete_photo/delete_post (deliberately not
        exposed to MCP at all), this is considered low-stakes enough to allow:
        undoing a bad tag just means re-tagging, not losing a photo or post."""
        async with session_scope() as session:
            await tags_service.delete_tag(session, tag_id_or_name)

    @mcp.tool()
    async def list_section_templates() -> list[dict[str, Any]]:
        """List the configured section templates (e.g. 'My Notes', 'Tips to Improve')."""
        async with session_scope() as session:
            result = await section_templates.list_section_templates(session)
            return [t.model_dump(mode="json") for t in result]

    @mcp.tool()
    async def create_section_template(key: str, label: str) -> dict[str, Any]:
        """Add a new section template that posts can then be written into."""
        async with session_scope() as session:
            result = await section_templates.create_section_template(
                session, SectionTemplateCreate(key=key, label=label)
            )
            return result.model_dump(mode="json")

    @mcp.tool()
    async def search_posts(
        query: str | None = None,
        tags: list[str] | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> list[dict[str, Any]]:
        """Full-text search over post titles/sections/tags (§7), plus tag/date filters."""
        async with session_scope() as session:
            result = await search_service.search_posts(
                session, query=query, tags=tags, date_from=date_from, date_to=date_to
            )
            return [r.model_dump(mode="json") for r in result]
