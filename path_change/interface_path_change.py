"""path_change doorway: the one module other components import for folder locations.

``app_paths``: reads ``path_change/paths.json`` (``read()`` for the whole file, ``get(key)`` for one path).
No routes: the file is edited by hand.
"""

from path_change.logic_path_change import app_paths

__all__ = ["app_paths"]
