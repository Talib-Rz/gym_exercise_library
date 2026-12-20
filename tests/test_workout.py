import json
import shutil
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from admin_storage import india_date
from plan_storage import Exercise, create_plan, delete_plan, list_plans, update_plan
from workout_storage import (
    ProfileDetails, WorkoutSet, delete_measurement, delete_workout, load_tracker, plan_exercises,
    reset_user_data, save_measurement, save_profile, save_workout,
)
from workout_ui import _bmi_category


class WorkoutTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.data = self.root / "user_data"
        self.plans = self.root / "user_plans"
        self.gifs = self.root / "gifs"
        self.press = Exercise("chest", "upper", "press.gif")
        self.pushup = Exercise("chest", "upper", "pushup.gif")
        for exercise, equipment in ((self.press, "barbell"), (self.pushup, "bodyweight")):
            path = self.gifs / exercise.group / exercise.section / equipment / exercise.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"gif")
        self.today = india_date().isoformat()

    def test_shared_history_and_retention_after_plan_deletion(self):
        first = create_plan(self.plans, self.gifs, "Monday", {self.press})
        second = create_plan(self.plans, self.gifs, "Tuesday", {self.pushup})
        self.assertEqual(set(plan_exercises(self.plans, self.gifs)), {self.press, self.pushup})
        tracker = load_tracker(self.data)
        save_workout(self.data, self.plans, self.gifs, tracker.revision, None, self.today,
                     self.press, (WorkoutSet(8, 40), WorkoutSet(6, 45)))
        tracker = load_tracker(self.data)
        save_profile(self.data, tracker.revision, 67, "Sudhanshu")
        tracker = load_tracker(self.data)
        save_measurement(self.data, tracker.revision, self.today, 70)
        info = json.loads((self.data / "user_info.json").read_text(encoding="utf-8"))
        workouts = json.loads((self.data / "user_workout.json").read_text(encoding="utf-8"))
        self.assertEqual(info["name"], "Sudhanshu")
        self.assertNotIn("workouts", info)
        self.assertNotIn("measurements", workouts)
        self.assertEqual(len(workouts["workouts"]), 1)
        delete_plan(self.plans, first.plan_id, first.revision)
        tracker = load_tracker(self.data)
        self.assertEqual(len(tracker.workouts), 1)
        self.assertEqual(tracker.measurements[0].weight_kg, 70)
        with self.assertRaisesRegex(ValueError, "one of your plans"):
            save_workout(self.data, self.plans, self.gifs, tracker.revision, None, self.today, self.press, (WorkoutSet(8, 40),))
        existing = tracker.workouts[0]
        save_workout(self.data, self.plans, self.gifs, tracker.revision, existing.id, self.today, self.press, (WorkoutSet(10, 30),))
        tracker = load_tracker(self.data)
        self.assertEqual(tracker.workouts[0].sets[0].reps, 10)
        delete_plan(self.plans, second.plan_id, second.revision)
        self.assertEqual(len(load_tracker(self.data).workouts), 1)
        delete_workout(self.data, tracker.revision, existing.id)
        tracker = load_tracker(self.data)
        delete_measurement(self.data, tracker.revision, self.today)
        self.assertEqual(load_tracker(self.data).measurements, ())

    def test_conflicts_between_profile_and_workout_files(self):
        create_plan(self.plans, self.gifs, "Monday", {self.pushup})
        initial = load_tracker(self.data)
        save_profile(self.data, initial.revision, None, "Sudhanshu")
        with self.assertRaisesRegex(ValueError, "changed"):
            save_workout(self.data, self.plans, self.gifs, initial.revision, None, self.today,
                         self.pushup, (WorkoutSet(10, None),))
        after_profile = load_tracker(self.data)
        save_workout(self.data, self.plans, self.gifs, after_profile.revision, None, self.today,
                     self.pushup, (WorkoutSet(10, None),))
        with self.assertRaisesRegex(ValueError, "changed"):
            save_profile(self.data, after_profile.revision, 70)
        self.assertEqual(load_tracker(self.data).name, "Sudhanshu")

    def test_profile_details_survive_weight_changes_and_legacy_updates(self):
        self.data.mkdir(parents=True)
        (self.data / "user_info.json").write_text(json.dumps({
            "version": 1, "name": "Test", "height_inches": 67, "measurements": [],
        }), encoding="utf-8")
        tracker = load_tracker(self.data)
        self.assertEqual(tracker.details, ProfileDetails())
        details = ProfileDetails("Non-binary", 30, "O+")
        save_profile(self.data, tracker.revision, 67, "Test", details)
        save_measurement(self.data, load_tracker(self.data).revision, self.today, 70)
        save_profile(self.data, load_tracker(self.data).revision, 68)
        delete_measurement(self.data, load_tracker(self.data).revision, self.today)
        self.assertEqual(load_tracker(self.data).details, details)
        with self.assertRaisesRegex(ValueError, "age"):
            save_profile(self.data, load_tracker(self.data).revision, 68, details=ProfileDetails(age=131))
        with self.assertRaisesRegex(ValueError, "blood group"):
            save_profile(self.data, load_tracker(self.data).revision, 68, details=ProfileDetails(blood_group="X"))
        save_profile(self.data, load_tracker(self.data).revision, 68, details=ProfileDetails())
        self.assertEqual(load_tracker(self.data).details, ProfileDetails())

    def test_validation_conflicts_and_invalid_data(self):
        create_plan(self.plans, self.gifs, "Monday", {self.press, self.pushup})
        tracker = load_tracker(self.data)
        for exercise, sets in (
            (self.press, (WorkoutSet(10, None),)),
            (self.press, (WorkoutSet(10, 0),)),
            (self.pushup, (WorkoutSet(0, None),)),
            (self.pushup, (WorkoutSet(10, float("nan")),)),
        ):
            with self.subTest(exercise=exercise, sets=sets), self.assertRaises(ValueError):
                save_workout(self.data, self.plans, self.gifs, tracker.revision, None, self.today, exercise, sets)
        with self.assertRaisesRegex(ValueError, "1900"):
            save_measurement(self.data, tracker.revision, "1899-12-31", 70)
        save_workout(self.data, self.plans, self.gifs, tracker.revision, None, self.today, self.pushup, (WorkoutSet(12, None),))
        with self.assertRaisesRegex(ValueError, "changed"):
            save_profile(self.data, tracker.revision, 67)
        path = self.data / "user_workout.json"
        path.write_text(json.dumps({"version": 999}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            load_tracker(self.data)

    def test_exercise_stays_available_until_removed_from_all_plans(self):
        first = create_plan(self.plans, self.gifs, "Monday", {self.press, self.pushup})
        second = create_plan(self.plans, self.gifs, "Friday", {self.press})
        update_plan(self.plans, self.gifs, first.plan_id, first.revision, "Monday", {self.pushup})
        self.assertIn(self.press, plan_exercises(self.plans, self.gifs))
        delete_plan(self.plans, second.plan_id, second.revision)
        self.assertNotIn(self.press, plan_exercises(self.plans, self.gifs))

    def app(self):
        shutil.copyfile(Path(__file__).resolve().parent.parent / "app.py", self.root / "app.py")
        return AppTest.from_file(str(self.root / "app.py"), default_timeout=30).run()

    def open_calendar_day(self, app, day):
        app.session_state["tracker_calendar_selected"] = day
        app.session_state["tracker_calendar_open"] = True
        app.session_state["tracker_workout_edit"] = None
        app.run()

    def test_profile_on_home_and_calendar_weight_history_can_be_edited_and_deleted(self):
        old_day = (india_date() - timedelta(days=1)).isoformat()
        save_measurement(self.data, load_tracker(self.data).revision, old_day, 72)
        save_measurement(self.data, load_tracker(self.data).revision, self.today, 71)
        app = self.app()
        app.button(key="profile-button").click().run()
        self.assertEqual(app.title[0].value, "Personal information")
        app.text_input[0].set_value("Test")
        next(button for button in app.button if button.label == "Save profile").click().run()
        self.assertEqual(load_tracker(self.data).name, "Test")
        next(button for button in app.button if button.label == "Back").click().run()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        self.assertFalse(any(item.label in ("Body weight", "Weight history", "Personal information") for item in app.expander))
        day = date.fromisoformat(old_day)
        if day.month != india_date().month or day.year != india_date().year:
            app.selectbox(key="tracker_calendar_year").select(day.year).run()
            app.selectbox(key="tracker_calendar_month_number").select(day.month).run()
        chart = app.echarts_chart[0]
        data = chart.datasets[chart.spec["dataset"]["source"]["name"]].set_index("Date")
        self.assertEqual(data.loc[old_day, "Body weight"], "72 kg")
        self.open_calendar_day(app, day)
        self.assertTrue(any(item.value == "Body weight: 72 kg" for item in app.text))
        self.assertFalse(any(item.label == "Record Weight" for item in app.button))
        app.button(key=f"calendar-weight-edit-{old_day}").click().run()
        app.number_input(key=f"calendar-weight-{old_day}").set_value(0.0)
        next(button for button in app.button if button.label == "Save weight").click().run()
        self.assertTrue(any("Could not save body weight" in item.value for item in app.error))
        self.assertEqual({item.date: item.weight_kg for item in load_tracker(self.data).measurements}[old_day], 72)
        app.number_input(key=f"calendar-weight-{old_day}").set_value(73.5)
        next(button for button in app.button if button.label == "Save weight").click().run()
        self.assertEqual({item.date: item.weight_kg for item in load_tracker(self.data).measurements},
                         {old_day: 73.5, self.today: 71})
        app.button(key=f"calendar-weight-delete-{old_day}").click().run()
        self.assertTrue(any("Delete the body-weight measurement" in item.value for item in app.markdown))
        next(button for button in app.button if button.label == "Cancel").click().run()
        self.assertEqual(len(load_tracker(self.data).measurements), 2)
        app.button(key=f"calendar-weight-delete-{old_day}").click().run()
        next(button for button in app.button if button.label == "Yes").click().run()
        self.assertEqual([item.date for item in load_tracker(self.data).measurements], [self.today])
        self.assertIsNone(app.number_input(key=f"calendar-weight-{old_day}").value)
        self.assertFalse(app.exception)

    def test_profile_displays_current_weight_and_saves_details(self):
        save_measurement(self.data, load_tracker(self.data).revision, self.today, 70)
        future = (india_date() + timedelta(days=1)).isoformat()
        save_measurement(self.data, load_tracker(self.data).revision, future, 90)
        app = self.app()
        app.button(key="profile-button").click().run()
        self.assertEqual(next(item.value for item in app.metric if item.label == "Current body weight"), "70 kg")
        next(item for item in app.text_input if item.label == "Name").set_value("Test")
        next(item for item in app.text_input if item.label == "Gender (optional)").set_value("Non-binary")
        next(item for item in app.number_input if item.label == "Age (optional)").set_value(30)
        next(item for item in app.selectbox if item.label == "Blood group (optional)").select("O+")
        next(button for button in app.button if button.label == "Save profile").click().run()
        self.assertEqual(load_tracker(self.data).details, ProfileDetails("Non-binary", 30, "O+"))
        self.assertEqual(next(item.value for item in app.metric if item.label == "Current body weight"), "70 kg")
        self.assertFalse(app.exception)

    def test_reset_user_data_confirmation_and_new_start(self):
        create_plan(self.plans, self.gifs, "Monday", {self.press})
        save_profile(self.data, load_tracker(self.data).revision, 67, "Test", ProfileDetails(age=30))
        save_measurement(self.data, load_tracker(self.data).revision, self.today, 70)
        save_workout(self.data, self.plans, self.gifs, load_tracker(self.data).revision,
                     None, self.today, self.press, (WorkoutSet(8, 40),))
        old_revision = load_tracker(self.data).revision
        app = self.app()
        app.button(key="profile-button").click().run()
        app.button(key="reset-user-data").click().run()
        self.assertTrue(any("permanently removes" in item.value for item in app.warning))
        next(button for button in app.button if button.label == "Cancel").click().run()
        self.assertEqual(len(list_plans(self.plans)), 1)
        self.assertEqual(load_tracker(self.data).name, "Test")
        app.button(key="reset-user-data").click().run()
        next(button for button in app.button if button.label == "Reset all data").click().run()
        tracker = load_tracker(self.data)
        self.assertEqual((tracker.name, tracker.height_inches, tracker.measurements, tracker.workouts),
                         ("", None, (), ()))
        self.assertEqual(tracker.details, ProfileDetails())
        self.assertNotEqual(tracker.revision, old_revision)
        self.assertEqual(list_plans(self.plans), [])
        self.assertTrue((self.gifs / "chest" / "upper" / "barbell" / "press.gif").exists())
        with self.assertRaisesRegex(ValueError, "changed"):
            save_profile(self.data, old_revision, 67, "Old")
        create_plan(self.plans, self.gifs, "New plan", {self.press})
        save_profile(self.data, tracker.revision, 68, "New")
        self.assertEqual(load_tracker(self.data).name, "New")
        self.assertFalse(app.exception)

    def test_reset_rejects_stale_data_and_restores_failed_writes(self):
        from plan_storage import _atomic_write

        plan = create_plan(self.plans, self.gifs, "Monday", {self.press})
        save_profile(self.data, load_tracker(self.data).revision, 67, "Test")
        revision = load_tracker(self.data).revision
        plan_revisions = ((plan.plan_id, plan.revision),)
        create_plan(self.plans, self.gifs, "Tuesday", {self.pushup})
        with self.assertRaisesRegex(ValueError, "Plans changed"):
            reset_user_data(self.data, self.plans, revision, plan_revisions)
        plan_revisions = tuple((item.plan_id, item.revision) for item in list_plans(self.plans))
        save_measurement(self.data, revision, self.today, 70)
        with self.assertRaisesRegex(ValueError, "tracker changed"):
            reset_user_data(self.data, self.plans, revision, plan_revisions)
        revision = load_tracker(self.data).revision
        original_info = (self.data / "user_info.json").read_bytes()

        def fail_workout_write(path, content):
            if path.name == "user_workout.json":
                raise OSError("write failed")
            return _atomic_write(path, content)

        with patch("workout_storage._atomic_write", side_effect=fail_workout_write):
            with self.assertRaisesRegex(OSError, "write failed"):
                reset_user_data(self.data, self.plans, revision, plan_revisions)
        self.assertEqual((self.data / "user_info.json").read_bytes(), original_info)
        self.assertEqual(len(list_plans(self.plans)), 2)
        self.assertFalse((self.data / "user_workout.json").exists())

    def test_record_edit_calendar_and_analytics(self):
        create_plan(self.plans, self.gifs, "Monday", {self.press})
        create_plan(self.plans, self.gifs, "Tuesday", {self.pushup})
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        self.assertEqual(app.title[0].value, "Workout Calendar")
        self.assertFalse(any(item.value == "Workout entry" for item in app.subheader))
        self.open_calendar_day(app, date.fromisoformat(self.today))
        self.assertEqual(app.title[0].value, "Workout details")
        self.assertFalse(app.echarts_chart)
        self.assertFalse(any(item.label == "Workout date" for item in app.date_input))
        self.assertEqual(app.selectbox(key=f"tracker-exercise-{self.today}-new-chest-upper").options,
                         ["Pushup", "Press"])
        app.selectbox(key=f"tracker-exercise-{self.today}-new-chest-upper").select(self.press).run()
        app.number_input(key=f"tracker-count-{self.today}-new").set_value(2).run()
        next(button for button in app.button if button.label == "Save workout").click().run()
        self.assertIn("weight", app.error[0].value.lower())
        next(widget for widget in app.number_input if widget.label == "Set 1 external weight (kg)").set_value(40.0)
        next(widget for widget in app.number_input if widget.label == "Set 2 external weight (kg)").set_value(45.0)
        next(button for button in app.button if button.label == "Save workout").click().run()
        workout = load_tracker(self.data).workouts[0]
        self.assertEqual(workout.date, self.today)
        self.assertFalse(load_tracker(self.data).measurements)
        app.button(key=f"history-edit-{workout.id}").click().run()
        self.assertTrue(any(button.label == "Back to workout" for button in app.button))
        self.assertFalse(any(button.label == "Reload tracker" for button in app.button))
        self.assertFalse(any(button.key and button.key.startswith("history-edit-") for button in app.button))
        next(button for button in app.button if button.label == "Back to workout").click().run()
        self.assertTrue(any(button.key == f"history-edit-{workout.id}" for button in app.button))
        app.button(key=f"history-edit-{workout.id}").click().run()
        self.assertFalse(any(item.label == "Workout date" for item in app.date_input))
        self.assertEqual(app.selectbox(key=f"tracker-exercise-{self.today}-{workout.id}-chest-upper").value, self.press)
        next(widget for widget in app.number_input if widget.label == "Set 1 reps").set_value(12)
        next(button for button in app.button if button.label == "Save workout").click().run()
        self.assertEqual(load_tracker(self.data).workouts[0].date, self.today)
        next(button for button in app.button if button.label == "Back to calendar").click().run()
        next(button for button in app.button if button.label == "Back").click().run()
        app.button(key="profile-button").click().run()
        next(widget for widget in app.number_input if widget.label == "Height (feet)").set_value(5)
        next(widget for widget in app.number_input if widget.label == "Height (inches)").set_value(7)
        next(widget for widget in app.text_input if widget.label == "Name").set_value("Sudhanshu")
        next(button for button in app.button if button.label == "Save profile").click().run()
        next(button for button in app.button if button.label == "Back").click().run()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        self.open_calendar_day(app, date.fromisoformat(self.today))
        app.number_input(key=f"calendar-weight-{self.today}").set_value(70.0)
        next(button for button in app.button if button.label == "Record Weight").click().run()
        next(button for button in app.button if button.label == "Back to calendar").click().run()
        next(button for button in app.button if button.label == "Back").click().run()
        next(button for button in app.button if button.label == "Analytics").click().run()
        metrics = {item.label: item.value for item in app.metric}
        self.assertEqual(metrics["Sets"], "2")
        self.assertEqual(metrics["Reps"], "20")
        self.assertEqual(metrics["Recorded volume"], "840.0 kg·reps")
        self.assertEqual(metrics["BMI"], "24.2")
        self.assertTrue(any(item.value == ":green-badge[Healthy weight]" for item in app.markdown))
        next(button for button in app.button if button.label == "Back").click().run()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        self.open_calendar_day(app, date.fromisoformat(self.today))
        app.button(key=f"history-edit-{workout.id}").click().run()
        next(button for button in app.button if button.label == "Delete entry").click().run()
        next(button for button in app.button if button.label == "Delete workout").click().run()
        self.assertFalse(load_tracker(self.data).workouts)
        self.assertFalse(app.exception)

    def test_bmi_categories_use_unrounded_boundaries(self):
        for bmi, expected in (
            (18.499, ("Underweight", "blue")), (18.5, ("Healthy weight", "green")),
            (24.999, ("Healthy weight", "green")), (25, ("Overweight", "orange")),
            (29.999, ("Overweight", "orange")), (30, ("Obesity", "red")),
        ):
            with self.subTest(bmi=bmi):
                self.assertEqual(_bmi_category(bmi), expected)

    def test_bmi_category_updates_with_current_weight_and_respects_age(self):
        save_profile(self.data, load_tracker(self.data).revision, 67, details=ProfileDetails(age=30))
        app = self.app()
        next(button for button in app.button if button.label == "Analytics").click().run()
        self.assertEqual(next(item.value for item in app.metric if item.label == "BMI"), "Not available")
        save_measurement(self.data, load_tracker(self.data).revision, self.today, 70)
        future = (india_date() + timedelta(days=1)).isoformat()
        save_measurement(self.data, load_tracker(self.data).revision, future, 100)
        app.run()
        metric = next(item for item in app.metric if item.label.startswith("BMI"))
        self.assertEqual((metric.label, metric.value), ("BMI", "24.2"))
        self.assertTrue(any(item.value == ":green-badge[Healthy weight]" for item in app.markdown))
        self.assertIn("Underweight: below 18.5", metric.proto.help)
        save_measurement(self.data, load_tracker(self.data).revision, self.today, 90)
        app.run()
        metric = next(item for item in app.metric if item.label.startswith("BMI"))
        self.assertEqual((metric.label, metric.value), ("BMI", "31.1"))
        self.assertTrue(any(item.value == ":red-badge[Obesity]" for item in app.markdown))
        save_profile(self.data, load_tracker(self.data).revision, 67, details=ProfileDetails(age=19))
        app.run()
        self.assertEqual(next(item.value for item in app.metric if item.label == "BMI"), "31.1")
        self.assertTrue(any("not shown for people under 20" in item.value for item in app.caption))
        self.assertFalse(app.exception)

    def test_workout_entry_cascades_through_all_plans(self):
        lower = Exercise("chest", "lower", "dip.gif")
        back = Exercise("back", "lats", "row.gif")
        for exercise in (lower, back):
            path = self.gifs / exercise.group / exercise.section / "bodyweight" / exercise.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"gif")
        create_plan(self.plans, self.gifs, "First", {self.press, back})
        create_plan(self.plans, self.gifs, "Second", {self.pushup, lower})
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        self.open_calendar_day(app, date.fromisoformat(self.today))
        suffix = f"{self.today}-new"
        self.assertEqual(app.selectbox(key=f"tracker-group-{suffix}").options, ["Back", "Chest"])
        self.assertEqual(app.selectbox(key=f"tracker-exercise-{suffix}-back-lats").options, ["Row"])
        app.selectbox(key=f"tracker-group-{suffix}").select("chest").run()
        self.assertEqual(app.selectbox(key=f"tracker-part-{suffix}-chest").options, ["Lower", "Upper"])
        self.assertEqual(app.selectbox(key=f"tracker-exercise-{suffix}-chest-lower").options, ["Dip"])
        app.selectbox(key=f"tracker-part-{suffix}-chest").select("upper").run()
        self.assertEqual(app.selectbox(key=f"tracker-exercise-{suffix}-chest-upper").options, ["Pushup", "Press"])
        app.selectbox(key=f"tracker-exercise-{suffix}-chest-upper").select(self.press).run()
        app.selectbox(key=f"tracker-group-{suffix}").select("back").run()
        self.assertEqual(app.selectbox(key=f"tracker-part-{suffix}-back").value, "lats")
        self.assertEqual(app.selectbox(key=f"tracker-exercise-{suffix}-back-lats").value, back)
        next(button for button in app.button if button.label == "Save workout").click().run()
        saved = load_tracker(self.data).workouts[0]
        app.button(key=f"history-edit-{saved.id}").click().run()
        suffix = f"{self.today}-{saved.id}"
        self.assertEqual(app.selectbox(key=f"tracker-group-{suffix}").value, "back")
        self.assertEqual(app.selectbox(key=f"tracker-part-{suffix}-back").value, "lats")
        self.assertEqual(app.selectbox(key=f"tracker-exercise-{suffix}-back-lats").value, back)
        self.assertFalse(app.exception)

    def test_workout_details_are_grouped_by_muscle_and_part(self):
        lower = Exercise("chest", "lower", "dip.gif")
        back = Exercise("back", "lats", "row.gif")
        for exercise in (lower, back):
            path = self.gifs / exercise.group / exercise.section / "bodyweight" / exercise.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"gif")
        create_plan(self.plans, self.gifs, "Mixed", {self.press, self.pushup, lower, back})
        for exercise, sets in (
            (self.press, (WorkoutSet(8, 40), WorkoutSet(6, 45))),
            (back, (WorkoutSet(12, None),)),
            (lower, (WorkoutSet(10, None),)),
            (self.pushup, (WorkoutSet(15, None),)),
            (self.press, (WorkoutSet(7, 42),)),
        ):
            save_workout(self.data, self.plans, self.gifs, load_tracker(self.data).revision,
                         None, self.today, exercise, sets)
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        self.open_calendar_day(app, date.fromisoformat(self.today))
        groups = [item for item in app.expander if item.label not in ("Body weight", "Weight history", "Personal information")]
        self.assertEqual([item.label for item in groups], ["Back · 1 exercise", "Chest · 4 exercises"])
        self.assertTrue(all(not item.proto.expanded for item in groups))
        self.assertEqual([item.value for item in groups[0].text], ["Lats", "Row"])
        self.assertEqual([item.value for item in groups[1].text], ["Lower", "Dip", "Upper", "Pushup", "Press", "Press"])
        self.assertEqual([item.value for item in app.text], ["Lats", "Row", "Lower", "Dip", "Upper", "Pushup", "Press", "Press"])
        self.assertTrue(any("Set 1: 8 reps × 40 kg · Set 2: 6 reps × 45 kg" in item.value for item in app.caption))
        self.assertTrue(any(item.value == "5 exercises · 6 sets · 58 reps" for item in app.caption))
        edit_buttons = [button for button in app.button if button.key and button.key.startswith("history-edit-")]
        self.assertEqual(len(edit_buttons), 5)
        self.assertTrue(all(button.label == "" and button.proto.icon == ":material/edit:" for button in edit_buttons))
        self.assertFalse(app.exception)

    def test_analytics_cascading_exercise_filters(self):
        lower = Exercise("chest", "lower", "dip.gif")
        back = Exercise("back", "lats", "row.gif")
        for exercise in (lower, back):
            path = self.gifs / exercise.group / exercise.section / "barbell" / exercise.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"gif")
        plan = create_plan(self.plans, self.gifs, "Mixed", {self.press, self.pushup, lower, back})
        old_day = (india_date() - timedelta(days=40)).isoformat()
        for day, exercise, sets in (
            (self.today, self.press, (WorkoutSet(8, 40), WorkoutSet(6, 45))),
            (self.today, self.press, (WorkoutSet(5, 42),)),
            (self.today, self.pushup, (WorkoutSet(12, None),)),
            (self.today, lower, (WorkoutSet(10, 25),)),
            (old_day, back, (WorkoutSet(9, 50),)),
        ):
            save_workout(self.data, self.plans, self.gifs, load_tracker(self.data).revision,
                         None, day, exercise, sets)
        delete_plan(self.plans, plan.plan_id, plan.revision)
        app = self.app()
        next(button for button in app.button if button.label == "Analytics").click().run()

        def chart_values(key):
            chart = app.echarts_chart(key=key)
            data = chart.datasets[chart.spec["dataset"]["source"]["name"]]
            return chart.spec["series"], data.set_index("Date")

        self.assertEqual(app.selectbox(key="tracker-progress-group").value, "back")
        self.assertEqual(app.selectbox(key="tracker-progress-group").options, ["Back", "Chest"])
        self.assertEqual(len(chart_values("tracker-progress-reps")[0]), 1)
        app.selectbox(key="tracker-progress-group").select("chest").run()
        series, data = chart_values("tracker-progress-reps")
        self.assertEqual(len(series), 3)
        press_series = next(item for item in series if item["name"].startswith("Press "))
        self.assertEqual(data.loc[self.today, press_series["encode"]["y"]], 19)
        weights, data = chart_values("tracker-progress-weight")
        self.assertEqual(len(weights), 2)
        press_series = next(item for item in weights if item["name"].startswith("Press "))
        self.assertEqual(data.loc[self.today, press_series["encode"]["y"]], 45)

        self.assertEqual(app.selectbox(key="tracker-progress-part").options, ["All parts", "Lower", "Upper"])
        app.selectbox(key="tracker-progress-part").select("upper").run()
        self.assertEqual(app.selectbox(key="tracker-progress-exercise").options, ["All exercises", "Pushup", "Press"])
        app.selectbox(key="tracker-progress-exercise").select(self.pushup).run()
        self.assertEqual(len(chart_values("tracker-progress-reps")[0]), 1)
        self.assertTrue(any("No external weights" in caption.value for caption in app.caption))
        app.selectbox(key="tracker-progress-group").select("back").run()
        self.assertIsNone(app.selectbox(key="tracker-progress-part").value)
        self.assertIsNone(app.selectbox(key="tracker-progress-exercise").value)
        self.assertEqual(len(chart_values("tracker-progress-reps")[0]), 1)
        app.selectbox(key="tracker-period").select("Last 30 days").run()
        self.assertEqual(app.selectbox(key="tracker-progress-group").value, "chest")
        self.assertNotIn("Back", app.selectbox(key="tracker-progress-group").options)
        self.assertEqual(len(chart_values("tracker-progress-reps")[0]), 3)
        self.assertFalse(app.exception)

    def test_analytics_exercise_filter_distinguishes_duplicate_names(self):
        lower_press = Exercise("chest", "lower", "press.gif")
        path = self.gifs / lower_press.group / lower_press.section / "barbell" / lower_press.filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"gif")
        create_plan(self.plans, self.gifs, "Mixed", {self.press, lower_press, self.pushup})
        for exercise in (self.press, lower_press, self.pushup):
            weight = None if exercise == self.pushup else 40
            save_workout(self.data, self.plans, self.gifs, load_tracker(self.data).revision,
                         None, self.today, exercise, (WorkoutSet(10, weight),))
        app = self.app()
        next(button for button in app.button if button.label == "Analytics").click().run()
        selector = app.selectbox(key="tracker-progress-exercise")
        self.assertEqual(selector.options, ["All exercises", "Press · Lower", "Pushup", "Press · Upper"])
        selector.select(lower_press).run()
        self.assertEqual(app.selectbox(key="tracker-progress-exercise").value, lower_press)
        app.selectbox(key="tracker-progress-exercise").select(self.press).run()
        self.assertEqual(app.selectbox(key="tracker-progress-exercise").value, self.press)
        self.assertFalse(app.exception)

    def test_calendar_navigation_and_empty_date(self):
        create_plan(self.plans, self.gifs, "Monday", {self.press, self.pushup})
        for day, exercise, sets in (
            ("2024-12-31", self.press, (WorkoutSet(8, 40),)),
            ("2025-01-02", self.pushup, (WorkoutSet(12, None),)),
            ("2025-01-02", self.press, (WorkoutSet(10, 45),)),
        ):
            tracker = load_tracker(self.data)
            save_workout(self.data, self.plans, self.gifs, tracker.revision, None, day, exercise, sets)
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        self.assertFalse(any(item.label == "Open a date" for item in app.selectbox))
        app.selectbox(key="tracker_calendar_year").select(2025).run()
        app.selectbox(key="tracker_calendar_month_number").select(1).run()
        heatmap = app.echarts_chart(key="tracker-calendar-heatmap-2025-01-01-0")
        data = heatmap.datasets[heatmap.spec["dataset"]["source"]["name"]].set_index("Date")
        self.assertEqual(data.loc["2025-01-02", "Reps"], 22)
        self.assertEqual(data.loc["2025-01-01", "Reps"], 0)
        self.open_calendar_day(app, date(2025, 1, 2))
        self.assertTrue(any("10 reps × 45 kg" in item.value for item in app.caption))
        self.assertTrue(any("12 reps" in item.value for item in app.caption))
        next(button for button in app.button if button.label == "Back to calendar").click().run()
        self.open_calendar_day(app, date(2025, 1, 1))
        self.assertTrue(any("No workouts recorded on this date" in item.value for item in app.info))
        next(button for button in app.button if button.label == "Back to calendar").click().run()
        app.button(key="tracker-calendar-previous").click().run()
        self.assertEqual(app.selectbox(key="tracker_calendar_year").value, 2024)
        self.assertEqual(app.selectbox(key="tracker_calendar_month_number").value, 12)
        self.open_calendar_day(app, date(2024, 12, 31))
        self.assertTrue(any("8 reps × 40 kg" in item.value for item in app.caption))
        next(button for button in app.button if button.label == "Back to calendar").click().run()
        app.button(key="tracker-calendar-next").click().run()
        self.assertEqual(app.selectbox(key="tracker_calendar_year").value, 2025)
        self.assertEqual(app.selectbox(key="tracker_calendar_month_number").value, 1)
        self.assertFalse(app.exception)

    def test_calendar_records_and_updates_weight_on_selected_date_without_workout(self):
        day = date(2025, 1, 2)
        save_measurement(self.data, load_tracker(self.data).revision, self.today, 80)
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        self.open_calendar_day(app, day)
        self.assertFalse(app.date_input)
        self.assertTrue(any("No workouts recorded" in item.value for item in app.info))
        next(button for button in app.button if button.label == "Record Weight").click().run()
        self.assertTrue(any("Could not save body weight" in item.value for item in app.error))
        app.number_input(key=f"calendar-weight-{day.isoformat()}").set_value(72.5)
        next(button for button in app.button if button.label == "Record Weight").click().run()
        self.assertEqual({item.date: item.weight_kg for item in load_tracker(self.data).measurements},
                         {day.isoformat(): 72.5, self.today: 80})
        self.assertFalse(load_tracker(self.data).workouts)
        app.button(key=f"calendar-weight-edit-{day.isoformat()}").click().run()
        app.number_input(key=f"calendar-weight-{day.isoformat()}").set_value(73.0)
        next(button for button in app.button if button.label == "Save weight").click().run()
        self.assertEqual({item.date: item.weight_kg for item in load_tracker(self.data).measurements},
                         {day.isoformat(): 73.0, self.today: 80})
        self.assertTrue(any(item.value == "Body weight: 73 kg" for item in app.text))
        self.assertFalse(any(item.key == f"calendar-weight-{day.isoformat()}" for item in app.number_input))
        self.assertFalse(app.exception)

    def test_calendar_year_and_month_allow_future_dates(self):
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        today = india_date()
        self.assertEqual(app.selectbox(key="tracker_calendar_year").value, today.year)
        self.assertEqual(app.selectbox(key="tracker_calendar_month_number").value, today.month)
        self.assertFalse(app.button(key="tracker-calendar-next").disabled)
        app.selectbox(key="tracker_calendar_month_number").select(12).run()
        app.button(key="tracker-calendar-next").click().run()
        self.assertEqual(app.selectbox(key="tracker_calendar_year").value, today.year + 1)
        self.assertEqual(app.selectbox(key="tracker_calendar_month_number").value, 1)
        app.selectbox(key="tracker_calendar_year").select(9999).run()
        app.selectbox(key="tracker_calendar_month_number").select(12).run()
        self.assertTrue(app.button(key="tracker-calendar-next").disabled)
        self.assertFalse(app.exception)

    def test_only_today_is_circled_in_its_month(self):
        today = india_date()
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        chart = app.echarts_chart(key=f"tracker-calendar-heatmap-{today.replace(day=1).isoformat()}-0")
        data = chart.datasets[chart.spec["dataset"]["source"]["name"]].set_index("Date")
        self.assertEqual(data.loc[today.isoformat(), "Day label"], f"{{today|{today.day}}}")
        self.assertEqual(data["Day label"].str.startswith("{today|").sum(), 1)
        app.button(key="tracker-calendar-next").click().run()
        chart = app.echarts_chart[0]
        data = chart.datasets[chart.spec["dataset"]["source"]["name"]]
        self.assertFalse(data["Day label"].str.startswith("{today|").any())
        app.segmented_control(key="tracker_calendar_view").set_value("Year").run()
        chart = app.echarts_chart[0]
        data = chart.datasets[chart.spec["dataset"]["source"]["name"]]
        self.assertFalse(data["Day label"].str.startswith("{today|").any())
        self.assertFalse(app.exception)

    def test_weight_ring_in_month_view_including_today(self):
        today = india_date()
        other = today.replace(day=1 if today.day != 1 else 2)
        unrecorded = today.replace(day=3 if today.day != 3 else 4)
        save_measurement(self.data, load_tracker(self.data).revision, today.isoformat(), 70)
        save_measurement(self.data, load_tracker(self.data).revision, other.isoformat(), 71)
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        chart = app.echarts_chart[0]
        data = chart.datasets[chart.spec["dataset"]["source"]["name"]].set_index("Date")
        self.assertEqual(data.loc[today.isoformat(), "Day label"], f"{{today_weight|{today.day}}}")
        self.assertEqual(data.loc[other.isoformat(), "Day label"], f"{{weight|{other.day}}}")
        self.assertEqual(data.loc[unrecorded.isoformat(), "Day label"], str(unrecorded.day))
        self.open_calendar_day(app, other)
        app.button(key=f"calendar-weight-delete-{other.isoformat()}").click().run()
        next(button for button in app.button if button.label == "Yes").click().run()
        next(button for button in app.button if button.label == "Back to calendar").click().run()
        chart = app.echarts_chart[0]
        data = chart.datasets[chart.spec["dataset"]["source"]["name"]].set_index("Date")
        self.assertEqual(data.loc[other.isoformat(), "Day label"], str(other.day))
        app.segmented_control(key="tracker_calendar_view").set_value("Year").run()
        chart = app.echarts_chart[0]
        data = chart.datasets[chart.spec["dataset"]["source"]["name"]]
        self.assertFalse(data["Day label"].str.startswith("{").any())
        self.assertFalse(chart.spec["series"][0]["label"]["show"])
        self.assertFalse(app.exception)

    def test_year_view_contains_full_leap_year_and_preserves_monthly_activity(self):
        create_plan(self.plans, self.gifs, "Monday", {self.pushup})
        for day, reps in (("2024-02-01", 8), ("2024-02-29", 20), ("2024-12-31", 10)):
            save_workout(self.data, self.plans, self.gifs, load_tracker(self.data).revision, None,
                         day, self.pushup, (WorkoutSet(reps, None),))
        save_measurement(self.data, load_tracker(self.data).revision, "2024-02-29", 72)
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        self.assertFalse(any(item.value == "Workout history" for item in app.subheader))
        app.selectbox(key="tracker_calendar_year").select(2024).run()
        app.selectbox(key="tracker_calendar_month_number").select(2).run()
        chart = app.echarts_chart(key="tracker-calendar-heatmap-2024-02-01-0")
        monthly = chart.datasets[chart.spec["dataset"]["source"]["name"]].set_index("Date")
        self.assertEqual(app.segmented_control(key="tracker_calendar_view").value, "Month")
        app.segmented_control(key="tracker_calendar_view").set_value("Year").run()
        chart = app.echarts_chart(key="tracker-calendar-heatmap-2024-0")
        yearly = chart.datasets[chart.spec["dataset"]["source"]["name"]].set_index("Date")
        self.assertEqual(len(yearly), 366)
        self.assertEqual(yearly.index[0], "2024-01-01")
        self.assertEqual(yearly.index[-1], "2024-12-31")
        self.assertEqual(yearly.loc["2024-02-29", "Reps"], 20)
        self.assertEqual(yearly.loc["2024-02-29", "Body weight"], "72 kg")
        self.assertEqual(yearly.loc["2024-02-29", "Intensity"], monthly.loc["2024-02-29", "Intensity"])
        app.button(key="tracker-calendar-next-year").click().run()
        self.assertEqual(app.selectbox(key="tracker_calendar_year").value, 2025)
        app.selectbox(key="tracker_calendar_year").select(9999).run()
        self.assertTrue(app.button(key="tracker-calendar-next-year").disabled)
        app.selectbox(key="tracker_calendar_year").select(1900).run()
        self.assertTrue(app.button(key="tracker-calendar-previous-year").disabled)
        app.segmented_control(key="tracker_calendar_view").set_value("Month").run()
        self.assertEqual(app.selectbox(key="tracker_calendar_month_number").value, 2)
        self.assertFalse(app.exception)

    def test_future_day_saves_weight_and_workout_and_recent_analytics_exclude_it(self):
        create_plan(self.plans, self.gifs, "Monday", {self.pushup})
        save_profile(self.data, load_tracker(self.data).revision, 67)
        save_measurement(self.data, load_tracker(self.data).revision, self.today, 70)
        day = date(india_date().year + 1, 1, 10)
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        app.selectbox(key="tracker_calendar_year").select(day.year).run()
        app.selectbox(key="tracker_calendar_month_number").select(day.month).run()
        self.open_calendar_day(app, day)
        self.assertFalse(any(item.label == "Body weight" for item in app.expander))
        app.number_input(key=f"calendar-weight-{day.isoformat()}").set_value(0.0)
        next(button for button in app.button if button.label == "Save workout").click().run()
        self.assertTrue(any("Body weight must be greater than zero" in item.value for item in app.error))
        self.assertFalse(load_tracker(self.data).workouts)
        app.number_input(key=f"calendar-weight-{day.isoformat()}").set_value(72.5)
        next(button for button in app.button if button.label == "Save workout").click().run()
        tracker = load_tracker(self.data)
        self.assertEqual({item.date: item.weight_kg for item in tracker.measurements}, {self.today: 70, day.isoformat(): 72.5})
        self.assertEqual([(item.date, item.exercise) for item in tracker.workouts], [(day.isoformat(), self.pushup)])
        app.button(key=f"calendar-weight-edit-{day.isoformat()}").click().run()
        app.button(key=f"history-edit-{tracker.workouts[0].id}").click().run()
        app.number_input(key=f"calendar-weight-{day.isoformat()}").set_value(73.0)
        next(widget for widget in app.number_input if widget.label == "Set 1 reps").set_value(10)
        next(button for button in app.button if button.label == "Save workout").click().run()
        tracker = load_tracker(self.data)
        self.assertEqual(next(item.weight_kg for item in tracker.measurements if item.date == day.isoformat()), 73)
        self.assertEqual(tracker.workouts[0].sets[0].reps, 10)
        next(button for button in app.button if button.label == "Back to calendar").click().run()
        heatmap = app.echarts_chart(key=f"tracker-calendar-heatmap-{day.replace(day=1).isoformat()}-1")
        data = heatmap.datasets[heatmap.spec["dataset"]["source"]["name"]].set_index("Date")
        self.assertEqual(data.loc[day.isoformat(), "Reps"], 26)
        next(button for button in app.button if button.label == "Back").click().run()
        next(button for button in app.button if button.label == "Analytics").click().run()
        self.assertEqual(next(item.value for item in app.metric if item.label == "Sets"), "3")
        self.assertEqual(next(item.value for item in app.metric if item.label == "Latest body weight"), "70 kg")
        self.assertEqual(next(item.value for item in app.metric if item.label.startswith("BMI")), "24.2")
        app.selectbox(key="tracker-period").select("Last 30 days").run()
        self.assertEqual(next(item.value for item in app.metric if item.label == "Sets"), "0")
        app.selectbox(key="tracker-period").select("Last 90 days").run()
        self.assertEqual(next(item.value for item in app.metric if item.label == "Sets"), "0")
        self.assertFalse(app.exception)

    def test_calendar_heatmap_combines_sets_reps_and_recorded_weight(self):
        create_plan(self.plans, self.gifs, "Monday", {self.pushup, self.press})
        for day, exercise, sets in (
            ("2025-01-01", self.pushup, (WorkoutSet(10, None),)),
            ("2025-01-02", self.pushup, (WorkoutSet(20, None),)),
            ("2025-01-03", self.pushup, (WorkoutSet(10, None), WorkoutSet(10, None))),
            ("2025-01-04", self.press, (WorkoutSet(20, 10),)),
            ("2025-01-05", self.press, (WorkoutSet(20, 10),)),
            ("2024-12-31", self.press, (WorkoutSet(100, 100),)),
        ):
            save_workout(self.data, self.plans, self.gifs, load_tracker(self.data).revision, None,
                         day, exercise, sets)
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        app.selectbox(key="tracker_calendar_year").select(2025).run()
        app.selectbox(key="tracker_calendar_month_number").select(1).run()
        heatmap = app.echarts_chart(key="tracker-calendar-heatmap-2025-01-01-0")
        data = heatmap.datasets[heatmap.spec["dataset"]["source"]["name"]].set_index("Date")
        pieces = heatmap.spec["visualMap"]["pieces"]
        self.assertEqual(data.loc["2025-01-01", "Intensity"], 1)
        self.assertEqual(data.loc["2025-01-02", "Intensity"], 2)
        self.assertEqual(data.loc["2025-01-03", "Intensity"], 3)
        self.assertEqual(data.loc["2025-01-04", "Intensity"], 4)
        self.assertEqual(data.loc["2025-01-05", "Intensity"], 4)
        self.assertEqual(data.loc["2025-01-06", "Intensity"], 0)
        self.assertEqual(data.loc["2025-01-03", "Sets"], 2)
        self.assertEqual(data.loc["2025-01-04", "Volume"], 200)
        self.assertEqual({piece["value"] for piece in pieces}, {0, 1, 2, 3, 4})
        self.assertEqual(len({piece["color"] for piece in pieces}), 5)
        self.assertFalse(any("Daily reps across all sets" in item.value for item in app.caption))
        self.assertFalse(app.exception)

    def test_record_screen_detects_external_tracker_changes(self):
        create_plan(self.plans, self.gifs, "Monday", {self.press})
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        save_profile(self.data, load_tracker(self.data).revision, 70)
        app.run()
        self.assertIn("changed elsewhere", app.warning[0].value)
        next(button for button in app.button if button.label == "Reload tracker").click().run()
        self.assertFalse(app.warning)

    def test_calendar_edit_conflict_can_be_reloaded_from_record_screen(self):
        create_plan(self.plans, self.gifs, "Monday", {self.pushup})
        save_workout(self.data, self.plans, self.gifs, load_tracker(self.data).revision, None,
                     self.today, self.pushup, (WorkoutSet(12, None),))
        workout = load_tracker(self.data).workouts[0]
        app = self.app()
        next(button for button in app.button if button.label == "Workout Calendar").click().run()
        self.open_calendar_day(app, date.fromisoformat(self.today))
        app.button(key=f"history-edit-{workout.id}").click().run()
        save_profile(self.data, load_tracker(self.data).revision, 70)
        next(button for button in app.button if button.label == "Save workout").click().run()
        self.assertTrue(any("changed elsewhere" in item.value for item in app.warning))
        next(button for button in app.button if button.label == "Reload tracker").click().run()
        self.assertFalse(app.warning)
        self.assertEqual(app.title[0].value, "Workout details")

    def test_existing_empty_json_is_not_silently_ignored(self):
        self.data.mkdir()
        (self.data / "user_info.json").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "Could not read workout tracker"):
            load_tracker(self.data)

    def test_legacy_data_is_not_silently_ignored(self):
        self.data.mkdir()
        (self.data / "workouts.json").write_text("{}", encoding="utf-8")
        app = self.app()
        self.assertTrue(any("previous storage layout" in item.value for item in app.error))
        self.assertFalse(any(button.label == "Workout Calendar" for button in app.button))


if __name__ == "__main__":
    unittest.main()
