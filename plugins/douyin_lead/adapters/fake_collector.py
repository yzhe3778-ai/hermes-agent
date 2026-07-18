"""Deterministic collector used by unit and fixture end-to-end tests."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .collector import (
    CollectionSpec,
    CollectorHealth,
    CollectorLogEntry,
    CollectorRunState,
    ExternalRun,
    ExternalRunStatus,
    LogPage,
    RawRecord,
    raw_record_from_mapping,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class _FakeRun:
    id: str
    started_at: str
    state: CollectorRunState
    spec: CollectionSpec
    logs: list[CollectorLogEntry]
    ended_at: str | None = None


class FakeCollectorAdapter:
    def __init__(self, fixture_path: Path, *, complete_immediately: bool = True) -> None:
        self.fixture_path = Path(fixture_path)
        self.complete_immediately = complete_immediately
        self._runs: dict[str, _FakeRun] = {}

    def health(self) -> CollectorHealth:
        return CollectorHealth(
            ready=self.fixture_path.is_file(),
            message="fixture collector ready" if self.fixture_path.is_file() else "fixture missing",
            version="fake-1",
        )

    def start(self, spec: CollectionSpec) -> ExternalRun:
        if any(run.state == "running" for run in self._runs.values()):
            raise RuntimeError("collector is already running")
        run_id = f"fake_{uuid.uuid4().hex}"
        started_at = _now()
        state: CollectorRunState = "completed" if self.complete_immediately else "running"
        logs = [
            CollectorLogEntry(1, started_at, "info", "fixture collector started"),
            CollectorLogEntry(2, _now(), "success", "fixture collector completed")
            if state == "completed"
            else CollectorLogEntry(2, _now(), "info", "fixture collector is running"),
        ]
        self._runs[run_id] = _FakeRun(
            id=run_id,
            started_at=started_at,
            state=state,
            spec=spec,
            logs=logs,
            ended_at=_now() if state == "completed" else None,
        )
        return ExternalRun(id=run_id, state=state, started_at=started_at)

    def status(self, external_run_id: str) -> ExternalRunStatus:
        run = self._run(external_run_id)
        return ExternalRunStatus(
            id=run.id,
            state=run.state,
            started_at=run.started_at,
            ended_at=run.ended_at,
        )

    def logs(self, external_run_id: str, cursor: str | None) -> LogPage:
        run = self._run(external_run_id)
        after = int(cursor) if cursor else 0
        entries = tuple(entry for entry in run.logs if entry.id > after)
        next_cursor = str(entries[-1].id) if entries else cursor
        return LogPage(entries=entries, next_cursor=next_cursor)

    def stop(self, external_run_id: str) -> None:
        run = self._run(external_run_id)
        if run.state != "running":
            raise RuntimeError("collector run is not running")
        run.state = "stopped"
        run.ended_at = _now()
        run.logs.append(CollectorLogEntry(len(run.logs) + 1, run.ended_at, "warning", "fixture collector stopped"))

    def iter_records(self, external_run_id: str) -> Iterable[RawRecord]:
        run = self._run(external_run_id)
        if run.state == "stopped":
            raise RuntimeError("stopped run cannot emit records")
        if run.state != "completed":
            raise RuntimeError("collector run has not completed")
        with self.fixture_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    yield raw_record_from_mapping(json.loads(line))

    def _run(self, external_run_id: str) -> _FakeRun:
        try:
            return self._runs[external_run_id]
        except KeyError as exc:
            raise KeyError(external_run_id) from exc
