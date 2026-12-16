@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv
    if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name PDFediting --collect-all pymupdf --collect-all pdf2docx --collect-all cv2 --hidden-import win32com.client --hidden-import openpyxl --hidden-import docx --hidden-import pptx --hidden-import matplotlib.mathtext --hidden-import matplotlib.backends.backend_pdf --hidden-import matplotlib.backends.backend_agg --collect-data matplotlib workspace_app.py
if errorlevel 1 goto fail
echo Build output: dist\PDFediting\PDFediting.exe
set QT_QPA_PLATFORM=offscreen
set MPLBACKEND=Agg
set PDFEDITING_LOG=%TEMP%\PDFediting-build.log
if exist "%PDFEDITING_LOG%" del "%PDFEDITING_LOG%"
start /wait "" "dist\PDFediting\PDFediting.exe" --self-test
if errorlevel 1 (
    if exist "%PDFEDITING_LOG%" type "%PDFEDITING_LOG%"
    goto fail
)
set QT_QPA_PLATFORM=
echo EXE smoke test completed.
pause
exit /b 0
:fail
echo Build failed. Check the error above.
pause
exit /b 1
