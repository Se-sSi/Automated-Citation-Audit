@echo off
 
REM Terminal 1: FastAPI backend
start "Backend" cmd /k "cd /d %~dp0aca-server && call venv\Scripts\activate && uvicorn main:app --reload"
 
REM Terminal 2: Vite frontend
start "Frontend" cmd /k "cd /d %~dp0aca-website && npm run dev"
 