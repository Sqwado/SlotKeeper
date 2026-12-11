"""Génère les notes de release Markdown (style LarpCity) depuis CHANGELOG.md."""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"


def normalize_version(version: str) -> str:
    return version.strip().lstrip("vV")


def _extract_section(changelog: str, version: str) -> str | None:
    """Retourne le bloc sous '## X.Y.Z' jusqu'à la prochaine '## '."""
    pattern = rf"(?ms)^##\s+{re.escape(version)}\b[^\n]*\n(.*?)(?=^##\s+|\Z)"
    match = re.search(pattern, changelog)
    if not match:
        return None
    return match.group(1).strip()


def _commits_since_previous(tag: str) -> list[str]:
    """Liste courte des messages de commit depuis le tag précédent (hors merge)."""
    try:
        tags = subprocess.check_output(
            ["git", "tag", "--sort=-version:refname"],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
        ).splitlines()
        prev = None
        for t in tags:
            t = t.strip()
            if t and t != tag:
                prev = t
                break
        rng = f"{prev}..HEAD" if prev else "HEAD"
        log = subprocess.check_output(
            ["git", "log", rng, "--pretty=format:%s", "--no-merges"],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.CalledProcessError):
        return []
    lines = []
    for line in log.splitlines():
        line = line.strip()
        if not line or line.lower().startswith("release v"):
            continue
        lines.append(line)
        if len(lines) >= 25:
            break
    return lines


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _append_body(parts: list[str], *, section: str | None, version: str, blurb: str) -> None:
    if section:
        body = re.sub(r"(?m)^###\s+Summary\s*\n+", "", section)
        parts.append(body)
        return
    summary = blurb.strip() or f"Release SlotKeeper {version}."
    parts.extend([f"> - {summary}", "", "### New", "", f"- SlotKeeper {version}"])


def _append_extras(
    parts: list[str],
    *,
    tag: str,
    section: str | None,
    blurb: str,
    assets: list[Path] | None,
    include_commits: bool,
) -> None:
    if blurb.strip() and section and blurb.strip() not in section:
        parts.extend(["", "### Notes de déploiement", "", blurb.strip()])
    if include_commits:
        commits = _commits_since_previous(tag)
        if commits:
            parts.extend(["", "### Commits", ""])
            parts.extend(f"- {msg}" for msg in commits)
    asset_list = [p for p in (assets or []) if p.is_file()]
    if asset_list:
        parts.extend(["", "### Checksums (SHA-256)", "", "| Fichier | SHA-256 |", "|---|---|"])
        parts.extend(f"| `{path.name}` | `{_sha256(path)}` |" for path in asset_list)


def build_notes(
    version: str,
    *,
    blurb: str = "",
    assets: list[Path] | None = None,
    include_commits: bool = True,
) -> str:
    version = normalize_version(version)
    tag = f"v{version}"
    raw = CHANGELOG.read_text(encoding="utf-8") if CHANGELOG.exists() else ""
    section = _extract_section(raw, version)
    parts: list[str] = [f"## SlotKeeper `{tag}`", ""]
    _append_body(parts, section=section, version=version, blurb=blurb)
    _append_extras(
        parts,
        tag=tag,
        section=section,
        blurb=blurb,
        assets=assets,
        include_commits=include_commits,
    )
    parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def _safe_path_under_root(path: str | Path) -> Path:
    """Refuse toute lecture/écriture hors du dépôt (anti path traversal)."""
    root = ROOT.resolve()
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"Chemin refusé hors du dépôt : {resolved}")
    return resolved


def main() -> int:
    parser = argparse.ArgumentParser(description="Build SlotKeeper release notes")
    parser.add_argument("--version", required=True)
    parser.add_argument("--blurb", default="", help="Note courte (arg deploy)")
    parser.add_argument(
        "--output",
        default=str(ROOT / "dist" / "RELEASE_NOTES.md"),
    )
    parser.add_argument(
        "--asset",
        action="append",
        default=[],
        help="Fichier à hasher (répétable)",
    )
    parser.add_argument("--no-commits", action="store_true")
    args = parser.parse_args()

    assets = [_safe_path_under_root(p) for p in args.asset]
    notes = build_notes(
        args.version,
        blurb=args.blurb,
        assets=assets,
        include_commits=not args.no_commits,
    )
    out = _safe_path_under_root(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(notes, encoding="utf-8", newline="\n")
    print(f"Wrote {out} ({len(notes)} chars)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
