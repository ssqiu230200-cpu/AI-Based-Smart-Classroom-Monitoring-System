# Changelog

All three editions (original project, portable edition, public repository) carry the same version number
(`VERSION`). Earlier versions are described in the git history and the tags.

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
