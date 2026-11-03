@echo off
 
@REM  REM Terminal 1: FastAPI backend
@REM  start "Backend" cmd /k "cd /d %~dp0aca-server && (if exist venv\Scripts\activate.bat call venv\Scripts\activate.bat) && uvicorn main:app --reload"
 
@REM  REM Terminal 2: Vite frontend
@REM  start "Frontend" cmd /k "cd /d %~dp0aca-website && npm run dev"
 
REM Terminal 3: AI Agent
start "AI Agent" cmd /k "cd /d %~dp0ai-agent && (if exist venv\Scripts\activate.bat call venv\Scripts\activate.bat) && python main.py"