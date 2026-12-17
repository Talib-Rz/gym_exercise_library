import io
import json
import shutil
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from streamlit.testing.v1 import AppTest

from admin_storage import india_date
from plan_storage import Exercise, authenticate, create_plan, delete_plan, list_plans, load_plan, recycle_and_update_plans, update_plan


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
        for item in (self.chest, self.back):
            path = self.gifs / item.group / item.section / item.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gif_bytes())

    def create(self, user_id="alice", exercises=None):
        create_plan(self.plans, self.gifs, user_id, "Alice", "a strong password", exercises or {self.chest, self.back})

    def test_create_authenticate_edit_and_conflicts(self):
        self.create()
        raw = (self.plans / "alice" / "plan.json").read_text(encoding="utf-8")
        self.assertNotIn("a strong password", raw)
        self.assertEqual(len(json.loads(raw)["exercises"]), 2)
        self.assertEqual([plan.user_id for plan in list_plans(self.plans)], ["alice"])
        with self.assertRaisesRegex(ValueError, "Incorrect"):
            authenticate(self.plans, "alice", "wrong password")
        plan = authenticate(self.plans, "alice", "a strong password")
        update_plan(self.plans, self.gifs, "alice", plan.revision, {self.back})
        self.assertEqual(set(load_plan(self.plans, "alice").exercises), {self.back})
        with self.assertRaisesRegex(ValueError, "changed"):
            update_plan(self.plans, self.gifs, "alice", plan.revision, {self.chest})
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.create()
        with self.assertRaises(ValueError):
            self.create("../other")

    def test_delete_removes_only_matching_path_from_every_plan(self):
        self.create()
        self.create("bob", {self.chest})
        before = load_plan(self.plans, "alice")
        recycled = recycle_and_update_plans(self.gifs, self.root / "recycle_bin", self.plans, self.chest)
        self.assertEqual(recycled.read_bytes(), gif_bytes())
        self.assertFalse((self.gifs / "chest" / "upper_chest" / "press.gif").exists())
        self.assertEqual(set(load_plan(self.plans, "alice").exercises), {self.back})
        self.assertEqual(load_plan(self.plans, "bob").exercises, ())
        with self.assertRaisesRegex(ValueError, "changed"):
            update_plan(self.plans, self.gifs, "alice", before.revision, {self.back})
        with self.assertRaisesRegex(ValueError, "no longer available"):
            create_plan(self.plans, self.gifs, "carol", "Carol", "a strong password", {self.chest})

    def test_failed_delete_restores_plans(self):
        self.create()
        self.create("bob", {self.chest})
        originals = {plan.user_id: (self.plans / plan.user_id / "plan.json").read_bytes() for plan in list_plans(self.plans)}
        with patch("plan_storage.recycle_exercise", side_effect=OSError("move failed")):
            with self.assertRaisesRegex(OSError, "move failed"):
                recycle_and_update_plans(self.gifs, self.root / "recycle_bin", self.plans, self.chest)
        for user_id, original in originals.items():
            self.assertEqual((self.plans / user_id / "plan.json").read_bytes(), original)
        self.assertTrue((self.gifs / "chest" / "upper_chest" / "press.gif").exists())

    def test_permanent_plan_deletion_and_stale_confirmation(self):
        self.create()
        self.create("bob", {self.back})
        plan = load_plan(self.plans, "alice")
        update_plan(self.plans, self.gifs, "alice", plan.revision, {self.chest})
        with self.assertRaisesRegex(ValueError, "changed"):
            delete_plan(self.plans, "alice", plan.revision)
        current = load_plan(self.plans, "alice")
        extra = self.plans / "alice" / "other.txt"
        extra.write_text("keep")
        with self.assertRaisesRegex(ValueError, "unexpected files"):
            delete_plan(self.plans, "alice", current.revision)
        self.assertTrue(extra.exists())
        extra.unlink()
        delete_plan(self.plans, "alice", current.revision)
        self.assertFalse((self.plans / "alice").exists())
        self.assertEqual([item.user_id for item in list_plans(self.plans)], ["bob"])
        self.assertTrue((self.gifs / "chest" / "upper_chest" / "press.gif").exists())

    def test_failed_plan_folder_removal_restores_plan(self):
        self.create()
        plan = load_plan(self.plans, "alice")
        original = (self.plans / "alice" / "plan.json").read_bytes()
        with patch.object(Path, "rmdir", side_effect=OSError("folder removal failed")):
            with self.assertRaisesRegex(OSError, "folder removal failed"):
                delete_plan(self.plans, "alice", plan.revision)
        self.assertEqual((self.plans / "alice" / "plan.json").read_bytes(), original)

    def test_delete_control_requires_admin_and_can_be_cancelled(self):
        self.create()
        shutil.copyfile(Path(__file__).resolve().parent.parent / "app.py", self.root / "app.py")
        app = AppTest.from_file(str(self.root / "app.py"), default_timeout=30).run()
        next(button for button in app.button if button.label == "View plans").click().run()
        self.assertFalse(any(button.label == "Delete plan" for button in app.button))
        app.session_state.admin_requested = True
        app.session_state.admin_day = india_date()
        app.run()
        app.button(key="delete-plan-alice").click().run()
        self.assertTrue(any(button.label == "Delete permanently" for button in app.button))
        next(button for button in app.button if button.label == "Cancel").click().run()
        self.assertTrue((self.plans / "alice" / "plan.json").exists())
        app.session_state.admin_day = india_date() - timedelta(days=1)
        app.run()
        self.assertFalse(any(button.label == "Delete plan" for button in app.button))

    def test_plan_ui_selection_creation_view_and_edit(self):
        shutil.copyfile(Path(__file__).resolve().parent.parent / "app.py", self.root / "app.py")
        app = AppTest.from_file(str(self.root / "app.py"), default_timeout=30).run()
        next(button for button in app.button if button.label == "Create plan").click().run()
        app.button(key="open-chest").click().run()
        app.checkbox(key="select-chest-upper_chest-press").check().run()
        self.assertIn("1 exercise selected", app.info[0].value)
        next(button for button in app.button if button.label == "Back").click().run()
        app.button(key="open-back").click().run()
        app.checkbox(key="select-back-lats-row").check().run()
        next(button for button in app.button if button.label == "Save plan").click().run()
        self.assertIn("2 exercises selected", app.caption[0].value)
        app.text_input[0].set_value("Alice")
        app.text_input[1].set_value("alice")
        app.text_input[2].set_value("a strong password")
        app.text_input[3].set_value("a strong password")
        next(button for button in app.button if button.label == "Create plan").click().run()
        self.assertEqual(set(load_plan(self.plans, "alice").exercises), {self.chest, self.back})
        next(button for button in app.button if button.label == "View plans").click().run()
        app.button(key="view-plan-alice").click().run()
        self.assertEqual(app.title[0].value, "Alice's plan")
        next(button for button in app.button if button.label == "Edit this plan").click().run()
        app.text_input[0].set_value("wrong")
        next(button for button in app.button if button.label == "Continue").click().run()
        self.assertIn("Incorrect", app.error[0].value)
        app.text_input[0].set_value("a strong password")
        next(button for button in app.button if button.label == "Continue").click().run()
        app.button(key="open-chest").click().run()
        self.assertTrue(app.checkbox(key="select-chest-upper_chest-press").value)
        app.checkbox(key="select-chest-upper_chest-press").uncheck().run()
        next(button for button in app.button if button.label == "Save plan").click().run()
        self.assertEqual(set(load_plan(self.plans, "alice").exercises), {self.back})
        self.assertFalse(app.exception)


if __name__ == "__main__":
    unittest.main()
