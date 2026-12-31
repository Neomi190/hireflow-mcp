@echo off
rem Opens the HireFlow page in the browser. Keep this file in the hireflow folder.
title HireFlow
echo Opening HireFlow, please wait a few seconds...
rem Close an older HireFlow page server, so the newest version always opens.
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Get-Process -Id $_.OwningProcess } | Where-Object ProcessName -like 'python*' | Stop-Process -Force"
"%~dp0backend\.venv\Scripts\python.exe" -m backend.web.browser
if errorlevel 1 pause
