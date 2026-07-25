"""Wires the lead-agent API into the Hermes web server (no Docker, no external project)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from hermes_constants import get_hermes_home

from .service import (
    agent_prompt,
    approve_job,
    attach_dataset,
    config_status,
    create_job,
    feishu_agent_prompt,
    feishu_payload,
    feishu_sync,
    get_job,
    list_jobs,
    queue_research,
    record_feishu_agent_sync,
    record_outreach_event,
    record_reply_cron,
    record_research_event,
    review_queue,
    send_manifest,
)


LEAD_AGENT_API_ROOT = '/api/capabilities/lead-agent'


def _cors_origin(origin: str | None) -> str:
    if not origin:
        return ''
    if origin == 'null' or re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):(?:5173|5174)', origin):
        return origin
    return ''


def _json_response(data: dict[str, Any] | list[Any], status: int = 200) -> dict[str, Any]:
    return {'status': status, 'body': data, 'headers': {'Content-Type': 'application/json; charset=utf-8'}}


def _error_response(message: str, status: int = 400) -> dict[str, Any]:
    return {'status': status, 'body': {'error': message}, 'headers': {'Content-Type': 'application/json; charset=utf-8'}}


def handle_lead_agent_request(
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute one capability request after FastAPI has decoded JSON.

    Starlette's ``Request.body()`` is asynchronous.  Keeping request parsing in
    the web route ensures Desktop POST actions retain their JSON payload rather
    than silently becoming empty objects.
    """
    body = body or {}

    try:
        clean = path.rstrip('/') or '/'

        if method == 'OPTIONS':
            return {'status': 204, 'body': {}, 'headers': {}}

        if method == 'GET':
            if clean == '/api/health':
                return _json_response({'ok': True, 'service': 'lead-agent', 'version': '0.3.0'})
            if clean == '/api/config':
                return _json_response(config_status())
            if clean == '/api/knowledge':
                from .service import knowledge_manifest
                return _json_response({'files': knowledge_manifest()})
            if clean == '/api/jobs':
                return _json_response({'jobs': list_jobs()})
            parts = clean.split('/')
            if len(parts) == 4 and parts[1:3] == ['api', 'jobs']:
                return _json_response(get_job(parts[3]))
            if len(parts) == 5 and parts[1:3] == ['api', 'jobs'] and parts[4] == 'agent-prompt':
                return _json_response(agent_prompt(parts[3]))
            if len(parts) == 5 and parts[1:3] == ['api', 'jobs'] and parts[4] == 'send-manifest':
                return _json_response(send_manifest(parts[3]))
            if len(parts) == 5 and parts[1:3] == ['api', 'jobs'] and parts[4] == 'review-queue':
                return _json_response(review_queue(parts[3]))
            if len(parts) == 5 and parts[1:3] == ['api', 'jobs'] and parts[4] == 'feishu-payload':
                return _json_response(feishu_payload(parts[3]))
            if len(parts) == 5 and parts[1:3] == ['api', 'jobs'] and parts[4] == 'feishu-agent-prompt':
                return _json_response(feishu_agent_prompt(parts[3]))
            return _error_response('路由不存在', 404)

        if method == 'POST':
            if clean == '/api/jobs':
                prompt = str(body.get('prompt') or '').strip()
                if not prompt:
                    return _error_response('请输入一句话获客需求')
                return _json_response(create_job(prompt, str(body.get('research_strategy') or 'hybrid')), 201)
            parts = clean.split('/')
            if len(parts) == 5 and parts[1:3] == ['api', 'jobs']:
                job_id, action = parts[3], parts[4]
                if action == 'attach-dataset':
                    return _json_response(attach_dataset(job_id, str(body.get('dataset_path') or '')))
                if action == 'start-research':
                    return _json_response(queue_research(job_id))
                if action == 'research-events':
                    return _json_response(
                        record_research_event(
                            job_id,
                            event_type=str(body.get('event_type') or ''),
                            detail=str(body.get('detail') or ''),
                            dataset_path=str(body.get('dataset_path') or ''),
                        ),
                        201,
                    )
                if action == 'approve':
                    names = body.get('company_names') or []
                    if not isinstance(names, list):
                        return _error_response('company_names 必须是列表')
                    return _json_response(
                        approve_job(
                            job_id,
                            confirmed=body.get('confirmed') is True,
                            approved_by=str(body.get('approved_by') or ''),
                            company_names=[str(name) for name in names],
                        )
                    )
                if action == 'feishu-sync':
                    return _json_response(feishu_sync(job_id))
                if action == 'outreach-events':
                    return _json_response(
                        record_outreach_event(
                            job_id,
                            company_name=str(body.get('company_name') or ''),
                            event_type=str(body.get('event_type') or ''),
                            detail=str(body.get('detail') or ''),
                            thread_url=str(body.get('thread_url') or ''),
                        ),
                        201,
                    )
                if action == 'reply-cron':
                    return _json_response(
                        record_reply_cron(
                            job_id,
                            cron_job_id=str(body.get('cron_job_id') or ''),
                            name=str(body.get('name') or ''),
                            schedule=str(body.get('schedule') or ''),
                            enabled=body.get('enabled') is not False,
                        )
                    )
                if action == 'feishu-sync-events':
                    records = body.get('records') or []
                    if not isinstance(records, list):
                        return _error_response('records 必须是列表')
                    return _json_response(
                        record_feishu_agent_sync(
                            job_id,
                            [record for record in records if isinstance(record, dict)],
                        )
                    )
            return _error_response('路由不存在', 404)

        return _error_response('Method not allowed', 405)

    except FileNotFoundError as error:
        return _error_response(str(error), 404)
    except ValueError as error:
        return _error_response(str(error), 400)
    except Exception as error:
        return _error_response(str(error), 500)
