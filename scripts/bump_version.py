"""Bump la version partout dans le dépôt SlotKeeper."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

VERSION_PY = ROOT / "core" / "version.py"
INNO_ISS = ROOT / "installer" / "SlotKeeper.iss"
UPDATE_EXAMPLE = ROOT / "update.json.example"
BUILD_BAT = ROOT / "build_exe.bat"
README = ROOT / "README.md"


def normalize_version(value: str) -> str:
    version = value.strip().lstrip("vV")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"Version invalide: {value!r} (attendu X.Y.Z)")
    return version


def _write(path: Path, text: str) -> None:
    """Écrit en UTF-8 ; conserve CRLF pour les .bat (sinon cmd casse sur echo.)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if path.suffix.lower() == ".bat":
        data = text.replace("\n", "\r\n").encode("utf-8")
        path.write_bytes(data)
    else:
        path.write_text(text, encoding="utf-8", newline="\n")


def bump_version_py(version: str) -> None:
    text = VERSION_PY.read_text(encoding="utf-8")
    text, n = re.subn(
        r'APP_VERSION\s*=\s*["\'][^"\']*["\']',
        f'APP_VERSION = "{version}"',
        text,
        count=1,
    )
    if n != 1:
        raise RuntimeError("APP_VERSION introuvable dans core/version.py")
    _write(VERSION_PY, text)


def bump_inno_iss(version: str) -> None:
    text = INNO_ISS.read_text(encoding="utf-8")
    text, n = re.subn(
        r'(#define\s+MyAppVersion\s+)"[^"]*"',
        rf'\1"{version}"',
        text,
        count=1,
    )
    if n != 1:
        raise RuntimeError("MyAppVersion introuvable dans installer/SlotKeeper.iss")
    _write(INNO_ISS, text)


def bump_update_example(version: str) -> None:
    if not UPDATE_EXAMPLE.exists():
        return
    data = json.loads(UPDATE_EXAMPLE.read_text(encoding="utf-8"))
    tag = f"v{version}"
    repo = "OWNER/SlotKeeper"
    old_url = str(data.get("installer_url") or "")
    match = re.search(r"github\.com/([^/]+/[^/]+)/", old_url)
    if match:
        repo = match.group(1)
    data["latest_version"] = version
    data["description"] = f"SlotKeeper {version}"
    data["installer_url"] = (
        f"https://github.com/{repo}/releases/download/{tag}/SlotKeeper_setup.exe"
    )
    data["portable_url"] = (
        f"https://github.com/{repo}/releases/download/{tag}/SlotKeeper-portable.zip"
    )
    data["release_url"] = f"https://github.com/{repo}/releases/tag/{tag}"
    _write(UPDATE_EXAMPLE, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def bump_build_bat(version: str) -> None:
    if not BUILD_BAT.exists():
        return
    text = BUILD_BAT.read_text(encoding="utf-8")
    text, n = re.subn(
        r"/DMyAppVersion=\d+\.\d+\.\d+",
        f"/DMyAppVersion={version}",
        text,
    )
    if n:
        _write(BUILD_BAT, text)


def bump_readme(version: str) -> None:
    if not README.exists():
        return
    text = README.read_text(encoding="utf-8")
    text, n = re.subn(
        r"/DMyAppVersion=\d+\.\d+\.\d+",
        f"/DMyAppVersion={version}",
        text,
    )
    if n:
        _write(README, text)


def bump_all(version: str) -> list[str]:
    version = normalize_version(version)
    touched: list[str] = []

    bump_version_py(version)
    touched.append("core/version.py")

    bump_inno_iss(version)
    touched.append("installer/SlotKeeper.iss")

    bump_update_example(version)
    if UPDATE_EXAMPLE.exists():
        touched.append("update.json.example")

    bump_build_bat(version)
    if BUILD_BAT.exists():
        touched.append("build_exe.bat")

    bump_readme(version)
    if README.exists():
        touched.append("README.md")

    return touched


def main() -> int:
    parser = argparse.ArgumentParser(description="Bump version SlotKeeper partout")
    parser.add_argument("--version", required=True, help="X.Y.Z")
    args = parser.parse_args()
    touched = bump_all(args.version)
    print(f"Bumped to {normalize_version(args.version)}:")
    for path in touched:
        print(f"  - {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
