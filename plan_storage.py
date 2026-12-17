from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

from admin_storage import RESERVED_NAMES, recycle_exercise


_LOCK = threading.RLock()
_USER_ID = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*\Z")
_ITERATIONS = 600_000


@dataclass(frozen=True, order=True)
class Exercise:
    group: str
    section: str
    filename: str


@dataclass(frozen=True)
class Plan:
    user_id: str
    name: str
    exercises: tuple[Exercise, ...]
    password_salt: str = field(repr=False)
    password_hash: str = field(repr=False)
    revision: str = ""


def _validate_id(user_id: str) -> None:
    if not _USER_ID.fullmatch(user_id) or len(user_id) > 32 or user_id in RESERVED_NAMES:
        raise ValueError("User ID must be lowercase letters, numbers, and single underscores (up to 32 characters).")


def _plan_path(root: Path, user_id: str) -> Path:
    _validate_id(user_id)
    folder = root / user_id
    if folder.is_symlink() or (folder / "plan.json").is_symlink():
        raise ValueError("Invalid user plan location.")
    return folder / "plan.json"


def _load_plan(root: Path, user_id: str) -> Plan:
    path = _plan_path(root, user_id)
    raw = path.read_bytes()
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or data["user_id"] != user_id:
            raise ValueError("Invalid user ID in plan.")
        name, salt, digest, entries = data["name"], data["password_salt"], data["password_hash"], data["exercises"]
        if not isinstance(name, str) or not name.strip() or not isinstance(entries, list):
            raise ValueError("Invalid plan contents.")
        if not isinstance(salt, str) or not isinstance(digest, str):
            raise ValueError("Invalid password data.")
        if len(bytes.fromhex(salt)) != 16 or len(bytes.fromhex(digest)) != 32:
            raise ValueError("Invalid password data.")
        exercises = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("Invalid exercise.")
            group, section, filename = entry["group"], entry["section"], entry["filename"]
            if not all(isinstance(value, str) for value in (group, section, filename)):
                raise ValueError("Invalid exercise.")
            exercises.append(Exercise(group, section, filename))
        if len(set(exercises)) != len(exercises):
            raise ValueError("Duplicate exercise.")
    except (KeyError, TypeError, ValueError, UnicodeDecodeError) as exc:
        raise ValueError(f"Could not read plan for user '{user_id}': {exc}") from exc
    return Plan(user_id, name, tuple(exercises), salt, digest, hashlib.sha256(raw).hexdigest())


def _list_plans(root: Path) -> list[Plan]:
    if not root.exists():
        return []
    return [_load_plan(root, path.name) for path in sorted(root.iterdir()) if path.is_dir() or path.is_symlink()]


def list_plans(root: Path) -> list[Plan]:
    with _LOCK:
        return _list_plans(root)


def load_plan(root: Path, user_id: str) -> Plan:
    with _LOCK:
        return _load_plan(root, user_id)


def _password_hash(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ITERATIONS).hex()


def authenticate(root: Path, user_id: str, password: str) -> Plan:
    with _LOCK:
        plan = _load_plan(root, user_id)
        if not hmac.compare_digest(_password_hash(password, bytes.fromhex(plan.password_salt)), plan.password_hash):
            raise ValueError("Incorrect user ID or password.")
        return plan


def _serialize(plan: Plan) -> bytes:
    data = {
        "user_id": plan.user_id,
        "name": plan.name,
        "password_salt": plan.password_salt,
        "password_hash": plan.password_hash,
        "exercises": [
            {"group": item.group, "section": item.section, "filename": item.filename}
            for item in sorted(plan.exercises)
        ],
    }
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _atomic_write(path: Path, content: bytes) -> None:
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as target:
            temporary = target.name
            target.write(content)
        os.replace(temporary, path)
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)


def _validate_exercises(gif_root: Path, exercises: set[Exercise]) -> None:
    if not exercises:
        raise ValueError("Select at least one exercise.")
    from catalog import collect_gifs

    catalog = collect_gifs(gif_root)
    available = {
        Exercise(group, section, path.name)
        for group, sections in catalog.items()
        for section, paths in sections.items()
        for path in paths
    }
    if not exercises <= available:
        raise ValueError("An exercise is no longer available. Discard and reopen the plan to refresh it.")


def create_plan(root: Path, gif_root: Path, user_id: str, name: str, password: str, exercises: set[Exercise]) -> None:
    _validate_id(user_id)
    name = name.strip()
    if not name or len(name) > 80:
        raise ValueError("Enter a name of up to 80 characters.")
    if len(password) < 8 or len(password) > 128:
        raise ValueError("Password must contain 8 to 128 characters.")
    with _LOCK:
        _validate_exercises(gif_root, exercises)
        path = _plan_path(root, user_id)
        root.mkdir(parents=True, exist_ok=True)
        try:
            path.parent.mkdir()
        except FileExistsError as exc:
            raise ValueError("This user ID already exists. Choose another or edit the existing plan.") from exc
        try:
            salt = secrets.token_bytes(16)
            plan = Plan(user_id, name, tuple(exercises), salt.hex(), _password_hash(password, salt))
            _atomic_write(path, _serialize(plan))
        except (OSError, ValueError):
            path.parent.rmdir()
            raise


def update_plan(root: Path, gif_root: Path, user_id: str, revision: str, exercises: set[Exercise]) -> None:
    with _LOCK:
        plan = _load_plan(root, user_id)
        if plan.revision != revision:
            raise ValueError("This plan changed while you were editing. Discard and reopen it to see the latest version.")
        _validate_exercises(gif_root, exercises)
        updated = Plan(plan.user_id, plan.name, tuple(exercises), plan.password_salt, plan.password_hash)
        _atomic_write(_plan_path(root, user_id), _serialize(updated))


def delete_plan(root: Path, user_id: str, revision: str) -> None:
    with _LOCK:
        plan = _load_plan(root, user_id)
        if plan.revision != revision:
            raise ValueError("This plan changed. Return to the list and review it before deleting.")
        path = _plan_path(root, user_id)
        if any(item != path for item in path.parent.iterdir()):
            raise ValueError("The user's folder contains unexpected files; the plan was not deleted.")
        original = path.read_bytes()
        path.unlink()
        try:
            path.parent.rmdir()
        except OSError as exc:
            try:
                _atomic_write(path, original)
            except OSError as restore_error:
                raise OSError(f"Could not remove the folder ({exc}); restoring the plan also failed: {restore_error}") from restore_error
            raise


def recycle_and_update_plans(
    gif_root: Path, recycle_root: Path, plans_root: Path, exercise: Exercise
) -> Path:
    with _LOCK:
        plans = _list_plans(plans_root)
        backups: list[tuple[Path, bytes]] = []
        try:
            for plan in plans:
                if exercise in plan.exercises:
                    path = _plan_path(plans_root, plan.user_id)
                    original = path.read_bytes()
                    updated = Plan(
                        plan.user_id, plan.name,
                        tuple(item for item in plan.exercises if item != exercise),
                        plan.password_salt, plan.password_hash,
                    )
                    _atomic_write(path, _serialize(updated))
                    backups.append((path, original))
            return recycle_exercise(gif_root, recycle_root, exercise.group, exercise.section, exercise.filename)
        except (OSError, ValueError) as exc:
            try:
                for path, original in reversed(backups):
                    _atomic_write(path, original)
            except OSError as rollback_error:
                raise OSError(f"Could not delete exercise ({exc}); restoring plans also failed: {rollback_error}") from rollback_error
            raise
