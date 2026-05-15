@echo off
chcp 65001 >nul 2>&1
cd /d "%~dp0"
powershell -WindowStyle Hidden -Command "cd 'D:\hermes-webui-windows'; Start-Process 'C:\Program Files\Python311\pythonw.exe' -ArgumentList 'bootstrap.py' -WindowStyle Hidden"
exit