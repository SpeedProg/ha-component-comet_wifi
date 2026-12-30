"""Validate HA JSON files: syntax, manifest, versions, strings/translations sync."""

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

    # The promised minimum must be the version the tests run against.
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    minimum = hacs["homeassistant"]
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    tested = {
        package["version"]
        for package in lock["package"]
        if package["name"] == "homeassistant"
    }
    if tested != {minimum}:
        print(
            f"hacs.json requires Home Assistant {minimum}, "
            f"but uv.lock tests {sorted(tested)}",
            file=sys.stderr,
        )
        return 1
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    if f"Home Assistant {minimum} or newer" not in readme:
        print(f"README.md does not state Home Assistant {minimum}", file=sys.stderr)
        return 1
    print("minimum Home Assistant version OK")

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
