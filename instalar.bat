@echo off
title CARTERA//TERMINAL - instalacion
color 0A
cd /d "%~dp0"
echo.
echo  Instalando CARTERA//TERMINAL...
echo.
python -m pip install --upgrade pip
python -m pip install -e .
if errorlevel 1 (
  echo.
  echo  ERROR: no se pudo instalar. Revisa el mensaje de arriba.
  pause
  exit /b 1
)
echo.
echo  Listo. Abre una terminal nueva y escribe:  cartera
echo  (si no lo reconoce, usa:  python -m cartera)
echo.
pause
