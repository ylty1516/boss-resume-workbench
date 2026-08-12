@echo off
chcp 65001 >nul
title BossResumeFilter - 静态工作台预览
cd /d "%~dp0"
echo.
echo  仅打开空白静态界面预览，不能登录、不能扫 BOSS。
echo.
"%~dp0BossResumeFilter.exe" --webui-preview
if errorlevel 1 pause
