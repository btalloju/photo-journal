import mimetypes
from pathlib import Path
from typing import Literal

from core.config import get_settings

# Camera RAW extension -> mime type. Python's stdlib `mimetypes` module doesn't
# know any of these (guess_type returns None), so local.py falls back to this
# map explicitly rather than mislabeling every RAW import as
# application/octet-stream, which would make extension_for_mime() below store
# it as a meaningless ".bin" file and break images.py's extension-based
# RAW-vs-Pillow decode routing.
RAW_MIME_BY_EXTENSION = {
    ".cr2": "image/x-canon-cr2",
    ".cr3": "image/x-canon-cr3",
    ".nef": "image/x-nikon-nef",
    ".arw": "image/x-sony-arw",
    ".dng": "image/x-adobe-dng",
    ".rw2": "image/x-panasonic-rw2",
    ".orf": "image/x-olympus-orf",
    ".raf": "image/x-fuji-raf",
    ".pef": "image/x-pentax-pef",
}


def mime_for_extension(extension: str) -> str | None:
    return RAW_MIME_BY_EXTENSION.get(extension.lower())


# Deterministic, not left to the system's installed mimetypes database (which can
# vary by platform/version and sometimes maps image/jpeg to ".jpe").
_EXTENSION_BY_MIME = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/heic": ".heic",
    "image/heif": ".heif",
    "image/tiff": ".tiff",
    **{mime: ext for ext, mime in RAW_MIME_BY_EXTENSION.items()},
}


def extension_for_mime(mime_type: str) -> str:
    return _EXTENSION_BY_MIME.get(mime_type) or (mimetypes.guess_extension(mime_type) or ".bin")


def library_root() -> Path:
    return Path(get_settings().photo_library_host_path)


def path_for_checksum(checksum_sha256: str, mime_type: str) -> Path:
    """Content-addressed path for an original file: library/{sha256[:2]}/{sha256}{ext}."""
    ext = extension_for_mime(mime_type)
    return library_root() / checksum_sha256[:2] / f"{checksum_sha256}{ext}"


def derivative_path(checksum_sha256: str, kind: Literal["thumb", "medium"]) -> Path:
    """Derivatives are always re-encoded to JPEG regardless of the original's format."""
    return library_root() / checksum_sha256[:2] / f"{checksum_sha256}_{kind}.jpg"


def media_url(relative_path: str) -> str:
    """Absolute URL for a library-relative path, served by the API's `/media` static
    mount (see api/main.py). Used wherever a client (MCP tool response, frontend)
    needs a fetchable URL rather than a filesystem path."""
    return f"{get_settings().api_base_url}/media/{relative_path}"
