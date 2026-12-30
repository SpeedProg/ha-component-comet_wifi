"""Validate HA JSON files: syntax, manifest, strings/translations sync."""

import json
from pathlib import Path
import sys
import tomllib

ROOT = Path(__file__).resolve().parent.parent
INTEGRATION = ROOT / "custom_components" / "comet_wifi"


def main() -> int:
    """Validate all integration JSON files.

    Returns:
        Process exit code (0 on success).
    """
    for path in INTEGRATION.rglob("*.json"):
        path.read_text(encoding="utf-8")
        json.loads(path.read_text(encoding="utf-8"))
    print("JSON OK")

    manifest = json.loads((INTEGRATION / "manifest.json").read_text(encoding="utf-8"))
    if manifest["domain"] != "comet_wifi":
        print("manifest domain mismatch", file=sys.stderr)
        return 1
    package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    versions = {
        manifest["version"],
        package["version"],
        project["project"]["version"],
    }
    if len(versions) != 1:
        print(f"version mismatch: {sorted(versions)}", file=sys.stderr)
        return 1
    print("manifest OK")

    strings = json.loads((INTEGRATION / "strings.json").read_text(encoding="utf-8"))
    en = json.loads(
        (INTEGRATION / "translations" / "en.json").read_text(encoding="utf-8")
    )
    if strings != en:
        print("strings.json and translations/en.json drifted", file=sys.stderr)
        return 1
    print("strings/translations in sync")
    return 0


if __name__ == "__main__":
    sys.exit(main())
