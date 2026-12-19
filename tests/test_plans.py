import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from streamlit.testing.v1 import AppTest

from plan_storage import Exercise, create_plan, delete_plan, list_plans, load_plan, recycle_and_update_plans, update_plan


def gif_bytes():
    output = io.BytesIO()
    Image.new("RGB", (2, 2), "white").save(output, format="GIF")
    return output.getvalue()


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.gifs = self.root / "gifs"
        self.plans = self.root / "user_plans"
        self.chest = Exercise("chest", "upper_chest", "press.gif")
        self.back = Exercise("back", "lats", "row.gif")
        for item, category in ((self.chest, "barbell"), (self.back, "cable")):
            path = self.gifs / item.group / item.section / category / item.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gif_bytes())

    def test_multiple_plans_rename_and_stale_edits(self):
        first = create_plan(self.plans, self.gifs, "Monday", {self.chest})
        second = create_plan(self.plans, self.gifs, "Tuesday", {self.back})
        self.assertNotEqual(first.plan_id, second.plan_id)
        self.assertEqual([path.name for path in self.plans.iterdir()], ["plans.json"])
        self.assertEqual([item.name for item in list_plans(self.plans)], ["Monday", "Tuesday"])
        update_plan(self.plans, self.gifs, first.plan_id, first.revision, "Push day", {self.chest, self.back})
        self.assertEqual(load_plan(self.plans, first.plan_id).name, "Push day")
        with self.assertRaisesRegex(ValueError, "changed"):
            update_plan(self.plans, self.gifs, first.plan_id, first.revision, "Old", {self.chest})
        with self.assertRaises(ValueError):
            create_plan(self.plans, self.gifs, "", {self.chest})
        with self.assertRaises(ValueError):
            create_plan(self.plans, self.gifs, "Empty", set())
        with self.assertRaises(ValueError):
            load_plan(self.plans, "..")
        delete_plan(self.plans, second.plan_id, second.revision)
        self.assertEqual([item.name for item in list_plans(self.plans)], ["Push day"])

    def test_recycling_updates_all_plans_and_rolls_back_on_failure(self):
        first = create_plan(self.plans, self.gifs, "Monday", {self.chest, self.back})
        second = create_plan(self.plans, self.gifs, "Friday", {self.chest})
        with patch("plan_storage.recycle_exercise", side_effect=OSError("move failed")):
            with self.assertRaisesRegex(OSError, "move failed"):
                recycle_and_update_plans(self.gifs, self.root / "recycle_bin", self.plans, self.chest, "barbell")
        self.assertEqual(load_plan(self.plans, first.plan_id).revision, first.revision)
        self.assertEqual(load_plan(self.plans, second.plan_id).revision, second.revision)
        recycled = recycle_and_update_plans(self.gifs, self.root / "recycle_bin", self.plans, self.chest, "barbell")
        self.assertEqual(recycled.read_bytes(), gif_bytes())
        self.assertEqual(load_plan(self.plans, second.plan_id).exercises, ())
        self.assertEqual(set(load_plan(self.plans, first.plan_id).exercises), {self.back})

    def test_equipment_order_in_library_selection_and_saved_plan(self):
        section = self.gifs / "chest" / "upper_chest"
        examples = [
            ("bodyweight", "bodyweight.gif"), ("dumbbell", "dumbbell.gif"),
            ("cable", "cable.gif"), ("machine", "machine.gif"), ("other", "other.gif"),
        ]
        exercises = {self.chest}
        for category, filename in examples:
            path = section / category / filename
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(gif_bytes())
            exercises.add(Exercise("chest", "upper_chest", filename))
        plan = create_plan(self.plans, self.gifs, "Monday", exercises)
        shutil.copyfile(Path(__file__).resolve().parent.parent / "app.py", self.root / "app.py")
        app = AppTest.from_file(str(self.root / "app.py"), default_timeout=30).run()

        def assert_order(row_key):
            row = app.get_by_key(row_key)
            self.assertEqual(row.proto.flex_container.direction, row.proto.flex_container.HORIZONTAL)
            self.assertFalse(row.proto.flex_container.wrap)
            cards = [item.value for item in row.markdown if 'class="gif-card"' in item.value]
            self.assertEqual(len(cards), 6)
            for card, category in zip(cards, ("bodyweight", "dumbbell", "barbell", "cable", "machine", "other")):
                self.assertIn(f'class="equipment-tag equipment-{category}"', card)

        app.button(key="open-chest").click().run()
        assert_order("exercise-row-chest-upper_chest")
        next(button for button in app.button if button.label == "Back").click().run()
        next(button for button in app.button if button.label == "My Plans").click().run()
        app.button(key=f"view-plan-{plan.plan_id}").click().run()
        assert_order("plan-row-chest-upper_chest")
        self.assertFalse(app.exception)

    def test_plan_ui_create_rename_view_and_delete(self):
        shutil.copyfile(Path(__file__).resolve().parent.parent / "app.py", self.root / "app.py")
        app = AppTest.from_file(str(self.root / "app.py"), default_timeout=30).run()
        self.assertTrue(all(any(button.label == label for button in app.button)
                            for label in ("My Plans", "Workout Calendar", "Analytics", "Personal Info")))
        next(button for button in app.button if button.label == "My Plans").click().run()
        next(button for button in app.button if button.label == "Create new plan").click().run()
        app.button(key="open-chest").click().run()
        self.assertTrue(any('equipment-barbell">Barbell</span>' in item.value for item in app.markdown))
        app.checkbox(key="select-chest-upper_chest-press").check().run()
        next(button for button in app.button if button.label == "Save plan").click().run()
        app.text_input[0].set_value("Monday")
        next(button for button in app.button if button.label == "Save plan").click().run()
        plan = list_plans(self.plans)[0]
        for action, icon in (("view", "visibility"), ("edit", "edit"), ("delete", "delete")):
            button = app.button(key=f"{action}-plan-{plan.plan_id}")
            self.assertEqual(button.proto.icon, f":material/{icon}:")
        app.button(key=f"view-plan-{plan.plan_id}").click().run()
        self.assertEqual(app.title[0].value, "Monday")
        self.assertTrue(any('equipment-barbell">Barbell</span>' in item.value for item in app.markdown))
        next(button for button in app.button if button.label == "Back").click().run()
        app.button(key=f"edit-plan-{plan.plan_id}").click().run()
        app.button(key="open-back").click().run()
        app.checkbox(key="select-back-lats-row").check().run()
        next(button for button in app.button if button.label == "Save plan").click().run()
        app.text_input[0].set_value("Push and pull")
        next(button for button in app.button if button.label == "Save plan").click().run()
        self.assertEqual(load_plan(self.plans, plan.plan_id).name, "Push and pull")
        self.assertEqual(set(load_plan(self.plans, plan.plan_id).exercises), {self.chest, self.back})
        app.button(key=f"delete-plan-{plan.plan_id}").click().run()
        self.assertTrue(any("workouts and measurements will be kept" in item.value for item in app.markdown))
        next(button for button in app.button if button.label == "Delete permanently").click().run()
        self.assertEqual(list_plans(self.plans), [])
        self.assertFalse(app.exception)


if __name__ == "__main__":
    unittest.main()
