@echo off
REM Φτιάχνει το YouTubeMixTracks.exe σε αυτόν τον φάκελο.
REM Τρέξ' το ξανά όποτε σταματήσει να κατεβάζει από το YouTube (ενημερώνει το yt-dlp).
chcp 65001 >nul
cd /d "%~dp0"

echo Ενημέρωση yt-dlp και PyInstaller...
python -m pip install -q -U yt-dlp pyinstaller playwright || goto :error

echo Δημιουργία exe (θέλει 1-2 λεπτά)...
python -m PyInstaller --noconfirm --onefile --windowed ^
  --name YouTubeMixTracks ^
  --paths "%~dp0." ^
  --collect-submodules yt_dlp ^
  --collect-all playwright ^
  --distpath "%~dp0." ^
  --workpath "%TEMP%\YouTubeMixTracks_build" ^
  --specpath "%TEMP%\YouTubeMixTracks_build" ^
  "%~dp0tracks_gui.pyw" || goto :error

echo.
echo Έτοιμο: %~dp0YouTubeMixTracks.exe
pause
exit /b 0

:error
echo.
echo Κάτι πήγε στραβά.
pause
exit /b 1
