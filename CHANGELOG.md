# Changelog

All three editions (original project, portable edition, public repository) carry the same version number
(`VERSION`). Earlier versions are described in the git history and the tags.

## 1.4.4 (2026-12-22)

### Project organised for the presentation (no code rewritten)
- The 87 scripts of `tools/` are now in 8 topic folders: `camera/`, `speed/`, `models/`, `datasets/`, `evaluation/`,
  `dashboard/`, `database/`, `translations/` (+ `tools/README.md`). Only the paths pointing at them changed (tests,
  launchers, the sync script, the dashboard's safety copy before a database upgrade, comments).
- A short "what is where" `README.md` in `core/`, `web/`, `database/`, `templates/` (also `static/`),
  `translations/`, `tests/`. `core/`, `web/`, `models/`, `results/`, `dataset/` and the databases were NOT moved
  (imports, model files and evidence stay exactly as they were) - `FOLDER_MAP.md` explains why.
- `FOLDER_MAP.md`: before / after structure, every moved tool, the 14 parts of the presentation. `CODE_TOUR.md`
  chapter 10 points to the new tool paths.
- Records page on an iPad: the whole 12-column table fits (upright and sideways); where it still scrolls (phone) a
  hint says "Swipe the table sideways".
- Portable system check: a "teacher submission" mode (only with `_portable\TEACHER_SUBMISSION.txt`) for a copy
  without the trained CNN files and datasets. Without that file every check is as before.
- `tools/models/model_report.py` compiles again (a line broken since v1.3.0 by a "\n" in a comment).

## 1.4.3 (2026-12-22)

### Manage teachers and classes (laptop, iPad, phone)
- Edit and Delete beside every Teacher / Viewer. Edit: name, email, the teacher's classes - assign an existing class,
  create and assign a new one, change a class's code / name / room, remove an assignment (the class, its lessons and
  reports stay). Delete asks first; the account can no longer sign in and an open sign-in ends at once; old lessons
  and reports are kept; administrators cannot be deleted; not while that teacher's lesson runs.
- One class can have several teachers and one teacher several classes (database version 4: table `class_teachers`,
  filled once from the existing classes; `users.deleted_at`). A lesson is saved under the teacher who started it.
- A class code is never made twice (assign the existing class instead). New classes start with "Capture allowed" OFF.
- Every answer is shown on the page: also "Your sign-in has ended" (before: an empty box after 30 minutes without
  activity) and a lost Wi-Fi connection. A new teacher appears at once in the table and the Add class list.
- iPad / iPhone sign-in: a Kurdish or Arabic keyboard can type look-alike characters (٧ for 7, a full-width ＠, an
  Arabic full stop, invisible direction marks); Safari then said "Enter an email address" and nothing was sent. The
  page and the server now clean these characters in the same way; the email check itself stays on.
- The laptop's camera (Start / Stop / Pause / camera settings) is controlled only on the laptop for EVERY account,
  not only the Head of Department. Teachers on a LAN device open their dashboard, classes and reports.
- Every new account (made on the laptop or on the iPad; Teacher or Viewer) signs in on the iPad and iPhone; the first
  password field on an iPad no longer adds a capital letter. If Safari still refuses an email, the page names the character.
- Checked: `tests/test_manage_classes.py` and `tools/manage_teachers_e2e.py` (Chrome on the laptop + WebKit with
  iPad / iPhone screens over the LAN address - browser simulation, not a physical iPad).

## 1.4.2 (2026-12-22)

### Folder organisation for the presentation (no file moved)
- VS Code groups related files: a main file shows an arrow and its helper files are folded under it
  (`explorer.fileNesting` in `.vscode/settings.json`, the same in the portable edition). Examples: `core/engine.py`
  ⟶ camera reader, tracker, head pose; `core/ai_coach.py` ⟶ Coach, advisor, F9 answer, tips; `database/db.py` ⟶
  migrations and writer; `tools/build_translations.py` ⟶ the `add_*_texts.py` scripts. No import or path changed.
- `FOLDER_MAP.md`: new table of the 12 parts of the presentation (folder + main file of each).
- `CODE_TOUR.md` chapter 10: the same 12 parts with the exact file and line to open first
  (`tools/make_code_index.py`, checked by `tests/test_code_index.py`).
- New test `tests/test_vscode_groups.py`: every group names real files and no file is in two groups.

## 1.4.1 (2026-12-22)

### One Live Monitor, fewer pages
- The Head of Department's "Watch Live Class" and "Open My Camera" are now two MODES of the existing Live Monitor
  (same cards, same picture). Switching the mode only changes the view: it never starts or stops a lesson.
  Watch mode: a teacher's running lesson, view only, or "No live class right now". Open My Camera (laptop only): an
  own lesson; while a teacher's lesson runs it says so and cannot start. `/hod/live` now opens the Live Monitor.
- "Stop sharing" now also hides the lesson from the Head of Department's Live Monitor (no picture, no numbers).
- The teacher's "Head of Department is viewing" pop-up appears once per lesson.
- Checked with a simulated camera: camera lost and back, new lesson after Stop, viewers closed - the teacher's
  camera keeps running (`tools/two_devices_test.py`).

## 1.4.0 (2026-12-21)

### Head of Department: two clear functions
- "Watch Live Class" (menu, department page, Live Monitor): the active classes to choose from, then the teacher's
  live picture with boxes and labels, face count, engagement, seven-emotion mix, alerts, timeline and lesson details.
  "No live class right now" when there is none.
- "Open My Camera" (only on the laptop that runs the dashboard): teach an own lesson. It never interrupts a teacher's lesson.
- Eligible lessons (a real class, "Students were informed" confirmed) are available by themselves
  (`AUTO_SHARE_WITH_HEAD`). The teacher gets a notice when the Head of Department starts watching and can still
  press "Stop sharing".
- Fixed: the alert table of Live class always said "Resolved", also for an active alert.

### Phone (same Wi-Fi)
- A Head of Department on another device only watches, enforced on the server: no camera, no Start / Stop, no change of
  the camera in Settings, no pause of a teacher's capture.
- A slow phone skips pictures instead of falling behind (`WEB_BUFFER_BYTES`); up to 8 pictures per second (was 5).
- The teacher sees the QR code in Settings, Camera tab, while LAN mode is running.

### Camera speed
- The same YuNet file is run by ONNX Runtime (`models/yunet_fast.py`, `YUNET_BACKEND`): identical faces, boxes and
  points, faster detection. Measurements: `results/speed/v140_camera_speed.md`. No model file was changed.

### Capture
- Checked end to end for every class (`tools/capture_classes_test.py`). The Start window now says before Start which
  permission is missing: the class is switched off, or "Students were informed" is not confirmed yet.

### Finding code
- `CODE_TOUR.md`, chapter 10: every important button, algorithm, formula, table and role rule with its exact line
  (`tools/make_code_index.py`).

## 1.3.1 (2026-12-14)

### Fixes and speed
- AI Model page error (500): came from the dashboard still running the code from before the 1.3.0 folder move;
  fixed by the restart (every page, every role, checked in a real browser by a new test).
- `http://localhost` answered after about 2 s per new connection on Windows: the server also listens on `::1`.
- Camera speed measured without a camera (`tools/speed_no_camera.py`, simulated classroom): not slower than 1.2.0;
  viewers never run face detection or the emotion model. The video stream now wakes up for each new picture
  (picture to browser 26 -> 12 ms).

### Pages
- "Camera setup" removed from the menu for every role: the same check is the Camera tab of Setup
  (`/camera-setup` opens it).
- AI Model page: the lower part in plain words (4 summary cards from the Model Intelligence Service); full tables
  behind "Show details", closed by default. The top is unchanged.
- Head of Department "Live class" (admin menu): the running lesson with the same camera picture and numbers as the
  teacher's Live Monitor, every second; "No live class right now" otherwise. The Head of Department only watches a
  teacher's lesson; teaching works on the laptop only (other devices: camera and Start / Stop refused and logged).
- "Share with Head of Department" on the Live Monitor: QR code + LAN address (never localhost), or how to switch
  LAN mode on. QR code shown directly on System health; "localhost works only on this laptop" help line.
- LAN mode off now disconnects other devices at once.
- iPhone screens (375 / 390 / 430 px): Menu button, one column, tables scroll inside cards, 16 px fields, 44 px
  buttons, notch / home bar safe areas (`static/css/phone.css`; the desktop layout is unchanged).

### Folders
- `templates/`, `static/css/`, `static/js/` at the top; each page's files share one name; `models/` also holds the
  model loading code; new `database/` and `evaluation/` folders. Every move: `FOLDER_MAP.md`.

## 1.3.0 (2026-12-08)

### Folder structure (original project)
- Clear top-level folders: `models/` (the 14 model files, YuNet, Haar Cascade, `labels.json`), `training/`
  (training and evaluation scripts, reports, confusion matrices), `scripts/` (start / open .bat files),
  `archive/` (early prototypes), `data/` (the databases; the old database files move here by themselves at the
  next start, unchanged). Every old path and its new place: `FOLDER_MAP.md`.
- Inline CSS and JavaScript of the templates moved to `web/static/css` and `web/static/js` (pages look the same).
- A header comment in every Python, HTML, CSS and JavaScript file; `CODE_TOUR.md` walks through the code in the
  order of a demonstration.
- VS Code: clean Explorer and a "Run Smart Classroom" launch configuration.

### Portable edition
- Same layout as the original project. Only what the portable edition needs is in `_portable\` (Python runtime,
  portable VS Code, launchers, presentation database, Visual C++ installer).
- Root: `START_SMART_CLASSROOM.bat`, `START_PRESENTATION_LAN.bat`, `OPEN_IN_VSCODE.bat`, `CHECK_SYSTEM.bat`,
  `README_FIRST.txt`. The VS Code Run button uses the bundled Python.
- Includes all 14 models and the full training history; never the development database, keys or face images.

### Any laptop
- Only relative paths; no system Python or PATH needed.
- `CHECK_SYSTEM.bat` reports OK / WARNING / FAIL for 64-bit Windows, AVX, RAM, free disk, read speed (suggests the
  Desktop when the USB is slow), Visual C++ runtime (offers the included Microsoft installer), webcam and port.
- The launcher accepts `--port N` (try that port first).

### Presentation day
- `START_PRESENTATION_LAN.bat`: the only launcher that opens the dashboard to the local network; shows the address
  and a QR code, with hotspot and firewall steps (`TEACHER_DEMO_GUIDE.md`).
- Head of Department live view (`/hod/live`, button on the Department weekly report): running classes and a
  view-only class page (engagement, overall class mood, timeline, alerts, lesson timer). No camera, no Start /
  Stop, no capture; all numbers come from the server.
- The teacher's Live Monitor shows "Head of Department is viewing" while the class is open on the HoD side.
- The default-password banner is hidden in the portable edition (`SHOW_DEFAULT_PASSWORD_BANNER`).
- Portable presentation database: photo capture always off; "Delete demo data" for the administrator
  (System health, with confirmation; accounts and settings stay).

### Saved login
- The sign-in form works with the browser's password manager (real POST form, `autocomplete="username"` /
  `"current-password"`, nothing clears the fields), so Chrome and Edge can save and fill in the password.
- "Remember me on this computer" (unchecked by default): signed in for 12 hours on that browser, then sign in
  again. Not ticked: signed out after 30 minutes without activity, as before. Log out ends it. The Review page still
  asks for the password again.
- Both editions open `http://localhost:5000` (saved passwords belong to one exact address). The portable launcher
  uses port 5000 when it is free and says clearly when it has to use another port.
- The portable edition and the public repository hold no account password of the development laptop: the tests
  there use throwaway test passwords (`tests/__init__.py`).

### Unchanged
- The 14 model files (checksums verified) and the live ensemble results on the FER2013 test set (identical
  predictions for all 7,178 faces, v3 + v6b tuned and v3 + v6arch tuned).
- Design, theme, sidebar and the Teacher and Head of Department dashboards.
