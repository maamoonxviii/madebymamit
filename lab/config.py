"""Settings from config/lab.toml. Secrets come from the environment, never from here."""
from __future__ import annotations

import os
import tomllib
from pathlib import Path

ROOT = Path(os.environ.get("LAB_ROOT") or Path(__file__).resolve().parent.parent)


def load(path: Path | None = None) -> dict:
    return tomllib.loads((path or ROOT / "config" / "lab.toml").read_text("utf-8"))
