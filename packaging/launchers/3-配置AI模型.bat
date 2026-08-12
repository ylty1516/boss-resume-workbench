@echo off
chcp 65001 >nul
title BossResumeFilter - 配置AI模型
cd /d "%~dp0"
echo.
echo  ========================================
echo   配置 AI 模型（配完自动测连通）
echo  ========================================
echo.
echo  填写：提供商 / Base URL / 模型 / 超时 / API Key
echo  API Key 只进 Windows 凭据管理器，不写配置文件。
echo.
echo  业务提示词请去 2-配置岗位.bat 写。
echo  这里保存后会自动发一条测试消息验证连通。
echo.
"%~dp0BossResumeFilter.exe" --configure-ai
echo.
pause
