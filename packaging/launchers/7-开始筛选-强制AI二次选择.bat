@echo off
chcp 65001 >nul
title BossResumeFilter - 筛选 + 强制AI二次选择
cd /d "%~dp0"
echo.
echo  ========================================
echo   开始筛选 + 强制模型二次选择
echo  ========================================
echo.
echo  等同：BossResumeFilter.exe --ai-eval
echo.
echo  会覆盖「自动二次选择」开关为开启本轮。
echo  若未配置模型或 API Key，程序会提示并跳过 AI。
echo.
echo  请先双击 3-配置AI模型.bat 配好模型与提示词。
echo.
"%~dp0BossResumeFilter.exe" --ai-eval
echo.
pause
