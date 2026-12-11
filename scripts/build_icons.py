"""Génère icon.ico + PNG pour SlotKeeper.

Méthode standard Inno Setup (docs officielles) :
  - un vrai .ico multi-tailles : 16, 32, 48, 64, 256
  - SetupIconFile=icon.ico dans le .iss
  - UninstallDisplayIcon={app}\\SlotKeeper.exe

Pas de patch PE, pas de plaque opaque.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "assets"
SVG_PATH = OUT_DIR / "logo.svg"
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from write_windows_ico import write_windows_ico  # noqa: E402

# Tailles recommandées par Inno Setup + Microsoft
INNO_SIZES = [16, 32, 48, 64, 256]
APP_SIZES = [16, 24, 32, 48, 64, 128, 256]


def render_svg(size: int) -> Image.Image:
    renderer = QSvgRenderer(QByteArray(SVG_PATH.read_bytes()))
    if not renderer.isValid():
        raise RuntimeError(f"SVG invalide: {SVG_PATH}")

    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()

    ptr = image.bits()
    if hasattr(ptr, "setsize"):
        ptr.setsize(image.sizeInBytes())
        raw = bytes(ptr)
    else:
        raw = bytes(ptr[: image.sizeInBytes()])
    pil = Image.frombuffer("RGBA", (size, size), raw, "raw", "BGRA", 0, 1).copy()

    pixels = pil.load()
    assert pixels is not None
    for y in range(size):
        for x in range(size):
            r, g, b, a = pixels[x, y]
            if a == 0:
                pixels[x, y] = (0, 0, 0, 0)
            elif a < 255:
                inv = 255 / a
                pixels[x, y] = (
                    min(255, int(r * inv)),
                    min(255, int(g * inv)),
                    min(255, int(b * inv)),
                    a,
                )
    return pil


def punch_near_black(im: Image.Image, threshold: int = 28) -> Image.Image:
    out = im.convert("RGBA")
    pixels = out.load()
    assert pixels is not None
    w, h = out.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            if a and r <= threshold and g <= threshold and b <= threshold:
                pixels[x, y] = (0, 0, 0, 0)
    return out


def square_rgba(im: Image.Image) -> Image.Image:
    w, h = im.size
    side = max(w, h)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(im, ((side - w) // 2, (side - h) // 2), im)
    return canvas


def load_master() -> Image.Image:
    source_png = OUT_DIR / "logo-source.png"
    if SVG_PATH.exists():
        print(f"from {SVG_PATH}")
        return render_svg(256)
    if source_png.exists():
        print(f"from {source_png}")
        return square_rgba(punch_near_black(Image.open(source_png).convert("RGBA"))).resize(
            (256, 256), Image.Resampling.LANCZOS
        )
    raise FileNotFoundError("Ni logo.svg ni logo-source.png")


def main() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (ROOT / "installer").mkdir(parents=True, exist_ok=True)

    master = load_master()

    # Un seul .ico transparent pour l'app ET le setup (doc Inno)
    ico_path = ROOT / "icon.ico"
    write_windows_ico(ico_path, master, sizes=APP_SIZES, png_for_256=True)
    # Copie à côté du .iss (SetupIconFile cherche dans le dossier source)
    installer_ico = ROOT / "installer" / "icon.ico"
    installer_ico.write_bytes(ico_path.read_bytes())
    print(f"OK {ico_path}")
    print(f"OK {installer_ico}  (= même fichier, pour SetupIconFile)")

    master.save(OUT_DIR / "logo-mark-256.png")
    render_svg(512).save(OUT_DIR / "logo-mark-512.png") if SVG_PATH.exists() else master.resize(
        (512, 512), Image.Resampling.LANCZOS
    ).save(OUT_DIR / "logo-mark-512.png")
    print(f"OK {OUT_DIR / 'logo-mark-256.png'}")

    _ = app


if __name__ == "__main__":
    main()
