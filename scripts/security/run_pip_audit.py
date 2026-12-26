#!/usr/bin/env python3
"""Run pip-audit with a time-bounded, fail-closed, source-verified waiver."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import re
import shlex
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / ".github" / "pip-audit-waivers.json"

_REQUIRED_FIELDS = (
    "id",
    "package",
    "version",
    "expires_on",
    "reason",
    "forbidden_symbol",
    "scan_paths",
)
_WILDCARD_RE = re.compile(r"[*?\[\]{}]")
_CVE_RE = re.compile(r"^CVE-\d{4}-\d+$")
_PACKAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_VERSION_RE = re.compile(r"^[0-9]+(?:\.[0-9A-Za-z]+)*(?:[.+-][0-9A-Za-z.+-]+)?$")
_SYMBOL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SKIP_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules"})


class WaiverError(RuntimeError):
    """Raised when a waiver is invalid, expired, or cannot be verified."""


def _parse_iso_date(value: str, field: str) -> date:
    if not isinstance(value, str) or not value.strip():
        raise WaiverError(f"{field} must be a non-empty ISO YYYY-MM-DD date")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise WaiverError(f"{field} is not a valid ISO date: {value!r}") from exc


def _validate_text_field(entry: dict, field: str, index: int) -> str:
    value = entry.get(field)
    if not isinstance(value, str) or not value.strip():
        raise WaiverError(f"waiver[{index}] missing required field: {field}")
    if _WILDCARD_RE.search(value):
        raise WaiverError(f"waiver[{index}].{field} contains an illegal wildcard: {value!r}")
    return value


def _validate_scan_paths(entry: dict, index: int) -> list[str]:
    raw = entry.get("scan_paths")
    if not isinstance(raw, list) or not raw:
        raise WaiverError(f"waiver[{index}] missing required field: scan_paths")
    paths: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise WaiverError(f"waiver[{index}].scan_paths contains an empty path")
        if _WILDCARD_RE.search(item):
            raise WaiverError(f"waiver[{index}].scan_paths contains an illegal wildcard: {item!r}")
        path = Path(item)
        if path.is_absolute() or ".." in path.parts:
            raise WaiverError(f"waiver[{index}].scan_paths must stay inside the repository: {item!r}")
        paths.append(item)
    return paths


def load_waivers(manifest_path: Path | str, *, today: date | None = None) -> list[dict]:
    path = Path(manifest_path)
    today_date = today if today is not None else date.today()
    if isinstance(today_date, str):
        today_date = _parse_iso_date(today_date, "--today")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WaiverError(f"cannot read waiver manifest {path}: {exc}") from exc
    if not isinstance(data, list) or not data:
        raise WaiverError("waiver manifest must be a non-empty JSON array")
    validated: list[dict] = []
    seen_ids: set[str] = set()
    for index, entry in enumerate(data):
        if not isinstance(entry, dict):
            raise WaiverError(f"waiver[{index}] must be a JSON object")
        for field in _REQUIRED_FIELDS:
            if field not in entry:
                raise WaiverError(f"waiver[{index}] missing required field: {field}")
        waiver_id = _validate_text_field(entry, "id", index)
        if not _CVE_RE.fullmatch(waiver_id):
            raise WaiverError(f"waiver[{index}].id is not a concrete CVE id: {waiver_id!r}")
        if waiver_id in seen_ids:
            raise WaiverError(f"waiver[{index}].id is duplicated: {waiver_id!r}")
        seen_ids.add(waiver_id)
        package = _validate_text_field(entry, "package", index)
        if not _PACKAGE_RE.fullmatch(package):
            raise WaiverError(f"waiver[{index}].package is invalid: {package!r}")
        version = _validate_text_field(entry, "version", index)
        if not _VERSION_RE.fullmatch(version):
            raise WaiverError(f"waiver[{index}].version is invalid: {version!r}")
        reason = _validate_text_field(entry, "reason", index)
        if not reason.strip():
            raise WaiverError(f"waiver[{index}].reason is empty")
        expires_on = _validate_text_field(entry, "expires_on", index)
        expires = _parse_iso_date(expires_on, f"waiver[{index}].expires_on")
        if today_date > expires:
            raise WaiverError(
                f"waiver[{index}] for {waiver_id} expired on {expires_on} " f"(today={today_date.isoformat()})"
            )
        symbol = _validate_text_field(entry, "forbidden_symbol", index)
        if not _SYMBOL_RE.fullmatch(symbol):
            raise WaiverError(f"waiver[{index}].forbidden_symbol is invalid: {symbol!r}")
        scan_paths = _validate_scan_paths(entry, index)
        validated.append(
            {
                "id": waiver_id,
                "package": package,
                "version": version,
                "expires_on": expires_on,
                "reason": reason,
                "forbidden_symbol": symbol,
                "scan_paths": scan_paths,
            }
        )
    return validated


def _iter_scan_files(root: Path, relative_path: str):
    target = root / relative_path
    if not target.exists():
        raise WaiverError(f"waiver scan path does not exist: {relative_path}")
    resolved = target.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise WaiverError(f"waiver scan path escapes repository: {relative_path}") from exc
    if target.is_file():
        yield target
        return
    if target.is_dir():
        for path in sorted(target.rglob("*")):
            if not path.is_file():
                continue
            if any(part in _SKIP_DIRS for part in path.relative_to(root).parts):
                continue
            yield path
        return
    raise WaiverError(f"waiver scan path is neither file nor directory: {relative_path}")


def scan_for_forbidden_symbols(root: Path | str, waivers: list[dict]) -> list[str]:
    root_path = Path(root)
    hits: list[str] = []
    for waiver in waivers:
        symbol = waiver["forbidden_symbol"]
        needle = symbol.encode("utf-8")
        for relative_path in waiver["scan_paths"]:
            for path in _iter_scan_files(root_path, relative_path):
                try:
                    content = path.read_bytes()
                except OSError as exc:
                    raise WaiverError(f"cannot read {path}: {exc}") from exc
                if needle in content:
                    try:
                        display = path.relative_to(root_path).as_posix()
                    except ValueError:
                        display = path.as_posix()
                    hits.append(f"{display}: contains forbidden symbol {symbol}")
    return hits


def verify_installed_versions(waivers: list[dict]) -> None:
    for waiver in waivers:
        package = waiver["package"]
        expected = waiver["version"]
        try:
            installed = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError as exc:
            raise WaiverError(
                f"waiver for {waiver['id']} requires {package}=={expected} " "but the package is not installed"
            ) from exc
        if installed != expected:
            raise WaiverError(
                f"waiver for {waiver['id']} requires {package}=={expected} " f"but installed version is {installed}"
            )


def build_pip_audit_command(
    *,
    manifest_path: Path | str | None = None,
    requirement: str | Path = "requirements.txt",
    today: date | str | None = None,
    root: Path | str | None = None,
    verify_installed: bool = False,
) -> list[str]:
    root_path = Path(root) if root is not None else ROOT
    manifest = Path(manifest_path) if manifest_path is not None else root_path / ".github" / "pip-audit-waivers.json"
    today_date = _parse_iso_date(today, "--today") if isinstance(today, str) else (today or date.today())
    waivers = load_waivers(manifest, today=today_date)
    if verify_installed:
        verify_installed_versions(waivers)
    hits = scan_for_forbidden_symbols(root_path, waivers)
    if hits:
        raise WaiverError("forbidden waiver symbol found: " + "; ".join(hits))
    command = [
        "pip-audit",
        "--strict",
        "--desc",
        "--requirement",
        str(requirement),
    ]
    for waiver in waivers:
        command.extend(["--ignore-vuln", waiver["id"]])
    return command


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default=None, help="path to pip-audit waiver manifest")
    parser.add_argument("--requirement", default="requirements.txt", help="requirements file to audit")
    parser.add_argument("--today", default=None, help="override current date (YYYY-MM-DD)")
    parser.add_argument("--dry-run", action="store_true", help="print command without running pip-audit")
    parser.add_argument("--root", default=None, help="repository root used to resolve scan paths")
    args = parser.parse_args(argv)
    try:
        command = build_pip_audit_command(
            manifest_path=args.manifest,
            requirement=args.requirement,
            today=args.today,
            root=args.root,
            verify_installed=not args.dry_run,
        )
    except WaiverError as exc:
        print(f"pip-audit waiver check failed: {exc}", file=sys.stderr)
        return 2
    if args.dry_run:
        print(shlex.join(command))
        return 0
    try:
        completed = subprocess.run(command, check=False)
    except FileNotFoundError as exc:
        print(f"pip-audit waiver runner failed to start: {exc}", file=sys.stderr)
        return 127
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
