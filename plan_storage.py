from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path

from admin_storage import recycle_exercise


_LOCK = threading.RLock()


@dataclass(frozen=True, order=True)
class Exercise:
    group: str
    section: str
    filename: str


@dataclass(frozen=True)
class Plan:
    plan_id: str
    name: str
    exercises: tuple[Exercise, ...]
    revision: str = ""


def _plan_path(root: Path) -> Path:
    path = root / "plans.json"
    if root.is_symlink() or path.is_symlink():
        raise ValueError("Invalid plan location.")
    return path


def _validate_id(plan_id: str) -> None:
    try:
        if uuid.UUID(hex=plan_id).hex != plan_id:
            raise ValueError("Invalid plan ID.")
    except (ValueError, AttributeError) as exc:
        raise ValueError("Invalid plan ID.") from exc


def _plan_data(plan: Plan) -> dict:
    return {
        "id": plan.plan_id,
        "name": plan.name,
        "exercises": [
            {"group": item.group, "section": item.section, "filename": item.filename}
            for item in sorted(plan.exercises)
        ],
    }


def _revision(plan: Plan) -> str:
    content = json.dumps(_plan_data(plan), sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(content).hexdigest()


def _list_plans(root: Path) -> list[Plan]:
    path = _plan_path(root)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return []
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or type(data["version"]) is not int or data["version"] != 1 or not isinstance(data["plans"], list):
            raise ValueError("Invalid plans format.")
        plans = []
        for entry in data["plans"]:
            plan_id, name, entries = entry["id"], entry["name"], entry["exercises"]
            _validate_id(plan_id)
            if not isinstance(name, str) or not name.strip() or len(name) > 80 or not isinstance(entries, list):
                raise ValueError("Invalid plan contents.")
            exercises = []
            for item in entries:
                values = (item["group"], item["section"], item["filename"])
                if not all(isinstance(value, str) and value for value in values):
                    raise ValueError("Invalid exercise.")
                exercises.append(Exercise(*values))
            if len(set(exercises)) != len(exercises):
                raise ValueError("Duplicate exercise.")
            plan = Plan(plan_id, name, tuple(exercises))
            plans.append(Plan(plan_id, name, tuple(exercises), _revision(plan)))
        if len({plan.plan_id for plan in plans}) != len(plans):
            raise ValueError("Duplicate plan ID.")
    except (KeyError, TypeError, ValueError, UnicodeDecodeError) as exc:
        raise ValueError(f"Could not read plans: {exc}") from exc
    return sorted(plans, key=lambda plan: (plan.name.casefold(), plan.plan_id))


def list_plans(root: Path) -> list[Plan]:
    with _LOCK:
        return _list_plans(root)


def _load_plan(root: Path, plan_id: str) -> Plan:
    _validate_id(plan_id)
    for plan in _list_plans(root):
        if plan.plan_id == plan_id:
            return plan
    raise ValueError("Plan not found.")


def load_plan(root: Path, plan_id: str) -> Plan:
    with _LOCK:
        return _load_plan(root, plan_id)


def _serialize(plans: list[Plan]) -> bytes:
    data = {"version": 1, "plans": [_plan_data(plan) for plan in plans]}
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


def _save_plans(root: Path, plans: list[Plan]) -> None:
    path = _plan_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, _serialize(plans))


def _validate_exercises(gif_root: Path, exercises: set[Exercise]) -> None:
    if not exercises:
        raise ValueError("Select at least one exercise.")
    from catalog import collect_gifs

    catalog = collect_gifs(gif_root)
    available = {
        Exercise(group, section, path.name)
        for group, sections in catalog.items()
        for section, categories in sections.items()
        for paths in categories.values()
        for path in paths
    }
    if not exercises <= available:
        raise ValueError("An exercise is no longer available. Discard and reopen the plan to refresh it.")


def _validate_name(name: str) -> str:
    name = name.strip()
    if not name or len(name) > 80:
        raise ValueError("Enter a plan name of up to 80 characters.")
    return name


def create_plan(root: Path, gif_root: Path, name: str, exercises: set[Exercise]) -> Plan:
    name = _validate_name(name)
    with _LOCK:
        _validate_exercises(gif_root, exercises)
        plans = _list_plans(root)
        plan = Plan(uuid.uuid4().hex, name, tuple(exercises))
        _save_plans(root, plans + [plan])
        return _load_plan(root, plan.plan_id)


def update_plan(root: Path, gif_root: Path, plan_id: str, revision: str, name: str, exercises: set[Exercise]) -> None:
    name = _validate_name(name)
    with _LOCK:
        plan = _load_plan(root, plan_id)
        if plan.revision != revision:
            raise ValueError("This plan changed while you were editing. Discard and reopen it to see the latest version.")
        _validate_exercises(gif_root, exercises)
        plans = _list_plans(root)
        _save_plans(root, [Plan(plan_id, name, tuple(exercises)) if item.plan_id == plan_id else item for item in plans])


def delete_plan(root: Path, plan_id: str, revision: str) -> None:
    with _LOCK:
        plan = _load_plan(root, plan_id)
        if plan.revision != revision:
            raise ValueError("This plan changed. Return to the list and review it before deleting.")
        _save_plans(root, [item for item in _list_plans(root) if item.plan_id != plan_id])


def recycle_and_update_plans(
    gif_root: Path, recycle_root: Path, plans_root: Path, exercise: Exercise, category: str = ""
) -> Path:
    with _LOCK:
        plans = _list_plans(plans_root)
        changed = any(exercise in plan.exercises for plan in plans)
        path = _plan_path(plans_root)
        original = path.read_bytes() if changed else None
        if changed:
            updated = [
                Plan(plan.plan_id, plan.name, tuple(item for item in plan.exercises if item != exercise))
                for plan in plans
            ]
            _save_plans(plans_root, updated)
        try:
            return recycle_exercise(gif_root, recycle_root, exercise.group, exercise.section, exercise.filename, category)
        except (OSError, ValueError) as exc:
            if original is not None:
                try:
                    _atomic_write(path, original)
                except OSError as rollback_error:
                    raise OSError(f"Could not delete exercise ({exc}); restoring plans also failed: {rollback_error}") from rollback_error
            raise
