# Gym exercise library

Install the requirements and run the app:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Exercises are read from `gifs\<muscle_group>\<muscle_part>\<exercise>.gif`.
Use lowercase names separated by underscores. Folder and file names become the
labels in the app. Place a GIF in multiple muscle-part folders if it belongs
in multiple sections; changes appear on the next app rerun.

## User plans

Choose **Create plan**, select exercises across muscle groups, and save
with a name, unique user ID, and password. Each user has one plan. Select
**View plans** to view anyone's exercises; open a plan and
choose **Edit this plan** to change it with its password. Passwords are stored
as salted hashes, not plaintext. There is no password recovery.
On a phone, tap an exercise card to select or deselect it.

Plans are stored as JSON in `user_plans\<user_id>\plan.json`, containing
exercise folder and filename references, not GIF copies. Deleting an exercise
through admin removes that specific group/section/file from all saved plans.
Manually moving or deleting GIFs can leave unavailable references.
Use one Streamlit server process for this local file-backed app; it does not
coordinate writes across multiple server processes or machines.

## Admin

Double-click the footer text on the home page to open the date-code prompt.
You can also focus the footer and press Enter or Space twice. Enter the current date in India as
`DDMMYYYY`. Access expires at the next midnight in India. The admin view can
add a named GIF to an existing section or move an exercise to `recycle_bin`,
preserving its original filename. Re-adding an existing filename is rejected.
In **View plans**, an admin can permanently delete a user's plan after
confirmation; plan deletions do not go to the recycle bin.

**The date code is predictable and is not security.** Use this app only on a
trusted local machine; the default server configuration binds to `127.0.0.1`.
Do not expose it to a network or the public internet. Files are stored on the
machine running Streamlit; hosting platforms with ephemeral filesystems may
discard uploads and recycle-bin contents.
