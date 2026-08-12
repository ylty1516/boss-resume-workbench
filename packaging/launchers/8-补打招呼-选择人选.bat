@echo off
chcp 65001 >nul
title BossResumeFilter - 补打招呼（选择人选）
cd /d "%~dp0"
echo.
echo  ========================================
echo   补打招呼：从已打分名单里选择
echo  ========================================
echo.
echo  读取本地已保存的候选人（不重新扫描）。
echo  会列出可招呼名单，按序号/姓名选择后再发送。
echo.
echo  输入示例：
echo    a / y     = 列表全部
echo    d         = 只选默认档（推荐+强烈推荐）
echo    1,3,5-8   = 按序号
echo    回车 / n  = 取消
echo.
"%~dp0BossResumeFilter.exe" --re-greet
echo.
pause
