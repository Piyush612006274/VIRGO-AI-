"""Validate and normalize chat images before sending them to the vision model."""
import io
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 8_000_000
MAX_PIXELS = 25_000_000


def prepare_image(path: Path) -> bytes:
    path = Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("Image exceeds the 8 MB limit.")
    try:
        with Image.open(path) as image:
            if image.width * image.height > MAX_PIXELS:
                raise ValueError("Image dimensions exceed the 25 megapixel limit.")
            image.seek(0)
            image = ImageOps.exif_transpose(image)
            image.thumbnail((2048, 2048))
            image = image.convert("RGB")
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=90)
            return output.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError) as error:
        raise ValueError("This file is not a supported image.") from error


def analyze_image(path: Path, question: str) -> dict:
    try:
        prepare_image(path)
    except (OSError, ValueError) as error:
        return {"ok": False, "message": f"Could not open image: {error}"}
    return {"ok": False, "message": "Local image understanding is not configured."}
