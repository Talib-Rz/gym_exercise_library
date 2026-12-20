# Gym exercise library

Install the requirements and run the app:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Exercises are read from
`gifs\<muscle_group>\<muscle_part>\<equipment>\<exercise>.gif`.
Use lowercase names separated by underscores. Folder and file names become the
labels in the app. Place a GIF in multiple muscle-part folders if it belongs
in multiple sections; changes appear on the next app rerun. Each muscle part
has six equipment folders: `bodyweight`, `dumbbell`, `barbell`, `cable`,
`machine`, and `other` (including bands). Exercises appear together with
colored equipment tags, ordered by equipment as listed above and alphabetically
within each equipment type. GIFs directly in a muscle-part folder remain visible
with an **Other** tag. Exercise filenames
must be unique within a muscle part, even across equipment folders.
Swipe or scroll sideways through the exercises for each muscle part.

## My Plans

Choose **My Plans** to create, view, rename, edit or delete multiple named
plans, such as a Monday plan or a chest and triceps plan. Select exercises
across muscle groups; on a phone, tap a card to select or deselect it.
Deleting a plan does not delete recorded workouts.

## Workout calendar and analytics

Choose **Workout Calendar** to view workout history by month or in a
GitHub-style yearly grid.
Select a year and month to navigate and add, edit or delete entries.
The current date is circled in blue in the monthly view; a grey ring marks
dates with recorded body weight.
Calendar colors compare workout days within each month in both views.
The activity score combines total sets, reps and recorded
external-weight volume (reps × kg), each scaled by that month's maximum.
Distinct scores are ranked into four green shades; identical scores share a
shade and days without workouts are grey. Bodyweight sets count toward sets
and reps even when no weight is recorded. Colors are relative, may change as
entries are added, and do not measure effort.
Select a date on the heatmap to open its workout
details page. Record or update body weight for that date, even on a day
without a workout. Select a date to view, edit or delete its weight.
Expand a muscle-group card to view or edit
its exercises, or add an exercise on that date. Choose
the muscle group, muscle part and exercise from your plans when recording an
entry. Entries are saved to the selected calendar date. Use **Personal Info**
on the home page to manage your name, gender, age, height and blood group.
Current body weight is shown from the latest measurement through today; it is
updated through the calendar, not the profile form. Age is entered manually.
**Reset user data** on that page permanently clears the profile, body weights,
workouts and all plans after confirmation, while keeping the exercise library.
Back up any data you want to keep first. Resetting local files does not remove
copies from Git history, backups, or other deployments.

Log an available exercise from any of your plans for any date from 1900 onward.
Body weight is optional and saves with the workout when entered; it can also
be saved independently for the selected date.
Each workout records its sets separately, with reps and external weight in kg.
Weight is required for dumbbell, barbell, cable and machine exercises and
optional for bodyweight and other exercises. Multiple entries per day are
allowed. Existing entries and dated body weights can be edited or deleted.
Removing an exercise from every plan does not delete its workout history;
existing entries can still be edited, but new ones require it in a plan.

Choose **Analytics** to view progress. Recent periods exclude future dates;
all-time results include them. Height is entered in feet and inches;
body weight is recorded by date in kg.
BMI uses the current height and latest body weight through today (excluding
future measurements) and is a screening estimate, not a diagnosis. For adults,
the color and category use the unrounded BMI: underweight below 18.5, healthy
weight from 18.5 to below 25, overweight from 25 to below 30, and obesity at
30 or above. Adult categories are assumed if age is not set and are not shown
for users under 20. Analytics update from saved data, with all-time and recent
periods, workout days, sets, reps, recorded volume, body weight and exercise
trends. Recorded volume is the sum of reps multiplied by explicitly entered
external weight; it does not estimate bodyweight resistance.
Exercise-progress charts can be filtered by muscle group, muscle part and
exercise, based on the workouts recorded in the selected time period. The
first available muscle group is selected by default. Selecting all exercises
displays a separate line for each exercise in that group.
The calendar always shows all saved history independently of the analytics
time-period filter.

This version is for one user and has no login or editing password. **Anyone
with access to the app can view and change all data.** Use it only on a trusted
local machine; do not expose it to a network or the public internet.

All plans are stored in `user_plans\plans.json`. Profile details and dated
body weights are stored in `user_data\user_info.json`; workout entries are
stored in `user_data\user_workout.json`. Files are created on first save and
are currently tracked by Git in this repository. Do not push personal data;
resetting the app does not remove it from Git history. Plans contain exercise references, not GIF copies.
Workout entries include an ID, date, exercise identity, equipment snapshot
and ordered reps/weight sets.
Editing replaces saved data without a separate edit-history log.
Older `user_data\plans` and `user_data\workouts.json` files are not
automatically migrated. Back them up and migrate them before using this
version; the app stops rather than silently ignoring them.
Deleting an exercise through admin leaves saved plans and workouts unchanged.
Plans containing it show an unavailable-exercise warning; remove the missing
exercise when editing the plan, or restore it to the same muscle part.
Moving a GIF between equipment folders within the same muscle part preserves
saved plan references. Moving it to another muscle part or deleting it manually
can leave unavailable references.
Use one Streamlit server process for this local file-backed app; it does not
coordinate writes across multiple server processes or machines.

## Admin

Double-click the footer text on the home page to open the date-code prompt.
You can also focus the footer and press Enter or Space twice. Enter the current date in India as
`DDMMYYYY`. Access expires at the next midnight in India. Admin mode hides user
plans, workouts, analytics and personal information. The admin view can
add a named GIF to an existing equipment folder or move an exercise to `recycle_bin`,
preserving its original filename. Re-adding an existing filename is rejected.
Choose an existing equipment folder when uploading.
**The date code is predictable and is not security.** Use this app only on a
trusted local machine; the default server configuration binds to `127.0.0.1`.
Do not expose it to a network or the public internet. Files are stored on the
machine running Streamlit; hosting platforms with ephemeral filesystems may
discard uploads and recycle-bin contents.
