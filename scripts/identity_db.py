"""Create, verify, and restore consistent SQLite identity database backups."""

from __future__ import annotations

import argparse
import os
import sqlite3
import tempfile
from pathlib import Path


def _verify_database(path: Path) -> None:
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
        result = connection.execute("PRAGMA integrity_check").fetchone()
        if result is None or result[0] != "ok":
            raise RuntimeError(f"SQLite integrity check failed for {path}: {result}")
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError(f"SQLite foreign-key check failed for {path}: {violations[:10]}")


def _online_copy(source: Path, destination: Path) -> None:
    with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as source_db:
        with sqlite3.connect(destination) as destination_db:
            source_db.backup(destination_db)
    _verify_database(destination)
    os.chmod(destination, 0o600)


def backup_database(source: str | Path, destination: str | Path) -> Path:
    """Take and verify an SQLite online backup, publishing it atomically."""
    source_path, destination_path = Path(source).resolve(), Path(destination).resolve()
    if source_path == destination_path or not source_path.is_file():
        raise ValueError("source must be an existing database distinct from destination")
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    if destination_path.exists():
        raise FileExistsError(destination_path)
    fd, temporary = tempfile.mkstemp(prefix=f".{destination_path.name}.", suffix=".tmp", dir=destination_path.parent)
    os.close(fd)
    temporary_path = Path(temporary)
    try:
        _online_copy(source_path, temporary_path)
        # Hard-link publication is atomic and fails if another process created
        # the destination after the earlier existence check.
        os.link(temporary_path, destination_path)
        temporary_path.unlink()
        os.chmod(destination_path, 0o600)
    finally:
        temporary_path.unlink(missing_ok=True)
    return destination_path


def restore_database(backup: str | Path, destination: str | Path, *, replace: bool = False) -> Path:
    """Verify a backup and atomically publish it as a stopped-app restore target."""
    backup_path, destination_path = Path(backup).resolve(), Path(destination).resolve()
    if backup_path == destination_path or not backup_path.is_file():
        raise ValueError("backup must be an existing database distinct from destination")
    _verify_database(backup_path)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    if destination_path.exists() and not replace:
        raise FileExistsError(f"{destination_path} exists; pass --replace after preserving the current database")
    fd, temporary = tempfile.mkstemp(
        prefix=f".{destination_path.name}.", suffix=".restore", dir=destination_path.parent
    )
    os.close(fd)
    temporary_path = Path(temporary)
    try:
        _online_copy(backup_path, temporary_path)
        os.replace(temporary_path, destination_path)
        for suffix in ("-wal", "-shm", "-journal"):
            destination_path.with_name(destination_path.name + suffix).unlink(missing_ok=True)
        os.chmod(destination_path, 0o600)
    finally:
        temporary_path.unlink(missing_ok=True)
    return destination_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    backup_parser = subparsers.add_parser("backup")
    backup_parser.add_argument("source")
    backup_parser.add_argument("destination")
    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument("database")
    restore_parser = subparsers.add_parser("restore")
    restore_parser.add_argument("backup")
    restore_parser.add_argument("destination")
    restore_parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()

    if args.command == "backup":
        path = backup_database(args.source, args.destination)
    elif args.command == "verify":
        path = Path(args.database).resolve()
        _verify_database(path)
    else:
        path = restore_database(args.backup, args.destination, replace=args.replace)
    print(f"OK: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
