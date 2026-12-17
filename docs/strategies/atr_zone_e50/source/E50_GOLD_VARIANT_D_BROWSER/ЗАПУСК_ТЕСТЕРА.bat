@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Установка необходимых библиотек (при первом запуске нужен интернет)...
py -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo Запуск браузерного тестера E50 Gold Variant D...
py -m streamlit run app.py
if errorlevel 1 goto failed
goto end
:failed
echo.
echo Не удалось запустить тестер. Проверь Python, команду py и подключение к интернету.
pause
:end
