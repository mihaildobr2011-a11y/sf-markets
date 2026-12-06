@echo off
chcp 65001 >nul
rem Загрузчик sf-markets для Windows: скачивает проект с GitHub, устанавливает и создаёт ярлык на рабочем столе.
rem Повторный запуск обновляет программу до последней версии (ваши данные и отчёты сохраняются).
setlocal
set "REPO=mihaildobr2011-a11y/sf-markets"
set "DEST=%USERPROFILE%\sf-markets"
set "TMPD=%TEMP%\sf-markets-download"
echo ============================================
echo   Прогноз цен: крипта и Мосбиржа (statsforecast)
echo   Папка установки: %DEST%
echo ============================================
echo [1/4] Скачиваю последнюю версию с GitHub...
if exist "%TMPD%" rmdir /s /q "%TMPD%"
mkdir "%TMPD%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing 'https://github.com/%REPO%/archive/refs/heads/main.zip' -OutFile '%TMPD%\sf.zip'; Expand-Archive -Force '%TMPD%\sf.zip' '%TMPD%'" || goto :fail
echo [2/4] Распаковываю в %DEST%
if not exist "%DEST%" mkdir "%DEST%"
xcopy /E /Y /Q /I "%TMPD%\sf-markets-main\*" "%DEST%\" >nul || goto :fail
rmdir /s /q "%TMPD%"
echo [3/4] Устанавливаю (первый раз 2-5 минут)...
cd /d "%DEST%"
set SF_NOPAUSE=1
call install.bat || goto :fail
echo [4/4] Создаю ярлык «Прогноз цен» на рабочем столе
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Прогноз цен.lnk')); $s.TargetPath='%DEST%\start.bat'; $s.WorkingDirectory='%DEST%'; $s.Save()"
echo.
echo Готово! Запускайте ярлык «Прогноз цен» на рабочем столе.
echo Сейчас откроется программа...
echo.
call "%DEST%\start.bat"
exit /b 0
:fail
echo.
echo Что-то пошло не так. Проверьте интернет и запустите загрузчик ещё раз.
echo Если не помогло — пришлите текст выше разработчику.
pause
exit /b 1
