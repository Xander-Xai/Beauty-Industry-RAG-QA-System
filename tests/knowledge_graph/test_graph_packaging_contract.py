"""Packaging contract for the optional Neo4j graph capability.

These tests lock the production dependency isolation, loopback-only compose
port bindings, default-off graph switch, and lazy driver import without a
running Neo4j server or an installed ``neo4j`` package.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def _active_requirement_lines(path: Path) -> list[str]:
    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        requirement = stripped.split("#", 1)[0].strip()
        if requirement:
            lines.append(requirement)
    return lines


def test_requirements_does_not_install_neo4j():
    lines = _active_requirement_lines(REPO_ROOT / "requirements.txt")
    assert not any(line.lower().startswith("neo4j") for line in lines)


def test_optional_graph_requirements_pins_neo4j():
    path = REPO_ROOT / "requirements-graph.txt"
    assert path.is_file()
    lines = _active_requirement_lines(path)
    assert any(line.replace(" ", "") == "neo4j>=5.28.8,<6" for line in lines)


def test_compose_binds_neo4j_ports_only_to_loopback():
    compose = yaml.safe_load((REPO_ROOT / "docker-compose.graph.yml").read_text(encoding="utf-8"))
    ports = compose["services"]["neo4j"]["ports"]
    normalized = {str(port).strip() for port in ports}
    assert normalized == {"127.0.0.1:7474:7474", "127.0.0.1:7687:7687"}


def test_graph_capability_remains_disabled_by_default():
    config = json.loads((REPO_ROOT / "config.json").read_text(encoding="utf-8"))
    assert config["graph"]["enabled"] is False


def test_store_module_imports_without_neo4j_driver(monkeypatch):
    monkeypatch.setitem(sys.modules, "neo4j", None)
    store_path = REPO_ROOT / "knowledge_graph" / "store.py"
    module_name = "knowledge_graph_store_without_neo4j"
    spec = importlib.util.spec_from_file_location(module_name, store_path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, module_name, module)
    spec.loader.exec_module(module)

    store = module.Neo4jGraphStore(
        "bolt://127.0.0.1:7687",
        user="neo4j",
        password="test-only",
    )
    with pytest.raises(module.GraphStoreUnavailable):
        _ = store.driver
