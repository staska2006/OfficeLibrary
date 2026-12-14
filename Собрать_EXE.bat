@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ===============================================================
echo   Сборка автономного файла OfficeLibrary.exe (для отправки)
echo ===============================================================
echo.
echo Этот файл можно будет отправлять преподавателю и друзьям —
echo он запустится на любом Windows БЕЗ установленного Python!
echo.

set PYTHON_CMD=
where python >nul 2>&1 && set PYTHON_CMD=python
if "%PYTHON_CMD%"=="" (
    where py >nul 2>&1 && set PYTHON_CMD=py -3
)

if "%PYTHON_CMD%"=="" (
    echo [!] Сначала установите Python с сайта https://www.python.org/downloads/
    echo     Обязательно поставьте галочку "Add python.exe to PATH"!
    echo.
    pause
    exit /b 1
)

echo [1/3] Проверка и установка сборщика PyInstaller (нужен интернет)...
%PYTHON_CMD% -m pip install --upgrade pyinstaller
if %errorlevel% neq 0 (
    echo [!] Ошибка установки PyInstaller. Проверьте подключение к интернету.
    pause
    exit /b 1
)

echo.
echo [2/3] Сборка OfficeLibrary.exe (подождите 20-40 секунд)...
%PYTHON_CMD% -m PyInstaller --noconfirm --onefile --windowed --name "OfficeLibrary" --distpath "Готовое_приложение_EXE" OfficeLibrary.pyw
if %errorlevel% neq 0 (
    echo [!] Произошла ошибка при сборке .exe.
    pause
    exit /b 1
)

echo.
echo [3/3] Очистка временных файлов сборки...
if exist build rmdir /s /q build
if exist OfficeLibrary.spec del /q OfficeLibrary.spec

echo.
echo ===============================================================
echo   ГОТОВО! Ваш файл лежит в папке: Готовое_приложение_EXE
echo   Файл называется: OfficeLibrary.exe
echo   Его можно смело отправлять людям или записывать на флешку!
echo ===============================================================
explorer "Готовое_приложение_EXE"
pause
