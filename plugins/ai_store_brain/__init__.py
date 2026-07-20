"""AI Store Brain edge plugin.

The dashboard API and isolated business database live in this plugin. Browser
credentials remain owned by Electron and are never registered as model tools.
"""

from __future__ import annotations

from typing import Any


def register(_ctx: Any) -> None:
    """Dashboard-only M0 plugin; no permanent model-tool footprint."""
