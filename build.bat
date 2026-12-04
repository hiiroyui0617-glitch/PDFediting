@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv
    if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name PDFediting --collect-all pymupdf --collect-all pdf2docx --collect-all cv2 --hidden-import win32com.client --hidden-import openpyxl --hidden-import docx --hidden-import pptx --hidden-import matplotlib.mathtext ribbon_app.py
if errorlevel 1 goto fail
echo Build output: dist\PDFediting\PDFediting.exe
pause
exit /b 0
:fail
echo Build failed. Check the error above.
pause
exit /b 1
