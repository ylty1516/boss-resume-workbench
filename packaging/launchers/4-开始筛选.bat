@echo off
chcp 65001 >nul
title BossResumeFilter - 开始筛选
cd /d "%~dp0"
echo.
echo  ========================================
echo   开始筛选（只读默认，不强制打招呼）
echo  ========================================
echo.
echo  前置：已开专用浏览器并登录招聘号、已配置岗位。
echo.
echo  本轮会：
echo    - 规则硬筛并保存通过名单
echo    - 若配置了「自动二次选择」且 Key 有效 → 模型精排
echo    - 筛完后列出已打分名单，按序号选择要打招呼的人（回车跳过）
echo.
echo  强制开 AI：改用 7-开始筛选-强制AI二次选择.bat
echo  强制关 AI：命令行加 --no-ai-eval
echo.
"%~dp0BossResumeFilter.exe"
echo.
pause
