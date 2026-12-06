@echo off
chcp 65001 >nul
rem Установщик для Windows: двойной щелчок по install.bat
cd /d "%~dp0"
set PY=
where py >nul 2>nul && (py -3.12 -V >nul 2>nul && set "PY=py -3.12")
if not defined PY where py >nul 2>nul && (py -3.11 -V >nul 2>nul && set "PY=py -3.11")
if not defined PY where py >nul 2>nul && (py -3.13 -V >nul 2>nul && set "PY=py -3.13")
if not defined PY where py >nul 2>nul && (py -3.10 -V >nul 2>nul && set "PY=py -3.10")
if not defined PY where python >nul 2>nul && (python -c "import sys; assert sys.version_info>=(3,10)" >nul 2>nul && set "PY=python")
if not defined PY (
  echo Python 3.10+ не найден. Пробую установить Python 3.12 через winget...
  winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
  if errorlevel 1 (
    echo Не получилось. Скачайте Python 3.12 с https://www.python.org/downloads/
    echo При установке поставьте галочку "Add python.exe to PATH", затем снова запустите install.bat
    pause
    exit /b 1
  )
  set "PY=py -3.12"
)
echo [1/3] Создаю окружение .venv
%PY% -m venv .venv || goto :fail
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip -q
echo [2/3] Ставлю statsforecast и остальное (1-3 минуты)
pip install -r requirements.txt -q || goto :fail
echo [3/3] Проверка
python -c "import statsforecast; print('Готово: statsforecast', statsforecast.__version__)" || goto :fail
echo.
echo Всё установлено. Запускайте start.bat
if not defined SF_NOPAUSE pause
exit /b 0
:fail
echo.
echo Ошибка установки. Пришлите текст выше разработчику.
pause
exit /b 1
