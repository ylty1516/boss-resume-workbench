@echo off
chcp 65001 >nul
title BossResumeFilter - 打开数据目录
cd /d "%~dp0"
echo.
echo  打开本机数据目录（candidates_all.json / Excel 等）
echo.
"%~dp0BossResumeFilter.exe" --open-data-dir
if errorlevel 1 pause
