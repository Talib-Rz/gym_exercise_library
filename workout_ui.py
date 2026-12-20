from __future__ import annotations

from calendar import Calendar, month_name
from collections import Counter
from datetime import date, timedelta
from functools import partial
from itertools import groupby
from pathlib import Path

import pandas as pd
import streamlit as st

from admin_storage import india_date
from catalog import display_name, equipment_rank
from plan_storage import Exercise, list_plans
from workout_storage import (
    BLOOD_GROUPS, WEIGHTED_EQUIPMENT, Measurement, ProfileDetails, Tracker, Workout, WorkoutSet, delete_measurement, delete_workout,
    load_tracker, plan_exercises, reset_user_data, save_measurement, save_profile, save_workout,
)


def exercise_label(exercise: Exercise) -> str:
    return f"{display_name(Path(exercise.filename).stem)} · {display_name(exercise.group)} / {display_name(exercise.section)}"


def _exercise_order(exercise: Exercise, equipment: str) -> tuple[str, str, int, str]:
    return exercise.group, exercise.section, equipment_rank(equipment), exercise.filename.casefold()


def _chart(rows: list[dict], column: str, kind: str, label: str, alt: str) -> None:
    st.echarts_chart(
        {
            "dataset": {"source": pd.DataFrame(rows)},
            "tooltip": {"trigger": "axis"},
            "xAxis": {"type": "category", "name": "Date"},
            "yAxis": {"type": "value", "name": label, "scale": kind == "line"},
            "series": [{"type": kind, "encode": {"x": "Date", "y": column}}],
        },
        height=260,
        alt=alt,
    )


def _reset_progress_filters(*keys: str) -> None:
    for key in keys:
        st.session_state[key] = None


def _progress_chart(rows: dict[str, dict], series: list[tuple[str, str]], label: str, alt: str, key: str) -> None:
    st.echarts_chart(
        {
            "dataset": {"source": pd.DataFrame([rows[day] for day in sorted(rows)])},
            "legend": {"type": "scroll", "bottom": 0},
            "grid": {"bottom": 75},
            "tooltip": {"trigger": "axis"},
            "xAxis": {"type": "category", "name": "Date"},
            "yAxis": {"type": "value", "name": label, "scale": True},
            "series": [
                {"type": "line", "name": name, "encode": {"x": "Date", "y": column}, "connectNulls": True}
                for column, name in series
            ],
        },
        height=300,
        alt=alt,
        key=key,
    )


def _latest_measurement(tracker: Tracker) -> Measurement | None:
    today = india_date()
    return max(
        (item for item in tracker.measurements if date.fromisoformat(item.date) <= today),
        key=lambda item: item.date, default=None,
    )


def _bmi_category(bmi: float) -> tuple[str, str]:
    if bmi < 18.5:
        return "Underweight", "blue"
    if bmi < 25:
        return "Healthy weight", "green"
    if bmi < 30:
        return "Overweight", "orange"
    return "Obesity", "red"


def _dashboard(tracker: Tracker) -> None:
    period = st.selectbox("Time period", ("All time", "Last 30 days", "Last 90 days"), key="tracker-period")
    today = india_date()
    cutoff = None if period == "All time" else today - timedelta(days=29 if period == "Last 30 days" else 89)
    workouts = [item for item in tracker.workouts if cutoff is None or cutoff <= date.fromisoformat(item.date) <= today]
    measurements = sorted(
        (item for item in tracker.measurements if cutoff is None or cutoff <= date.fromisoformat(item.date) <= today),
        key=lambda item: item.date,
    )
    latest = _latest_measurement(tracker)
    total_sets = sum(len(item.sets) for item in workouts)
    reps = sum(part.reps for item in workouts for part in item.sets)
    volume = sum(part.reps * part.weight_kg for item in workouts for part in item.sets if part.weight_kg is not None)
    st.caption(f"{period} · Volume counts only explicitly recorded external weights.")
    with st.container(horizontal=True):
        st.metric("Workout days", len({item.date for item in workouts}), border=True)
        st.metric("Exercise entries", len(workouts), border=True)
        st.metric("Sets", total_sets, border=True)
        st.metric("Reps", reps, border=True)
        st.metric("Recorded volume", f"{volume:,.1f} kg·reps", border=True)

    st.subheader("Body measurements")
    height = tracker.height_inches
    bmi = latest.weight_kg / (height * 0.0254) ** 2 if latest and height else None
    height_col, weight_col, bmi_col = st.columns(3)
    height_col.metric("Height", f"{height // 12} ft {height % 12} in" if height else "Not set",
                      border=True, height="stretch")
    weight_col.metric("Latest body weight", f"{latest.weight_kg:g} kg" if latest else "Not recorded",
                      border=True, height="stretch")
    bmi_help = (
        "**Adult BMI categories**\n\n"
        "- Underweight: below 18.5\n"
        "- Healthy: 18.5 to below 25\n"
        "- Overweight: 25 to below 30\n"
        "- Obesity: 30 or above"
    )
    with bmi_col.container(border=True, height="stretch", gap=None):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="top"):
            st.metric("BMI", f"{bmi:.1f}" if bmi is not None else "Not available",
                      help=bmi_help, width="content")
            if bmi is not None and (tracker.details.age is None or tracker.details.age >= 20):
                category, color = _bmi_category(bmi)
                st.markdown(f":{color}-badge[{category}]", width="content")
    if latest:
        st.caption(f"Latest measurement through today: {latest.date}. BMI is a screening estimate, not a diagnosis.")
    if bmi is not None:
        if tracker.details.age is not None and tracker.details.age < 20:
            st.caption("Adult BMI categories are not shown for people under 20.")
        else:
            st.caption("Adult BMI category uses the unrounded value. If age is not set, adult categories are assumed.")
    if measurements:
        st.markdown("**Body weight over time**")
        _chart([{"Date": item.date, "Weight (kg)": item.weight_kg} for item in measurements],
               "Weight (kg)", "line", "kg", "Recorded body weight over time")
    if not workouts:
        st.info("No workouts recorded for this period.")
        return

    daily = {}
    for workout in workouts:
        row = daily.setdefault(workout.date, {"Date": workout.date, "Sets": 0, "Reps": 0, "Volume (kg·reps)": 0.0})
        row["Sets"] += len(workout.sets)
        row["Reps"] += sum(part.reps for part in workout.sets)
        row["Volume (kg·reps)"] += sum(part.reps * part.weight_kg for part in workout.sets if part.weight_kg is not None)
    rows = [daily[day] for day in sorted(daily)]
    st.subheader("Workout trends")
    st.markdown("**Sets by day**")
    _chart(rows, "Sets", "bar", "Sets", "Number of recorded sets on each workout day")
    st.markdown("**Recorded volume by day**")
    _chart(rows, "Volume (kg·reps)", "bar", "kg·reps", "Recorded external-weight volume on each workout day")

    st.subheader("Exercise progress")
    st.caption("Filter recorded exercises for the selected time period. Each line represents one exercise.")
    equipment_by_exercise = {item.exercise: item.equipment for item in sorted(workouts, key=lambda item: (item.date, item.id))}
    exercises = sorted(equipment_by_exercise, key=lambda item: _exercise_order(item, equipment_by_exercise[item]))
    group_key, part_key, exercise_key = "tracker-progress-group", "tracker-progress-part", "tracker-progress-exercise"
    groups = sorted({item.group for item in exercises}, key=str.casefold)
    if st.session_state.get(group_key) not in groups:
        st.session_state[group_key] = groups[0]
        _reset_progress_filters(part_key, exercise_key)
    with st.container(horizontal=True, vertical_alignment="bottom"):
        group = st.selectbox(
            "Muscle group", groups, format_func=display_name,
            key=group_key, on_change=_reset_progress_filters, args=(part_key, exercise_key),
        )
        group_exercises = [item for item in exercises if item.group == group]
        parts = sorted({item.section for item in group_exercises}, key=str.casefold)
        if st.session_state.get(part_key) not in [None, *parts]:
            _reset_progress_filters(part_key, exercise_key)
        part = st.selectbox(
            "Muscle part", [None, *parts], format_func=lambda value: display_name(value) if value else "All parts",
            key=part_key, on_change=_reset_progress_filters, args=(exercise_key,),
        )
        matching = [item for item in group_exercises if part is None or item.section == part]
        exercise_names = {item: display_name(Path(item.filename).stem) for item in matching}
        name_counts = Counter(exercise_names.values())
        if st.session_state.get(exercise_key) not in [None, *matching]:
            _reset_progress_filters(exercise_key)
        selected = st.selectbox(
            "Exercise", [None, *matching],
            format_func=lambda value: (
                f"{exercise_names[value]} · {display_name(value.section)}"
                if value and name_counts[exercise_names[value]] > 1
                else exercise_names[value] if value else "All exercises"
            ),
            key=exercise_key,
        )
    matching = [selected] if selected is not None else matching
    columns = {exercise: f"exercise_{index}" for index, exercise in enumerate(matching)}
    rep_days: dict[str, dict] = {}
    weight_days: dict[str, dict] = {}
    weighted_exercises: set[Exercise] = set()
    for workout in workouts:
        if workout.exercise not in columns:
            continue
        column = columns[workout.exercise]
        row = rep_days.setdefault(workout.date, {"Date": workout.date})
        row[column] = row.get(column, 0) + sum(part.reps for part in workout.sets)
        weights = [part.weight_kg for part in workout.sets if part.weight_kg is not None]
        if weights:
            weight_row = weight_days.setdefault(workout.date, {"Date": workout.date})
            weight_row[column] = max(weights + ([weight_row[column]] if column in weight_row else []))
            weighted_exercises.add(workout.exercise)
    st.markdown("**Reps by day**")
    _progress_chart(rep_days, [(columns[item], exercise_label(item)) for item in matching],
                    "Reps", "Daily recorded reps by exercise for the selected filters", "tracker-progress-reps")
    if weighted_exercises:
        st.markdown("**Heaviest recorded set by day**")
        _progress_chart(weight_days, [(columns[item], exercise_label(item)) for item in matching if item in weighted_exercises],
                        "kg", "Heaviest recorded external weight by exercise for the selected filters", "tracker-progress-weight")
    else:
        st.caption("No external weights recorded for these exercises.")


def _calendar_month_changed() -> None:
    st.session_state.tracker_calendar_selected = None


def _close_workout_day() -> None:
    st.session_state.tracker_calendar_open = False
    st.session_state.tracker_calendar_selected = None
    st.session_state.tracker_calendar_heatmap_version += 1
    st.session_state.tracker_weight_edit_date = None
    _edit_calendar_workout(None)


def _change_calendar_month(month: date) -> None:
    st.session_state.tracker_calendar_year = month.year
    st.session_state.tracker_calendar_month_number = month.month
    _calendar_month_changed()


def _select_calendar_day(chart_key: str, dates: list[date]) -> None:
    selection = st.session_state[chart_key].selection.selected
    indices = [index for series in selection for index in series["data_indices"]]
    if indices and 0 <= indices[-1] < len(dates):
        selected = dates[indices[-1]]
        st.session_state.tracker_calendar_selected = selected
        st.session_state.tracker_calendar_year = selected.year
        st.session_state.tracker_calendar_month_number = selected.month
        st.session_state.tracker_calendar_open = True
        st.session_state.tracker_workout_edit = None


def _edit_calendar_workout(workout_id: str | None) -> None:
    st.session_state.tracker_workout_edit = workout_id
    st.session_state.tracker_workout_confirm_delete = False


def _workout_history(tracker: Tracker) -> None:
    by_day: dict[date, list[Workout]] = {}
    for workout in tracker.workouts:
        by_day.setdefault(date.fromisoformat(workout.date), []).append(workout)
    today = india_date()
    this_month = today.replace(day=1)
    st.session_state.setdefault("tracker_calendar_year", this_month.year)
    st.session_state.setdefault("tracker_calendar_month_number", this_month.month)
    st.session_state.setdefault("tracker_calendar_selected", None)
    view = st.segmented_control(
        "Calendar view", ("Month", "Year"), default="Month", required=True, label_visibility="collapsed",
        key="tracker_calendar_view", persist_state="session",
    )
    if view == "Month":
        year_col, month_col = st.columns(2, wrap=False)
        year = year_col.selectbox(
            "Year", range(9999, 1899, -1), key="tracker_calendar_year", on_change=_calendar_month_changed,
            persist_state="session",
        )
        month_number = month_col.selectbox(
            "Month", range(1, 13), format_func=lambda value: month_name[value],
            key="tracker_calendar_month_number", on_change=_calendar_month_changed, persist_state="session",
        )
    else:
        year = st.selectbox(
            "Year", range(9999, 1899, -1), key="tracker_calendar_year", on_change=_calendar_month_changed,
            persist_state="session",
        )
        month_number = st.session_state.tracker_calendar_month_number
    month = date(year, month_number, 1)
    with st.container(horizontal=True):
        if view == "Month":
            previous_month = (month - timedelta(days=1)).replace(day=1) if month > date(1900, 1, 1) else month
            next_month = (month.replace(day=28) + timedelta(days=4)).replace(day=1) if month < date(9999, 12, 1) else month
            st.button("Previous month", key="tracker-calendar-previous", disabled=month == date(1900, 1, 1),
                      on_click=_change_calendar_month, args=(previous_month,))
            st.button("Next month", key="tracker-calendar-next", disabled=month == date(9999, 12, 1),
                      on_click=_change_calendar_month, args=(next_month,))
        else:
            st.button("Previous year", key="tracker-calendar-previous-year", disabled=year == 1900,
                      on_click=_change_calendar_month, args=(date(max(1900, year - 1), month_number, 1),))
            st.button("Next year", key="tracker-calendar-next-year", disabled=year == 9999,
                      on_click=_change_calendar_month, args=(date(min(9999, year + 1), month_number, 1),))

    activity = {}
    for day, entries in by_day.items():
        if day.year == year and (view == "Year" or day.month == month_number):
            sets = [part for workout in entries for part in workout.sets]
            activity[day] = (
                len(sets),
                sum(part.reps for part in sets),
                sum(part.reps * part.weight_kg for part in sets if part.weight_kg is not None),
            )
    levels = {}
    for selected_month in {day.month for day in activity}:
        monthly = {day: values for day, values in activity.items() if day.month == selected_month}
        maxima = tuple(max(values[index] for values in monthly.values()) for index in range(3))
        scores = {day: sum(value / maximum for value, maximum in zip(values, maxima) if maximum)
                  for day, values in monthly.items()}
        distinct_scores = sorted(set(scores.values()))
        levels.update({
            day: 1 + (3 * distinct_scores.index(score) // (len(distinct_scores) - 1) if len(distinct_scores) > 1 else 3)
            for day, score in scores.items()
        })
    weekdays = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
    if view == "Year":
        period_start = date(year, 1, 1)
        dates = [period_start + timedelta(days=index) for index in range((date(year, 12, 31) - period_start).days + 1)]
    else:
        period_start = month
        weeks = Calendar(firstweekday=0).monthdayscalendar(year, month_number)
        dates = [month.replace(day=day) for week in weeks for day in week if day]
    week_count = ((dates[-1] - period_start).days + period_start.weekday()) // 7 + 1
    weights = {date.fromisoformat(item.date): item.weight_kg for item in tracker.measurements}
    if view == "Month":
        st.caption("A grey ring marks a recorded body weight.")
    rows = [
        {"Weekday": weekdays[day.weekday()], "Week": str(((day - period_start).days + period_start.weekday()) // 7),
         "Intensity": levels.get(day, 0),
         "Sets": activity.get(day, (0, 0, 0))[0], "Reps": activity.get(day, (0, 0, 0))[1],
         "Volume": activity.get(day, (0, 0, 0))[2],
         "Body weight": f"{weights[day]:g} kg" if day in weights else "Not recorded",
         "Day": str(day.day), "Day label": (
             f"{{today_weight|{day.day}}}" if view == "Month" and day == today and day in weights else
             f"{{today|{day.day}}}" if view == "Month" and day == today else
             f"{{weight|{day.day}}}" if view == "Month" and day in weights else str(day.day)
         ),
         "Date": day.isoformat()}
        for day in dates
    ]
    st.session_state.setdefault("tracker_calendar_heatmap_version", 0)
    period = str(year) if view == "Year" else month.isoformat()
    chart_key = f"tracker-calendar-heatmap-{period}-{st.session_state.tracker_calendar_heatmap_version}"
    week_axis = {"type": "category", "data": [str(index) for index in range(week_count)], "axisTick": {"show": False}}
    weekday_axis = {"type": "category", "data": list(weekdays), "axisTick": {"show": False}}
    if view == "Year":
        x_axis = [{**week_axis, "show": False}, {
            "type": "category", "data": [month_name[index][:3] for index in range(1, 13)],
            "position": "top", "axisTick": {"show": False}, "axisLine": {"show": False},
            "axisLabel": {"interval": 0},
        }]
        y_axis = {**weekday_axis, "inverse": True, "axisLine": {"show": False}, "axisLabel": {"interval": 0}}
        encode = {"x": "Week", "y": "Weekday", "value": "Intensity"}
    else:
        x_axis = {**weekday_axis, "position": "top"}
        y_axis = {**week_axis, "inverse": True, "show": False}
        encode = {"x": "Weekday", "y": "Week", "value": "Intensity"}
    st.echarts_chart(
        {
            "dataset": {"source": pd.DataFrame(rows)},
            "tooltip": {"appendTo": "body", "formatter": "{@Date}<br/>Sets: {@Sets}<br/>Reps: {@Reps}<br/>Recorded volume: {@Volume} kg·reps<br/>Body weight: {@Body weight}"},
            "grid": {"left": 0 if view == "Year" else 2, "right": 2, "top": 30, "bottom": 2,
                     "containLabel": view == "Year"},
            "xAxis": x_axis,
            "yAxis": y_axis,
            "visualMap": {
                "show": False, "type": "piecewise", "dimension": 2, "seriesIndex": 0,
                "pieces": [
                    {"value": 0, "color": "#e2e8f0"},
                    {"value": 1, "color": "#d9f2df"},
                    {"value": 2, "color": "#a8dfb7"},
                    {"value": 3, "color": "#70c78d"},
                    {"value": 4, "color": "#2d9858"},
                ],
            },
            "series": [{
                "type": "heatmap", "selectedMode": "single",
                "encode": {**encode, "itemName": "Date"},
                "label": {
                    "show": view == "Month", "formatter": "{@Day label}", "color": "#102317",
                    "rich": {"today": {"color": "#ffffff", "backgroundColor": "#4056a1",
                                       "width": 24, "height": 24, "borderRadius": 12, "align": "center"},
                             "weight": {"width": 24, "height": 24, "borderRadius": 14, "align": "center",
                                        "borderColor": "#64748b", "borderWidth": 1},
                             "today_weight": {"color": "#ffffff", "backgroundColor": "#4056a1",
                                              "width": 24, "height": 24, "borderRadius": 14, "align": "center",
                                              "borderColor": "#64748b", "borderWidth": 1}},
                },
                "itemStyle": {"borderColor": "#f5f7fb", "borderWidth": 2 if view == "Year" else 4,
                              "borderRadius": 3 if view == "Year" else 9},
                "select": {"itemStyle": {"borderColor": "#172033", "borderWidth": 3}},
            }],
        },
        key=chart_key, width="stretch", height=175 if view == "Year" else 300,
        on_select=partial(_select_calendar_day, chart_key, dates),
        alt=f"Daily workout activity in {year if view == 'Year' else month.strftime('%B %Y')}; darker green means more recorded activity within each month" + ("; grey rings mark recorded body weight" if view == "Month" else "") + ("; today is circled in blue" if view == "Month" and today in dates else ""),
    )


def analytics_screen(root: Path) -> None:
    try:
        tracker = load_tracker(root)
    except (ValueError, OSError) as exc:
        st.error(f"Could not load analytics: {exc}")
        if st.button("Back"):
            st.session_state.page = "library"
            st.rerun()
        return
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.title("Analytics")
        if st.button("Back"):
            st.session_state.page = "library"
            st.rerun()
    _dashboard(tracker)


def _refresh(root: Path, message: str) -> None:
    st.session_state.tracker_revision = load_tracker(root).revision
    st.session_state.notice = message
    st.rerun()


@st.dialog("Are you sure?")
def _confirm_measurement_delete(root: Path, day: str, revision: str) -> None:
    st.write(f"Delete the body-weight measurement for {day}?")
    with st.container(horizontal=True, horizontal_alignment="distribute", wrap=False):
        if st.button("Yes", type="primary"):
            try:
                delete_measurement(root, revision, day)
            except (ValueError, OSError) as exc:
                st.error(f"Could not delete measurement: {exc}")
            else:
                st.session_state.pop(f"calendar-weight-{day}", None)
                st.session_state.tracker_weight_edit_date = None
                _refresh(root, "Measurement deleted.")
        if st.button("Cancel"):
            st.rerun()


def _profile_editor(root: Path, tracker: Tracker, revision: str) -> None:
    latest = _latest_measurement(tracker)
    st.metric("Current body weight", f"{latest.weight_kg:g} kg" if latest else "Not recorded")
    if latest:
        st.caption(f"Recorded on {latest.date}")
    with st.form("tracker_height"):
        height = tracker.height_inches
        name = st.text_input("Name", value=tracker.name, max_chars=80)
        gender = st.text_input("Gender (optional)", value=tracker.details.gender, max_chars=60)
        age = st.number_input("Age (optional)", min_value=0, max_value=130, value=tracker.details.age, step=1)
        blood_groups = ("", *BLOOD_GROUPS)
        blood_group = st.selectbox("Blood group (optional)", blood_groups,
                                   index=blood_groups.index(tracker.details.blood_group),
                                   format_func=lambda value: value or "Not specified")
        feet_col, inches_col = st.columns(2)
        feet = feet_col.number_input("Height (feet)", min_value=1, max_value=8, value=height // 12 if height else None, step=1)
        inches = inches_col.number_input("Height (inches)", min_value=0, max_value=11, value=height % 12 if height else 0, step=1)
        height_saved = st.form_submit_button("Save profile")
    if height_saved:
        try:
            if feet is None and inches:
                raise ValueError("Enter the feet part of your height.")
            save_profile(root, revision, feet * 12 + inches if feet is not None else None, name,
                         ProfileDetails(gender.strip(), age, blood_group))
        except (ValueError, OSError) as exc:
            st.error(f"Could not save profile: {exc}")
        else:
            _refresh(root, "Profile saved.")


@st.dialog("Reset all user data?")
def _confirm_user_reset(root: Path, plans_root: Path, revision: str, plan_revisions: tuple[tuple[str, str], ...]) -> None:
    st.warning("This permanently removes your personal information, body weights, workouts, and all plans. "
               "The exercise library stays unchanged. This cannot be undone.")
    with st.container(horizontal=True, horizontal_alignment="distribute", wrap=False):
        if st.button("Reset all data", type="primary"):
            try:
                reset_user_data(root, plans_root, revision, plan_revisions)
            except (ValueError, OSError) as exc:
                st.error(f"Could not reset user data: {exc}")
            else:
                st.session_state.clear()
                st.session_state.page = "library"
                st.session_state.notice = "User data reset."
                st.rerun()
        if st.button("Cancel"):
            st.rerun()


def profile_screen(root: Path, plans_root: Path) -> None:
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.title("Personal information")
        if st.button("Back"):
            st.session_state.page = "library"
            st.rerun()
    try:
        tracker = load_tracker(root)
    except (ValueError, OSError) as exc:
        st.error(f"Could not open profile: {exc}")
        return
    if st.session_state.get("tracker_revision") is None:
        st.session_state.tracker_revision = tracker.revision
    if st.session_state.tracker_revision != tracker.revision:
        st.warning("The tracker changed elsewhere. Reload before saving to avoid overwriting newer data.")
        if st.button("Reload tracker"):
            _refresh(root, "Tracker reloaded.")
        return
    _profile_editor(root, tracker, st.session_state.tracker_revision)
    if st.button("Reset user data", key="reset-user-data"):
        try:
            plan_revisions = tuple((plan.plan_id, plan.revision) for plan in list_plans(plans_root))
        except (ValueError, OSError) as exc:
            st.error(f"Could not open reset confirmation: {exc}")
        else:
            _confirm_user_reset(root, plans_root, tracker.revision, plan_revisions)


def _workout_day_screen(
    root: Path, plans_root: Path, gif_root: Path, tracker: Tracker,
    available: dict[Exercise, str], day: date, revision: str,
) -> None:
    st.button("Back to calendar", icon=":material/arrow_back:", on_click=_close_workout_day)
    st.title("Workout details")
    st.subheader(day.strftime("%A, %B %d, %Y"))
    measurement = next((item for item in tracker.measurements if item.date == day.isoformat()), None)
    if measurement:
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.text(f"Body weight: {measurement.weight_kg:g} kg")
            with st.container(horizontal=True, gap="xsmall"):
                if st.button("", icon=":material/edit:", help="Edit body weight", key=f"calendar-weight-edit-{day.isoformat()}"):
                    st.session_state.tracker_weight_edit_date = day.isoformat()
                if st.button("", icon=":material/delete:", help="Delete body weight", key=f"calendar-weight-delete-{day.isoformat()}"):
                    _confirm_measurement_delete(root, day.isoformat(), revision)
    editing_weight = st.session_state.get("tracker_weight_edit_date") == day.isoformat()
    body_weight = None
    if measurement is None or editing_weight:
        body_weight = st.number_input(
            "Body weight (kg) (optional)", min_value=0.0, max_value=10000.0,
            value=measurement.weight_kg if measurement else None, step=0.1,
            key=f"calendar-weight-{day.isoformat()}",
        )
        with st.container(horizontal=True):
            if st.button("Save weight" if measurement else "Record Weight"):
                try:
                    save_measurement(root, revision, day.isoformat(), body_weight)
                except (ValueError, OSError) as exc:
                    st.error(f"Could not save body weight: {exc}")
                else:
                    st.session_state.tracker_weight_edit_date = None
                    _refresh(root, "Body weight saved.")
            if editing_weight and st.button("Cancel weight edit"):
                st.session_state.tracker_weight_edit_date = None
                st.rerun()
    workouts = sorted(
        (item for item in tracker.workouts if item.date == day.isoformat()),
        key=lambda item: (*_exercise_order(item.exercise, item.equipment), item.id),
    )
    if not workouts:
        st.info("No workouts recorded on this date. Add an exercise below.")
    choice = st.session_state.get("tracker_workout_edit")
    if workouts:
        if choice is None:
            total_sets = sum(len(workout.sets) for workout in workouts)
            total_reps = sum(part.reps for workout in workouts for part in workout.sets)
            st.caption(f"{len(workouts)} exercises · {total_sets} sets · {total_reps} reps")
            with st.container(gap="xsmall"):
                for group, group_workouts in groupby(workouts, key=lambda item: item.exercise.group):
                    entries = list(group_workouts)
                    count_label = "exercise" if len(entries) == 1 else "exercises"
                    with st.expander(f"{display_name(group)} · {len(entries)} {count_label}"):
                        with st.container(gap="xsmall"):
                            for section, section_workouts in groupby(entries, key=lambda item: item.exercise.section):
                                st.text(display_name(section))
                                for workout in section_workouts:
                                    details = " · ".join(
                                        f"Set {index}: {part.reps} reps" + (f" × {part.weight_kg:g} kg" if part.weight_kg is not None else "")
                                        for index, part in enumerate(workout.sets, 1)
                                    )
                                    name = display_name(Path(workout.exercise.filename).stem)
                                    with st.container(gap=None):
                                        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
                                            st.text(name)
                                            st.button("", icon=":material/edit:", key=f"history-edit-{workout.id}",
                                                      help=f"Edit {name}", on_click=_edit_calendar_workout, args=(workout.id,))
                                        st.caption(f"{display_name(workout.equipment)} · {details}")
            st.button("Add exercise", icon=":material/add:", on_click=_edit_calendar_workout, args=("new",))
            return
        st.button("Back to workout", icon=":material/arrow_back:", on_click=_edit_calendar_workout, args=(None,))
    else:
        choice = "new"
    existing = next((item for item in workouts if item.id == choice), None)
    if choice != "new" and existing is None:
        st.error("This workout entry is no longer available. Reload the tracker.")
        return
    categories = dict(available)
    if existing:
        categories[existing.exercise] = existing.equipment
    choices = sorted(categories, key=lambda item: _exercise_order(item, categories[item]))
    if not choices:
        st.info("Add an available exercise to one of your plans before logging a workout.")
        return

    st.markdown("**Edit exercise**" if existing else "**Add exercise**")
    suffix = f"{day.isoformat()}-{choice}"
    group_key = f"tracker-group-{suffix}"
    groups = sorted({item.group for item in choices}, key=str.casefold)
    if st.session_state.get(group_key) not in groups:
        st.session_state.pop(group_key, None)
    group = st.selectbox(
        "Muscle group", groups, format_func=display_name,
        index=groups.index(existing.exercise.group) if existing else 0,
        key=group_key,
    )
    parts = sorted({item.section for item in choices if item.group == group}, key=str.casefold)
    part_key = f"tracker-part-{suffix}-{group}"
    if st.session_state.get(part_key) not in parts:
        st.session_state.pop(part_key, None)
    part = st.selectbox(
        "Muscle part", parts, format_func=display_name,
        index=parts.index(existing.exercise.section) if existing and existing.exercise.group == group else 0,
        key=part_key,
    )
    matching = [item for item in choices if item.group == group and item.section == part]
    exercise_key = f"tracker-exercise-{suffix}-{group}-{part}"
    if st.session_state.get(exercise_key) not in matching:
        st.session_state.pop(exercise_key, None)
    exercise = st.selectbox(
        "Exercise", matching, index=matching.index(existing.exercise) if existing and existing.exercise in matching else 0,
        format_func=lambda value: display_name(Path(value.filename).stem), key=exercise_key,
    )
    equipment = existing.equipment if existing and existing.exercise == exercise else available[exercise]
    required = equipment in WEIGHTED_EQUIPMENT
    st.caption(f"{display_name(equipment)} · External weight in kg is {'required' if required else 'optional'} for each set.")
    count = st.number_input(
        "Number of sets", min_value=1, max_value=20,
        value=len(existing.sets) if existing else 3, step=1, key=f"tracker-count-{day.isoformat()}-{choice}",
    )
    with st.form(f"tracker_workout_{day.isoformat()}_{choice}"):
        sets = []
        for index in range(count):
            previous = existing.sets[index] if existing and index < len(existing.sets) else None
            reps_col, weight_col = st.columns(2)
            reps = reps_col.number_input(f"Set {index + 1} reps", min_value=1, max_value=1000,
                                         value=previous.reps if previous else 8, step=1)
            weight = weight_col.number_input(f"Set {index + 1} external weight (kg)", min_value=0.0, max_value=10000.0,
                                            value=previous.weight_kg if previous else None, step=0.5)
            sets.append(WorkoutSet(reps, weight))
        saved = st.form_submit_button("Save workout", type="primary")
    if saved:
        try:
            if body_weight is not None and body_weight <= 0:
                raise ValueError("Body weight must be greater than zero.")
            new_revision = save_workout(root, plans_root, gif_root, revision, existing.id if existing else None,
                                        day.isoformat(), exercise, tuple(sets))
        except (ValueError, OSError) as exc:
            st.error(f"Could not save workout: {exc}")
            st.caption("If the tracker changed, go back to the calendar and reload it.")
        else:
            _edit_calendar_workout(None)
            if body_weight is not None and (measurement is None or body_weight != measurement.weight_kg):
                try:
                    save_measurement(root, new_revision, day.isoformat(), body_weight)
                except (ValueError, OSError) as exc:
                    st.error(f"Workout saved, but body weight could not be saved: {exc}")
                    return
            st.session_state.tracker_weight_edit_date = None
            _refresh(root, "Workout saved.")
    if existing:
        if st.button("Delete entry", icon=":material/delete:"):
            st.session_state.tracker_workout_confirm_delete = True
        if st.session_state.get("tracker_workout_confirm_delete", False):
            st.warning("Permanently delete this workout entry?")
            if st.button("Delete workout", type="primary"):
                try:
                    delete_workout(root, revision, existing.id)
                except (ValueError, OSError) as exc:
                    st.error(f"Could not delete workout: {exc}")
                    st.caption("If the tracker changed, go back to the calendar and reload it.")
                else:
                    _edit_calendar_workout(None)
                    _refresh(root, "Workout deleted.")
            if st.button("Cancel deletion"):
                st.session_state.tracker_workout_confirm_delete = False
                st.rerun()


def record_workout_screen(root: Path, plans_root: Path, gif_root: Path) -> None:
    try:
        tracker = load_tracker(root)
        plans = list_plans(plans_root)
        available = plan_exercises(plans_root, gif_root)
    except (ValueError, OSError) as exc:
        st.error(f"Could not open tracker: {exc}")
        if st.button("Back"):
            st.session_state.page = "library"
            st.rerun()
        return
    if st.session_state.get("tracker_revision") is None:
        st.session_state.tracker_revision = tracker.revision
    revision = st.session_state.tracker_revision
    if revision != tracker.revision:
        st.warning("The tracker changed elsewhere. Reload before saving to avoid overwriting newer data.")
        if st.button("Reload tracker"):
            _refresh(root, "Tracker reloaded.")
        return

    if st.session_state.get("tracker_calendar_open") and st.session_state.get("tracker_calendar_selected") is not None:
        _workout_day_screen(root, plans_root, gif_root, tracker, available, st.session_state.tracker_calendar_selected, revision)
        return

    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.title("Workout Calendar")
        if st.button("Back"):
            st.session_state.page = "library"
            st.rerun()
    unavailable = len({exercise for plan in plans for exercise in plan.exercises} - set(available))
    if unavailable:
        st.warning(f"{unavailable} planned exercises are unavailable and cannot be added until restored.")
    _workout_history(tracker)
