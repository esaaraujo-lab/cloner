@echo off
python autorclone.py create-sas
if %errorlevel% neq 0 exit /b %errorlevel%
python share_folders.py
if %errorlevel% neq 0 exit /b %errorlevel%
python autorclone.py run
