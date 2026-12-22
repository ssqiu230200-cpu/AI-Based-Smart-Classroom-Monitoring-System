@echo off
rem ============================================================
rem SMART CLASSROOM - look at the database (one click, READ ONLY)
rem  1. makes a fresh photo-free copy of smart_classroom.db
rem     (tools\database\backup_database.py - the real database is only read)
rem  2. opens the newest copy in DB Browser for SQLite read-only (-R)
rem VS Code: Terminal -> Run Task... -> "Open database"
rem ============================================================
cd /d "%~dp0.."
echo Making a photo-free copy of the database...
venv\Scripts\python.exe tools\database\backup_database.py
if errorlevel 1 (
  echo The copy could not be made - read the message above.
  pause
  exit /b 1
)
call tools\database\open_database_copy.bat
