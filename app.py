from __future__ import annotations

import base64
import hmac
import html
from pathlib import Path

import streamlit as st

from admin_storage import add_exercise, india_date, recycle_exercise
from catalog import collect_gifs, display_name, equipment_rank
from plan_storage import Exercise, create_plan, delete_plan, list_plans, load_plan, update_plan
from workout_ui import analytics_screen, profile_screen, record_workout_screen


ROOT = Path(__file__).resolve().parent
GIF_ROOT = ROOT / "gifs"
RECYCLE_ROOT = ROOT / "recycle_bin"
PLANS_ROOT = ROOT / "user_plans"
DATA_ROOT = ROOT / "user_data"

footer = st.components.v2.component(
    "admin_footer",
    html='<div><button type="button" aria-label="Built with a lot of love. Double-click or double-press Enter or Space for admin access">Built with a lot of love 💖 ~Talib</button></div>',
    css="""
        div { text-align: center; margin-top: 2rem; }
        button {
            min-height: 44px;
            padding: 0 8px;
            border: 0;
            background: transparent;
            color: #64748b;
            font: inherit;
            font-size: 0.875rem;
            touch-action: manipulation;
        }
    """,
    js="""
        export default function({ parentElement, data, setTriggerValue }) {
            const button = parentElement.querySelector("button");
            let lastKeyPress = 0;
            button.ondblclick = () => {
                if (!data.adminActive) setTriggerValue("open_admin", true);
            };
            button.onkeydown = (event) => {
                if ((event.key === "Enter" || event.key === " ") && !event.repeat) {
                    event.preventDefault();
                    const now = Date.now();
                    if (!data.adminActive && now - lastKeyPress < 500) {
                        setTriggerValue("open_admin", true);
                        lastKeyPress = 0;
                    } else {
                        lastKeyPress = now;
                    }
                }
            };
        }
    """,
)


@st.cache_data
def gif_data_uri(path: str) -> str:
    data = Path(path).read_bytes()
    return "data:image/gif;base64," + base64.b64encode(data).decode("ascii")


def gif_frame_html(path: Path, title: str) -> str:
    uri = gif_data_uri(str(path))
    safe_title = html.escape(title)
    return (
        f'<div class="gif-frame">'
        f'<img class="gif-image" src="{uri}" alt="{safe_title}">'
        f"</div>"
    )


def exercise_sort_key(item: tuple[Path, str]) -> tuple[int, str]:
    path, category = item
    return equipment_rank(category), path.name.casefold()


def fixed_gif_html(path: Path, title: str, category: str) -> str:
    if category not in {"dumbbell", "barbell", "cable", "machine", "bodyweight"}:
        category = "other"
    return (
        f'<div class="gif-card">'
        f'<span class="equipment-tag equipment-{category}">{display_name(category)}</span>'
        f'<div class="exercise-title">{html.escape(title)}</div>'
        f'{gif_frame_html(path, title)}'
        f"</div>"
    )


def exercise_count(count: int) -> str:
    return f"{count} {'exercise' if count == 1 else 'exercises'}"


st.set_page_config(
    page_title="Gym Bro Exercise Library",
    page_icon="💪",
    layout="wide",
    initial_sidebar_state="collapsed",
)

if (DATA_ROOT / "plans").exists() or (DATA_ROOT / "workouts.json").exists():
    st.error(
        "Data from the previous storage layout is still present. Back it up and migrate it before using this version; "
        "no existing data has been changed."
    )
    st.stop()

st.markdown(
    """
    <style>
    .stApp {
        background: #f5f7fb;
    }
    .block-container {
        max-width: 1180px;
        padding-top: 2rem;
        padding-bottom: 3rem;
    }
    .stApp h1 {
        font-size: clamp(1.7rem, 5vw, 2.25rem);
        overflow-wrap: anywhere;
    }
    .hero-eyebrow {
        text-align: center;
        color: #4056a1;
        font-size: 0.72rem;
        font-weight: 800;
        letter-spacing: 0.13em;
        margin-bottom: 0.5rem;
    }
    .hero-title {
        text-align: center;
        font-size: clamp(1.8rem, 5vw, 2.5rem);
        font-weight: 800;
        color: #172033;
        margin-bottom: 0.25rem;
        line-height: 1.15;
    }
    .hero-subtitle {
        text-align: center;
        color: #526179;
        margin: 0.5rem auto 1.5rem;
        max-width: 38rem;
    }
    .gif-card {
        box-sizing: border-box;
        width: min(242px, 100%);
        min-height: 270px;
        background: white;
        border: 1px solid #e1e7f0;
        border-radius: 14px;
        box-shadow: 0 4px 18px rgba(30, 45, 70, 0.06);
        padding: 10px;
        margin: 4px auto 18px auto;
        overflow: hidden;
    }
    .exercise-title {
        min-height: 42px;
        display: flex;
        align-items: center;
        justify-content: flex-start;
        text-align: left;
        font-size: 0.88rem;
        font-weight: 700;
        color: #172033;
        line-height: 1.15;
    }
    .equipment-tag {
        display: inline-block;
        border-radius: 999px;
        padding: 3px 8px;
        font-size: 0.7rem;
        font-weight: 700;
        line-height: 1.3;
    }
    .equipment-dumbbell { background: #dbeafe; color: #1e40af; }
    .equipment-barbell { background: #fee2e2; color: #991b1b; }
    .equipment-cable { background: #dcfce7; color: #166534; }
    .equipment-machine { background: #f3e8ff; color: #6b21a8; }
    .equipment-bodyweight { background: #ffedd5; color: #9a3412; }
    .equipment-other { background: #e2e8f0; color: #334155; }
    [class*="st-key-exercise-row-"],
    [class*="st-key-plan-row-"] {
        overflow-y: hidden;
    }
    .gif-frame {
        width: min(220px, 100%);
        aspect-ratio: 1;
        display: flex;
        align-items: center;
        justify-content: center;
        margin: 8px auto;
        background: white;
    }
    .gif-image {
        display: block;
        max-width: 100%;
        max-height: 100%;
        width: auto;
        height: auto;
        border-radius: 10px;
    }
    .muscle-card {
        background: white;
        border: 1px solid #e1e7f0;
        border-radius: 16px;
        padding: 10px;
        margin-bottom: 16px;
        min-height: 295px;
        box-shadow: 0 4px 18px rgba(30, 45, 70, 0.06);
        transition: border-color 160ms ease, box-shadow 160ms ease;
    }
    .muscle-card-title {
        text-align: center;
        font-size: 1.05rem;
        font-weight: 800;
        color: #172033;
        height: 42px;
        display: flex;
        align-items: center;
        justify-content: center;
    }
    .section-title {
        color: #172033;
        border-bottom: 1px solid #dfe5ef;
        padding-bottom: 8px;
        margin: 30px 0 18px 0;
    }
    div.stButton > button {
        border-radius: 10px;
        min-height: 44px;
        font-weight: 600;
    }
    [class*="st-key-muscle-card"] {
        position: relative;
    }
    [class*="st-key-muscle-card"] > [class*="st-key-open-"] {
        position: absolute;
        inset: 0;
        z-index: 5;
        width: 100%;
    }
    [class*="st-key-muscle-card"] .stButton {
        height: 100%;
    }
    [class*="st-key-muscle-card"] .stButton button {
        height: 100%;
        width: 100%;
        background: transparent;
        color: transparent;
        border: 0;
    }
    [class*="st-key-muscle-card"] .stButton button:hover,
    [class*="st-key-muscle-card"] .stButton button:active {
        background: transparent;
        color: transparent;
        border: 0;
        box-shadow: none;
    }
    [class*="st-key-muscle-card"] .stButton button:focus-visible {
        outline: 3px solid #4056a1;
        outline-offset: -3px;
    }
    [class*="st-key-muscle-card"]:hover .muscle-card {
        border-color: #9daedb;
        box-shadow: 0 8px 24px rgba(43, 62, 112, 0.14);
    }
    [class*="st-key-admin-exercise-"] {
        position: relative;
    }
    [class*="st-key-admin-exercise-"] .exercise-title {
        padding-right: 40px;
    }
    [class*="st-key-admin-exercise-"] > [class*="st-key-delete-"] {
        position: absolute;
        top: 10px;
        right: max(8px, calc((100% - 242px) / 2 + 8px));
        width: auto;
        z-index: 1;
    }
    [class*="st-key-admin-exercise-"] .stButton button {
        color: #b42318;
        background: white;
    }
    [class*="st-key-plan-exercise-"] {
        position: relative;
    }
    [class*="st-key-plan-exercise-"] .exercise-title {
        padding-right: 40px;
    }
    [class*="st-key-plan-exercise-"] > [class*="st-key-select-"] {
        position: absolute;
        top: 4px;
        bottom: 2px;
        left: 50%;
        transform: translateX(-50%);
        width: min(242px, 100%);
        z-index: 1;
    }
    [class*="st-key-plan-exercise-"] .stCheckbox {
        width: 100%;
        height: 100%;
    }
    [class*="st-key-plan-exercise-"] .stCheckbox label {
        box-sizing: border-box;
        display: flex;
        align-items: flex-start;
        justify-content: flex-end;
        width: 100%;
        height: 100%;
        padding: 14px;
        cursor: pointer;
    }
    [class*="st-key-plan-exercise-"] .stCheckbox label:has(input:focus-visible) {
        outline: 3px solid #4056a1;
        outline-offset: -3px;
        border-radius: 14px;
    }
    [class*="st-key-plan-exercise-"]:has(input:checked) .gif-card {
        border-color: #4056a1;
        box-shadow: 0 0 0 2px rgba(64, 86, 161, 0.2);
    }
    @media (max-width: 767px) {
        .block-container {
            padding: 1.25rem 1rem 2.5rem;
        }
        [class*="st-key-grid-row-"] [data-testid="stHorizontalBlock"] {
            gap: 0.75rem;
        }
        [class*="st-key-grid-row-"] [data-testid="stColumn"] {
            width: calc(50% - 0.375rem) !important;
            min-width: calc(50% - 0.375rem) !important;
            flex: 0 0 calc(50% - 0.375rem) !important;
        }
        .muscle-card {
            min-height: 0;
        }
        .gif-card {
            min-height: 0;
        }
        .section-title {
            margin: 20px 0 8px;
        }
    }
    @media (prefers-reduced-motion: reduce) {
        .muscle-card { transition: none; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.session_state.setdefault("selected_group", None)
st.session_state.setdefault("admin_requested", False)
st.session_state.setdefault("admin_day", None)
st.session_state.setdefault("page", "library")
st.session_state.setdefault("building_plan", False)
st.session_state.setdefault("plan_selection", set())
st.session_state.setdefault("editing_plan", None)
st.session_state.setdefault("plan_name", "")
st.session_state.setdefault("plan_revision", None)
st.session_state.setdefault("view_plan", None)
catalog = collect_gifs(GIF_ROOT)


def admin_active() -> bool:
    return st.session_state.admin_requested and st.session_state.admin_day == india_date()


def require_admin() -> None:
    if not admin_active():
        st.error("Admin access expired. Return to the home page to sign in again.")
        if st.button("Return to home"):
            st.rerun()
        st.stop()


@st.dialog("Add exercise")
def add_exercise_dialog(group: str, section: str) -> None:
    require_admin()
    st.caption(f"{display_name(group)} · {display_name(section)}")
    with st.form("add_exercise"):
        categories = sorted(catalog[group][section], key=equipment_rank)
        if not categories:
            categories = [""]
        category = st.selectbox(
            "Equipment category", categories,
            format_func=lambda value: display_name(value) if value else "Uncategorized",
        )
        name = st.text_input("Exercise name")
        upload = st.file_uploader("Exercise GIF", type=["gif"])
        submitted = st.form_submit_button("Add exercise")
    if submitted:
        require_admin()
        if upload is None:
            st.error("Choose a GIF file.")
        else:
            try:
                add_exercise(GIF_ROOT, group, section, name, upload.getvalue(), category)
            except (ValueError, OSError) as exc:
                st.error(f"Could not add exercise: {exc}")
            else:
                gif_data_uri.clear()
                st.session_state.notice = "Exercise added."
                st.rerun()
    if st.button("Cancel"):
        st.rerun()


@st.dialog("Move exercise to recycle bin?")
def delete_exercise_dialog(group: str, section: str, category: str, path: Path) -> None:
    require_admin()
    st.write(f"Move **{display_name(path.stem)}** to the recycle bin? Saved plans and workouts will not be changed.")
    confirm, cancel = st.columns(2)
    if confirm.button("Move to recycle bin", type="primary"):
        require_admin()
        try:
            recycle_exercise(GIF_ROOT, RECYCLE_ROOT, group, section, path.name, category)
        except (ValueError, OSError) as exc:
            st.error(f"Could not move exercise: {exc}")
        else:
            gif_data_uri.clear()
            st.session_state.notice = "Exercise moved to the recycle bin. Saved plans and workouts were not changed."
            st.rerun()
    if cancel.button("Cancel"):
        st.rerun()


@st.dialog("Permanently delete plan?")
def delete_plan_dialog(plan_id: str, name: str, revision: str) -> None:
    st.write(f"Delete **{name}**? Recorded workouts and measurements will be kept.")
    confirm, cancel = st.columns(2)
    if confirm.button("Delete permanently", type="primary"):
        try:
            delete_plan(PLANS_ROOT, plan_id, revision)
        except (ValueError, OSError) as exc:
            st.error(f"Could not delete plan: {exc}")
        else:
            st.session_state.notice = "Plan deleted. Workout history was kept."
            st.rerun()
    if cancel.button("Cancel"):
        st.rerun()


@st.dialog("Admin access")
def admin_login_dialog() -> None:
    st.caption("Local use only: the date code is not a secure password.")
    with st.form("admin_login", clear_on_submit=True):
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Enter admin")
    if submitted:
        today = india_date()
        if password.isascii() and hmac.compare_digest(password, today.strftime("%d%m%Y")):
            st.session_state.admin_requested = True
            st.session_state.admin_day = today
            st.session_state.selected_group = None
            st.session_state.page = "library"
            st.rerun()
        st.error("Incorrect password.")
    if st.button("Cancel"):
        st.rerun()


def start_plan(plan_id: str | None = None, name: str = "", exercises: set[Exercise] | None = None, revision: str | None = None) -> None:
    st.session_state.building_plan = True
    st.session_state.plan_selection = exercises if exercises is not None else set()
    st.session_state.editing_plan = plan_id
    st.session_state.plan_name = name
    st.session_state.plan_revision = revision
    st.session_state.selected_group = None
    st.session_state.page = "library"


def discard_plan() -> None:
    st.session_state.building_plan = False
    st.session_state.plan_selection = set()
    st.session_state.editing_plan = None
    st.session_state.plan_name = ""
    st.session_state.plan_revision = None
    st.session_state.selected_group = None
    st.session_state.page = "plans"


def plan_controls() -> None:
    count = exercise_count(len(st.session_state.plan_selection))
    st.info(f"Building your plan: {count} selected. Choose exercises across muscle groups.")
    available = {
        Exercise(group, section, path.name)
        for group, sections in catalog.items()
        for section, categories in sections.items()
        for paths in categories.values()
        for path in paths
    }
    unavailable = sorted(st.session_state.plan_selection - available)
    if unavailable:
        st.warning("These saved exercises are no longer in the library. Remove them before saving this plan.")
        for item in unavailable:
            if st.button(
                f"Remove {display_name(Path(item.filename).stem)} · {display_name(item.group)} / {display_name(item.section)}",
                key=f"remove-unavailable-{item.group}-{item.section}-{item.filename}",
            ):
                st.session_state.plan_selection.remove(item)
                st.rerun()
    with st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("Discard plan"):
            discard_plan()
            st.rerun()
        if st.button("Save plan", type="primary"):
            if not st.session_state.plan_selection:
                st.error("Select at least one exercise.")
            else:
                st.session_state.page = "save_plan"
                st.rerun()


def set_exercise_selection(exercise: Exercise, key: str) -> None:
    if st.session_state[key]:
        st.session_state.plan_selection.add(exercise)
    else:
        st.session_state.plan_selection.discard(exercise)


def home_screen() -> None:
    if admin_active():
        with st.container(horizontal_alignment="right"):
            if st.button("Exit admin"):
                st.session_state.admin_requested = False
                st.session_state.admin_day = None
                st.rerun()
    st.markdown(
        '<div class="hero-eyebrow">YOUR TRAINING LIBRARY</div>'
        '<div class="hero-title">Gym Exercise Library</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="hero-subtitle">'
        + ("Admin mode · choose a muscle group to manage exercises" if admin_active()
           else "Choose muscle groups and select exercises for your plan" if st.session_state.building_plan
           else "Choose a muscle group to explore every exercise")
        + "</div>",
        unsafe_allow_html=True,
    )

    if admin_active():
        pass
    elif st.session_state.building_plan:
        plan_controls()
    else:
        with st.container(horizontal=True, horizontal_alignment="center"):
            if st.button("My Plans", type="primary", icon=":material/list_alt:"):
                st.session_state.page = "plans"
                st.rerun()
            if st.button("Workout Calendar", icon=":material/edit_note:"):
                st.session_state.tracker_revision = None
                st.session_state.page = "record_workout"
                st.rerun()
            if st.button("Analytics", icon=":material/monitoring:"):
                st.session_state.page = "analytics"
                st.rerun()
            if st.button("Personal Info", icon=":material/account_circle:", key="profile-button"):
                st.session_state.tracker_revision = None
                st.session_state.page = "profile"
                st.rerun()

    groups = list(catalog)
    for row_start in range(0, len(groups), 4):
        with st.container(key=f"grid-row-groups-{row_start}"):
            columns = st.columns(4)
            for column, group in zip(columns, groups[row_start:row_start + 4]):
                label = display_name(group)
                preview = next(
                    (path for categories in catalog[group].values() for paths in categories.values() for path in paths),
                    None,
                )
                with column:
                    with st.container(key=f"muscle-card-{group}", border=False):
                        preview_html = gif_frame_html(preview, label) if preview else ""
                        st.markdown(
                            f'<div class="muscle-card">'
                            f'<div class="muscle-card-title">{html.escape(label)}</div>'
                            f'{preview_html}'
                            f'</div>',
                            unsafe_allow_html=True,
                        )
                        if st.button(f"Open {label}", key=f"open-{group}", width="stretch"):
                            st.session_state.selected_group = group
                            st.rerun()

    result = footer(
        key="admin-footer",
        data={"adminActive": admin_active()},
        on_open_admin_change=lambda: None,
    )
    if result.open_admin and not admin_active() and not st.session_state.building_plan:
        admin_login_dialog()


def detail_screen(group: str) -> None:
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.title(display_name(group))
        if st.button("Back"):
            st.session_state.selected_group = None
            st.rerun()

    if st.session_state.building_plan and not admin_active():
        plan_controls()

    sections = catalog[group]
    if not any(paths for categories in sections.values() for paths in categories.values()) and not admin_active():
        st.info("No GIFs are available for this muscle group.")
        return

    if any(sum(len(paths) for paths in categories.values()) > 1 for categories in sections.values()):
        st.caption("Swipe or scroll sideways to explore exercises.")

    for section, categories in sections.items():
        if not any(categories.values()) and not admin_active():
            continue
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.markdown(
                f'<h2 class="section-title">{html.escape(display_name(section))}</h2>',
                unsafe_allow_html=True,
            )
            if admin_active() and not st.session_state.building_plan and st.button("+ Add new", key=f"add-{group}-{section}"):
                add_exercise_dialog(group, section)
        exercises = sorted(
            ((path, category) for category, paths in categories.items() for path in paths),
            key=exercise_sort_key,
        )
        if exercises:
            with st.container(key=f"exercise-row-{group}-{section}", horizontal=True, wrap=False):
                for path, category in exercises:
                    with st.container(width=220):
                        if st.session_state.building_plan and not admin_active():
                            with st.container(key=f"plan-exercise-{group}-{section}-{path.stem}"):
                                st.markdown(
                                    fixed_gif_html(path, display_name(path.stem), category),
                                    unsafe_allow_html=True,
                                )
                                exercise = Exercise(group, section, path.name)
                                key = f"select-{group}-{section}-{path.stem}"
                                st.checkbox(
                                    f"Select {display_name(path.stem)}",
                                    value=exercise in st.session_state.plan_selection,
                                    key=key,
                                    label_visibility="collapsed",
                                    on_change=set_exercise_selection,
                                    args=(exercise, key),
                                )
                        elif admin_active():
                            with st.container(key=f"admin-exercise-{group}-{section}-{path.stem}"):
                                st.markdown(
                                    fixed_gif_html(path, display_name(path.stem), category),
                                    unsafe_allow_html=True,
                                )
                                if st.button(
                                    ":material/delete:",
                                    key=f"delete-{group}-{section}-{path.stem}",
                                    help=f"Delete {display_name(path.stem)}",
                                ):
                                    delete_exercise_dialog(group, section, category, path)
                        else:
                            st.markdown(
                                fixed_gif_html(path, display_name(path.stem), category),
                                unsafe_allow_html=True,
                            )


def save_plan_screen() -> None:
    st.title("Save your plan")
    count = exercise_count(len(st.session_state.plan_selection))
    st.caption(f"{count} selected. Give this plan a name, such as Monday or Chest and triceps.")
    with st.form("create_plan"):
        name = st.text_input("Plan name", value=st.session_state.plan_name, max_chars=80)
        submitted = st.form_submit_button("Save plan", type="primary")
    if submitted:
        try:
            if st.session_state.editing_plan:
                update_plan(
                    PLANS_ROOT, GIF_ROOT, st.session_state.editing_plan,
                    st.session_state.plan_revision, name, st.session_state.plan_selection,
                )
            else:
                create_plan(PLANS_ROOT, GIF_ROOT, name, st.session_state.plan_selection)
        except (ValueError, OSError) as exc:
            st.error(f"Could not save plan: {exc}")
        else:
            discard_plan()
            st.session_state.notice = "Plan saved."
            st.rerun()
    if st.button("Back to selection"):
        st.session_state.page = "library"
        st.rerun()


def plans_screen() -> None:
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.title("My Plans")
        if st.button("Back"):
            st.session_state.page = "library"
            st.rerun()
    if st.button("Create new plan", type="primary", icon=":material/add:"):
        start_plan()
        st.rerun()
    try:
        plans = list_plans(PLANS_ROOT)
    except (ValueError, OSError) as exc:
        st.error(f"Could not load plans: {exc}")
        return
    if not plans:
        st.info("No plans yet. Create one for a day or training combination.")
    for plan in plans:
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", border=True):
            with st.container(width="content", gap=None):
                st.text(plan.name)
                st.caption(exercise_count(len(plan.exercises)))
            with st.container(horizontal=True, width="content", vertical_alignment="center", gap="xsmall"):
                if st.button("View", icon=":material/visibility:", key=f"view-plan-{plan.plan_id}"):
                    st.session_state.view_plan = plan.plan_id
                    st.session_state.page = "view_plan"
                    st.rerun()
                if st.button("Edit", icon=":material/edit:", key=f"edit-plan-{plan.plan_id}"):
                    start_plan(plan.plan_id, plan.name, set(plan.exercises), plan.revision)
                    st.rerun()
                if st.button("Delete", icon=":material/delete:", key=f"delete-plan-{plan.plan_id}"):
                    delete_plan_dialog(plan.plan_id, plan.name, plan.revision)


def plan_view_screen() -> None:
    try:
        plan = load_plan(PLANS_ROOT, st.session_state.view_plan)
    except (ValueError, OSError) as exc:
        st.error(f"Could not load plan: {exc}")
        if st.button("Back"):
            st.session_state.page = "plans"
            st.rerun()
        return
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.title(plan.name)
        if st.button("Back"):
            st.session_state.page = "plans"
            st.rerun()
    if st.button("Edit this plan"):
        start_plan(plan.plan_id, plan.name, set(plan.exercises), plan.revision)
        st.rerun()
    if not plan.exercises:
        st.info("This plan has no exercises.")
    else:
        st.caption("Swipe or scroll sideways to explore exercises.")
    remaining = set(plan.exercises)
    for group, sections in catalog.items():
        group_items = [item for item in remaining if item.group == group]
        if not group_items:
            continue
        st.header(display_name(group))
        for section, categories in sections.items():
            matches = sorted(
                ((path, category)
                for category, paths in categories.items()
                for path in paths if Exercise(group, section, path.name) in remaining),
                key=exercise_sort_key,
            )
            if not matches:
                continue
            st.subheader(display_name(section))
            with st.container(key=f"plan-row-{group}-{section}", horizontal=True, wrap=False):
                for path, category in matches:
                    with st.container(width=220):
                        st.markdown(fixed_gif_html(path, display_name(path.stem), category), unsafe_allow_html=True)
                    remaining.remove(Exercise(group, section, path.name))
    if remaining:
        st.warning(f"{len(remaining)} saved exercises are unavailable in the GIF library.")


if notice := st.session_state.pop("notice", None):
    st.success(notice)

if st.session_state.admin_requested and not admin_active():
    st.session_state.admin_requested = False
    st.session_state.admin_day = None
    st.session_state.selected_group = None
    st.warning("Admin access expired. Sign in again to manage exercises.")

if admin_active():
    st.session_state.page = "library"
    if st.session_state.selected_group in catalog:
        detail_screen(st.session_state.selected_group)
    else:
        st.session_state.selected_group = None
        home_screen()
elif st.session_state.page == "save_plan":
    save_plan_screen()
elif st.session_state.page == "plans":
    plans_screen()
elif st.session_state.page == "view_plan":
    plan_view_screen()
elif st.session_state.page == "record_workout":
    record_workout_screen(DATA_ROOT, PLANS_ROOT, GIF_ROOT)
elif st.session_state.page == "profile":
    profile_screen(DATA_ROOT, PLANS_ROOT)
elif st.session_state.page == "analytics":
    analytics_screen(DATA_ROOT)
elif st.session_state.selected_group in catalog:
    detail_screen(st.session_state.selected_group)
else:
    st.session_state.selected_group = None
    home_screen()
