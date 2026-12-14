@echo off
chcp 65001 >nul
cd /d "%~dp0"

where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw OfficeLibrary.pyw
    exit /b 0
)

where pyw >nul 2>&1
if %errorlevel%==0 (
    start "" pyw -3 OfficeLibrary.pyw
    exit /b 0
)

where python >nul 2>&1
if %errorlevel%==0 (
    python OfficeLibrary.pyw
    exit /b 0
)

echo ===========================================================
echo   [!] На компьютере не найден Python.
echo   Скачайте его бесплатно: https://www.python.org/downloads/
echo   При установке поставьте галочку "Add python.exe to PATH"!
echo ===========================================================
pause
