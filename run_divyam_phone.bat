@echo off
title DIVYAM - Mobile / Wi-Fi Server (KNIT Sultanpur)
echo ================================================================
echo   DIVYAM - Phone / Wi-Fi Access Mode
echo ================================================================
echo.
echo Connect your phone to the SAME Wi-Fi network as this laptop,
echo then open ONE of the IPv4 addresses below with :8000 in Chrome:
echo.
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /i "IPv4"') do (
  for /f "tokens=*" %%b in ("%%a") do echo     http://%%b:8000
)
echo.
echo On your phone: tap Chrome menu (3 dots) ^> "Add to Home screen"
echo Keep this window open while using the app on your phone.
echo.
cd /d "%~dp0"
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
pause
