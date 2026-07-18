"""Append-only, profile-scoped JSONL evidence storage."""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from plugins.douyin_lead.adapters.collector import RawRecord


_JOB_ID = re.compile(r"job_[0-9a-f]{32}")
_MAX_LINE_BYTES = 128 * 1024


class RawEvidenceError(RuntimeError):
    code = "RAW_EVIDENCE_WRITE_FAILED"


class RawEvidenceStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self._lock = threading.Lock()

    def append(self, job_id: str, record: RawRecord) -> str:
        if not _JOB_ID.fullmatch(job_id):
            raise RawEvidenceError("raw evidence requires a generated collection job ID")
        payload = self._payload(job_id, record)
        encoded = (json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n").encode(
            "utf-8"
        )
        if len(encoded) > _MAX_LINE_BYTES:
            raise RawEvidenceError("raw evidence record exceeds the bounded line size")

        with self._lock:
            evidence_path = self._evidence_path(job_id)
            flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY
            if hasattr(os, "O_CLOEXEC"):
                flags |= os.O_CLOEXEC
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            try:
                descriptor = os.open(evidence_path, flags, 0o600)
                try:
                    if os.name == "posix":
                        os.fchmod(descriptor, 0o600)
                    offset = os.lseek(descriptor, 0, os.SEEK_END)
                    view = memoryview(encoded)
                    while view:
                        written = os.write(descriptor, view)
                        if written <= 0:
                            raise OSError("short write")
                        view = view[written:]
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
            except OSError as exc:
                raise RawEvidenceError("raw evidence could not be appended") from exc

        digest = hashlib.sha256(encoded).hexdigest()
        return f"{job_id}/records.jsonl@{offset}:{len(encoded)}:{digest}"

    def _evidence_path(self, job_id: str) -> Path:
        try:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            if os.name == "posix":
                os.chmod(self.root, 0o700)
            resolved_root = self.root.resolve(strict=True)
            job_dir = self.root / job_id
            if job_dir.is_symlink():
                raise RawEvidenceError("raw evidence job directory must not be a symlink")
            job_dir.mkdir(mode=0o700, exist_ok=True)
            if os.name == "posix":
                os.chmod(job_dir, 0o700)
            job_dir.resolve(strict=True).relative_to(resolved_root)
            evidence_path = job_dir / "records.jsonl"
            if evidence_path.is_symlink():
                raise RawEvidenceError("raw evidence file must not be a symlink")
            return evidence_path
        except (OSError, ValueError) as exc:
            if isinstance(exc, RawEvidenceError):
                raise
            raise RawEvidenceError("raw evidence path could not be prepared") from exc

    @staticmethod
    def _payload(job_id: str, record: RawRecord) -> dict[str, Any]:
        return {
            "job_id": job_id,
            "record": asdict(record),
            "schema_version": 1,
            "written_at": datetime.now(timezone.utc).isoformat(),
        }
