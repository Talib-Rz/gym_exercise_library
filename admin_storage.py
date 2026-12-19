from __future__ import annotations

import io
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from PIL import Image, UnidentifiedImageError


INDIA_TIME = timezone(timedelta(hours=5, minutes=30))
FOLDER_NAME = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*\Z")
RESERVED_NAMES = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def india_date(now: datetime | None = None) -> date:
    if now is None:
        now = datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("The current time must include a time zone.")
    return now.astimezone(INDIA_TIME).date()


def exercise_filename(name: str) -> str:
    normalized = name.replace("\u2019", "'").replace("'", "").replace("&", " and ")
    normalized = unicodedata.normalize("NFKD", normalized).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "_", normalized.lower()).strip("_")
    if not slug or len(slug) > 100 or slug in RESERVED_NAMES:
        raise ValueError("Enter a valid exercise name of up to 100 characters.")
    return f"{slug}.gif"


def section_path(root: Path, group: str, section: str) -> Path:
    if not FOLDER_NAME.fullmatch(group) or not FOLDER_NAME.fullmatch(section):
        raise ValueError("Invalid muscle group or section.")
    group_path = root / group
    directory = group_path / section
    if group_path.is_symlink() or directory.is_symlink() or not directory.is_dir():
        raise ValueError("The muscle group or section is no longer available.")
    if directory.resolve().parent.parent != root.resolve():
        raise ValueError("Invalid muscle group or section.")
    return directory


def category_path(root: Path, group: str, section: str, category: str) -> Path:
    directory = section_path(root, group, section)
    if not category:
        return directory
    if not FOLDER_NAME.fullmatch(category):
        raise ValueError("Invalid equipment category.")
    target = directory / category
    if target.is_symlink() or not target.is_dir() or target.resolve().parent != directory.resolve():
        raise ValueError("The equipment category is no longer available.")
    return target


def add_exercise(root: Path, group: str, section: str, name: str, data: bytes, category: str = "") -> Path:
    filename = exercise_filename(name)
    directory = category_path(root, group, section, category)
    section_dir = section_path(root, group, section)
    locations = [section_dir, *(path for path in section_dir.iterdir() if path.is_dir() and not path.is_symlink())]
    if any(any(item.name.casefold() == filename.casefold() for item in location.iterdir()) for location in locations):
        raise FileExistsError("An exercise with this name already exists in this section.")
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format != "GIF":
                raise ValueError("Please upload a valid GIF file.")
            image.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Please upload a valid GIF file.") from exc

    destination = directory / filename
    created = False
    try:
        with destination.open("xb") as target:
            created = True
            target.write(data)
    except FileExistsError as exc:
        raise FileExistsError("An exercise with this name already exists in this section.") from exc
    except OSError:
        if created:
            destination.unlink()
        raise
    return destination


def recycle_exercise(root: Path, recycle_root: Path, group: str, section: str, filename: str, category: str = "") -> Path:
    directory = category_path(root, group, section, category)
    if (
        Path(filename).name != filename
        or not filename.endswith(".gif")
        or not FOLDER_NAME.fullmatch(Path(filename).stem)
    ):
        raise ValueError("Invalid exercise filename.")
    source = directory / filename
    if source.is_symlink() or not source.is_file():
        raise FileNotFoundError("The exercise is no longer available.")

    destination_dir = recycle_root / group / section
    if category:
        destination_dir = destination_dir / category
    destination_dir = destination_dir / uuid4().hex
    destination_dir.mkdir(parents=True, exist_ok=False)
    destination = destination_dir / filename
    try:
        source.rename(destination)
    except OSError:
        destination_dir.rmdir()
        raise
    return destination
