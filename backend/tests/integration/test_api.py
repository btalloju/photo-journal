import io
import zipfile
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from api.main import app
from core.db import get_session

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def client(
    engine: AsyncEngine, db_session: None
) -> AsyncGenerator[AsyncClient, None]:
    """One override per test, backed by the same testcontainer engine `db_session`
    already depends on — piggybacking on `db_session` here means its post-test
    TRUNCATE also cleans up whatever this client's requests wrote."""
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_session() -> AsyncGenerator[object, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _create_photo(client: AsyncClient, checksum: str, **overrides: object) -> dict:
    body = {
        "source_type": "local",
        "source_ref": f"inbox/{checksum}.jpg",
        "checksum_sha256": checksum,
        "mime_type": "image/jpeg",
        "width": 100,
        "height": 100,
        **overrides,
    }
    resp = await client.post("/api/v1/photos", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture
def library_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "library"
    root.mkdir()
    monkeypatch.setattr("core.services.storage.library_root", lambda: root)
    return root


async def test_create_and_list_and_get_photo(client: AsyncClient) -> None:
    created = await _create_photo(client, "1" * 64)

    listed = await client.get("/api/v1/photos")
    assert listed.status_code == 200
    assert any(p["id"] == created["id"] for p in listed.json())

    by_id = await client.get(f"/api/v1/photos/{created['id']}")
    assert by_id.status_code == 200

    by_short_code = await client.get(f"/api/v1/photos/{created['short_code']}")
    assert by_short_code.status_code == 200
    assert by_short_code.json()["id"] == created["id"]


async def test_get_photo_not_found_returns_404(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/photos/ZZZZ")
    assert resp.status_code == 404


async def test_patch_photo_sets_rating(client: AsyncClient) -> None:
    created = await _create_photo(client, "9" * 64)

    resp = await client.patch(f"/api/v1/photos/{created['id']}", json={"rating": 7.5})
    assert resp.status_code == 200, resp.text
    assert resp.json()["rating"] == 7.5

    fetched = await client.get(f"/api/v1/photos/{created['id']}")
    assert fetched.json()["rating"] == 7.5


async def test_patch_photo_rejects_out_of_range_rating(client: AsyncClient) -> None:
    created = await _create_photo(client, "8" * 64)

    resp = await client.patch(f"/api/v1/photos/{created['id']}", json={"rating": 11})
    assert resp.status_code == 422


async def test_patch_photo_sets_critique(client: AsyncClient) -> None:
    created = await _create_photo(client, "c1" + "0" * 62)

    resp = await client.patch(
        f"/api/v1/photos/{created['id']}", json={"critique_markdown": "Nice use of negative space."}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["critique_markdown"] == "Nice use of negative space."

    fetched = await client.get(f"/api/v1/photos/{created['id']}")
    assert fetched.json()["critique_markdown"] == "Nice use of negative space."


async def test_patch_photo_sets_critique_title(client: AsyncClient) -> None:
    created = await _create_photo(client, "c2" + "0" * 62)

    resp = await client.patch(
        f"/api/v1/photos/{created['id']}", json={"critique_title": "warm evening stall"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["critique_title"] == "warm evening stall"


async def test_list_photos_sort_by_rating(client: AsyncClient) -> None:
    low = await _create_photo(client, "a" * 64)
    high = await _create_photo(client, "b" * 64)
    await client.patch(f"/api/v1/photos/{low['id']}", json={"rating": 3})
    await client.patch(f"/api/v1/photos/{high['id']}", json={"rating": 9})

    resp = await client.get("/api/v1/photos", params={"sort": "rating_desc"})
    assert resp.status_code == 200
    ids = [p["id"] for p in resp.json()]
    # The unrated photo(s) created by other tests in this run sort last —
    # just check high comes before low among the two we set.
    assert ids.index(high["id"]) < ids.index(low["id"])


async def test_download_photos_returns_zip_of_originals(
    client: AsyncClient, library_root: Path
) -> None:
    original = library_root / "z1" / "z1.jpg"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"original bytes")
    created = await _create_photo(
        client, "z" * 64, source_ref="inbox/z1.jpg", storage_path="z1/z1.jpg"
    )

    resp = await client.get("/api/v1/photos/download", params={"photo_ids": [created["id"]]})

    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/zip"
    assert "attachment" in resp.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zip_file:
        assert zip_file.namelist() == [f"{created['short_code']}.jpg"]
        assert zip_file.read(f"{created['short_code']}.jpg") == b"original bytes"


async def test_list_photos_filters_by_post_id(client: AsyncClient) -> None:
    in_post = await _create_photo(client, "c" * 64)
    not_in_post = await _create_photo(client, "d" * 64)
    post_resp = await client.post(
        "/api/v1/posts",
        json={
            "title": "Post ID Filter Test",
            "post_date": "2026-01-01",
            "photo_ids": [in_post["id"]],
        },
    )
    post_id = post_resp.json()["id"]

    resp = await client.get("/api/v1/photos", params={"post_id": post_id})
    assert resp.status_code == 200
    ids = {p["id"] for p in resp.json()}
    assert ids == {in_post["id"]}
    assert not_in_post["id"] not in ids


async def test_create_list_get_patch_delete_post(client: AsyncClient) -> None:
    created_resp = await client.post(
        "/api/v1/posts", json={"title": "Golden Hour", "post_date": "2026-01-01"}
    )
    assert created_resp.status_code == 201, created_resp.text
    post = created_resp.json()

    listed = await client.get("/api/v1/posts")
    assert any(p["id"] == post["id"] for p in listed.json())

    fetched = await client.get(f"/api/v1/posts/{post['id']}")
    assert fetched.status_code == 200

    patched = await client.patch(f"/api/v1/posts/{post['id']}", json={"title": "Renamed"})
    assert patched.status_code == 200
    assert patched.json()["title"] == "Renamed"

    deleted = await client.delete(f"/api/v1/posts/{post['id']}")
    assert deleted.status_code == 204

    gone = await client.get(f"/api/v1/posts/{post['id']}")
    assert gone.status_code == 404


async def test_update_post_section(client: AsyncClient) -> None:
    post = (
        await client.post(
            "/api/v1/posts", json={"title": "Section Post", "post_date": "2026-01-01"}
        )
    ).json()

    resp = await client.put(
        f"/api/v1/posts/{post['id']}/sections/my_notes",
        json={"content_markdown": "First note.", "mode": "replace"},
    )
    assert resp.status_code == 200
    assert resp.json()["content_markdown"] == "First note."


async def _ensure_ai_notes_template(client: AsyncClient) -> None:
    """Unlike my_notes/tips_to_improve, ai_notes isn't seeded by the initial
    migration — created ad hoc via create_section_template in real usage.
    section_templates isn't truncated between tests (shared across the whole
    run), so check before creating rather than risk a duplicate-key error."""
    existing = await client.get("/api/v1/section-templates")
    if any(t["key"] == "ai_notes" for t in existing.json()):
        return
    resp = await client.post(
        "/api/v1/section-templates", json={"key": "ai_notes", "label": "AI Notes", "position": 2}
    )
    assert resp.status_code == 201, resp.text


async def test_update_post_section_rejects_embedded_photo_critique_returns_422(
    client: AsyncClient,
) -> None:
    await _ensure_ai_notes_template(client)
    post = (
        await client.post(
            "/api/v1/posts", json={"title": "Guard REST Post", "post_date": "2026-01-01"}
        )
    ).json()
    photo = await _create_photo(client, "d1" + "0" * 62)
    await client.post(f"/api/v1/posts/{post['id']}/photos", json={"photo_ids": [photo["id"]]})

    resp = await client.put(
        f"/api/v1/posts/{post['id']}/sections/ai_notes",
        json={
            "content_markdown": f"### {photo['short_code']} — a photo\n\nSome critique text.",
            "mode": "replace",
        },
    )
    assert resp.status_code == 422


async def test_add_and_remove_photo_on_post(client: AsyncClient) -> None:
    post = (
        await client.post(
            "/api/v1/posts", json={"title": "Photo Post", "post_date": "2026-01-01"}
        )
    ).json()
    photo = await _create_photo(client, "2" * 64)

    added = await client.post(
        f"/api/v1/posts/{post['id']}/photos", json={"photo_ids": [photo["id"]]}
    )
    assert added.status_code == 200
    assert len(added.json()["photos"]) == 1

    removed = await client.delete(f"/api/v1/posts/{post['id']}/photos/{photo['id']}")
    assert removed.status_code == 200
    assert len(removed.json()["photos"]) == 0


async def test_create_and_list_tags(client: AsyncClient) -> None:
    created = await client.post(
        "/api/v1/tags", json={"name": "backlight", "kind": "technique"}
    )
    assert created.status_code == 201, created.text

    listed = await client.get("/api/v1/tags")
    assert any(t["name"] == "backlight" for t in listed.json())


async def test_add_tags_to_post_and_photo(client: AsyncClient) -> None:
    post = (
        await client.post(
            "/api/v1/posts", json={"title": "Tagged Post", "post_date": "2026-01-01"}
        )
    ).json()
    photo = await _create_photo(client, "3" * 64)

    post_tags = await client.post(
        f"/api/v1/posts/{post['id']}/tags", json={"tags": ["mood:calm"]}
    )
    assert post_tags.status_code == 200
    assert post_tags.json()[0]["name"] == "mood:calm"

    photo_tags = await client.post(
        f"/api/v1/photos/{photo['id']}/tags", json={"tags": ["subject:tree"]}
    )
    assert photo_tags.status_code == 200
    assert photo_tags.json()[0]["name"] == "subject:tree"


async def test_remove_tag_from_photo_and_post(client: AsyncClient) -> None:
    post = (
        await client.post(
            "/api/v1/posts", json={"title": "Untag Post", "post_date": "2026-01-01"}
        )
    ).json()
    photo = await _create_photo(client, "6" * 64)
    await client.post(f"/api/v1/posts/{post['id']}/tags", json={"tags": ["temp"]})
    await client.post(f"/api/v1/photos/{photo['id']}/tags", json={"tags": ["temp"]})

    photo_resp = await client.delete(f"/api/v1/photos/{photo['id']}/tags/temp")
    assert photo_resp.status_code == 204
    post_resp = await client.delete(f"/api/v1/posts/{post['id']}/tags/temp")
    assert post_resp.status_code == 204

    fetched_photo = await client.get(f"/api/v1/photos/{photo['id']}")
    fetched_post = await client.get(f"/api/v1/posts/{post['id']}")
    assert fetched_photo.json()["tags"] == []
    assert fetched_post.json()["tags"] == []

    # The tag itself still exists — this was an unlink, not a delete.
    all_tags = await client.get("/api/v1/tags")
    assert any(t["name"] == "temp" for t in all_tags.json())


async def test_rename_and_delete_tag(client: AsyncClient) -> None:
    photo = await _create_photo(client, "7" * 64)
    await client.post(f"/api/v1/photos/{photo['id']}/tags", json={"tags": ["kitten"]})

    renamed = await client.patch("/api/v1/tags/kitten", json={"name": "cat"})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "cat"

    deleted = await client.delete("/api/v1/tags/cat")
    assert deleted.status_code == 204

    fetched = await client.get(f"/api/v1/photos/{photo['id']}")
    assert fetched.json()["tags"] == []


async def test_rename_tag_conflict_returns_409(client: AsyncClient) -> None:
    photo = await _create_photo(client, "e" * 64)
    await client.post(
        f"/api/v1/photos/{photo['id']}/tags", json={"tags": ["alpha", "beta"]}
    )

    conflict = await client.patch("/api/v1/tags/alpha", json={"name": "beta"})
    assert conflict.status_code == 409


async def test_remove_photo_from_post_endpoint(client: AsyncClient) -> None:
    photo = await _create_photo(client, "f" * 64)
    post = (
        await client.post(
            "/api/v1/posts",
            json={
                "title": "Detach Endpoint Post",
                "post_date": "2026-01-01",
                "photo_ids": [photo["id"]],
            },
        )
    ).json()

    resp = await client.delete(f"/api/v1/posts/{post['id']}/photos/{photo['id']}")
    assert resp.status_code == 200
    assert resp.json()["photos"] == []


async def test_list_create_and_update_section_templates(client: AsyncClient) -> None:
    listed = await client.get("/api/v1/section-templates")
    assert listed.status_code == 200
    keys = {t["key"] for t in listed.json()}
    assert {"my_notes", "tips_to_improve"}.issubset(keys)

    created = await client.post(
        "/api/v1/section-templates",
        json={"key": "gear_used_api", "label": "Gear Used", "position": 5},
    )
    assert created.status_code == 201, created.text
    template_id = created.json()["id"]

    updated = await client.patch(
        f"/api/v1/section-templates/{template_id}", json={"label": "Equipment"}
    )
    assert updated.status_code == 200
    assert updated.json()["label"] == "Equipment"


async def test_search_endpoint(client: AsyncClient) -> None:
    await client.post(
        "/api/v1/posts",
        json={
            "title": "Golden Hour",
            "post_date": "2026-01-01",
            "sections": {"my_notes": "Beautiful backlit portrait."},
            "tags": ["silhouette"],
        },
    )

    by_query = await client.get("/api/v1/search", params={"q": "backlit"})
    assert by_query.status_code == 200
    assert len(by_query.json()["posts"]) == 1
    assert by_query.json()["photos"] == []

    by_tag = await client.get("/api/v1/search", params={"tags": ["silhouette"]})
    assert len(by_tag.json()["posts"]) == 1


async def test_search_endpoint_includes_photos_matched_by_tag(client: AsyncClient) -> None:
    photo = await _create_photo(client, "5" * 64)
    await client.post(
        f"/api/v1/photos/{photo['id']}/tags",
        json={"tags": ["sunset"]},
    )

    by_query = await client.get("/api/v1/search", params={"q": "sunset"})
    assert by_query.status_code == 200
    assert by_query.json()["posts"] == []
    assert [p["id"] for p in by_query.json()["photos"]] == [photo["id"]]

    by_tag = await client.get("/api/v1/search", params={"tags": ["sunset"]})
    assert [p["id"] for p in by_tag.json()["photos"]] == [photo["id"]]
