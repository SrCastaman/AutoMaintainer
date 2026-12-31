@echo off
cd /d "%~dp0"
echo Open http://127.0.0.1:8765 and use the credentials shown below.
".venv\Scripts\automaintainer.exe" dashboard --ci-checkout ".sandbox\phase29"
pause
