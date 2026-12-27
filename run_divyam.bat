@echo off
title DIVYAM - MCQ Generator App (KNIT Sultanpur Mini Project)
echo ================================================================
echo   DIVYAM - An MCQ Generator App for PDF and YouTube Videos
echo   Submitted by: Divyansh (25625) | Guide: Prof. Sandhya Soni
echo ================================================================
echo.
echo Starting FastAPI server at http://127.0.0.1:8000 ...
echo Keep this window open while presenting your project.
echo Press Ctrl+C to stop the server.
echo.
cd /d "%~dp0"
start "" "http://127.0.0.1:8000"
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
pause
