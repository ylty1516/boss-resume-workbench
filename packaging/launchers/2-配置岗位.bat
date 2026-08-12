@echo off
chcp 65001 >nul
title BossResumeFilter - 配置岗位
cd /d "%~dp0"
echo.
echo  ========================================
echo   配置岗位：硬条件 + AI 二次选择提示词
echo  ========================================
echo.
echo  硬条件只保留：
echo    学历 / 最低经验 / 最大年龄 / 性别 / 工作地点 / 薪资上下限
echo.
echo  教师证、专业、稳定性等写进「AI 二次选择提示词」
echo  （可选预制：托教老师 / 专业上课老师 / 宽松沟通）
echo.
echo  流程：硬筛通过并保存后 → 模型通读完整信息做二轮选择
echo.
"%~dp0BossResumeFilter.exe" --configure-job
echo.
pause
