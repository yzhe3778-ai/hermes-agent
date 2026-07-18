"""Versioned, bounded local knowledge snapshots for reply grounding."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from hermes_constants import get_hermes_home

from .scoring import BoundedKnowledgeSnippet


_ALLOWED_SUFFIXES = {".md", ".txt"}
_MAX_FILE_BYTES = 256 * 1024
_MAX_ITEMS = 8
_MAX_ITEM_CHARS = 4_000
_MAX_TOTAL_CHARS = 12_000


class KnowledgeError(ValueError):
    pass


@dataclass(frozen=True)
class KnowledgeItem:
    id: str
    label: str
    version: str
    text: str

    def reference(self) -> dict[str, str]:
        return {"id": self.id, "label": self.label, "version": self.version}

    def snippet(self, text: str | None = None) -> BoundedKnowledgeSnippet:
        return BoundedKnowledgeSnippet(
            id=self.id,
            label=self.label,
            version=self.version,
            text=text if text is not None else self.text,
        )


class KnowledgeStore:
    def __init__(self, roots: Iterable[Path]) -> None:
        self.roots = tuple(
            Path(root).expanduser().resolve(strict=False) for root in roots
        )

    @classmethod
    def default(cls) -> "KnowledgeStore":
        home = get_hermes_home()
        return cls((home / "douyin-lead" / "knowledge", home / "knowledge"))

    def list_items(self) -> list[KnowledgeItem]:
        items: list[KnowledgeItem] = []
        for root_index, root in enumerate(self.roots):
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("*")):
                if (
                    not path.is_file()
                    or path.is_symlink()
                    or path.suffix.lower() not in _ALLOWED_SUFFIXES
                ):
                    continue
                resolved = path.resolve(strict=True)
                if root not in resolved.parents:
                    continue
                if resolved.stat().st_size > _MAX_FILE_BYTES:
                    continue
                raw = resolved.read_bytes()
                try:
                    text = raw.decode("utf-8").strip()
                except UnicodeDecodeError:
                    continue
                if not text:
                    continue
                relative = resolved.relative_to(root).as_posix()
                item_key = f"{root_index}:{relative}".encode("utf-8")
                item_id = "kb:" + hashlib.sha256(item_key).hexdigest()[:24]
                version = "sha256:" + hashlib.sha256(raw).hexdigest()
                items.append(
                    KnowledgeItem(
                        id=item_id,
                        label=relative,
                        version=version,
                        text=text,
                    )
                )
        return items

    def snapshot(self, item_ids: Iterable[str]) -> tuple[KnowledgeItem, ...]:
        requested = tuple(item_ids)
        if not requested:
            raise KnowledgeError("at least one knowledge item is required")
        if len(requested) > _MAX_ITEMS:
            raise KnowledgeError("too many knowledge items were selected")
        if len(set(requested)) != len(requested):
            raise KnowledgeError("knowledge item selection contains duplicates")

        catalog = {item.id: item for item in self.list_items()}
        missing = [item_id for item_id in requested if item_id not in catalog]
        if missing:
            raise KnowledgeError("knowledge item not found: " + ", ".join(missing))

        remaining = _MAX_TOTAL_CHARS
        snapshots: list[KnowledgeItem] = []
        for item_id in requested:
            item = catalog[item_id]
            bounded = item.text[: min(_MAX_ITEM_CHARS, remaining)].strip()
            if not bounded:
                raise KnowledgeError("knowledge selection exceeds the text limit")
            snapshots.append(
                KnowledgeItem(
                    id=item.id, label=item.label, version=item.version, text=bounded
                )
            )
            remaining -= len(bounded)
        return tuple(snapshots)
