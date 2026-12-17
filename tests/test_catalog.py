import tempfile
import unittest
from pathlib import Path

from catalog import collect_gifs, display_name
from streamlit.testing.v1 import AppTest


class CatalogTests(unittest.TestCase):
    def test_reads_groups_sections_and_gifs_from_folders(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for parts in (
                ("chest", "upper_chest", "incline_press.gif"),
                ("chest", "middle_chest", "flat_press.gif"),
                ("back", "lats", "row.gif"),
            ):
                path = root.joinpath(*parts)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"gif")
            (root / "chest" / "upper_chest" / "notes.txt").write_text("notes")

            catalog = collect_gifs(root)

            self.assertEqual(list(catalog), ["back", "chest"])
            self.assertEqual(list(catalog["chest"]), ["middle_chest", "upper_chest"])
            self.assertEqual(
                [path.name for path in catalog["chest"]["upper_chest"]],
                ["incline_press.gif"],
            )
            self.assertEqual(display_name("upper_chest"), "Upper chest")
            self.assertEqual(display_name("incline_press"), "Incline press")

    def test_discovers_new_folders_on_next_read(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(collect_gifs(root), {})
            section = root / "new_group" / "new_section"
            section.mkdir(parents=True)
            (section / "new_move.gif").write_bytes(b"gif")
            self.assertEqual(
                collect_gifs(root)["new_group"]["new_section"][0].name,
                "new_move.gif",
            )

    def test_missing_root_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                collect_gifs(Path(directory) / "missing")

    def test_group_displays_folder_sections_without_equipment_filters(self):
        root = Path(__file__).resolve().parent.parent
        chest = collect_gifs(root / "gifs")["chest"]
        app = AppTest.from_file(str(root / "app.py"), default_timeout=30).run()
        self.assertEqual(len(app.get("bidi_component")), 1)
        app.button(key="open-chest").click().run()

        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, "Chest")
        self.assertEqual(len(app.get("segmented_control")), 0)
        content = [item.value for item in app.markdown]
        self.assertEqual(len(app.get("bidi_component")), 0)
        for section in chest:
            self.assertTrue(any(
                f'class="section-title">{display_name(section)}</h2>' in item
                for item in content
            ))
        self.assertEqual(
            sum('class="gif-card"' in item for item in content),
            sum(len(paths) for paths in chest.values()),
        )
        app.button[0].click().run()
        self.assertEqual(app.button(key="open-chest").label, "Open Chest")


if __name__ == "__main__":
    unittest.main()
