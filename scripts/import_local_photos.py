"""CLI wrapper around core.services.ingestion.local's import function.

Run via:
    cd backend && uv run python ../scripts/import_local_photos.py <path> [<path> ...]

Each path may be a single image file or a directory (scanned non-recursively for
common image extensions).
"""

import argparse
import asyncio
import sys
from collections.abc import Iterable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from core.db import get_session_factory  # noqa: E402
from core.services.ingestion.local import import_local_photo  # noqa: E402

_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff"}


def _iter_image_paths(inputs: Iterable[str]) -> Iterable[Path]:
    for raw in inputs:
        path = Path(raw)
        if path.is_dir():
            yield from (
                p for p in sorted(path.iterdir()) if p.suffix.lower() in _IMAGE_EXTENSIONS
            )
        elif path.is_file():
            yield path
        else:
            print(f"skipping {path}: not a file or directory", file=sys.stderr)


async def _run(paths: list[str]) -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        for path in _iter_image_paths(paths):
            photo = await import_local_photo(session, path)
            print(f"{path} -> {photo.short_code} ({photo.id})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", help="image file(s) or director(y/ies) to import")
    args = parser.parse_args()
    asyncio.run(_run(args.paths))


if __name__ == "__main__":
    main()
