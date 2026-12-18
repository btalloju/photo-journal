import io
from pathlib import Path

import numpy as np
import pytest
import rawpy
from PIL import Image

from core.services import images
from tests.fixtures.make_fixture_images import (
    make_heic,
    make_jpeg_with_gps,
    make_jpeg_with_null_padded_lens,
    make_plain_jpeg,
    make_png,
    make_rotated_jpeg,
)


class _FakeThumb:
    def __init__(self, thumb_format: object, data: object) -> None:
        self.format = thumb_format
        self.data = data


class _FakeRawPy:
    """Stands in for rawpy's RawPy object — real RAW files can't be
    synthesized in Python (rawpy is read-only), so the LibRaw layer itself
    is faked here; _decode_raw_to_pil's branching logic is what's under
    test, not LibRaw's actual demosaic."""

    def __init__(
        self,
        thumb: _FakeThumb | None = None,
        thumb_error: Exception | None = None,
        postprocess_array: np.ndarray | None = None,
    ) -> None:
        self._thumb = thumb
        self._thumb_error = thumb_error
        self._postprocess_array = postprocess_array

    def __enter__(self) -> "_FakeRawPy":
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def extract_thumb(self) -> _FakeThumb | None:
        if self._thumb_error is not None:
            raise self._thumb_error
        return self._thumb

    def postprocess(self) -> np.ndarray | None:
        return self._postprocess_array


def test_extract_exif_returns_empty_for_no_exif(tmp_path: Path) -> None:
    path = tmp_path / "plain.jpg"
    make_plain_jpeg(path)

    exif = images.extract_exif(path)

    assert exif.taken_at is None
    assert exif.camera_make is None
    assert exif.gps_lat is None


def test_extract_exif_reads_camera_and_gps(tmp_path: Path) -> None:
    path = tmp_path / "gps.jpg"
    make_jpeg_with_gps(path)

    exif = images.extract_exif(path)

    assert exif.camera_make == "Fujifilm"
    assert exif.camera_model == "X-T5"
    assert exif.iso == 400
    assert exif.aperture == 2.8
    assert exif.focal_length_mm == 35.0
    assert exif.taken_at is not None
    assert exif.taken_at.year == 2026
    assert exif.gps_lat is not None
    assert abs(exif.gps_lat - 37.7749) < 0.01
    assert exif.gps_lng is not None
    assert abs(exif.gps_lng - (-122.4194)) < 0.01


def test_extract_exif_strips_null_padding_from_string_fields(tmp_path: Path) -> None:
    """A real inbox import of Fujifilm JPEGs 500'd with
    CharacterNotInRepertoireError: invalid byte sequence for encoding "UTF8": 0x00
    — LensModel came back with ~20 trailing NUL bytes that Postgres rejects outright."""
    path = tmp_path / "fuji.jpg"
    make_jpeg_with_null_padded_lens(path)

    exif = images.extract_exif(path)

    assert exif.lens == "XC13-33mmF3.5-6.3 OIS"
    assert "\x00" not in (exif.lens or "")
    assert exif.camera_make == "FUJIFILM"
    assert exif.camera_model == "X-T30 III"


def test_generate_derivatives_produces_thumb_medium_and_lqip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "core.services.storage.library_root", lambda: tmp_path / "library"
    )
    original = tmp_path / "source.jpg"
    make_plain_jpeg(original, size=(2000, 1000))

    derivatives = images.generate_derivatives(original, "a" * 64)

    assert derivatives.thumb_path.exists()
    assert derivatives.medium_path.exists()
    assert derivatives.width == 2000
    assert derivatives.height == 1000
    assert derivatives.lqip_base64.startswith("data:image/jpeg;base64,")


def test_generate_derivatives_bakes_in_exif_orientation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "core.services.storage.library_root", lambda: tmp_path / "library"
    )
    original = tmp_path / "rotated.jpg"
    make_rotated_jpeg(original, size=(800, 600))

    derivatives = images.generate_derivatives(original, "b" * 64)

    # Orientation 6 (rotate 90) swaps width/height once baked in.
    assert derivatives.width == 600
    assert derivatives.height == 800


def test_generate_derivatives_works_on_non_jpeg_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "core.services.storage.library_root", lambda: tmp_path / "library"
    )
    original = tmp_path / "source.png"
    make_png(original)

    derivatives = images.generate_derivatives(original, "c" * 64)

    assert derivatives.thumb_path.suffix == ".jpg"
    assert derivatives.medium_path.suffix == ".jpg"


def test_extract_exif_works_on_heic(tmp_path: Path) -> None:
    """iPhones default to HEIC — Pillow can't open it at all without the
    pillow_heif plugin registered (a real upload failed on this before the fix)."""
    path = tmp_path / "photo.heic"
    make_heic(path)

    exif = images.extract_exif(path)

    assert exif.taken_at is None  # no EXIF baked into this fixture, just checking it opens


def test_generate_derivatives_works_on_heic_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "core.services.storage.library_root", lambda: tmp_path / "library"
    )
    original = tmp_path / "photo.heic"
    make_heic(original, size=(800, 600))

    derivatives = images.generate_derivatives(original, "d" * 64)

    assert derivatives.thumb_path.exists()
    assert derivatives.width == 800
    assert derivatives.height == 600


def test_is_raw_detects_known_extensions_case_insensitively(tmp_path: Path) -> None:
    assert images._is_raw(tmp_path / "photo.CR2")
    assert images._is_raw(tmp_path / "photo.nef")
    assert images._is_raw(tmp_path / "photo.dng")
    assert not images._is_raw(tmp_path / "photo.jpg")
    assert not images._is_raw(tmp_path / "photo.heic")


def test_decode_raw_to_pil_uses_embedded_jpeg_thumbnail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), color=(10, 20, 30)).save(buf, "JPEG")
    fake = _FakeRawPy(thumb=_FakeThumb(rawpy.ThumbFormat.JPEG, buf.getvalue()))
    monkeypatch.setattr(rawpy, "imread", lambda path: fake)

    img = images._decode_raw_to_pil(tmp_path / "photo.cr2")

    assert img.size == (400, 300)


def test_decode_raw_to_pil_falls_back_to_postprocess_without_embedded_thumbnail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    array = np.zeros((300, 400, 3), dtype=np.uint8)
    fake = _FakeRawPy(thumb_error=rawpy.LibRawNoThumbnailError(), postprocess_array=array)
    monkeypatch.setattr(rawpy, "imread", lambda path: fake)

    img = images._decode_raw_to_pil(tmp_path / "photo.nef")

    # numpy arrays are (height, width, channels) — Pillow's .size is (width, height).
    assert img.size == (400, 300)


def test_generate_derivatives_routes_raw_extension_through_rawpy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "core.services.storage.library_root", lambda: tmp_path / "library"
    )
    monkeypatch.setattr(
        images, "_decode_raw_to_pil", lambda path: Image.new("RGB", (2000, 1000), (50, 60, 70))
    )
    original = tmp_path / "source.cr2"
    original.write_bytes(b"not a real RAW file -- decode is mocked above")

    derivatives = images.generate_derivatives(original, "e" * 64)

    assert derivatives.thumb_path.exists()
    assert derivatives.medium_path.exists()
    assert derivatives.width == 2000
    assert derivatives.height == 1000
    assert derivatives.lqip_base64.startswith("data:image/jpeg;base64,")


def test_extract_exif_returns_empty_for_a_file_pillow_cannot_open(tmp_path: Path) -> None:
    """A real RAW file may or may not be readable by Pillow's generic TIFF
    probe (best-effort) — but a file it flatly can't open at all (corrupt,
    or a RAW variant Pillow doesn't recognize as TIFF-like) must fail soft,
    not raise and abort the whole import."""
    path = tmp_path / "corrupt.cr2"
    path.write_bytes(b"this is not valid image data at all")

    exif = images.extract_exif(path)

    assert exif.taken_at is None
    assert exif.camera_make is None
