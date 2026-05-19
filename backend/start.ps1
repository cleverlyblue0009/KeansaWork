# Start the COA Platform backend server
Set-Location $PSScriptRoot
Write-Host "Starting COA Platform backend on http://localhost:8000 ..."
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
