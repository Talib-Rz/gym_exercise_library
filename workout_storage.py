from __future__ import annotations

import hashlib
import json
import math
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path

from catalog import collect_gifs
from plan_storage import Exercise, _LOCK, _atomic_write, _list_plans, _plan_path


WEIGHTED_EQUIPMENT = {"dumbbell", "barbell", "cable", "machine"}
EQUIPMENT = WEIGHTED_EQUIPMENT | {"bodyweight", "other"}
BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")


@dataclass(frozen=True)
class WorkoutSet:
    reps: int
    weight_kg: float | None


@dataclass(frozen=True)
class Workout:
    id: str
    date: str
    exercise: Exercise
    equipment: str
    sets: tuple[WorkoutSet, ...]


@dataclass(frozen=True)
class Measurement:
    date: str
    weight_kg: float


@dataclass(frozen=True)
class ProfileDetails:
    gender: str = ""
    age: int | None = None
    blood_group: str = ""


@dataclass(frozen=True)
class Tracker:
    height_inches: int | None
    measurements: tuple[Measurement, ...]
    workouts: tuple[Workout, ...]
    revision: str = ""
    name: str = ""
    details: ProfileDetails = ProfileDetails()


def _data_path(root: Path, filename: str) -> Path:
    path = root / filename
    if root.is_symlink() or path.is_symlink():
        raise ValueError("Invalid workout tracker location.")
    return path


def _valid_date(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Invalid date.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Invalid date.") from exc
    if parsed.isoformat() != value or parsed < date(1900, 1, 1):
        raise ValueError("Choose a date on or after January 1, 1900.")
    return value


def _valid_weight(value: object, *, required: bool) -> float | None:
    if value is None and not required:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Enter a valid weight in kilograms.")
    weight = float(value)
    if not math.isfinite(weight) or weight < 0 or weight > 10000 or (required and weight == 0):
        raise ValueError("Enter a weight between 0 and 10,000 kg; required weights must be greater than zero.")
    return weight


def _validate_profile_details(details: ProfileDetails) -> None:
    if not isinstance(details.gender, str) or len(details.gender) > 60:
        raise ValueError("Enter a gender of up to 60 characters.")
    if details.age is not None and (type(details.age) is not int or not 0 <= details.age <= 130):
        raise ValueError("Enter an age between 0 and 130.")
    if not isinstance(details.blood_group, str) or details.blood_group not in ("", *BLOOD_GROUPS):
        raise ValueError("Select a valid blood group.")


def _validate_workout(workout: Workout) -> None:
    try:
        if uuid.UUID(hex=workout.id).hex != workout.id:
            raise ValueError("Invalid workout ID.")
    except (ValueError, AttributeError) as exc:
        raise ValueError("Invalid workout ID.") from exc
    _valid_date(workout.date)
    if workout.equipment not in EQUIPMENT:
        raise ValueError("Invalid workout equipment.")
    if not 1 <= len(workout.sets) <= 20:
        raise ValueError("Enter between 1 and 20 sets.")
    for item in workout.sets:
        if isinstance(item.reps, bool) or not isinstance(item.reps, int) or not 1 <= item.reps <= 1000:
            raise ValueError("Reps must be a whole number between 1 and 1,000.")
        _valid_weight(item.weight_kg, required=workout.equipment in WEIGHTED_EQUIPMENT)


def _serialize(data: dict) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def _load_tracker(root: Path) -> Tracker:
    try:
        info_path = _data_path(root, "user_info.json")
        workout_path = _data_path(root, "user_workout.json")
        try:
            info_raw = info_path.read_bytes()
        except FileNotFoundError:
            info_raw = None
        try:
            workout_raw = workout_path.read_bytes()
        except FileNotFoundError:
            workout_raw = None
        info = json.loads(info_raw) if info_raw is not None else {"version": 1, "name": "", "height_inches": None, "measurements": []}
        data = json.loads(workout_raw) if workout_raw is not None else {"version": 1, "workouts": []}
        if any(not isinstance(item, dict) or type(item.get("version")) is not int or item["version"] != 1 for item in (info, data)):
            raise ValueError("Unsupported tracker format.")
        name, height = info["name"], info["height_inches"]
        details = ProfileDetails(info.get("gender", ""), info.get("age"), info.get("blood_group", ""))
        _validate_profile_details(details)
        if not isinstance(name, str) or len(name) > 80:
            raise ValueError("Invalid name.")
        if height is not None and (type(height) is not int or not 12 <= height <= 107):
            raise ValueError("Invalid height.")
        if not isinstance(info["measurements"], list) or not isinstance(data["workouts"], list):
            raise ValueError("Invalid tracker contents.")
        measurements = []
        for item in info["measurements"]:
            day = _valid_date(item["date"])
            weight = _valid_weight(item["weight_kg"], required=True)
            assert weight is not None
            measurements.append(Measurement(day, weight))
        workouts = []
        for item in data["workouts"]:
            exercise = item["exercise"]
            values = (exercise["group"], exercise["section"], exercise["filename"])
            if not all(isinstance(value, str) and value for value in values):
                raise ValueError("Invalid exercise.")
            if not isinstance(item["sets"], list):
                raise ValueError("Invalid workout sets.")
            sets = tuple(WorkoutSet(part["reps"], part["weight_kg"]) for part in item["sets"])
            workout = Workout(item["id"], item["date"], Exercise(*values), item["equipment"], sets)
            _validate_workout(workout)
            workouts.append(workout)
        if len({item.date for item in measurements}) != len(measurements):
            raise ValueError("Duplicate measurement date.")
        if len({item.id for item in workouts}) != len(workouts):
            raise ValueError("Duplicate workout ID.")
    except (KeyError, TypeError, ValueError, UnicodeDecodeError, OverflowError) as exc:
        raise ValueError(f"Could not read workout tracker: {exc}") from exc
    revision = ""
    if info_raw is not None or workout_raw is not None:
        revision = hashlib.sha256(hashlib.sha256(info_raw or b"").digest() + hashlib.sha256(workout_raw or b"").digest()).hexdigest()
    return Tracker(height, tuple(measurements), tuple(workouts), revision, name, details)


def load_tracker(root: Path) -> Tracker:
    with _LOCK:
        return _load_tracker(root)


def reset_user_data(root: Path, plans_root: Path, revision: str, plan_revisions: tuple[tuple[str, str], ...]) -> None:
    with _LOCK:
        if _load_tracker(root).revision != revision:
            raise ValueError("The tracker changed. Close this confirmation and review the data before resetting.")
        if tuple((plan.plan_id, plan.revision) for plan in _list_plans(plans_root)) != plan_revisions:
            raise ValueError("Plans changed. Close this confirmation and review the data before resetting.")

        paths = (_data_path(root, "user_info.json"), _data_path(root, "user_workout.json"), _plan_path(plans_root))
        originals = {}
        for path in paths:
            try:
                originals[path] = path.read_bytes()
            except FileNotFoundError:
                originals[path] = None
        contents = (
            _serialize({"version": 1, "name": "", "height_inches": None, "measurements": [],
                        "reset_id": uuid.uuid4().hex}),
            _serialize({"version": 1, "workouts": []}),
            _serialize({"version": 1, "plans": []}),
        )
        written = []
        try:
            for path, content in zip(paths, contents):
                path.parent.mkdir(parents=True, exist_ok=True)
                _atomic_write(path, content)
                written.append(path)
        except OSError as exc:
            errors = []
            for path in reversed(written):
                try:
                    original = originals[path]
                    if original is None:
                        path.unlink()
                    else:
                        _atomic_write(path, original)
                except OSError as rollback_error:
                    errors.append(f"{path.name}: {rollback_error}")
            if errors:
                raise OSError(f"Reset failed ({exc}); restoring data also failed: {'; '.join(errors)}") from exc
            raise


def _write(root: Path, expected_revision: str, filename: str, data: dict) -> None:
    current = _load_tracker(root)
    if current.revision != expected_revision:
        raise ValueError("The tracker changed while you were editing. Reload it and try again.")
    path = _data_path(root, filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, _serialize(data))


def _info_data(tracker: Tracker) -> dict:
    return {
        "version": 1, "name": tracker.name, "height_inches": tracker.height_inches,
        **asdict(tracker.details),
        "measurements": [asdict(item) for item in sorted(tracker.measurements, key=lambda item: item.date)],
    }


def _workout_data(workouts: tuple[Workout, ...]) -> dict:
    return {"version": 1, "workouts": [asdict(item) for item in sorted(workouts, key=lambda item: (item.date, item.id))]}


def save_profile(
    root: Path, revision: str, height_inches: int | None, name: str | None = None,
    details: ProfileDetails | None = None,
) -> None:
    if height_inches is not None and (type(height_inches) is not int or not 12 <= height_inches <= 107):
        raise ValueError("Enter a height between 1 ft and 8 ft 11 in.")
    if name is not None:
        name = name.strip()
        if not name or len(name) > 80:
            raise ValueError("Enter a name of up to 80 characters.")
    if details is not None:
        _validate_profile_details(details)
    with _LOCK:
        tracker = _load_tracker(root)
        updated = replace(tracker, name=tracker.name if name is None else name, height_inches=height_inches,
                          details=tracker.details if details is None else details)
        _write(root, revision, "user_info.json", _info_data(updated))


def save_measurement(root: Path, revision: str, day: str, weight_kg: float | None) -> None:
    _valid_date(day)
    weight = _valid_weight(weight_kg, required=True)
    assert weight is not None
    with _LOCK:
        tracker = _load_tracker(root)
        measurements = tuple(item for item in tracker.measurements if item.date != day) + (Measurement(day, weight),)
        _write(root, revision, "user_info.json", _info_data(replace(tracker, measurements=measurements)))


def delete_measurement(root: Path, revision: str, day: str) -> None:
    with _LOCK:
        tracker = _load_tracker(root)
        if not any(item.date == day for item in tracker.measurements):
            raise ValueError("That measurement no longer exists.")
        measurements = tuple(item for item in tracker.measurements if item.date != day)
        _write(root, revision, "user_info.json", _info_data(replace(tracker, measurements=measurements)))


def plan_exercises(root: Path, gif_root: Path) -> dict[Exercise, str]:
    with _LOCK:
        planned = {exercise for plan in _list_plans(root) for exercise in plan.exercises}
        catalog = collect_gifs(gif_root)
        result = {}
        for group, sections in catalog.items():
            for section, categories in sections.items():
                for category, paths in categories.items():
                    for path in paths:
                        exercise = Exercise(group, section, path.name)
                        if exercise in planned:
                            result[exercise] = category if category in EQUIPMENT else "other"
        return result


def save_workout(
    root: Path, plans_root: Path, gif_root: Path, revision: str, workout_id: str | None,
    day: str, exercise: Exercise, sets: tuple[WorkoutSet, ...],
) -> str:
    with _LOCK:
        tracker = _load_tracker(root)
        existing = next((item for item in tracker.workouts if item.id == workout_id), None)
        if workout_id is not None and existing is None:
            raise ValueError("That workout no longer exists.")
        available = plan_exercises(plans_root, gif_root)
        if existing and existing.exercise == exercise:
            equipment = existing.equipment
        elif exercise in available:
            equipment = available[exercise]
        else:
            raise ValueError("Choose an available exercise from one of your plans.")
        workout = Workout(workout_id or uuid.uuid4().hex, day, exercise, equipment, sets)
        _validate_workout(workout)
        workouts = tuple(item for item in tracker.workouts if item.id != workout.id) + (workout,)
        _write(root, revision, "user_workout.json", _workout_data(workouts))
        return _load_tracker(root).revision


def delete_workout(root: Path, revision: str, workout_id: str) -> None:
    with _LOCK:
        tracker = _load_tracker(root)
        if not any(item.id == workout_id for item in tracker.workouts):
            raise ValueError("That workout no longer exists.")
        workouts = tuple(item for item in tracker.workouts if item.id != workout_id)
        _write(root, revision, "user_workout.json", _workout_data(workouts))
