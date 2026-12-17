"""Download verified Pexels photos into an existing local website project."""

import io
import os
import re
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PIL import Image


MAX_BYTES = 10 * 1024 * 1024
_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _downloads_folder() -> Path:
    if os.name == "nt":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, (
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            )) as key:
                value, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
                return Path(os.path.expandvars(value)).resolve()
        except FileNotFoundError:
            pass
    return (Path.home() / "Downloads").resolve()


def download_photo(url: str, project: str, filename: str, *, opener=None) -> dict:
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.netloc != "images.pexels.com"
                or not re.fullmatch(r"/photos/\d+/[A-Za-z0-9_.-]+\.(?:jpeg|jpg|png|webp)", parsed.path)
                or parsed.fragment or len(url) > 2048):
            raise ValueError("Use a direct HTTPS image link from images.pexels.com.")
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,79}", project)
                or project.rstrip() != project
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}\.(?:jpg|jpeg|png|webp)", filename)):
            raise ValueError("Use an existing Downloads project name and a simple image filename.")
        if os.name == "nt" and os.path.isreserved(filename):
            raise ValueError("Choose a different image filename.")
        downloads = _downloads_folder()
        site = downloads / project
        if not site.is_dir() or site.resolve().parent != downloads:
            raise ValueError("The website project must already exist in your Downloads folder.")
        assets = site / "assets" / "images"
        target = assets / filename
        if not target.resolve().is_relative_to(site.resolve()):
            raise ValueError("Image path leaves the website project.")
        if target.exists():
            raise ValueError("An image with that name already exists.")
        request = Request(url, headers={"User-Agent": "VirgoAI/1.0 (website asset downloader)"})
        with (opener or build_opener(_NoRedirect()).open)(request, timeout=15) as response:
            payload = response.read(MAX_BYTES + 1)
        if not payload or len(payload) > MAX_BYTES:
            raise ValueError("Image is empty or exceeds 10 MiB.")
        with Image.open(io.BytesIO(payload)) as photo:
            if photo.format != _FORMATS[Path(filename).suffix] or photo.width * photo.height > 24_000_000:
                raise ValueError("Image format or dimensions do not match the requested file.")
            width, height = photo.size
            photo.verify()
        assets.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as file:
            try:
                file.write(payload)
            except OSError:
                file.close()
                target.unlink(missing_ok=True)
                raise
        return {
            "ok": True, "path": str(target), "relative_src": f"assets/images/{filename}",
            "width": width, "height": height, "bytes": len(payload),
            "license_url": "https://www.pexels.com/license/",
            "message": "Image saved and validated. Browser rendering has not been checked.",
        }
    except (OSError, ValueError, TypeError, Image.DecompressionBombError) as error:
        return {"ok": False, "message": "Image download failed: " + str(error)[:180]}

def open_website_preview(project: str) -> dict:
    """Open an existing Downloads site's entry point using a canonical file URL."""
    import webbrowser

    try:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,79}", project) or project.rstrip() != project:
            raise ValueError("Use an existing Downloads project name.")
        downloads = _downloads_folder()
        site = downloads / project
        entry = site / "index.html"
        if site.resolve().parent != downloads or entry.resolve().parent != site.resolve() or not entry.is_file():
            raise ValueError("No local index.html found in that Downloads project.")
        url = entry.resolve().as_uri()
        if not webbrowser.open(url, new=2):
            raise OSError("No browser accepted the preview URL.")
        return {"ok": True, "url": url, "message": "Browser launch requested. Inspect the page to confirm rendering."}
    except (OSError, ValueError, TypeError) as error:
        return {"ok": False, "message": str(error)[:180]}
