from pathlib import Path

import pytest

from core.models import SourceType
from core.schemas import PhotoCreate
from core.services import photos as photos_service
from mcp_server.db import session_scope
from tests.fixtures.make_fixture_images import make_jpeg_with_gps
from tests.mcp.conftest import mcp_client_session

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("mcp_env")]


@pytest.fixture
def library_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "library"
    root.mkdir()
    monkeypatch.setattr("core.services.storage.library_root", lambda: root)
    return root


async def test_list_tools_matches_spec() -> None:
    """§5.3 lists exactly these tools — this test fails the moment one is renamed,
    removed, or a new one is added without updating the spec/this list."""
    async with mcp_client_session() as client:
        result = await client.list_tools()
    names = {t.name for t in result.tools}
    assert names == {
        "list_photos",
        "get_photo",
        "get_photo_image",
        "rate_photo",
        "critique_photo",
        "search_photos",
        "create_post",
        "get_post",
        "update_post",
        "update_post_section",
        "add_photos_to_post",
        "remove_photo_from_post",
        "add_tags",
        "remove_tags",
        "list_tags",
        "rename_tag",
        "delete_tag",
        "list_section_templates",
        "create_section_template",
        "search_posts",
    }


async def test_list_section_templates() -> None:
    async with mcp_client_session() as client:
        result = await client.call_tool("list_section_templates", {})
    assert result.isError is False
    keys = {t["key"] for t in result.structuredContent["result"]}
    assert {"my_notes", "tips_to_improve"}.issubset(keys)


async def test_create_section_template() -> None:
    async with mcp_client_session() as client:
        result = await client.call_tool(
            "create_section_template", {"key": "gear_used_mcp", "label": "Gear Used"}
        )
    assert result.isError is False
    assert result.structuredContent["key"] == "gear_used_mcp"


async def test_create_and_get_post() -> None:
    async with mcp_client_session() as client:
        created = await client.call_tool(
            "create_post",
            {
                "title": "Golden Hour",
                "post_date": "2026-01-01",
                "sections": {"my_notes": "Beautiful backlit portrait."},
                "tags": ["silhouette"],
            },
        )
        assert created.isError is False
        post_id = created.structuredContent["id"]
        assert created.structuredContent["slug"] == "golden-hour"
        assert len(created.structuredContent["sections"]) == 1
        assert [t["name"] for t in created.structuredContent["tags"]] == ["silhouette"]

        fetched = await client.call_tool("get_post", {"post_id": post_id})
    assert fetched.isError is False
    assert fetched.structuredContent["id"] == post_id


async def test_update_post() -> None:
    async with mcp_client_session() as client:
        created = await client.call_tool(
            "create_post", {"title": "Draft", "post_date": "2026-01-01"}
        )
        post_id = created.structuredContent["id"]

        updated = await client.call_tool(
            "update_post", {"post_id": post_id, "title": "Renamed", "status": "published"}
        )
    assert updated.isError is False
    assert updated.structuredContent["title"] == "Renamed"
    assert updated.structuredContent["status"] == "published"


async def test_update_post_section() -> None:
    async with mcp_client_session() as client:
        created = await client.call_tool(
            "create_post", {"title": "Section Post", "post_date": "2026-01-01"}
        )
        post_id = created.structuredContent["id"]

        result = await client.call_tool(
            "update_post_section",
            {"post_id": post_id, "section_key": "my_notes", "content_markdown": "Hello."},
        )
    assert result.isError is False
    assert result.structuredContent["content_markdown"] == "Hello."


async def test_add_photos_to_post_and_get_photo() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/a.jpg",
                checksum_sha256="a" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        created = await client.call_tool(
            "create_post", {"title": "Photo Post", "post_date": "2026-01-01"}
        )
        post_id = created.structuredContent["id"]

        added = await client.call_tool(
            "add_photos_to_post", {"post_id": post_id, "photo_ids": [photo.short_code]}
        )
        assert added.isError is False
        assert len(added.structuredContent["photos"]) == 1

        fetched_photo = await client.call_tool(
            "get_photo", {"photo_id_or_short_code": photo.short_code}
        )
    assert fetched_photo.isError is False
    assert fetched_photo.structuredContent["id"] == str(photo.id)
    assert fetched_photo.structuredContent["tags"] == []


async def test_lqip_base64_excluded_from_every_photo_bearing_tool_response() -> None:
    """A real 39-photo post's get_post response hit 88KB and overflowed a
    client's tool-result token limit — almost entirely lqip_base64 (a ~1KB
    base64 blur-placeholder, frontend-only, never useful to an MCP client)
    repeated per photo. Covers every tool that returns a photo dict, nested or
    not: get_photo, rate_photo, get_post, create_post, update_post,
    add_photos_to_post."""
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/lqip.jpg",
                checksum_sha256="1" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
                lqip_base64="data:image/jpeg;base64,fakeplaceholderbytes",
            ),
        )
        second_photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/lqip2.jpg",
                checksum_sha256="2" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
                lqip_base64="data:image/jpeg;base64,fakeplaceholderbytes2",
            ),
        )

    async with mcp_client_session() as client:
        fetched_photo = await client.call_tool(
            "get_photo", {"photo_id_or_short_code": photo.short_code}
        )
        assert "lqip_base64" not in fetched_photo.structuredContent

        rated = await client.call_tool(
            "rate_photo", {"photo_id_or_short_code": photo.short_code, "rating": 5}
        )
        assert "lqip_base64" not in rated.structuredContent

        created = await client.call_tool(
            "create_post",
            {"title": "LQIP Check", "post_date": "2026-01-01", "photo_ids": [photo.short_code]},
        )
        post_id = created.structuredContent["id"]
        assert "lqip_base64" not in created.structuredContent["photos"][0]

        fetched_post = await client.call_tool("get_post", {"post_id": post_id})
        assert "lqip_base64" not in fetched_post.structuredContent["photos"][0]

        updated = await client.call_tool("update_post", {"post_id": post_id, "title": "Renamed"})
        assert "lqip_base64" not in updated.structuredContent["photos"][0]

        added = await client.call_tool(
            "add_photos_to_post", {"post_id": post_id, "photo_ids": [second_photo.short_code]}
        )
    assert all("lqip_base64" not in p for p in added.structuredContent["photos"])


async def test_get_post_includes_medium_local_path_per_photo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/f.jpg",
                checksum_sha256="f" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
                medium_path="f1/f1_medium.jpg",
            ),
        )

    monkeypatch.setattr(
        "mcp_server.tools.get_settings",
        lambda: type("S", (), {"photo_library_host_absolute_path": "/Users/x/library"})(),
    )

    async with mcp_client_session() as client:
        created = await client.call_tool(
            "create_post", {"title": "Post With Photo", "post_date": "2026-01-01"}
        )
        post_id = created.structuredContent["id"]
        await client.call_tool(
            "add_photos_to_post", {"post_id": post_id, "photo_ids": [photo.short_code]}
        )

        fetched = await client.call_tool("get_post", {"post_id": post_id})
    assert fetched.isError is False
    [photo_data] = fetched.structuredContent["photos"]
    assert photo_data["medium_local_path"] == "/Users/x/library/f1/f1_medium.jpg"


async def test_get_photo_includes_medium_local_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """A real Claude Desktop chat hit intermittent MCP image-content failures
    (the model saw a text placeholder instead of the actual photo, even though
    the server delivered real bytes both directly and through the mcp-remote
    bridge) — medium_local_path lets it fall back to local file access instead
    of guessing at what's in frame."""
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/e.jpg",
                checksum_sha256="e" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
                medium_path="e1/e1_medium.jpg",
            ),
        )

    monkeypatch.setattr(
        "mcp_server.tools.get_settings",
        lambda: type("S", (), {"photo_library_host_absolute_path": "/Users/x/library"})(),
    )

    async with mcp_client_session() as client:
        result = await client.call_tool(
            "get_photo", {"photo_id_or_short_code": photo.short_code}
        )
    assert result.isError is False
    assert result.structuredContent["medium_local_path"] == "/Users/x/library/e1/e1_medium.jpg"


async def test_add_tags_to_photo() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/b.jpg",
                checksum_sha256="b" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        result = await client.call_tool(
            "add_tags",
            {"target_type": "photo", "target_id": photo.short_code, "tags": ["backlight"]},
        )
    assert result.isError is False
    assert result.structuredContent["result"][0]["name"] == "backlight"


async def test_list_tags_returns_every_tag() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/list-tags.jpg",
                checksum_sha256="1" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        await client.call_tool(
            "add_tags",
            {"target_type": "photo", "target_id": photo.short_code, "tags": ["cat", "sunset"]},
        )
        listed = await client.call_tool("list_tags", {})
    assert listed.isError is False
    names = {t["name"] for t in listed.structuredContent["result"]}
    assert {"cat", "sunset"}.issubset(names)


async def test_remove_tags_unlinks_without_deleting_tag() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/remove-tags.jpg",
                checksum_sha256="2" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        await client.call_tool(
            "add_tags",
            {"target_type": "photo", "target_id": photo.short_code, "tags": ["mislabeled"]},
        )
        removed = await client.call_tool(
            "remove_tags",
            {"target_type": "photo", "target_id": photo.short_code, "tags": ["mislabeled"]},
        )
        assert removed.isError is False

        fetched = await client.call_tool(
            "get_photo", {"photo_id_or_short_code": photo.short_code}
        )
        assert fetched.structuredContent["tags"] == []

        # The tag itself still exists (just unlinked from this photo) — list_tags
        # should still show it, not silently delete an orphaned tag.
        listed = await client.call_tool("list_tags", {})
    assert "mislabeled" in {t["name"] for t in listed.structuredContent["result"]}


async def test_remove_tags_is_idempotent_for_a_tag_never_attached() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/remove-tags-noop.jpg",
                checksum_sha256="3" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        result = await client.call_tool(
            "remove_tags",
            {"target_type": "photo", "target_id": photo.short_code, "tags": ["never-added"]},
        )
    assert result.isError is False


async def test_rename_tag() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/rename-tag.jpg",
                checksum_sha256="4" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        await client.call_tool(
            "add_tags",
            {"target_type": "photo", "target_id": photo.short_code, "tags": ["kitten"]},
        )
        renamed = await client.call_tool(
            "rename_tag", {"tag_id_or_name": "kitten", "new_name": "cat"}
        )
        assert renamed.isError is False
        assert renamed.structuredContent["name"] == "cat"

        fetched = await client.call_tool(
            "get_photo", {"photo_id_or_short_code": photo.short_code}
        )
    assert fetched.structuredContent["tags"] == ["cat"]


async def test_rename_tag_rejects_collision_with_existing_name() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/rename-collision.jpg",
                checksum_sha256="5" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        await client.call_tool(
            "add_tags",
            {"target_type": "photo", "target_id": photo.short_code, "tags": ["alpha", "beta"]},
        )
        result = await client.call_tool(
            "rename_tag", {"tag_id_or_name": "alpha", "new_name": "beta"}
        )
    assert result.isError is True


async def test_delete_tag_removes_it_from_every_photo() -> None:
    async with session_scope() as session:
        photo_a = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/delete-tag-a.jpg",
                checksum_sha256="6" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )
        photo_b = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/delete-tag-b.jpg",
                checksum_sha256="7" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        await client.call_tool(
            "add_tags",
            {"target_type": "photo", "target_id": photo_a.short_code, "tags": ["temp"]},
        )
        await client.call_tool(
            "add_tags",
            {"target_type": "photo", "target_id": photo_b.short_code, "tags": ["temp"]},
        )
        deleted = await client.call_tool("delete_tag", {"tag_id_or_name": "temp"})
        assert deleted.isError is False

        fetched_a = await client.call_tool(
            "get_photo", {"photo_id_or_short_code": photo_a.short_code}
        )
        fetched_b = await client.call_tool(
            "get_photo", {"photo_id_or_short_code": photo_b.short_code}
        )
        listed = await client.call_tool("list_tags", {})
    assert fetched_a.structuredContent["tags"] == []
    assert fetched_b.structuredContent["tags"] == []
    assert "temp" not in {t["name"] for t in listed.structuredContent["result"]}


async def test_remove_photo_from_post() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/remove-from-post.jpg",
                checksum_sha256="8" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        created = await client.call_tool(
            "create_post", {"title": "Remove Photo Test", "post_date": "2026-01-01"}
        )
        post_id = created.structuredContent["id"]
        await client.call_tool(
            "add_photos_to_post", {"post_id": post_id, "photo_ids": [photo.short_code]}
        )

        removed = await client.call_tool(
            "remove_photo_from_post",
            {"post_id": post_id, "photo_id_or_short_code": photo.short_code},
        )
        assert removed.isError is False
        assert removed.structuredContent["photos"] == []

        # The photo itself still exists, just detached from this post.
        fetched = await client.call_tool(
            "get_photo", {"photo_id_or_short_code": photo.short_code}
        )
    assert fetched.isError is False
    assert fetched.structuredContent["posts"] == []


async def test_list_photos_and_search_photos() -> None:
    async with session_scope() as session:
        await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/c.jpg",
                checksum_sha256="c" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
                camera_make="Fujifilm",
            ),
        )

    async with mcp_client_session() as client:
        listed = await client.call_tool("list_photos", {})
        assert listed.isError is False
        assert any(p["tags"] == [] for p in listed.structuredContent["result"])
        # Without camera_make/model/lens in the summary, a critique written
        # from list_photos alone (no per-photo get_photo call) had no way to
        # know what camera took the shot — regression test for that gap.
        assert any(p["camera_make"] == "Fujifilm" for p in listed.structuredContent["result"])

        searched = await client.call_tool("search_photos", {"query": "Fujifilm"})
    assert searched.isError is False
    assert len(searched.structuredContent["result"]) >= 1
    assert searched.structuredContent["result"][0]["camera_make"] == "Fujifilm"


async def test_list_photos_filters_by_post_id() -> None:
    async with session_scope() as session:
        in_post = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/d.jpg",
                checksum_sha256="d" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        created = await client.call_tool(
            "create_post", {"title": "MCP Post ID Filter", "post_date": "2026-01-01"}
        )
        post_id = created.structuredContent["id"]
        await client.call_tool(
            "add_photos_to_post", {"post_id": post_id, "photo_ids": [in_post.short_code]}
        )

        scoped = await client.call_tool("list_photos", {"post_id": post_id})
    assert scoped.isError is False
    assert [p["short_code"] for p in scoped.structuredContent["result"]] == [in_post.short_code]


async def test_list_photos_paginates_with_limit_and_offset() -> None:
    """The batching workflow for large posts (100s of photos) — see
    list_photos's docstring — depends on limit/offset actually working on the
    MCP tool, not just the underlying service function."""
    async with session_scope() as session:
        for i in range(5):
            await photos_service.create_photo(
                session,
                PhotoCreate(
                    source_type=SourceType.local,
                    source_ref=f"inbox/page{i}.jpg",
                    checksum_sha256=str(i) * 64,
                    mime_type="image/jpeg",
                    width=10,
                    height=10,
                ),
            )

    async with mcp_client_session() as client:
        first_page = await client.call_tool("list_photos", {"limit": 2, "offset": 0})
        second_page = await client.call_tool("list_photos", {"limit": 2, "offset": 2})
    assert first_page.isError is False
    assert second_page.isError is False
    assert len(first_page.structuredContent["result"]) == 2
    assert len(second_page.structuredContent["result"]) == 2
    first_ids = {p["id"] for p in first_page.structuredContent["result"]}
    second_ids = {p["id"] for p in second_page.structuredContent["result"]}
    assert first_ids.isdisjoint(second_ids)


async def test_rate_photo() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/g.jpg",
                checksum_sha256="g" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        rated = await client.call_tool(
            "rate_photo", {"photo_id_or_short_code": photo.short_code, "rating": 7.5}
        )
        assert rated.isError is False
        assert rated.structuredContent["rating"] == 7.5

        listed = await client.call_tool("list_photos", {})
    assert any(
        p["short_code"] == photo.short_code and p["rating"] == 7.5
        for p in listed.structuredContent["result"]
    )


async def test_rate_photo_rejects_out_of_range() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/h.jpg",
                checksum_sha256="h" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        result = await client.call_tool(
            "rate_photo", {"photo_id_or_short_code": photo.short_code, "rating": 11}
        )
    assert result.isError is True


async def test_critique_photo() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/i.jpg",
                checksum_sha256="i" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        critiqued = await client.call_tool(
            "critique_photo",
            {
                "photo_id_or_short_code": photo.short_code,
                "critique_markdown": "Strong leading lines pulling the eye to the subject.",
            },
        )
        assert critiqued.isError is False
        assert (
            critiqued.structuredContent["critique_markdown"]
            == "Strong leading lines pulling the eye to the subject."
        )

        fetched = await client.call_tool(
            "get_photo", {"photo_id_or_short_code": photo.short_code}
        )
    assert (
        fetched.structuredContent["critique_markdown"]
        == "Strong leading lines pulling the eye to the subject."
    )


async def test_critique_photo_with_title() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/j.jpg",
                checksum_sha256="j" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        critiqued = await client.call_tool(
            "critique_photo",
            {
                "photo_id_or_short_code": photo.short_code,
                "critique_markdown": "Tight, clean crop on the subject.",
                "critique_title": "cat statue, tight portrait crop",
            },
        )
    assert critiqued.isError is False
    assert critiqued.structuredContent["critique_title"] == "cat statue, tight portrait crop"


async def test_critique_photo_refuses_to_overwrite_existing_critique() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/k.jpg",
                checksum_sha256="k" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        first = await client.call_tool(
            "critique_photo",
            {
                "photo_id_or_short_code": photo.short_code,
                "critique_markdown": "Original write-up.",
                "critique_title": "original title",
            },
        )
        assert first.isError is False

        second = await client.call_tool(
            "critique_photo",
            {
                "photo_id_or_short_code": photo.short_code,
                "critique_markdown": "Replacement write-up.",
            },
        )
        assert second.isError is True
        assert "replace=True" in second.content[0].text

        fetched = await client.call_tool(
            "get_photo", {"photo_id_or_short_code": photo.short_code}
        )
    assert fetched.structuredContent["critique_markdown"] == "Original write-up."
    assert fetched.structuredContent["critique_title"] == "original title"


async def test_critique_photo_replace_true_overwrites_existing_critique() -> None:
    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/l.jpg",
                checksum_sha256="l" * 64,
                mime_type="image/jpeg",
                width=10,
                height=10,
            ),
        )

    async with mcp_client_session() as client:
        await client.call_tool(
            "critique_photo",
            {"photo_id_or_short_code": photo.short_code, "critique_markdown": "Original."},
        )
        replaced = await client.call_tool(
            "critique_photo",
            {
                "photo_id_or_short_code": photo.short_code,
                "critique_markdown": "Revised.",
                "replace": True,
            },
        )
    assert replaced.isError is False
    assert replaced.structuredContent["critique_markdown"] == "Revised."


async def test_search_posts() -> None:
    async with mcp_client_session() as client:
        await client.call_tool(
            "create_post",
            {
                "title": "Backlit Portrait",
                "post_date": "2026-01-01",
                "sections": {"my_notes": "Rim light and silhouette."},
            },
        )

        result = await client.call_tool("search_posts", {"query": "silhouette"})
    assert result.isError is False
    assert len(result.structuredContent["result"]) == 1


async def test_get_photo_image_returns_medium_derivative_bytes(library_root: Path) -> None:
    medium_relative = "d/d.jpg"
    medium_path = library_root / medium_relative
    medium_path.parent.mkdir(parents=True)
    make_jpeg_with_gps(medium_path)

    async with session_scope() as session:
        photo = await photos_service.create_photo(
            session,
            PhotoCreate(
                source_type=SourceType.local,
                source_ref="inbox/d.heic",
                checksum_sha256="d" * 64,
                mime_type="image/heic",
                width=10,
                height=10,
                medium_path=medium_relative,
            ),
        )

    async with mcp_client_session() as client:
        result = await client.call_tool(
            "get_photo_image", {"photo_id_or_short_code": photo.short_code}
        )
    assert result.isError is False
    [image_content] = result.content
    assert image_content.type == "image"
    assert image_content.mimeType == "image/jpeg"
    assert image_content.data
