from __future__ import annotations

import base64
import hmac
import html
from pathlib import Path

import streamlit as st

from admin_storage import add_exercise, india_date
from catalog import collect_gifs, display_name
from plan_storage import Exercise, authenticate, create_plan, delete_plan, list_plans, load_plan, recycle_and_update_plans, update_plan


ROOT = Path(__file__).resolve().parent
GIF_ROOT = ROOT / "gifs"
RECYCLE_ROOT = ROOT / "recycle_bin"
PLANS_ROOT = ROOT / "user_plans"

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


def fixed_gif_html(path: Path, title: str) -> str:
    return (
        f'<div class="gif-card">'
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
        justify-content: center;
        text-align: center;
        font-size: 0.88rem;
        font-weight: 700;
        color: #172033;
        line-height: 1.15;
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
st.session_state.setdefault("editing_user", None)
st.session_state.setdefault("plan_revision", None)
st.session_state.setdefault("view_user", None)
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
        name = st.text_input("Exercise name")
        upload = st.file_uploader("Exercise GIF", type=["gif"])
        submitted = st.form_submit_button("Add exercise")
    if submitted:
        require_admin()
        if upload is None:
            st.error("Choose a GIF file.")
        else:
            try:
                add_exercise(GIF_ROOT, group, section, name, upload.getvalue())
            except (ValueError, OSError) as exc:
                st.error(f"Could not add exercise: {exc}")
            else:
                gif_data_uri.clear()
                st.session_state.notice = "Exercise added."
                st.rerun()
    if st.button("Cancel"):
        st.rerun()


@st.dialog("Move exercise to recycle bin?")
def delete_exercise_dialog(group: str, section: str, path: Path) -> None:
    require_admin()
    st.write(f"Move **{display_name(path.stem)}** to the recycle bin and remove it from all user plans?")
    confirm, cancel = st.columns(2)
    if confirm.button("Move to recycle bin", type="primary"):
        require_admin()
        try:
            recycle_and_update_plans(
                GIF_ROOT, RECYCLE_ROOT, PLANS_ROOT, Exercise(group, section, path.name)
            )
        except (ValueError, OSError) as exc:
            st.error(f"Could not move exercise: {exc}")
        else:
            gif_data_uri.clear()
            st.session_state.notice = "Exercise moved to the recycle bin and removed from user plans."
            st.rerun()
    if cancel.button("Cancel"):
        st.rerun()


@st.dialog("Permanently delete plan?")
def delete_plan_dialog(user_id: str, name: str, revision: str) -> None:
    require_admin()
    st.text(f"Delete {name}'s plan (user ID: {user_id}) permanently? This cannot be undone.")
    confirm, cancel = st.columns(2)
    if confirm.button("Delete permanently", type="primary"):
        require_admin()
        try:
            delete_plan(PLANS_ROOT, user_id, revision)
        except (ValueError, OSError) as exc:
            st.error(f"Could not delete plan: {exc}")
        else:
            st.session_state.notice = "User plan permanently deleted."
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
            st.rerun()
        st.error("Incorrect password.")
    if st.button("Cancel"):
        st.rerun()


def start_plan(user_id: str | None = None, exercises: set[Exercise] | None = None, revision: str | None = None) -> None:
    st.session_state.building_plan = True
    st.session_state.plan_selection = exercises if exercises is not None else set()
    st.session_state.editing_user = user_id
    st.session_state.plan_revision = revision
    st.session_state.selected_group = None
    st.session_state.page = "library"


def discard_plan() -> None:
    st.session_state.building_plan = False
    st.session_state.plan_selection = set()
    st.session_state.editing_user = None
    st.session_state.plan_revision = None
    st.session_state.selected_group = None
    st.session_state.page = "library"


def plan_controls() -> None:
    count = exercise_count(len(st.session_state.plan_selection))
    st.info(f"Building your plan: {count} selected. Choose exercises across muscle groups.")
    with st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("Discard plan"):
            discard_plan()
            st.rerun()
        if st.button("Save plan", type="primary"):
            if not st.session_state.plan_selection:
                st.error("Select at least one exercise.")
            elif st.session_state.editing_user:
                try:
                    update_plan(
                        PLANS_ROOT, GIF_ROOT, st.session_state.editing_user,
                        st.session_state.plan_revision, st.session_state.plan_selection,
                    )
                except (ValueError, OSError) as exc:
                    st.error(f"Could not save plan: {exc}")
                else:
                    discard_plan()
                    st.session_state.notice = "Your plan was saved."
                    st.rerun()
            else:
                st.session_state.page = "create_account"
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
        + ("Choose muscle groups and select exercises for your plan" if st.session_state.building_plan
           else "Admin mode · choose a muscle group to manage exercises" if admin_active()
           else "Choose a muscle group to explore every exercise")
        + "</div>",
        unsafe_allow_html=True,
    )

    if st.session_state.building_plan:
        plan_controls()
    else:
        with st.container(horizontal=True, horizontal_alignment="center"):
            if not admin_active() and st.button("Create plan", type="primary", icon=":material/add:"):
                start_plan()
                st.rerun()
            if st.button("View plans", icon=":material/groups:"):
                st.session_state.page = "plans"
                st.rerun()

    groups = list(catalog)
    for row_start in range(0, len(groups), 4):
        with st.container(key=f"grid-row-groups-{row_start}"):
            columns = st.columns(4)
            for column, group in zip(columns, groups[row_start:row_start + 4]):
                label = display_name(group)
                preview = next(
                    (path for paths in catalog[group].values() for path in paths),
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
    if result.open_admin and not admin_active():
        admin_login_dialog()


def detail_screen(group: str) -> None:
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.title(display_name(group))
        if st.button("Back"):
            st.session_state.selected_group = None
            st.rerun()

    if st.session_state.building_plan:
        plan_controls()

    sections = catalog[group]
    if not any(sections.values()) and not admin_active():
        st.info("No GIFs are available for this muscle group.")
        return

    for section, paths in sections.items():
        if not paths and not admin_active():
            continue
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.markdown(
                f'<h2 class="section-title">{html.escape(display_name(section))}</h2>',
                unsafe_allow_html=True,
            )
            if admin_active() and not st.session_state.building_plan and st.button("+ Add new", key=f"add-{group}-{section}"):
                add_exercise_dialog(group, section)
        for row_start in range(0, len(paths), 4):
            with st.container(key=f"grid-row-exercise-{group}-{section}-{row_start}"):
                columns = st.columns(4)
                for column, path in zip(columns, paths[row_start:row_start + 4]):
                    with column:
                        if st.session_state.building_plan:
                            with st.container(key=f"plan-exercise-{group}-{section}-{path.stem}"):
                                st.markdown(
                                    fixed_gif_html(path, display_name(path.stem)),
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
                                    fixed_gif_html(path, display_name(path.stem)),
                                    unsafe_allow_html=True,
                                )
                                if st.button(
                                    ":material/delete:",
                                    key=f"delete-{group}-{section}-{path.stem}",
                                    help=f"Delete {display_name(path.stem)}",
                                ):
                                    delete_exercise_dialog(group, section, path)
                        else:
                            st.markdown(
                                fixed_gif_html(path, display_name(path.stem)),
                                unsafe_allow_html=True,
                            )


def create_account_screen() -> None:
    st.title("Save your plan")
    count = exercise_count(len(st.session_state.plan_selection))
    st.caption(f"{count} selected. Choose a user ID and password to edit your plan later.")
    with st.form("create_plan"):
        name = st.text_input("Your name", max_chars=80)
        user_id = st.text_input("User ID", max_chars=32, help="Lowercase letters, numbers, and underscores.")
        password = st.text_input("Password", type="password", max_chars=128)
        confirmation = st.text_input("Confirm password", type="password", max_chars=128)
        submitted = st.form_submit_button("Create plan")
    if submitted:
        if password != confirmation:
            st.error("Passwords do not match.")
        else:
            try:
                create_plan(PLANS_ROOT, GIF_ROOT, user_id.strip(), name, password, st.session_state.plan_selection)
            except (ValueError, OSError) as exc:
                st.error(f"Could not create plan: {exc}")
            else:
                discard_plan()
                st.session_state.notice = "Your plan was created. Remember your user ID and password to edit it."
                st.rerun()
    if st.button("Back to selection"):
        st.session_state.page = "library"
        st.rerun()


def plans_screen() -> None:
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.title("All user plans")
        if st.button("← Home"):
            st.session_state.page = "library"
            st.rerun()
    try:
        plans = list_plans(PLANS_ROOT)
    except (ValueError, OSError) as exc:
        st.error(f"Could not load user plans: {exc}")
        return
    if not plans:
        st.info("No user plans yet.")
    for plan in plans:
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", border=True):
            count = exercise_count(len(plan.exercises))
            st.text(f"{plan.name} · {plan.user_id} · {count}")
            if st.button("View plan", key=f"view-plan-{plan.user_id}"):
                st.session_state.view_user = plan.user_id
                st.session_state.page = "view_plan"
                st.rerun()
            if admin_active() and st.button("Delete plan", key=f"delete-plan-{plan.user_id}"):
                delete_plan_dialog(plan.user_id, plan.name, plan.revision)


def plan_view_screen() -> None:
    try:
        plan = load_plan(PLANS_ROOT, st.session_state.view_user)
    except (ValueError, OSError) as exc:
        st.error(f"Could not load plan: {exc}")
        if st.button("← All user plans"):
            st.session_state.page = "plans"
            st.rerun()
        return
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.title(f"{plan.name}'s plan")
        if st.button("← All user plans"):
            st.session_state.page = "plans"
            st.rerun()
    st.caption(f"User ID: {plan.user_id}")
    if st.button("Edit this plan"):
        st.session_state.page = "edit_login"
        st.rerun()
    if not plan.exercises:
        st.info("This plan has no exercises.")
    remaining = set(plan.exercises)
    for group, sections in catalog.items():
        group_items = [item for item in remaining if item.group == group]
        if not group_items:
            continue
        st.header(display_name(group))
        for section, paths in sections.items():
            matches = [path for path in paths if Exercise(group, section, path.name) in remaining]
            if not matches:
                continue
            st.subheader(display_name(section))
            for row_start in range(0, len(matches), 4):
                with st.container(key=f"grid-row-plan-{group}-{section}-{row_start}"):
                    for column, path in zip(st.columns(4), matches[row_start:row_start + 4]):
                        with column:
                            st.markdown(fixed_gif_html(path, display_name(path.stem)), unsafe_allow_html=True)
                        remaining.remove(Exercise(group, section, path.name))
    if remaining:
        st.warning(f"{len(remaining)} saved exercises are unavailable in the GIF library.")


def edit_login_screen() -> None:
    st.title("Edit your plan")
    st.caption(f"User ID: {st.session_state.view_user}")
    with st.form("edit_plan_login", clear_on_submit=True):
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Continue")
    if submitted:
        try:
            plan = authenticate(PLANS_ROOT, st.session_state.view_user, password)
        except (ValueError, OSError) as exc:
            st.error(f"Could not open plan: {exc}")
        else:
            start_plan(plan.user_id, set(plan.exercises), plan.revision)
            st.rerun()
    if st.button("Cancel"):
        st.session_state.page = "view_plan"
        st.rerun()


if notice := st.session_state.pop("notice", None):
    st.success(notice)

if st.session_state.admin_requested and not admin_active():
    st.session_state.admin_requested = False
    st.session_state.admin_day = None
    st.session_state.selected_group = None
    st.warning("Admin access expired. Sign in again to manage exercises.")

if st.session_state.page == "create_account":
    create_account_screen()
elif st.session_state.page == "plans":
    plans_screen()
elif st.session_state.page == "view_plan":
    plan_view_screen()
elif st.session_state.page == "edit_login":
    edit_login_screen()
elif st.session_state.selected_group in catalog:
    detail_screen(st.session_state.selected_group)
else:
    st.session_state.selected_group = None
    home_screen()
