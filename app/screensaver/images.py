"""Turns an original photo into a small, upright JPEG for the tablet."""

from __future__ import annotations

import io
import os
import tempfile
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps

try:  # HEIC/HEIF from phones
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover - optional at runtime
    pass

# Panoramas and scans can be huge; we only ever shrink them.
Image.MAX_IMAGE_PIXELS = 300_000_000

EXIF_IFD = 0x8769
DATE_TIME_ORIGINAL = 0x9003
DATE_TIME_DIGITIZED = 0x9004
DATE_TIME = 0x0132


def taken_date(image: Image.Image) -> str | None:
    """The day the photo was taken, as YYYY-MM-DD, from EXIF. None if unknown."""
    try:
        exif = image.getexif()
    except Exception:
        return None
    sub = exif.get_ifd(EXIF_IFD) if exif else {}
    for value in (sub.get(DATE_TIME_ORIGINAL), sub.get(DATE_TIME_DIGITIZED), exif.get(DATE_TIME) if exif else None):
        parsed = parse_exif_date(value)
        if parsed:
            return parsed
    return None


def parse_exif_date(value) -> str | None:
    if not value:
        return None
    if isinstance(value, bytes):
        value = value.decode("ascii", "ignore")
    text = str(value).strip().replace("\x00", "")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y:%m:%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            day = datetime.strptime(text[: len(datetime(2000, 1, 1).strftime(fmt))], fmt)
        except ValueError:
            continue
        if 1900 < day.year <= datetime.now().year + 1:  # cameras with an unset clock say 0000 or 1970
            return day.strftime("%Y-%m-%d") if day.year != 1970 else None
    return None


def make_small_copy(data: bytes, target: Path, max_size: int, quality: int) -> str | None:
    """Write a resized JPEG of `data` to `target`. Returns the date taken, if known.

    Runs in a worker process. The file appears atomically, so the web server never
    serves a half-written photo.
    """
    with Image.open(io.BytesIO(data)) as image:
        taken = taken_date(image)
        image.draft("RGB", (max_size, max_size))  # fast JPEG decode at reduced size
        image = ImageOps.exif_transpose(image)
        if image.mode not in ("RGB", "L"):
            background = Image.new("RGB", image.size, (0, 0, 0))
            rgba = image.convert("RGBA")
            background.paste(rgba, mask=rgba.getchannel("A"))
            image = background
        image.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        image = image.convert("RGB")

        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as out:
                image.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
            os.replace(tmp, target)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    return taken
