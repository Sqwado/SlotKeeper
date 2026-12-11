"""Convertit un PNG source en icon.ico transparent multi-tailles.

Ne patch pas dist\\SlotKeeper.exe : sur un binaire onefile PyInstaller,
modifier les ressources PE tronque l'archive. Relancer build_exe.bat.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from write_windows_ico import write_windows_ico  # noqa: E402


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


def to_square(img: Image.Image) -> Image.Image:
    w, h = img.size
    side = max(w, h)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(img, ((side - w) // 2, (side - h) // 2), img)
    return canvas


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "source",
        nargs="?",
        default=str(ROOT / "assets" / "logo-source.png"),
        help="PNG source",
    )
    args = parser.parse_args()
    src = Path(args.source)
    if not src.exists():
        print(f"Source introuvable: {src}", file=sys.stderr)
        return 1

    img = punch_near_black(Image.open(src).convert("RGBA"))
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    img.save(assets / "logo-source.png")

    canvas = to_square(img)
    ico_path = ROOT / "icon.ico"
    write_windows_ico(ico_path, canvas, sizes=[16, 24, 32, 48, 64, 128, 256])
    (ROOT / "installer" / "icon.ico").write_bytes(ico_path.read_bytes())
    canvas.resize((256, 256), Image.Resampling.LANCZOS).save(assets / "logo-mark-256.png")
    canvas.resize((512, 512), Image.Resampling.LANCZOS).save(assets / "logo-mark-512.png")
    print(f"OK {ico_path} (transparent)")
    print("Relancer build_exe.bat pour embarquer l'icone dans l'exe.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
