"""Thin adapter over Hermes' existing profile-scoped Cron infrastructure."""

from __future__ import annotations

import re
from typing import Any


AI_STORE_BRAIN_SKILL = "ai-store-brain:ai-store-brain-analysis"


class HermesCronAdapter:
    def remove(self, cron_job_id: str) -> bool:
        from cron.jobs import remove_job

        return remove_job(cron_job_id)

    def upsert(
        self,
        *,
        cron_job_id: str | None,
        schedule: str,
        store_id: str,
        enabled: bool,
    ) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{3,200}", store_id):
            raise ValueError("invalid store id")
        from cron.jobs import create_job, pause_job, resume_job, update_job

        prompt = (
            "Run a read-only AI Store Brain patrol for store "
            f"{store_id}. Use the {AI_STORE_BRAIN_SKILL} skill and the command "
            f"hermes ai-store-brain patrol --store-id {store_id}. "
            "Never write to Douyin Life, never request browser credentials, and "
            "only create local diagnoses, drafts, audit records, and reminders."
        )
        if cron_job_id:
            job = update_job(
                cron_job_id,
                {"prompt": prompt, "schedule": schedule, "skills": [AI_STORE_BRAIN_SKILL]},
            )
            if job is None:
                cron_job_id = None
        if not cron_job_id:
            job = create_job(
                prompt=prompt,
                schedule=schedule,
                name=f"AI 店脑巡店 · {store_id}",
                deliver="local",
                skills=[AI_STORE_BRAIN_SKILL],
            )
            cron_job_id = str(job["id"])
        if enabled:
            job = resume_job(cron_job_id) or job
        else:
            job = pause_job(cron_job_id, reason="AI Store Brain schedule disabled") or job
        return {
            "cron_job_id": cron_job_id,
            "enabled": bool(job.get("enabled", enabled)),
            "next_run_at": job.get("next_run_at"),
        }
