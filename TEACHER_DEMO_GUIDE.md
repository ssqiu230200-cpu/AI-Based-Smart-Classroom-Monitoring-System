# Presentation day guide

Step-by-step for the FYP presentation with the portable edition (USB). You sign in as **Teacher** on your laptop.
Your supervisor signs in as **Administrator / Head of Department** on their own laptop over the local network. Both
of you use the existing accounts and passwords; no new accounts are needed.

## 1. The day before

1. Copy the whole `SmartClassroomProject_Portable` folder from the USB to your laptop's **Desktop** (faster and
   safer than running from the USB). Keep the USB as a backup.
2. Double-click **`CHECK_SYSTEM.bat`**. Every line should say **OK**:
   - 64-bit Windows, CPU with AVX, RAM, free space, read speed, Visual C++ runtime.
   - Python, libraries, models, a real CNN test, the YuNet face detector, the webcam, the port and the
     presentation database.
   - If the Visual C++ runtime is missing, answer **Y**. It installs Microsoft's runtime from the folder.
3. Plug in the webcam and run `CHECK_SYSTEM.bat` again. The camera line must say **OK**.
4. Start once with **`START_SMART_CLASSROOM.bat`**, sign in as Teacher, start a short lesson, stop it, and open the
   report. Then, as Head of Department, open **System health → Delete demo data** to clear the practice lesson.
5. Charge the laptop and your phone. Bring the USB and the webcam.

## 2. Connecting the hotspot (recommended network)

A phone hotspot is your own small network. It does not depend on the university Wi-Fi, which often blocks
laptops from reaching each other.

1. On your phone, turn on **Personal Hotspot** (iPhone) or **Mobile hotspot** (Android). Note its name and password.
2. Connect **your laptop** to the hotspot.
3. Ask your supervisor to connect **their laptop** (or phone) to the same hotspot.
4. Mobile data is not needed: everything stays between the two laptops. You can turn mobile data off.

## 3. Starting LAN mode

1. Double-click **`START_PRESENTATION_LAN.bat`**. Keep the black window open the whole time.
2. The first time, Windows may ask **"Allow Python on networks?"**. Tick **Private networks**, untick Public
   networks, then press **Allow access**. If you pressed Cancel by mistake, close the window, open
   *Windows Security → Firewall → Allow an app*, allow **python.exe** from `_portable\python` on **Private**, and
   start again.
3. After 30–90 seconds the browser opens on your laptop. The black window shows a big address like
   `http://172.20.10.2:5000` and a **QR code**.
4. Sign in as **Teacher**. When the browser offers **Save password**, accept it: next time it fills in by itself
   (the address is `http://localhost:5000`, the same as on your development laptop). Tick **Remember me on this
   computer** to stay signed in for 12 hours on this browser; **Log out** ends it. If port 5000 was busy, the black
   window says so and the saved password may not fill in on the other port.

Only this launcher opens the dashboard to the local network. `START_SMART_CLASSROOM.bat` stays "this computer only".
Internet addresses are always refused.

## 4. What the supervisor does

1. Scan the QR code in your black window with the phone or laptop camera, or type the address into the browser.
2. Sign in as **Administrator / Head of Department** (existing account).
3. The Department weekly report opens. Press the gold button **Watch Live Class**. The Live Monitor opens in
   "Watch Live Class" mode: "No live class right now" until you start a lesson.
4. Your lesson appears by itself as soon as you start it (you do not need to press Share).
5. The supervisor sees the **same camera picture** as your screen, with boxes and emotion labels, and the face count,
   engagement, seven-emotion mix, alerts, timeline and lesson details, refreshed every second. It works the same on an
   iPhone in Safari.
6. Their page has **no Start / Stop and no capture buttons** and never uses their own camera. The server refuses it too.
   You get the notice **"Head of Department is viewing"**. **Stop sharing** on your Live Monitor closes their view.

## 5. What to click, in order (suggested demonstration)

1. **Live Monitor** → choose the class → **Start session**. Your screen shows **"Head of Department is viewing"**
   while the supervisor has the class open.
2. Show the live camera view: boxes, anonymous IDs (S01…), and the note "processed in memory, no images stored".
3. Show the KPI cards and charts. Explain High / Medium / Low and the participation rule.
4. Look sad or turn away for about a minute to show the **low engagement alert** (threshold and trigger time are
   in Settings & Help). The supervisor's view shows the same alert at the same time.
5. Change the **activity** (Lecture → Group work): it appears in the supervisor's view.
6. **Stop session** → the lesson report opens. On the supervisor's laptop the view says "This lesson has ended"
   with a link to the same report. The Records and weekly pages include the lesson.
7. **AI Model** page: the 7-face Model Playground with the real CNN, the five summary cards and the tabs.
8. **Alerts** and **Settings & Help** pages; the privacy switches that cannot be turned off.
9. Optional: **OPEN_IN_VSCODE.bat** to show the code (`CODE_TOUR.md` lists the files in order). The Run button
   ("Run Smart Classroom") uses the bundled Python.

What the system does **not** have: "marked moments" or teacher notes. Do not promise them. The supervisor sees
lesson start / end, alerts, activity changes, the timeline, the report and the weekly summaries.

## 6. If something fails

| Problem | What to do |
|---|---|
| **No camera picture** | Close other camera apps (Teams, Zoom, Camera), unplug and re-plug the webcam, then Settings & Help → Camera → choose the camera → Test camera. Still nothing: present the **AI Model** page (real CNN on test faces). Or close everything and start `_portable\launcher\START_SIMULATION.bat` (clearly marked simulated data; say so). |
| **Supervisor cannot open the address** | Both laptops on the **same hotspot**? Same address as in the black window (it changes when the network changes, so start again after changing network)? Firewall: allow Python on Private networks (step 3.2). Last resort: present everything on your laptop only. |
| **Port 5000 busy** | Nothing to do. The launcher takes the next free port and shows the right address. |
| **Very slow start** | Run from the Desktop copy, not from the USB. Close other programs. |
| **The page says "already running"** | The dashboard is open in another black window. Use that one, or close it and start again. |
| **Hotspot drops** | Reconnect both laptops, then close the black window and start `START_PRESENTATION_LAN.bat` again, because the address may have changed. Lesson numbers already saved stay saved. |
| **Wrong numbers after practice** | Head of Department → System health → **Delete demo data** (asks for confirmation; accounts and settings stay). |

## 7. After the presentation

Close the black window. The presentation database stays on the USB and holds numbers only, no images.
To clear the demo lessons: Head of Department → System health → **Delete demo data**.
