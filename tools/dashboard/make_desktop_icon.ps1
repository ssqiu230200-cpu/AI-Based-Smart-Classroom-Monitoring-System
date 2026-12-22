# Makes (or re-makes) the "Smart Classroom" icon on the Desktop.
# The icon starts scripts\open_dashboard.bat: it starts the server, waits until the AI model is loaded and then opens
# http://127.0.0.1:5000 (this laptop only, works without Wi-Fi). The model set comes from config.py
# (LIVE_MODEL_SET), so the icon never needs to change when the model changes.
# Run:  powershell -ExecutionPolicy Bypass -File tools\dashboard\make_desktop_icon.ps1

$project = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)      # tools\dashboard -> the project folder
$desktop = [Environment]::GetFolderPath('Desktop')          # on this laptop: OneDrive\Desktop
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut((Join-Path $desktop 'Smart Classroom.lnk'))
$link.TargetPath = Join-Path $project 'scripts\open_dashboard.bat'
$link.WorkingDirectory = $project
$link.WindowStyle = 7                                        # 7 = start minimized (only the server window stays)
$link.IconLocation = "$env:SystemRoot\System32\imageres.dll,1023"
$link.Description = 'Open the Smart Classroom dashboard (offline, 127.0.0.1)'
$link.Save()
Write-Output "Icon made: $(Join-Path $desktop 'Smart Classroom.lnk')"
