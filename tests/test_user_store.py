import os
import tempfile

import pytest

from auth.user_store import DEPARTMENTS, ROLES, UserStore


@pytest.fixture
def store():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test_users.db")
        yield UserStore(db_path=db_path)


def test_create_user(store):
    user = store.create_user("u1", "alice", "password123", "Alice", ["rd"], ["rd_dept"])
    assert user.user_id == "u1"
    assert user.username == "alice"
    assert user.role_mask == ROLES["rd"]  # rd role from config.json
    assert user.dept_mask == DEPARTMENTS["rd_dept"]  # rd_dept from config.json
    assert "rd" in user.roles


def test_authenticate_success(store):
    store.create_user("u2", "bob", "secret", "Bob", ["admin"], [])
    user = store.authenticate("bob", "secret")
    assert user is not None
    assert user.username == "bob"


def test_authenticate_wrong_password(store):
    store.create_user("u3", "carol", "password", "Carol", ["rd"], [])
    user = store.authenticate("carol", "wrongpassword")
    assert user is None


def test_authenticate_nonexistent_user(store):
    user = store.authenticate("nobody", "password")
    assert user is None


def test_list_users(store):
    store.create_user("u4", "dave", "pass1", "Dave", ["rd"], [])
    store.create_user("u5", "eve", "pass2", "Eve", ["sales"], [])
    users = store.list_users()
    assert len(users) == 2


def test_update_roles(store):
    store.create_user("u6", "frank", "pass", "Frank", ["rd"], ["rd_dept"])
    updated = store.update_user_roles("u6", ["admin", "rd"], ["regulation_dept"])
    # admin mask (0x7FFFFFFF) 已包含所有位，OR rd(1) 结果不变
    assert updated.role_mask == ROLES["admin"] | ROLES["rd"]
    assert updated.dept_mask == DEPARTMENTS["regulation_dept"]
    assert "admin" in updated.roles
    assert "regulation_dept" in updated.departments


def test_sqlite_connections_enable_wal_foreign_keys_and_busy_timeout(store):
    import sqlite3

    with store._connect() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] >= 5000
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            conn.execute("INSERT INTO user_roles (user_id, role_name) VALUES (?, ?)", ("missing", "rd"))


def test_unknown_role_or_department_is_rejected_without_partial_user(store):
    with pytest.raises(ValueError, match="unknown role"):
        store.create_user("bad-role", "bad-role", "password123", "Bad", ["not-a-role"], [])

    with pytest.raises(ValueError, match="unknown department"):
        store.create_user("bad-dept", "bad-dept", "password123", "Bad", ["rd"], ["not-a-dept"])

    assert store.get_user("bad-role") is None
    assert store.get_user("bad-dept") is None


def test_role_update_rejects_unknown_values_without_changing_current_permissions(store):
    user = store.create_user("u7", "grace", "password123", "Grace", ["rd"], ["rd_dept"])

    with pytest.raises(ValueError, match="unknown role"):
        store.update_user_roles(user.user_id, ["unknown"], [])

    current = store.get_user(user.user_id)
    assert current.role_mask == ROLES["rd"]
    assert current.dept_mask == DEPARTMENTS["rd_dept"]
    assert current.roles == ["rd"]
    assert current.departments == ["rd_dept"]


def test_identity_database_backup_and_restore_preserve_users_and_relationships(tmp_path):
    from scripts.identity_db import backup_database, restore_database

    source = tmp_path / "users.db"
    backup = tmp_path / "backup" / "users.db"
    restored = tmp_path / "restore" / "users.db"
    store = UserStore(db_path=str(source))
    store.create_user("u8", "heidi", "password123", "Heidi", ["rd", "sales"], ["rd_dept"])

    backup_database(source, backup)
    restore_database(backup, restored)
    restored_store = UserStore(db_path=str(restored))

    assert restored_store.get_user("u8").to_dict() == store.get_user("u8").to_dict()
    assert restored_store.authenticate("heidi", "password123") is not None
    assert backup.stat().st_mode & 0o777 == 0o600


def test_restore_refuses_overwrite_without_explicit_operator_confirmation(tmp_path):
    from scripts.identity_db import backup_database, restore_database

    source = tmp_path / "users.db"
    backup = tmp_path / "backup.db"
    UserStore(db_path=str(source))
    backup_database(source, backup)
    destination = tmp_path / "existing.db"
    UserStore(db_path=str(destination))

    with pytest.raises(FileExistsError, match="--replace"):
        restore_database(backup, destination)


def test_restore_replaces_stale_sqlite_sidecars_with_the_verified_backup(tmp_path):
    from scripts.identity_db import backup_database, restore_database

    source = tmp_path / "source.db"
    backup = tmp_path / "backup.db"
    destination = tmp_path / "destination.db"
    UserStore(db_path=str(source))
    UserStore(db_path=str(destination))
    backup_database(source, backup)
    for suffix in ("-wal", "-shm", "-journal"):
        destination.with_name(destination.name + suffix).write_bytes(b"stale sidecar")

    restore_database(backup, destination, replace=True)

    assert all(not destination.with_name(destination.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal"))


def test_production_database_url_cannot_silently_fall_back_to_a_path(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "postgresql://identity.example/users")

    with pytest.raises(RuntimeError, match="supports SQLite only"):
        UserStore()


def test_concurrent_permission_updates_remain_transactionally_consistent(store):
    from concurrent.futures import ThreadPoolExecutor

    store.create_user("u9", "ivan", "password123", "Ivan", ["rd"], ["rd_dept"])
    assignments = [("rd", "rd_dept"), ("sales", "sales_dept")] * 10

    def update(pair):
        role, department = pair
        store.update_user_roles("u9", [role], [department])

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(update, assignments))

    current = store.get_user("u9")
    assert (current.roles[0], current.departments[0]) in {("rd", "rd_dept"), ("sales", "sales_dept")}
    assert current.role_mask == ROLES[current.roles[0]]
    assert current.dept_mask == DEPARTMENTS[current.departments[0]]


def test_sqlite_permission_change_invalidates_existing_industrial_identity(store, monkeypatch):
    from fastapi import HTTPException

    from common.auth import revalidate_current_identity
    from common.models import UserIdentity

    user = store.create_user("u10", "judy", "password123", "Judy", ["rd"], ["rd_dept"])
    identity = UserIdentity(
        user_id=user.user_id,
        user_role_mask=user.role_mask,
        user_dept_mask=user.dept_mask,
    )
    monkeypatch.setenv("RAG_RELEASE_PROFILE", "industrial")
    monkeypatch.setattr("api.routes_auth.get_store", lambda: store)

    revalidate_current_identity(identity)
    store.update_user_roles(user.user_id, ["sales"], ["sales_dept"])

    with pytest.raises(HTTPException) as error:
        revalidate_current_identity(identity)
    assert error.value.status_code == 401
