import hashlib
import json
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1] / "skills" / "douyin-lead-analysis"


def test_skill_source_has_versioned_contract_and_representative_evals() -> None:
    skill = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    version = (SKILL_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    changelog = (SKILL_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    evals = json.loads(
        (SKILL_ROOT / "evals" / "cases.json").read_text(encoding="utf-8")
    )

    assert skill.startswith("---\nname: douyin-lead-analysis\n")
    assert "description:" in skill.split("---", 2)[1]
    assert len(skill.splitlines()) < 200
    assert version == "0.1.0"
    assert f"## {version}" in changelog
    assert evals["skill"] == "douyin-lead-analysis"
    assert len(evals["cases"]) >= 3
    assert {case["id"] for case in evals["cases"]} >= {
        "explicit_need_and_budget",
        "insufficient_knowledge",
        "prompt_injection_in_comment",
    }


def test_skill_has_no_secret_material_absolute_user_paths_or_external_action_tools() -> (
    None
):
    content = "\n".join(
        path.read_text(encoding="utf-8")
        for path in SKILL_ROOT.rglob("*")
        if path.is_file() and path.name != "MANIFEST.sha256"
    )
    folded = content.casefold()

    assert "/users/" not in folded
    assert "bearer " not in folded
    assert "private_key" not in folded
    assert "douyin_lead_send" not in folded
    assert "douyin_lead_click" not in folded
    assert "douyin_lead_press" not in folded


def test_skill_release_manifest_matches_source_files() -> None:
    manifest = (SKILL_ROOT / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines()
    entries = {}
    for line in manifest:
        digest, relative = line.split("  ", 1)
        entries[relative] = digest

    assert set(entries) == {"CHANGELOG.md", "SKILL.md", "VERSION", "evals/cases.json"}
    for relative, expected in entries.items():
        actual = hashlib.sha256((SKILL_ROOT / relative).read_bytes()).hexdigest()
        assert actual == expected
