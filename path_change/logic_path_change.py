"""Path-change logic: reads path_change/paths.json, the one place the folder locations are set."""

import json
import os
from pathlib import Path


class AppPaths:
    """The folder locations in ``path_change/paths.json``, re-read on every call."""

    PATH = Path(__file__).resolve().parent / "paths.json"

    def read(self) -> dict:
        """The whole file; {} when it is missing, unreadable or not a JSON object."""
        try:
            data = json.loads(self.PATH.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def get(self, key: str) -> str:
        """One path setting with environment variables and ~ expanded; "" when it is not set."""
        value = self.read().get(key)
        if not isinstance(value, str) or not value.strip():
            return ""
        return str(Path(os.path.expandvars(value.strip())).expanduser())


app_paths = AppPaths()
