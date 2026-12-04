@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
title Rawnaq Bridge - listening + translation
cd /d "%~dp0"

if not exist "RawnaqBridge.exe" (
  echo [ERROR] RawnaqBridge.exe is not in this folder. Keep both files in one folder.
  echo [خطأ] RawnaqBridge.exe غير موجود بجانب هذا الملف. ضع الملفين في مجلد واحد.
  pause
  exit /b 1
)

if not exist "openrouter-key.txt" (
  type nul > "openrouter-key.txt"
  echo A new file "openrouter-key.txt" was created next to this launcher.
  echo Paste your OpenRouter key into it ^(it starts with sk-or-^), save, close Notepad,
  echo then run this file again.
  echo [عربي] أُنشئ ملف openrouter-key.txt بجانب هذا الملف. الصق مفتاح OpenRouter فيه ^(يبدأ بـ sk-or-^)،
  echo [عربي] احفظ، أغلق المفكرة، ثم شغّل هذا الملف مرة أخرى.
  start "" notepad "openrouter-key.txt"
  pause
  exit /b 1
)

set "ORK="
for /f "usebackq delims=" %%a in ("openrouter-key.txt") do if not defined ORK set "ORK=%%a"
set "ORK=%ORK: =%"
if not defined ORK (
  echo "openrouter-key.txt" is empty.
  echo Paste your OpenRouter key into it ^(it starts with sk-or-^), save, close Notepad,
  echo then run this file again.
  start "" notepad "openrouter-key.txt"
  pause
  exit /b 1
)

echo ============================================
echo   Rawnaq Bridge - listening + translation
echo   روّنق بريدج - الاستماع والترجمة
echo ============================================
echo.
echo Keep this window open. The address and the key are printed below.
echo Put them in the app: Settings - AI Service - Other (OpenAI-compatible).
echo.
echo Your OpenRouter key is read from openrouter-key.txt and is never printed here.
echo.

RawnaqBridge.exe --upstream https://openrouter.ai/api/v1 --upstream-model nvidia/nemotron-3.5-lightning:free --upstream-key "%ORK%"
echo.
echo The bridge stopped. Press any key to close this window.
pause >nul
