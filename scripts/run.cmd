@echo off
setlocal
cd /d "%~dp0.."
set "APP_ENV=%USERPROFILE%\.conda\envs\TemtopDesktop"
if /I "%CONDA_DEFAULT_ENV%"=="TemtopDesktop" set "APP_ENV=%CONDA_PREFIX%"
if exist "%APP_ENV%\pythonw.exe" goto launch
for /f "delims=" %%D in ('conda info --base 2^>nul') do set "APP_ENV=%%D\envs\TemtopDesktop"
if exist "%APP_ENV%\pythonw.exe" goto launch
echo Cannot find the TemtopDesktop Conda environment.
echo Run conda env create -f environment.yml in Anaconda Prompt.
pause
exit /b 1
:launch
set "PATH=%APP_ENV%;%APP_ENV%\Library\bin;%APP_ENV%\Scripts;%PATH%"
set "QT_PLUGIN_PATH="
set "QT_QPA_PLATFORM_PLUGIN_PATH="
set "QT_API=pyqt5"
set "MODE="
if /I "%~1"=="--tray" set "MODE=--tray"
start "" "%APP_ENV%\pythonw.exe" -Es "%~dp0..\main.py" %MODE%
