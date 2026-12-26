"""Tests for the time-bounded, fail-closed pip-audit waiver runner."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "security" / "run_pip_audit.py"
MANIFEST = REPO_ROOT / ".github" / "pip-audit-waivers.json"


def _load_runner():
    assert SCRIPT.exists(), f"missing runner script: {SCRIPT}"
    spec = importlib.util.spec_from_file_location("run_pip_audit", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _waiver(**overrides):
    waiver = {
        "id": "CVE-2026-137940",
        "package": "pillow",
        "version": "13.0.0",
        "expires_on": "2027-01-10",
        "reason": "ImageMath INT32_MIN / -1 overflow; application code does not use ImageMath",
        "forbidden_symbol": "ImageMath",
        "scan_paths": ["app.py"],
    }
    waiver.update(overrides)
    return waiver


def _make_tree(tmp_path, waiver=None, files=None):
    (tmp_path / "requirements.txt").write_text("Pillow>=13.0.0\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("print('clean')\n", encoding="utf-8")
    manifest = tmp_path / ".github" / "pip-audit-waivers.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps([waiver if waiver is not None else _waiver()]), encoding="utf-8")
    for rel_path, text in (files or {}).items():
        path = tmp_path / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return manifest


def test_valid_unexpired_waiver_and_clean_source_builds_exact_command(tmp_path):
    runner = _load_runner()
    manifest = _make_tree(tmp_path)

    command = runner.build_pip_audit_command(
        manifest_path=manifest,
        requirement="requirements.txt",
        today=date(2026, 12, 27),
        root=tmp_path,
    )

    assert command == [
        "pip-audit",
        "--strict",
        "--desc",
        "--requirement",
        "requirements.txt",
        "--ignore-vuln",
        "CVE-2026-137940",
    ]


def test_waiver_expires_and_fails_closed_after_expiry_date(tmp_path):
    runner = _load_runner()
    manifest = _make_tree(tmp_path)

    with pytest.raises(runner.WaiverError):
        runner.build_pip_audit_command(
            manifest_path=manifest,
            requirement="requirements.txt",
            today=date(2027, 1, 11),
            root=tmp_path,
        )

    exit_code = runner.main(
        [
            "--manifest",
            str(manifest),
            "--requirement",
            "requirements.txt",
            "--today",
            "2027-01-11",
            "--dry-run",
            "--root",
            str(tmp_path),
        ]
    )
    assert exit_code != 0


@pytest.mark.parametrize(
    "source",
    [
        "from PIL import ImageMath\n",
        "import PIL.ImageMath\n",
        "PIL.ImageMath.eval('x', x=1)\n",
    ],
)
def test_forbidden_imagemath_reference_fails_closed(tmp_path, source):
    runner = _load_runner()
    manifest = _make_tree(
        tmp_path,
        waiver=_waiver(scan_paths=["app.py", "pkg"]),
        files={"pkg/module.py": source},
    )

    with pytest.raises(runner.WaiverError):
        runner.build_pip_audit_command(
            manifest_path=manifest,
            requirement="requirements.txt",
            today=date(2026, 12, 27),
            root=tmp_path,
        )


@pytest.mark.parametrize("missing_field", ["expires_on", "reason", "package", "version", "id"])
def test_waiver_missing_required_field_fails_closed(tmp_path, missing_field):
    runner = _load_runner()
    waiver = _waiver()
    waiver.pop(missing_field)
    manifest = _make_tree(tmp_path, waiver=waiver)

    with pytest.raises(runner.WaiverError):
        runner.build_pip_audit_command(
            manifest_path=manifest,
            requirement="requirements.txt",
            today=date(2026, 12, 27),
            root=tmp_path,
        )


@pytest.mark.parametrize(
    "overrides",
    [
        {"id": "CVE-*"},
        {"package": "pill*"},
        {"version": "13.*"},
        {"scan_paths": ["*"]},
    ],
)
def test_waiver_wildcards_are_rejected(tmp_path, overrides):
    runner = _load_runner()
    manifest = _make_tree(tmp_path, waiver=_waiver(**overrides))

    with pytest.raises(runner.WaiverError):
        runner.build_pip_audit_command(
            manifest_path=manifest,
            requirement="requirements.txt",
            today=date(2026, 12, 27),
            root=tmp_path,
        )


def test_real_repository_manifest_is_valid_single_cve_and_source_has_no_imagemath():
    runner = _load_runner()
    assert MANIFEST.exists(), f"missing manifest: {MANIFEST}"

    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    assert len(data) == 1
    waiver = data[0]
    assert waiver["id"] == "CVE-2026-137940"
    assert waiver["package"].lower() == "pillow"
    assert waiver["version"] == "13.0.0"
    assert waiver["expires_on"] == "2027-01-10"
    assert waiver["forbidden_symbol"] == "ImageMath"

    today = date(2026, 12, 27)
    command = runner.build_pip_audit_command(
        manifest_path=MANIFEST,
        requirement="requirements.txt",
        today=today,
        root=REPO_ROOT,
    )
    assert command == [
        "pip-audit",
        "--strict",
        "--desc",
        "--requirement",
        "requirements.txt",
        "--ignore-vuln",
        "CVE-2026-137940",
    ]

    waivers = runner.load_waivers(MANIFEST, today=today)
    assert runner.scan_for_forbidden_symbols(REPO_ROOT, waivers) == []


def test_duplicate_cve_ids_are_rejected(tmp_path):
    runner = _load_runner()
    manifest = tmp_path / ".github" / "pip-audit-waivers.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps([_waiver(), _waiver()]), encoding="utf-8")
    (tmp_path / "app.py").write_text("print('clean')\n", encoding="utf-8")

    with pytest.raises(runner.WaiverError):
        runner.load_waivers(manifest, today=date(2026, 12, 27))


def test_installed_version_mismatch_fails_closed(tmp_path, monkeypatch):
    runner = _load_runner()
    manifest = _make_tree(tmp_path)
    monkeypatch.setattr(runner.importlib.metadata, "version", lambda package: "13.0.0")

    runner.build_pip_audit_command(
        manifest_path=manifest,
        requirement="requirements.txt",
        today=date(2026, 12, 27),
        root=tmp_path,
        verify_installed=True,
    )

    monkeypatch.setattr(runner.importlib.metadata, "version", lambda package: "12.2.0")
    with pytest.raises(runner.WaiverError):
        runner.build_pip_audit_command(
            manifest_path=manifest,
            requirement="requirements.txt",
            today=date(2026, 12, 27),
            root=tmp_path,
            verify_installed=True,
        )

    def _missing(package):
        raise runner.importlib.metadata.PackageNotFoundError(package)

    monkeypatch.setattr(runner.importlib.metadata, "version", _missing)
    with pytest.raises(runner.WaiverError):
        runner.build_pip_audit_command(
            manifest_path=manifest,
            requirement="requirements.txt",
            today=date(2026, 12, 27),
            root=tmp_path,
            verify_installed=True,
        )


def test_manifest_scan_paths_cover_production_and_services_and_expiry_boundary():
    runner = _load_runner()
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    scan_paths = set(data[0]["scan_paths"])
    required = {
        "app.py",
        "run_offline.py",
        "run_services.py",
        "admission",
        "dags",
        "api-gateway",
        "cache-service",
        "generation-service",
        "monitoring-service",
        "retrieval-service",
        "rewrite-service",
    }
    assert required <= scan_paths
    for relative_path in scan_paths:
        assert (REPO_ROOT / relative_path).exists(), relative_path

    valid = runner.build_pip_audit_command(
        manifest_path=MANIFEST,
        requirement="requirements.txt",
        today=date(2027, 1, 10),
        root=REPO_ROOT,
    )
    assert "--ignore-vuln" in valid
    with pytest.raises(runner.WaiverError):
        runner.build_pip_audit_command(
            manifest_path=MANIFEST,
            requirement="requirements.txt",
            today=date(2027, 1, 11),
            root=REPO_ROOT,
        )


def test_security_workflow_uses_waiver_runner_not_bare_or_hardcoded_ignore():
    text = (REPO_ROOT / ".github" / "workflows" / "security.yml").read_text(encoding="utf-8")
    assert "python scripts/security/run_pip_audit.py --requirement requirements.txt" in text
    assert "run: pip-audit" not in text
    assert "--ignore-vuln" not in text
