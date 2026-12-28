@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>&1
if errorlevel 1 goto python_missing
py -3 -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1
if errorlevel 1 goto python_missing

if not exist ".venv\Scripts\python.exe" (
    echo Preparando Python por primera vez...
    py -3 -m venv .venv
    if errorlevel 1 goto failed
)

echo Instalando dependencias necesarias...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed

echo Abriendo Orange Jira Subscription Manager...
echo Para cerrar la aplicacion, cierra esta ventana.
".venv\Scripts\python.exe" -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
goto end

:python_missing
echo Necesitas Python 3.12 o una version mas reciente.
echo Instalalo desde https://www.python.org/downloads/windows/
echo Durante la instalacion, marca "Add python.exe to PATH".
goto failed

:failed
echo.
echo No se pudo iniciar la aplicacion. Revisa el mensaje anterior.
pause

:end
