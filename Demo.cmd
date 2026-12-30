@echo off
setlocal
title AutoMaintainer - Demo local
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo No se encuentra el entorno .venv de AutoMaintainer.
  echo Abre arquitectura.html y entra en Demo y ayuda para ver la instalacion.
  pause
  exit /b 1
)
echo AutoMaintainer - 5 ejemplos locales. No se modificara el repositorio.
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\demo.py"
if errorlevel 1 (
  echo La demo no pudo terminar. Consulta Demo y ayuda en arquitectura.html.
  pause
  exit /b 1
)
echo.
echo 5 de 5 resultados esperados. Las solicitudes detenidas son parte de la prueba.
pause
exit /b 0
