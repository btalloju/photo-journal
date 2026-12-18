"""Generates fixture images at test time rather than committing binaries — keeps the
repo diff-friendly and the fixtures obviously reproducible from their generation code."""

from pathlib import Path

import piexif
import pillow_heif
from PIL import Image

pillow_heif.register_heif_opener()


def _deg_to_dms_rational(deg_float: float) -> tuple:
    deg = int(deg_float)
    minutes_float = (deg_float - deg) * 60
    minutes = int(minutes_float)
    seconds = round((minutes_float - minutes) * 60 * 100)
    return ((deg, 1), (minutes, 1), (seconds, 100))


def make_plain_jpeg(path: Path, size: tuple[int, int] = (800, 600)) -> None:
    """No EXIF at all."""
    Image.new("RGB", size, color=(120, 160, 200)).save(path, "JPEG")


def make_jpeg_with_gps(path: Path, size: tuple[int, int] = (800, 600)) -> None:
    exif_dict = {
        "0th": {piexif.ImageIFD.Make: b"Fujifilm", piexif.ImageIFD.Model: b"X-T5"},
        "Exif": {
            piexif.ExifIFD.DateTimeOriginal: b"2026:01:15 17:30:00",
            piexif.ExifIFD.FNumber: (28, 10),
            piexif.ExifIFD.FocalLength: (350, 10),
            piexif.ExifIFD.ISOSpeedRatings: 400,
        },
        "GPS": {
            piexif.GPSIFD.GPSLatitudeRef: b"N",
            piexif.GPSIFD.GPSLatitude: _deg_to_dms_rational(37.7749),
            piexif.GPSIFD.GPSLongitudeRef: b"W",
            piexif.GPSIFD.GPSLongitude: _deg_to_dms_rational(122.4194),
        },
    }
    exif_bytes = piexif.dump(exif_dict)
    Image.new("RGB", size, color=(200, 140, 90)).save(path, "JPEG", exif=exif_bytes)


def make_jpeg_with_null_padded_lens(path: Path, size: tuple[int, int] = (800, 600)) -> None:
    """Real Fujifilm output stores LensModel as a fixed-length field padded with
    trailing NUL bytes, which Pillow decodes as literal '\\x00' characters —
    reproduces the exact bytes that broke a real inbox import (Postgres's UTF8
    columns reject raw 0x00)."""
    exif_dict = {
        "0th": {piexif.ImageIFD.Make: b"FUJIFILM", piexif.ImageIFD.Model: b"X-T30 III"},
        "Exif": {piexif.ExifIFD.LensModel: b"XC13-33mmF3.5-6.3 OIS" + b"\x00" * 21},
    }
    exif_bytes = piexif.dump(exif_dict)
    Image.new("RGB", size, color=(140, 120, 90)).save(path, "JPEG", exif=exif_bytes)


def make_rotated_jpeg(path: Path, size: tuple[int, int] = (800, 600)) -> None:
    """Orientation=6 means 'rotate 90deg CW to display correctly' — Pillow's
    ImageOps.exif_transpose should bake this into thumb/medium derivatives."""
    exif_dict = {"0th": {piexif.ImageIFD.Orientation: 6}}
    exif_bytes = piexif.dump(exif_dict)
    Image.new("RGB", size, color=(90, 200, 140)).save(path, "JPEG", exif=exif_bytes)


def make_png(path: Path, size: tuple[int, int] = (640, 480)) -> None:
    Image.new("RGB", size, color=(60, 60, 60)).save(path, "PNG")


def make_heic(path: Path, size: tuple[int, int] = (800, 600)) -> None:
    """The default photo format on iPhones — Pillow can't open it without the
    pillow_heif plugin registered (see core/services/images.py)."""
    Image.new("RGB", size, color=(180, 120, 60)).save(path, "HEIF")
