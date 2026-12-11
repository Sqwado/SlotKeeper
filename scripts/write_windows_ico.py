"""Écrit un .ico Windows (BMP 32bpp + masque AND) compatible Explorateur / Inno.

Règle Chromium (crbug.com/526622) : le masque AND doit être transparent
uniquement si alpha == 0. Sinon Windows affiche un carré / bords noirs.
"""

from __future__ import annotations

import io
import struct
from pathlib import Path

from PIL import Image


def compute_and_mask_from_alpha(xor: bytes, width: int, height: int) -> bytes:
    """Masque 1bpp bottom-up, bit=1 seulement si alpha == 0 (Chromium)."""
    and_row_bytes = ((width + 31) // 32) * 4
    rows: list[bytearray] = []
    xor_stride = width * 4
    for y in range(height):
        # xor est déjà bottom-up
        row_and = bytearray(and_row_bytes)
        base = y * xor_stride
        for x in range(width):
            alpha = xor[base + x * 4 + 3]
            if alpha == 0:
                row_and[x // 8] |= 1 << (7 - (x % 8))
        rows.append(row_and)
    return b"".join(rows)


def rgba_to_bmp_dib(im: Image.Image) -> bytes:
    im = im.convert("RGBA")
    w, h = im.size
    pixels = im.load()
    assert pixels is not None

    xor = bytearray()
    for y in range(h - 1, -1, -1):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            if a == 0:
                xor += bytes((0, 0, 0, 0))
            else:
                xor += bytes((b, g, r, a))

    and_mask = compute_and_mask_from_alpha(bytes(xor), w, h)
    header = struct.pack(
        "<IIIHHIIIIII",
        40,
        w,
        h * 2,
        1,
        32,
        0,
        len(xor),
        0,
        0,
        0,
        0,
    )
    return header + xor + and_mask


def write_windows_ico(
    path: Path,
    canvas: Image.Image,
    sizes: list[int] | None = None,
    *,
    png_for_256: bool = True,
) -> None:
    # Inno docs: 16, 32, 48, 64, 256
    sizes = sizes or [16, 24, 32, 48, 64, 128, 256]
    images = [canvas.resize((s, s), Image.Resampling.LANCZOS).convert("RGBA") for s in sizes]

    blobs: list[bytes] = []
    entries: list[tuple[int, int, int, int]] = []
    offset = 6 + 16 * len(images)
    for im in images:
        w, h = im.size
        if png_for_256 and w >= 256:
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            blob = buf.getvalue()
        else:
            blob = rgba_to_bmp_dib(im)
        entries.append((0 if w >= 256 else w, 0 if h >= 256 else h, len(blob), offset))
        blobs.append(blob)
        offset += len(blob)

    data = struct.pack("<HHH", 0, 1, len(images))
    for w, h, size, off in entries:
        data += struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, size, off)
    data += b"".join(blobs)
    path.write_bytes(data)
