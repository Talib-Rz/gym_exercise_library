import io
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from streamlit.testing.v1 import AppTest

from admin_storage import add_exercise, india_date, recycle_exercise
from plan_storage import Exercise, create_plan, load_plan
from workout_storage import WorkoutSet, load_tracker, save_measurement, save_profile, save_workout


def image_bytes(image_format: str = "GIF") -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (2, 2), "white").save(output, format=image_format)
    return output.getvalue()


class AdminStorageTests(unittest.TestCase):
    def test_date_rolls_over_at_midnight_in_india(self):
        utc = timezone.utc
        self.assertEqual(india_date(datetime(2026, 12, 17, 18, 29, tzinfo=utc)).isoformat(), "2026-12-17")
        self.assertEqual(india_date(datetime(2026, 12, 17, 18, 30, tzinfo=utc)).isoformat(), "2026-12-18")
        with self.assertRaises(ValueError):
            india_date(datetime(2026, 12, 17))

    def test_upload_and_recycle_preserve_files_without_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gifs = root / "gifs"
            section = gifs / "chest" / "upper_chest"
            section.mkdir(parents=True)
            original = image_bytes()
            path = add_exercise(gifs, "chest", "upper_chest", "Incline Press", original)
            self.assertEqual(path.name, "incline_press.gif")
            with self.assertRaises(FileExistsError):
                add_exercise(gifs, "chest", "upper_chest", "Incline Press", image_bytes())
            self.assertEqual(path.read_bytes(), original)
            recycled = recycle_exercise(gifs, root / "recycle_bin", "chest", "upper_chest", path.name)
            self.assertFalse(path.exists())
            self.assertEqual(recycled.name, path.name)
            self.assertEqual(recycled.read_bytes(), original)

            add_exercise(gifs, "chest", "upper_chest", "Incline Press", original)
            recycled_again = recycle_exercise(gifs, root / "recycle_bin", "chest", "upper_chest", path.name)
            self.assertNotEqual(recycled, recycled_again)
            self.assertEqual(recycled.read_bytes(), original)

    def test_rejects_bad_uploads_and_invalid_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "chest" / "upper_chest").mkdir(parents=True)
            for name, data in [("", image_bytes()), ("Valid", b"not a gif"), ("Valid", image_bytes("PNG"))]:
                with self.subTest(name=name, data=data[:4]):
                    with self.assertRaises(ValueError):
                        add_exercise(root, "chest", "upper_chest", name, data)
            with self.assertRaises(ValueError):
                add_exercise(root, "..", "upper_chest", "Valid", image_bytes())
            with self.assertRaises(ValueError):
                recycle_exercise(root, root / "recycle_bin", "chest", "upper_chest", r"..\valid.gif")
            self.assertEqual(list((root / "chest" / "upper_chest").iterdir()), [])

    def test_category_upload_recycle_and_duplicate_check(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            section = root / "gifs" / "chest" / "upper_chest"
            for category in ("barbell", "dumbbell"):
                (section / category).mkdir(parents=True)
            path = add_exercise(root / "gifs", "chest", "upper_chest", "Press", image_bytes(), "barbell")
            with self.assertRaises(FileExistsError):
                add_exercise(root / "gifs", "chest", "upper_chest", "Press", image_bytes(), "dumbbell")
            with self.assertRaises(ValueError):
                add_exercise(root / "gifs", "chest", "upper_chest", "Press 2", image_bytes(), "..")
            recycled = recycle_exercise(root / "gifs", root / "recycle_bin", "chest", "upper_chest", path.name, "barbell")
            self.assertFalse(path.exists())
            self.assertIn("barbell", recycled.parts)
            self.assertEqual(recycled.read_bytes(), image_bytes())


class AdminAppTests(unittest.TestCase):
    def test_upload_dialog_offers_existing_equipment_categories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copyfile(Path(__file__).resolve().parent.parent / "app.py", root / "app.py")
            for category in ("barbell", "dumbbell", "bodyweight", "cable", "machine", "other"):
                (root / "gifs" / "chest" / "upper_chest" / category).mkdir(parents=True)
            app = AppTest.from_file(str(root / "app.py"), default_timeout=30).run()
            app.session_state.admin_requested = True
            app.session_state.admin_day = india_date()
            app.run()
            app.button(key="open-chest").click().run()
            app.button(key="add-chest-upper_chest").click().run()
            self.assertEqual(app.selectbox[0].options, ["Bodyweight", "Dumbbell", "Barbell", "Cable", "Machine", "Other"])
            self.assertFalse(app.exception)

    def test_login_expiry_delete_confirmation_and_logout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copyfile(Path(__file__).resolve().parent.parent / "app.py", root / "app.py")
            section = root / "gifs" / "chest" / "upper_chest"
            section.mkdir(parents=True)
            gif = section / "sample.gif"
            gif.write_bytes(image_bytes())
            today = india_date(datetime(2026, 12, 17, 12, tzinfo=timezone.utc))
            with patch("admin_storage.india_date", return_value=today):
                app = AppTest.from_file(str(root / "app.py"), default_timeout=30).run()
                app.button(key="open-chest").click().run()
                self.assertEqual(len([b for b in app.button if b.label == "+ Add new"]), 0)
                self.assertFalse(any(b.key and b.key.startswith("delete-") for b in app.button))
                app.button[0].click().run()
                self.assertFalse(any(b.label == "Admin" for b in app.button))
                self.assertEqual(app.button(key="open-chest").label, "Open Chest")
                app.session_state.admin_requested = True
                app.session_state.admin_day = today
                app.run()
                self.assertTrue(any(b.label == "Exit admin" for b in app.button))
                self.assertFalse(any(b.label in ("My Plans", "Workout Calendar", "Analytics", "Personal Info")
                                     for b in app.button))
                app.button(key="open-chest").click().run()
                self.assertEqual(len([b for b in app.button if b.label == "+ Add new"]), 1)
                app.button(key="delete-chest-upper_chest-sample").click().run()
                self.assertTrue(any(b.label == "Move to recycle bin" for b in app.button))
                next(b for b in app.button if b.label == "Cancel").click().run()
                self.assertTrue(gif.exists())
                app.session_state.admin_day = today - timedelta(days=1)
                app.run()
                self.assertIn("Admin access expired", app.warning[0].value)
                self.assertEqual(app.button(key="open-chest").label, "Open Chest")
                self.assertFalse(any(b.label == "+ Add new" for b in app.button))
                app.session_state.admin_requested = True
                app.session_state.admin_day = today
                app.run()
                next(b for b in app.button if b.label == "Exit admin").click().run()
                self.assertFalse(any(b.label in ("Admin", "Exit admin") for b in app.button))
                self.assertTrue(any(b.label == "My Plans" for b in app.button))

    def test_admin_removes_only_exercise_and_user_can_update_missing_plan_item(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copyfile(Path(__file__).resolve().parent.parent / "app.py", root / "app.py")
            section = root / "gifs" / "chest" / "upper_chest" / "barbell"
            section.mkdir(parents=True)
            (section / "sample.gif").write_bytes(image_bytes())
            (section / "other.gif").write_bytes(image_bytes())
            exercise = Exercise("chest", "upper_chest", "sample.gif")
            other = Exercise("chest", "upper_chest", "other.gif")
            plans, data, gifs = root / "user_plans", root / "user_data", root / "gifs"
            plan = create_plan(plans, gifs, "Monday", {exercise, other})
            save_profile(data, load_tracker(data).revision, 67, "Test")
            save_measurement(data, load_tracker(data).revision, india_date().isoformat(), 70)
            save_workout(data, plans, gifs, load_tracker(data).revision, None,
                         india_date().isoformat(), exercise, (WorkoutSet(8, 40),))
            originals = {path: path.read_bytes() for path in
                         (plans / "plans.json", data / "user_info.json", data / "user_workout.json")}
            app = AppTest.from_file(str(root / "app.py"), default_timeout=30).run()
            app.session_state.admin_requested = True
            app.session_state.admin_day = india_date()
            app.session_state.page = "plans"
            app.run()
            self.assertFalse(any(b.label in ("My Plans", "Create new plan", "Workout Calendar", "Analytics", "Personal Info")
                                 for b in app.button))
            app.button(key="open-chest").click().run()
            app.button(key="add-chest-upper_chest").click().run()
            next(item for item in app.text_input if item.label == "Exercise name").set_value("New exercise")
            app.file_uploader[0].upload("new.gif", image_bytes())
            next(button for button in app.button if button.label == "Add exercise").click().run()
            self.assertTrue((section / "new_exercise.gif").exists())
            self.assertEqual({path: path.read_bytes() for path in originals}, originals)
            app.button(key="delete-chest-upper_chest-sample").click().run()
            next(button for button in app.button if button.label == "Move to recycle bin").click().run()
            self.assertFalse((section / "sample.gif").exists())
            self.assertEqual({path: path.read_bytes() for path in originals}, originals)
            self.assertEqual(load_plan(plans, plan.plan_id).exercises, plan.exercises)
            next(button for button in app.button if button.label == "Back").click().run()
            next(button for button in app.button if button.label == "Exit admin").click().run()
            next(button for button in app.button if button.label == "My Plans").click().run()
            app.button(key=f"view-plan-{plan.plan_id}").click().run()
            self.assertTrue(any("unavailable in the GIF library" in warning.value for warning in app.warning))
            next(button for button in app.button if button.label == "Edit this plan").click().run()
            app.button(key="remove-unavailable-chest-upper_chest-sample.gif").click().run()
            next(button for button in app.button if button.label == "Save plan").click().run()
            next(button for button in app.button if button.label == "Save plan").click().run()
            self.assertEqual(load_plan(plans, plan.plan_id).exercises, (other,))
            self.assertFalse(app.exception)


if __name__ == "__main__":
    unittest.main()
