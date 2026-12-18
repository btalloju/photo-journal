from collections.abc import Iterable

from mcp.server.fastmcp import FastMCP
from mcp.server.lowlevel.helper_types import ReadResourceContents
from pydantic import AnyUrl

from core.services import photos, storage
from mcp_server.db import session_scope

_SCHEME = "photo"


async def _load_photo_file(photo_ref: str) -> tuple[bytes, str]:
    async with session_scope() as session:
        photo = await photos.get_photo(session, photo_ref)
        if photo.storage_path is None:
            raise ValueError(f"Photo {photo_ref} has no cached original on disk")
        data = (storage.library_root() / photo.storage_path).read_bytes()
        return data, photo.mime_type


def register_resources(mcp: FastMCP) -> None:
    @mcp.resource(f"{_SCHEME}://{{photo_ref}}")
    async def photo_resource(photo_ref: str) -> bytes:
        """Registered so `photo://{id}` shows up in resource discovery/listing.
        The actual read is intercepted by the override installed below, which sets
        each photo's real mime_type — FastMCP's resource templates only support one
        static mime_type fixed at registration time, which can't work for a photo
        library spanning JPEG/PNG/HEIC/etc."""
        data, _ = await _load_photo_file(photo_ref)
        return data

    _install_dynamic_mime_type_reader(mcp)


def _install_dynamic_mime_type_reader(mcp: FastMCP) -> None:
    # mcp._mcp_server.read_resource is the low-level SDK's untyped decorator
    # factory — reaching past FastMCP's own resource registration (which only
    # supports one static mime_type per template) to get per-photo mime types.
    @mcp._mcp_server.read_resource()  # type: ignore[untyped-decorator, no-untyped-call]
    async def _read_resource(uri: AnyUrl) -> Iterable[ReadResourceContents]:
        if uri.scheme != _SCHEME:
            raise ValueError(f"Unsupported resource scheme: {uri.scheme}")
        photo_ref = uri.host or ""
        data, mime_type = await _load_photo_file(photo_ref)
        return [ReadResourceContents(content=data, mime_type=mime_type)]
