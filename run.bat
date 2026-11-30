@echo off
chcp 65001 >nul
title VN100 Linear Quant Server
cd /d "%~dp0"

echo ========================================================
echo   VN100 Linear Quant ^& Grouped Quartile Analyzer
echo ========================================================
echo.
echo Dang khoi dong he thong va mo trinh duyet...
echo Dia chi: http://127.0.0.1:8085
echo.
echo (Luu y: Giu cua so nay mo trong suot qua trinh su dung)
echo ========================================================
echo.

:: Tu dong mo trinh duyet sau 2 giay
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8085"

:: Chay server bang py (hoac fallback sang duong dan python goc)
where py >nul 2>nul
if %errorlevel% equ 0 (
    py server.py
) else (
    "C:\Users\ADMIN\AppData\Local\Programs\Python\Python313\python.exe" server.py
)

pause
