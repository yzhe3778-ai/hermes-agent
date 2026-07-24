from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "douyin_lead_e2e.py"
SCHEMA = (
    REPO_ROOT / "docs" / "capabilities" / "douyin-lead-acquisition-evidence.schema.json"
)
PUBLIC_TEXT = (
    "请问可以做全屋木门方案吗？",
    "想了解一下环保等级",
    "可以先说说您更关注材质、隔音还是预算",
    "viewer-hash-1",
    "creator-hash-1",
)
SENSITIVE = re.compile(
    r"(?i)(?:bearer\s+|cookie\s*[:=]|authorization\s*[:=]|"
    r"access[_-]?token\s*[:=]|password\s*[:=]|client[_-]?secret\s*[:=]|wss?://)"
)


def _run(tmp_path: Path, *, prefill_workspace: bool = False):
    workspace = tmp_path / "runtime"
    output = tmp_path / "evidence.json"
    inherited_home = tmp_path / "production-hermes-home"
    inherited_home.mkdir()
    marker = inherited_home / "must-remain-untouched"
    marker.write_text("sentinel", encoding="utf-8")
    if prefill_workspace:
        workspace.mkdir()
        (workspace / "existing-state").write_text("preserve", encoding="utf-8")
    environment = {**os.environ, "HERMES_HOME": str(inherited_home)}
    completed = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--mode",
            "fixture",
            "--workspace",
            str(workspace),
            "--output",
            str(output),
        ],
        cwd=REPO_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    return completed, json.loads(output.read_text(encoding="utf-8")), workspace, marker


def _validate_schema(evidence: dict) -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(evidence)


def test_fixture_flow_proves_dedupe_grounding_one_dispatch_and_verification(
    tmp_path: Path,
) -> None:
    completed, evidence, workspace, marker = _run(tmp_path)

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == ""
    _validate_schema(evidence)
    assert evidence["verdict"] == "PASS"
    assert evidence["redaction"] == {"matchCount": 0, "passed": True}
    assert all(item["passed"] for item in evidence["assertions"])

    verified = evidence["verifiedFlow"]
    assert verified["collection"] == {
        "commentsAccepted": 2,
        "jobStatus": "completed",
        "recordsSeen": 3,
        "worksAccepted": 1,
    }
    assert verified["dedupeReplay"]["commentsDuplicate"] == 2
    assert verified["dedupeReplay"]["uniqueComments"] == 2
    assert verified["dedupeReplay"]["uniqueWorks"] == 1
    assert verified["analysis"]["leadStatus"] == "qualified"
    assertion_names = {item["name"] for item in evidence["assertions"]}
    assert "analysis created one candidate lead" in assertion_names
    assert "human review qualified the lead" in assertion_names
    assert verified["draft"]["generationStatus"] == "needs_review"
    assert verified["draft"]["approvalStatus"] == "approved"
    assert verified["reply"]["initialPostDispatchStatus"] == "dispatched"
    assert verified["reply"]["finalStatus"] == "verified"
    assert verified["browser"] == {
        "callOrder": ["inspect", "dispatch", "verify"],
        "dispatchCount": 1,
        "verifyCount": 1,
    }

    ambiguous = evidence["ambiguousFlow"]
    assert ambiguous["reply"]["initialPostDispatchStatus"] == "unknown"
    assert ambiguous["reply"]["executeRetryCode"] == "ACTION_ALREADY_DISPATCHED"
    assert ambiguous["reply"]["finalStatus"] == "unknown"
    assert ambiguous["browser"] == {
        "callOrder": ["inspect", "dispatch", "verify", "verify"],
        "dispatchCount": 1,
        "verifyCount": 2,
    }

    serialized = json.dumps(evidence, ensure_ascii=False, sort_keys=True)
    assert not SENSITIVE.search(serialized)
    assert "/Users/" not in serialized
    assert all(value not in serialized for value in PUBLIC_TEXT)
    assert marker.read_text(encoding="utf-8") == "sentinel"
    assert list(marker.parent.iterdir()) == [marker]

    for scenario, expected_status in (
        ("verified", "verified"),
        ("ambiguous", "unknown"),
    ):
        scenario_root = workspace / scenario
        assert (scenario_root / "electron-user-data").is_dir()
        database_path = scenario_root / "hermes-home" / "douyin-lead" / "douyin_lead.db"
        assert database_path.is_file()
        with sqlite3.connect(database_path) as connection:
            assert (
                connection.execute("SELECT COUNT(*) FROM content_items").fetchone()[0]
                == 1
            )
            assert (
                connection.execute("SELECT COUNT(*) FROM comments").fetchone()[0] == 2
            )
            assert connection.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == 1
            assert (
                connection.execute("SELECT COUNT(*) FROM reply_drafts").fetchone()[0]
                == 1
            )
            action = connection.execute("SELECT status FROM reply_actions").fetchone()
            assert action == (expected_status,)
            audits = {
                row[0]
                for row in connection.execute(
                    "SELECT action FROM audit_events WHERE action LIKE 'reply_action.%'"
                )
            }
            assert "reply_action.target_verified" in audits
            assert "reply_action.dispatch_claimed" in audits


def test_fixture_cli_refuses_to_mix_with_a_nonempty_workspace(tmp_path: Path) -> None:
    completed, evidence, workspace, marker = _run(tmp_path, prefill_workspace=True)

    assert completed.returncode == 1
    _validate_schema(evidence)
    assert evidence["verdict"] == "FAIL"
    assert evidence["failureCode"] == "FIXTURE_ASSERTION_FAILED"
    assert (workspace / "existing-state").read_text(encoding="utf-8") == "preserve"
    assert marker.read_text(encoding="utf-8") == "sentinel"
