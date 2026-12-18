import base64
import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pillow_heif
import rawpy
from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError

from core.services import storage

# Pillow has no built-in HEIC/HEIF decoder — this registers one so Image.open()
# can read the format iPhones default to. Must happen before any Image.open()
# call in this module.
pillow_heif.register_heif_opener()

THUMB_MAX_EDGE = 480
MEDIUM_MAX_EDGE = 1600
LQIP_MAX_EDGE = 20

# Camera RAW sensor data needs rawpy (LibRaw), not Pillow, to decode at all —
# routing below is by extension, not a failed Image.open() probe, so a RAW
# file is never misdecoded as a corrupt "regular" image.
RAW_EXTENSIONS = frozenset(storage.RAW_MIME_BY_EXTENSION)


def _is_raw(path: Path) -> bool:
    return path.suffix.lower() in RAW_EXTENSIONS


def _decode_raw_to_pil(path: Path) -> Image.Image:
    """RAW sensor data isn't directly displayable pixels — extract the
    camera's own embedded JPEG preview (near-instant, no demosaic) when one
    exists, since it's plenty of resolution for a ~1600px 'medium' derivative.
    Only falls back to a full postprocess() demosaic (multi-second, CPU-heavy)
    for the rare RAW file with no usable embedded preview. Either way the
    result is already right-side-up — unlike JPEG/HEIC's EXIF orientation
    tag, there's no separate un-rotation step needed here."""
    # rawpy's __init__.py doesn't declare these as an explicit re-export
    # (no __all__), which mypy's strict mode flags even though they exist
    # and work fine at runtime.
    thumbnail_error = (
        rawpy.LibRawNoThumbnailError,  # type: ignore[attr-defined]
        rawpy.LibRawUnsupportedThumbnailError,  # type: ignore[attr-defined]
    )
    with rawpy.imread(str(path)) as raw:
        try:
            thumb = raw.extract_thumb()
        except thumbnail_error:
            thumb = None

        if thumb is not None and thumb.format == rawpy.ThumbFormat.JPEG:  # type: ignore[attr-defined]
            return Image.open(io.BytesIO(thumb.data)).convert("RGB")
        if thumb is not None and thumb.format == rawpy.ThumbFormat.BITMAP:  # type: ignore[attr-defined]
            return Image.fromarray(thumb.data)  # type: ignore[arg-type]
        return Image.fromarray(raw.postprocess())


@dataclass
class ExifData:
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


@dataclass
class DerivativeSet:
    thumb_path: Path
    medium_path: Path
    lqip_base64: str
    width: int
    height: int


def _ratio_to_float(value: object) -> float | None:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _dms_to_decimal(dms: Sequence[object], ref: str) -> float | None:
    try:
        degrees, minutes, seconds = (float(v) for v in dms)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    decimal = degrees + minutes / 60 + seconds / 3600
    return -decimal if ref in ("S", "W") else decimal


def _clean_str(value: object) -> str | None:
    """EXIF string fields are often fixed-length and null-padded at the byte
    level (seen on real Fujifilm output, e.g. LensModel = 'XC13-33mm...\\x00\\x00'
    — Pillow decodes the padding as literal NUL characters, and Postgres's UTF8
    columns reject raw 0x00 outright). Strips them, plus incidental whitespace."""
    if value is None:
        return None
    text = str(value).replace("\x00", "").strip()
    return text or None


def extract_exif(path: Path) -> ExifData:
    """Reads EXIF via Pillow. Many camera RAW containers are TIFF-based enough
    that Pillow's generic TIFF reader can still pull the EXIF IFD out even
    though it can't decode the actual sensor pixels — so this is attempted
    for RAW files too rather than skipped outright. Any format Pillow can't
    open at all (and any other decode failure) falls back to returning empty
    data rather than failing the import — EXIF is best-effort metadata, not
    required for a photo to be importable."""
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            if not exif:
                return ExifData()

            tags = {ExifTags.TAGS.get(k, k): v for k, v in exif.items()}
            exif_ifd = {
                ExifTags.TAGS.get(k, k): v for k, v in exif.get_ifd(ExifTags.IFD.Exif).items()
            }
            gps_ifd = {
                ExifTags.GPSTAGS.get(k, k): v
                for k, v in exif.get_ifd(ExifTags.IFD.GPSInfo).items()
            }
    except (UnidentifiedImageError, OSError):
        return ExifData()

    taken_at = None
    raw_dt = exif_ifd.get("DateTimeOriginal") or tags.get("DateTime")
    if raw_dt:
        try:
            taken_at = datetime.strptime(str(raw_dt), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            taken_at = None

    gps_lat = gps_lng = None
    if "GPSLatitude" in gps_ifd and "GPSLatitudeRef" in gps_ifd:
        gps_lat = _dms_to_decimal(gps_ifd["GPSLatitude"], gps_ifd["GPSLatitudeRef"])
    if "GPSLongitude" in gps_ifd and "GPSLongitudeRef" in gps_ifd:
        gps_lng = _dms_to_decimal(gps_ifd["GPSLongitude"], gps_ifd["GPSLongitudeRef"])

    iso = exif_ifd.get("ISOSpeedRatings") or exif_ifd.get("PhotographicSensitivity")

    return ExifData(
        taken_at=taken_at,
        camera_make=_clean_str(tags.get("Make")),
        camera_model=_clean_str(tags.get("Model")),
        lens=_clean_str(exif_ifd.get("LensModel")),
        focal_length_mm=_ratio_to_float(exif_ifd.get("FocalLength")),
        aperture=_ratio_to_float(exif_ifd.get("FNumber")),
        shutter_speed=str(exif_ifd["ExposureTime"]) if "ExposureTime" in exif_ifd else None,
        iso=int(iso) if iso is not None else None,
        gps_lat=gps_lat,
        gps_lng=gps_lng,
    )


def generate_derivatives(original_path: Path, checksum_sha256: str) -> DerivativeSet:
    """Generates thumb/medium/LQIP alongside the untouched original. The original
    file itself is never opened for writing here — only read — per §3.1's 'same
    definition I uploaded' requirement. Derivatives bake in EXIF orientation (so they
    render upright) via `ImageOps.exif_transpose`; the original's bytes are untouched.
    RAW files are decoded separately (see _decode_raw_to_pil) — rawpy/LibRaw, not
    Pillow, since Pillow has no sensor-data demosaic support at all."""
    if _is_raw(original_path):
        rgb = _decode_raw_to_pil(original_path).convert("RGB")
    else:
        with Image.open(original_path) as raw:
            img = ImageOps.exif_transpose(raw) or raw
            rgb = img.convert("RGB")

    # Reported width/height match the *displayed* (post-rotation) orientation —
    # this is what the frontend reserves aspect-ratio space for, and what the
    # thumb/medium derivatives below actually look like.
    width, height = rgb.size

    thumb_path = storage.derivative_path(checksum_sha256, "thumb")
    thumb_path.parent.mkdir(parents=True, exist_ok=True)
    thumb = rgb.copy()
    thumb.thumbnail((THUMB_MAX_EDGE, THUMB_MAX_EDGE))
    thumb.save(thumb_path, "JPEG", quality=82)

    medium_path = storage.derivative_path(checksum_sha256, "medium")
    medium = rgb.copy()
    medium.thumbnail((MEDIUM_MAX_EDGE, MEDIUM_MAX_EDGE))
    medium.save(medium_path, "JPEG", quality=88)

    lqip = rgb.copy()
    lqip.thumbnail((LQIP_MAX_EDGE, LQIP_MAX_EDGE))
    buf = io.BytesIO()
    lqip.save(buf, "JPEG", quality=40)
    lqip_base64 = f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()}"

    return DerivativeSet(
        thumb_path=thumb_path,
        medium_path=medium_path,
        lqip_base64=lqip_base64,
        width=width,
        height=height,
    )
