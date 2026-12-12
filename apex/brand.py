"""Local UI resources. A generation worker never needs the viewer or its session data."""
import json
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1] / "lab" / "viewer"
ICON = _ROOT / "assets" / "icon.png"


def display_name() -> str:
    try:
        name = json.loads((_ROOT / "brand.json").read_bytes())["name"]
        if isinstance(name, str) and name.strip() and name.strip().isprintable():
            return name.strip()
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return "Creator"
