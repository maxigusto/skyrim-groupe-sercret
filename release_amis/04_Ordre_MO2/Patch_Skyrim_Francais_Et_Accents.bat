@echo off
chcp 65001 >nul
title Patch Skyrim SE - Francais + Accents (e, a, c)
echo ====================================================================
echo   PATCH AUTOMATIQUE SKYRIM.INI : FRANCAIS + POLICE ACCENTS LATINS
echo ====================================================================
echo.
set /p MO2_INI="Glisse ici le fichier skyrim.ini de ton profil MO2 (ou appuie sur Entree pour passer) : "

powershell -NoProfile -Command ^
  "$targets = @(\"$env:USERPROFILE\Documents\My Games\Skyrim Special Edition\Skyrim.ini\"); " ^
  "$m = '%MO2_INI%'.Trim('\" '); if ($m -and (Test-Path $m)) { $targets += $m }; " ^
  "foreach ($f in $targets) { " ^
  "  if (Test-Path $f) { " ^
  "    $c = Get-Content $f -Raw; " ^
  "    $c = $c -replace '(?m)^sLanguage=.*','sLanguage=FRENCH'; " ^
  "    $c = $c -replace 'Skyrim - Voices_[a-z]{2}0\.bsa','Skyrim - Voices_fr0.bsa'; " ^
  "    $c = $c -replace '(?m)^sFontConfigFile=.*','sFontConfigFile=Interface\FontConfig.txt'; " ^
  "    Set-Content -Path $f -Value $c -NoNewline; " ^
  "    Write-Host ('[OK] Corrige : ' + $f) " ^
  "  } " ^
  "}"

echo.
echo Termine ! Les voix FR et les accents (e, a, c) sont actives.
pause
