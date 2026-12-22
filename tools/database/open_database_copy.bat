@echo off
rem ============================================================
rem SMART CLASSROOM - open the NEWEST photo-free copy of the database
rem in DB Browser for SQLite, READ ONLY (-R). The real database
rem (smart_classroom.db) is never opened here.
rem Copies are made by:  python tools\database\backup_database.py
rem (names like smart_classroom_2026-11-06_1344.db, in ..\SmartClassroomProject_backups)
rem ============================================================
cd /d "%~dp0..\.."
for %%I in ("%~dp0..\..\..\SmartClassroomProject_backups") do set "FOLDER=%%~fI"
set "NEWEST="
for /f "delims=" %%f in ('dir /b /o-d "%FOLDER%\smart_classroom_20*.db" 2^>nul') do if not defined NEWEST set "NEWEST=%%f"
if not defined NEWEST (
  echo No copy yet - making a photo-free copy first...
  venv\Scripts\python.exe tools\database\backup_database.py
  for /f "delims=" %%f in ('dir /b /o-d "%FOLDER%\smart_classroom_20*.db" 2^>nul') do if not defined NEWEST set "NEWEST=%%f"
)
if not defined NEWEST (
  echo Could not make a copy. Run: python tools\database\backup_database.py
  pause
  exit /b 1
)
start "" "C:\Program Files\DB Browser for SQLite\DB Browser for SQLite.exe" -R "%FOLDER%\%NEWEST%"
