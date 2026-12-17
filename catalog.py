from pathlib import Path


def display_name(name: str) -> str:
    return name.replace("_", " ").capitalize()


def collect_gifs(root: Path) -> dict[str, dict[str, list[Path]]]:
    groups: dict[str, dict[str, list[Path]]] = {}
    for group in sorted(root.iterdir()):
        if not group.is_dir():
            continue
        sections = {}
        for section in sorted(group.iterdir()):
            if not section.is_dir():
                continue
            sections[section.name] = sorted(
                path for path in section.iterdir()
                if path.is_file() and path.suffix.lower() == ".gif"
            )
        groups[group.name] = sections
    return groups
