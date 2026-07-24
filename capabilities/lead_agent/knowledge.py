"""Local, explicit knowledge-base manifest. No broad filesystem indexing."""

from __future__ import annotations

from pathlib import Path


def _knowledge_dir() -> Path:
    from hermes_constants import get_hermes_home
    return get_hermes_home() / "data" / "lead-agent" / "knowledge"


KNOWLEDGE_PATHS = (
    "docs/20260718-出海增长销售数据库与对赌报价框架.md",
    "docs/20260717-预见之网业务矩阵与销售承诺底稿.md",
    "docs/20260718-佛山户外家具A组首封开发邮件.md",
    "docs/7-day-first-order-runbook.md",
    "docs/20260718-Hermes企业获客Agent自进化记录.md",
    ".agents/skills/b2b-export-lead-research/SKILL.md",
)


def knowledge_manifest() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    base = _knowledge_dir()
    for relative in KNOWLEDGE_PATHS:
        path = base / relative
        rows.append(
            {
                "path": relative,
                "absolute_path": str(path),
                "exists": path.is_file(),
                "bytes": path.stat().st_size if path.is_file() else 0,
            }
        )
    return rows


def knowledge_ready() -> bool:
    return all(bool(row["exists"]) for row in knowledge_manifest())
