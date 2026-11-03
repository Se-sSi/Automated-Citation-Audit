@echo off
 
REM Terminal 1: FastAPI backend
start "Backend" cmd /k "cd /d %~dp0aca-server && (if exist venv\Scripts\activate.bat call venv\Scripts\activate.bat) && uvicorn main:app --reload"
 
REM Terminal 2: Vite frontend
start "Frontend" cmd /k "cd /d %~dp0aca-website && npm run dev"
 
@REM  REM Terminal 3: AI Agent
@REM  start "AI Agent" cmd /k "cd /d %~dp0ai-agent && (if exist venv\Scripts\activate.bat call venv\Scripts\activate.bat) && python main.py"