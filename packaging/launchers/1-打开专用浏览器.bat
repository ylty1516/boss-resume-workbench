@echo off
chcp 65001 >nul
title BossResumeFilter - 打开专用浏览器
cd /d "%~dp0"
echo.
echo  启动项目专用浏览器（与日常浏览器隔离）
echo  请用招聘账号登录 BOSS，打开「推荐牛人」后再去跑筛选。
echo.
"%~dp0BossResumeFilter.exe" --browser-only
if errorlevel 1 pause
