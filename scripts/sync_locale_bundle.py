"""Génère ui/locale_bundle.py depuis ui/locales/*.json (fallback exe)."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCALES = ROOT / "ui" / "locales"
OUT = ROOT / "ui" / "locale_bundle.py"


def main() -> int:
    langs: dict[str, dict[str, str]] = {}
    for path in sorted(LOCALES.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise SystemExit(f"Invalid locale file: {path}")
        langs[path.stem] = {str(k): str(v) for k, v in data.items()}

    if "fr" not in langs:
        raise SystemExit("ui/locales/fr.json manquant")

    lines = [
        '"""Traduction embarquée — généré par scripts/sync_locale_bundle.py. Ne pas éditer."""',
        "",
        "from __future__ import annotations",
        "",
        "BUNDLE: dict[str, dict[str, str]] = ",
        json.dumps(langs, ensure_ascii=False, indent=2, sort_keys=True),
        "",
    ]
    # json.dumps already produced the dict; fix assignment formatting
    text = (
        '"""Traduction embarquée — généré par scripts/sync_locale_bundle.py. Ne pas éditer."""\n'
        "\n"
        "from __future__ import annotations\n"
        "\n"
        f"BUNDLE: dict[str, dict[str, str]] = {json.dumps(langs, ensure_ascii=False, indent=2, sort_keys=True)}\n"
    )
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"OK {OUT} ({', '.join(sorted(langs))} — {sum(len(v) for v in langs.values())} keys)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
