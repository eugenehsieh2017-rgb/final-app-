@echo off
echo Starting Backend (FastAPI + Uvicorn)...
cd backend
python -m uvicorn main:app --host 0.0.0.0 --reload
pause
