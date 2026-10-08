"""Shared photo resizing used by fetch_images.py and new_post.py."""
import io
from pathlib import Path

from PIL import Image, ImageOps

MAX_SIDE = 1600      # longest edge, in pixels
JPEG_QUALITY = 82


def save_web_image(data_or_path, dest, max_side=MAX_SIDE, quality=JPEG_QUALITY):
    """Open an image (bytes or a file path), shrink it to max_side and save it
    to dest. .jpg/.jpeg destinations are saved as JPEG, .png as PNG.
    Returns (width, height)."""
    src = io.BytesIO(data_or_path) if isinstance(data_or_path, (bytes, bytearray)) else data_or_path
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)  # respect the camera's rotation flag
        im.thumbnail((max_side, max_side), Image.LANCZOS)
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        if dest.suffix.lower() in (".jpg", ".jpeg"):
            if im.mode not in ("RGB", "L"):
                bg = Image.new("RGB", im.size, (255, 255, 255))
                rgba = im.convert("RGBA")
                bg.paste(rgba, mask=rgba.split()[-1])
                im = bg
            im.save(tmp, "JPEG", quality=quality, optimize=True, progressive=True)
        else:
            im.save(tmp, "PNG", optimize=True)
        tmp.replace(dest)
        return im.size
