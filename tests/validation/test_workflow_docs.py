"""Contract tests for the workflow docs and README closeout declaration."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

REQUIRED_WORKFLOW_FILES = [
    ROOT / "docs/agents/issue-tracker.md",
    ROOT / "docs/agents/domain.md",
    ROOT / "GLOSSARY.md",
    ROOT / "docs/adr/0001-canonical-modular-monolith-and-evidence-gates.md",
    ROOT / "docs/adr/0002-synthetic-fixture-inline-provenance.md",
    ROOT / ".scratch/engineering-closeout/spec.md",
]

ALLOWED_STATUSES = {"ready-for-agent", "in-progress", "blocked", "done"}
BACKTICK_TOKEN_RE = re.compile(r"`([A-Z][A-Z0-9_]+)`")


def _read(path: Path) -> str:
    assert path.is_file(), f"missing workflow document: {path.relative_to(ROOT)}"
    return path.read_text(encoding="utf-8")


def canonical_evidence_levels() -> set[str]:
    """Parse the canonical evidence levels from the vocabulary table."""
    text = _read(ROOT / "docs/evidence-map.md")
    lines = text.splitlines()
    section = next(
        (index for index, line in enumerate(lines) if line.strip() == "## Classification vocabulary"),
        None,
    )
    assert section is not None, "docs/evidence-map.md must keep the classification vocabulary section"
    header = next(
        (index for index in range(section + 1, len(lines)) if lines[index].strip().lower().startswith("| level |")),
        None,
    )
    assert header is not None, "evidence-map vocabulary table must have a '| Level |' header"
    levels: set[str] = set()
    for line in lines[header + 1 :]:
        if not line.startswith("|"):
            if line.strip():
                break
            continue
        if "---" in line:
            continue
        first_cell = line.strip("|").split("|")[0]
        levels.update(BACKTICK_TOKEN_RE.findall(first_cell))
    assert levels, "evidence-map vocabulary table parsed no levels"
    return levels


def closeout_section() -> str:
    text = _read(ROOT / "README.md")
    lines = text.splitlines()
    start = next(
        (
            index
            for index, line in enumerate(lines)
            if line.startswith("## ") and "收尾" in line
        ),
        None,
    )
    assert start is not None, "README.md must have a closeout section heading containing '收尾'"
    end = next(
        (index for index in range(start + 1, len(lines)) if lines[index].startswith("## ")),
        len(lines),
    )
    return "\n".join(lines[start:end])


def assumption_table_rows(section: str) -> list[list[str]]:
    lines = section.splitlines()
    header_index = next(
        (
            index
            for index, line in enumerate(lines)
            if line.startswith("|") and "假设" in line and "证据" in line and ("核验" in line or "验证" in line)
        ),
        None,
    )
    assert header_index is not None, "closeout section must include an assumptions table with evidence/verification columns"
    rows: list[list[str]] = []
    for line in lines[header_index + 1 :]:
        if not line.startswith("|"):
            break
        if "---" in line:
            continue
        rows.append([cell.strip() for cell in line.strip("|").split("|")])
    assert rows, "assumptions table must contain data rows"
    return rows


def ticket_metadata(path: Path) -> tuple[str, list[str]]:
    text = _read(path)
    status_match = re.search(r"^\*\*Status:\*\*\s*([A-Za-z-]+)\s*$", text, re.MULTILINE)
    assert status_match, f"{path.name}: missing **Status:** line"
    status = status_match.group(1)
    assert status in ALLOWED_STATUSES, f"{path.name}: invalid status {status!r}"

    blocked_match = re.search(r"^\*\*Blocked by:\*\*\s*(.+?)\s*$", text, re.MULTILINE)
    assert blocked_match, f"{path.name}: missing **Blocked by:** line"
    blocked_value = blocked_match.group(1)
    if blocked_value.strip("` ").lower() == "none":
        return status, []
    blockers = re.findall(r"`?([0-9A-Za-z._-]+\.md)`?", blocked_value)
    assert blockers, f"{path.name}: **Blocked by:** must name ticket filenames or 'none'"
    return status, blockers


def test_required_workflow_files_exist():
    for path in REQUIRED_WORKFLOW_FILES:
        assert path.is_file(), f"missing workflow file: {path.relative_to(ROOT)}"

    issues_dir = ROOT / ".scratch/engineering-closeout/issues"
    assert issues_dir.is_dir(), "missing closeout issues directory"
    tickets = sorted(issues_dir.glob("*.md"))
    assert tickets, "closeout issues directory must contain tickets"
    assert any(ticket.name.startswith("03-") for ticket in tickets)
    for ticket in tickets:
        assert ticket.is_file()


def test_agents_md_points_to_workflow_docs():
    agents = _read(ROOT / "AGENTS.md")
    assert "## Agent skills" in agents
    for reference in (
        "docs/agents/issue-tracker.md",
        "docs/agents/domain.md",
        "GLOSSARY.md",
        "docs/adr/",
    ):
        assert reference in agents, f"AGENTS.md must reference {reference}"


def test_docs_index_lists_workflow_surface():
    index = _read(ROOT / "docs/README.md")
    for reference in (
        "agents/issue-tracker.md",
        "agents/domain.md",
        "GLOSSARY.md",
        "adr/0001-canonical-modular-monolith-and-evidence-gates.md",
        "adr/0002-synthetic-fixture-inline-provenance.md",
    ):
        assert reference in index, f"docs/README.md must index {reference}"


def test_gitignore_ignores_spike_scratch():
    gitignore = _read(ROOT / ".gitignore")
    assert ".scratch/spikes/" in gitignore


def test_tickets_have_valid_metadata_and_acyclic_blockers():
    issues_dir = ROOT / ".scratch/engineering-closeout/issues"
    tickets = sorted(issues_dir.glob("*.md"))
    graph: dict[str, list[str]] = {}
    for ticket in tickets:
        _, blockers = ticket_metadata(ticket)
        for blocker in blockers:
            assert (issues_dir / blocker).is_file(), f"{ticket.name}: blocker ticket does not exist: {blocker}"
        graph[ticket.name] = blockers

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str) -> None:
        if node in visited:
            return
        assert node not in visiting, f"ticket dependency cycle involving {node}"
        visiting.add(node)
        for blocker in graph.get(node, []):
            visit(blocker)
        visiting.remove(node)
        visited.add(node)

    for ticket_name in graph:
        visit(ticket_name)


def test_readme_closeout_declaration_matches_contract():
    levels = canonical_evidence_levels()
    section = closeout_section()

    for token in ("收尾", "一句话演示", "假设", "非目标", "PENDING"):
        assert token in section, f"README closeout section must contain {token!r}"

    for token in ("权限", "Query Rewrite", "检索", "Evidence Gate", "Answer Gate", "拒答"):
        assert token in section, f"README closeout demo must describe {token!r}"

    for reference in (
        "docs/evidence-map.md",
        "DATA_PROVENANCE.md",
        "GLOSSARY.md",
        "docs/adr/",
    ):
        assert reference in section, f"README closeout section must reference {reference}"

    rows = assumption_table_rows(section)
    parsed_rows: list[tuple[str, set[str]]] = []
    for row in rows:
        joined = " | ".join(row)
        tokens = set(BACKTICK_TOKEN_RE.findall(joined))
        assert tokens, f"assumption row has no canonical evidence level: {joined}"
        assert tokens <= levels, f"assumption row uses non-canonical evidence level(s): {tokens - levels}"
        parsed_rows.append((joined, tokens))

    assert any(tokens == {"PENDING"} and "模型" in row and "生产" in row for row, tokens in parsed_rows), (
        "assumptions must keep external model/production assets PENDING"
    )

    inline_rows = [row for row, _ in parsed_rows if "_data_class" in row]
    assert inline_rows, "assumptions must state the inline _data_class provenance"
    inline_row = inline_rows[0]
    assert "`REPO_VERIFIED`" in inline_row
    assert "`DESIGN_TARGET`" not in inline_row
    assert "DATA_MANIFEST.json" in inline_row
    assert "test_fixture_inline_provenance.py" in inline_row or "check_public_repository_boundary.py" in inline_row
    assert "记录级" in inline_row and ("已关闭" in inline_row or "closed" in inline_row)
    assert "字段级" in inline_row and ("投影" in inline_row or "projection" in inline_row)
    assert "仍" in inline_row or "remain" in inline_row.lower()

    for token in ("法律意见", "凭据", "生产部署", "Real Corpus V1", "Spec Kit"):
        assert token in section, f"README non-goals must cover {token!r}"

    assert "不构成法律意见" in section
    assert "不代表生产部署" in section or "不声称生产部署" in section
    assert not re.search(r"(?<!不)(?:提供|构成)[^\n。]{0,8}法律意见", section)
    assert not re.search(r"(?:已|已经|完成)[^\n。]{0,8}生产部署", section)
    assert not re.search(r"production[- ]deployed|deployed in production", section, re.IGNORECASE)
