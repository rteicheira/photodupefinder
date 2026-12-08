"""Opening images of every supported format, and computing fingerprints.

Formats: JPEG, PNG, GIF, BMP, TIFF, WEBP, AVIF (built into Pillow 11.3+),
HEIC/HEIF (pillow-heif), and camera RAW files such as CR2/NEF/ARW/DNG
(rawpy, using the preview JPEG the camera embeds in the file).
"""
from __future__ import annotations

import hashlib
import io
import os

import numpy as np
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = None  # big panoramas are fine, we only read them

try:  # HEIC / HEIF (iPhone photos)
    import pillow_heif

    pillow_heif.register_heif_opener()
    HAVE_HEIF = True
except Exception:  # pragma: no cover - optional
    HAVE_HEIF = False

try:  # camera RAW
    import rawpy

    HAVE_RAW = True
except Exception:  # pragma: no cover - optional
    HAVE_RAW = False

STANDARD_EXTS = {
    ".jpg", ".jpeg", ".jpe", ".jfif",
    ".png", ".gif", ".bmp", ".dib",
    ".tif", ".tiff",
    ".webp", ".avif",
}
HEIF_EXTS = {".heic", ".heif", ".hif"}
RAW_EXTS = {".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2", ".raf", ".pef", ".srw"}


def supported_extensions() -> set[str]:
    exts = set(STANDARD_EXTS)
    if HAVE_HEIF:
        exts |= HEIF_EXTS
    if HAVE_RAW:
        exts |= RAW_EXTS
    return exts


# LibRaw's `flip` value (the camera's orientation) -> how to turn the picture upright.
_RAW_FLIP = {
    3: Image.Transpose.ROTATE_180,
    5: Image.Transpose.ROTATE_90,   # stored turned 90° clockwise: turn it back
    6: Image.Transpose.ROTATE_270,  # stored turned 90° counterclockwise: turn it back
}


def _upright_raw_preview(img: Image.Image, flip: int) -> Image.Image:
    """The preview a camera embeds in a RAW file is stored sideways for portrait shots,
    and usually has no EXIF rotation of its own: the rotation is in the RAW's `flip`."""
    try:
        orient = img.getexif().get(0x0112, 1)
    except Exception:
        orient = 1
    if orient != 1:  # the preview says how to rotate it: trust that
        return ImageOps.exif_transpose(img)
    t = _RAW_FLIP.get(flip)
    return img.transpose(t) if t is not None else img


def open_image(path: str, draft_size: tuple[int, int] | None = None) -> Image.Image:
    """Open any supported image, upright (EXIF rotation applied), first frame only."""
    ext = os.path.splitext(path)[1].lower()
    if ext in RAW_EXTS:
        if not HAVE_RAW:
            raise ValueError("RAW support (rawpy) is not installed")
        with rawpy.imread(path) as raw:
            flip = raw.sizes.flip
            try:
                thumb = raw.extract_thumb()
            except Exception:
                thumb = None
            if thumb is not None and thumb.format == rawpy.ThumbFormat.JPEG:
                img = Image.open(io.BytesIO(thumb.data))
                img.load()
                return _upright_raw_preview(img, flip)
            if thumb is not None and thumb.format == rawpy.ThumbFormat.BITMAP:
                return _upright_raw_preview(Image.fromarray(thumb.data), flip)
            # no preview embedded: do a fast, half-size decode (LibRaw turns it upright)
            return Image.fromarray(raw.postprocess(half_size=True, use_camera_wb=True))

    img = Image.open(path)
    if draft_size and img.format == "JPEG":
        img.draft("RGB", draft_size)  # decode JPEGs at reduced size: much faster
    img.seek(0)
    img.load()
    return ImageOps.exif_transpose(img)


def image_info(path: str) -> tuple[int, int, str]:
    """Full-size width, height and format name, read cheaply from the header."""
    ext = os.path.splitext(path)[1].lower()
    if ext in RAW_EXTS and HAVE_RAW:
        with rawpy.imread(path) as raw:
            s = raw.sizes
            if s.flip in (5, 6):  # portrait: stored sideways
                return s.height, s.width, ext[1:].upper()
            return s.width, s.height, ext[1:].upper()
    with Image.open(path) as img:
        w, h = img.size
        try:
            orient = img.getexif().get(0x0112, 1)
        except Exception:
            orient = 1
        if orient in (5, 6, 7, 8):
            w, h = h, w
        return w, h, (img.format or ext[1:].upper())


def file_digest(path: str) -> str:
    h = hashlib.blake2b(digest_size=16)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --- perceptual fingerprints -------------------------------------------------

def _dct_matrix(n: int) -> np.ndarray:
    k = np.arange(n)[:, None]
    i = np.arange(n)[None, :]
    m = np.cos(np.pi * (2 * i + 1) * k / (2 * n)) * np.sqrt(2.0 / n)
    m[0, :] /= np.sqrt(2.0)
    return m


_DCT32 = _dct_matrix(32)


def _bits_to_int(bits: np.ndarray) -> int:
    v = 0
    for b in bits.flatten():
        v = (v << 1) | int(b)
    return v


def _to_gray(img: Image.Image) -> Image.Image:
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        # flatten transparency onto white so PNG/WEBP with alpha compare sensibly
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, img)
    return img.convert("L")


def phash(gray: Image.Image) -> int:
    """64-bit DCT perceptual hash."""
    a = np.asarray(gray.resize((32, 32), Image.Resampling.LANCZOS), dtype=np.float64)
    d = _DCT32 @ a @ _DCT32.T
    low = d[:8, :8].flatten()
    med = np.median(low[1:])
    return _bits_to_int(low > med)


def dhash(gray: Image.Image) -> int:
    """64-bit gradient (difference) hash."""
    a = np.asarray(gray.resize((9, 8), Image.Resampling.LANCZOS), dtype=np.int16)
    return _bits_to_int(a[:, 1:] > a[:, :-1])


def fingerprint(path: str) -> dict:
    """Everything the scanner needs about one file. Raises on unreadable files."""
    st = os.stat(path)
    width, height, fmt = image_info(path)
    img = open_image(path, draft_size=(256, 256))
    gray = _to_gray(img)
    return {
        "path": path,
        "size": st.st_size,
        "mtime": st.st_mtime,
        "width": width,
        "height": height,
        "format": fmt,
        "digest": file_digest(path),
        "phash": phash(gray),
        "dhash": dhash(gray),
    }


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()
