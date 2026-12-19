from pathlib import Path


EQUIPMENT_ORDER = ("bodyweight", "dumbbell", "barbell", "cable", "machine", "other")
EQUIPMENT_RANK = {category: index for index, category in enumerate(EQUIPMENT_ORDER)}


def equipment_rank(category: str) -> int:
    return EQUIPMENT_RANK.get(category, EQUIPMENT_RANK["other"])


def display_name(name: str) -> str:
    return name.replace("_", " ").capitalize()


def collect_gifs(root: Path) -> dict[str, dict[str, dict[str, list[Path]]]]:
    groups: dict[str, dict[str, dict[str, list[Path]]]] = {}
    for group in sorted(root.iterdir()):
        if not group.is_dir():
            continue
        sections = {}
        for section in sorted(group.iterdir()):
            if not section.is_dir():
                continue
            direct = sorted(
                path for path in section.iterdir()
                if path.is_file() and path.suffix.lower() == ".gif"
            )
            categories = {"": direct} if direct else {}
            for category in sorted(section.iterdir()):
                if category.is_dir():
                    categories[category.name] = sorted(
                        path for path in category.iterdir()
                        if path.is_file() and path.suffix.lower() == ".gif"
                    )
            names: set[str] = set()
            for paths in categories.values():
                for path in paths:
                    name = path.name.casefold()
                    if name in names:
                        raise ValueError(f"Duplicate exercise filename in {section}: {path.name}")
                    names.add(name)
            sections[section.name] = categories
        groups[group.name] = sections
    return groups
