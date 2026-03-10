@echo off
chcp 65001 >nul 2>&1
setlocal enabledelayedexpansion
title Email Monitor - 一键部署

echo ====================================================
echo   Email Monitor 一键部署脚本
echo ====================================================
echo.

:: ─── 检查 Python ───
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] 未检测到 Python，请先安装 Python 3.10+
    echo   下载地址: https://www.python.org/downloads/
    pause
    exit /b 1
)
for /f "tokens=2 delims= " %%v in ('python --version 2^>^&1') do set PY_VER=%%v
echo [OK] Python %PY_VER%

:: ─── 创建虚拟环境 ───
if not exist ".venv" (
    echo.
    echo [1/3] 创建虚拟环境...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] 虚拟环境创建失败
        pause
        exit /b 1
    )
    echo [OK] 虚拟环境已创建
) else (
    echo [OK] 虚拟环境已存在
)

:: ─── 安装依赖 ───
echo.
echo [2/3] 安装依赖包...
.venv\Scripts\pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple -q
if errorlevel 1 (
    echo [ERROR] 依赖安装失败，请检查网络
    pause
    exit /b 1
)
echo [OK] 依赖安装完成

:: ─── 配置文件 ───
echo.
echo [3/3] 配置文件设置
if exist "config.yaml" (
    echo [OK] config.yaml 已存在，跳过配置
    goto :launch
)

echo.
echo  请输入以下配置信息（按回车确认）：
echo  ─────────────────────────────────
echo.

:: IMAP
set /p EMAIL_HOST="  IMAP 服务器地址 (如 mail.example.com): "
set /p EMAIL_PORT="  IMAP 端口 [993]: "
if "!EMAIL_PORT!"=="" set EMAIL_PORT=993
set /p EMAIL_USER="  邮箱账号 (完整邮箱): "
set /p EMAIL_PASS="  邮箱密码/授权码: "

echo.

:: 飞书
set /p FEISHU_ID="  飞书 App ID: "
set /p FEISHU_SECRET="  飞书 App Secret: "
set /p FEISHU_RECV="  飞书接收人标识 (邮箱或 open_id): "
set /p FEISHU_RECV_TYPE="  标识类型 [email]: "
if "!FEISHU_RECV_TYPE!"=="" set FEISHU_RECV_TYPE=email

echo.

:: 翻译
set /p TRANS_ENABLED="  启用 DeepSeek 翻译? (true/false) [true]: "
if "!TRANS_ENABLED!"=="" set TRANS_ENABLED=true
set TRANS_KEY=
if "!TRANS_ENABLED!"=="true" (
    set /p TRANS_KEY="  DeepSeek API Key: "
)

echo.

:: 关键字
set /p KEYWORDS_RAW="  监控关键字 (多个用逗号分隔): "

:: ─── 生成 config.yaml ───
(
echo email:
echo   host: "!EMAIL_HOST!"
echo   port: !EMAIL_PORT!
echo   username: "!EMAIL_USER!"
echo   password: "!EMAIL_PASS!"
echo   use_ssl: true
echo   folder: "INBOX"
echo   check_interval: 30
echo.
echo filter:
echo   direct_only: true
echo   sender_blacklist: []
echo   subject_blacklist: []
echo   max_recipients: 10
echo   keywords:
) > config.yaml

:: 逐个写入关键字
for %%k in (!KEYWORDS_RAW!) do (
    set "kw=%%k"
    set "kw=!kw: =!"
    if not "!kw!"=="" (
        echo   - "!kw!" >> config.yaml
    )
)

(
echo   match_mode: "any"
echo   search_fields:
echo   - subject
echo   - body
echo   body_scan_lines: 10
echo.
echo feishu:
echo   app_id: "!FEISHU_ID!"
echo   app_secret: "!FEISHU_SECRET!"
echo   receive_id: "!FEISHU_RECV!"
echo   receive_id_type: "!FEISHU_RECV_TYPE!"
echo.
echo translation:
echo   enabled: !TRANS_ENABLED!
echo   api_key: "!TRANS_KEY!"
echo   api_base: "https://api.deepseek.com/v1"
echo   model: "deepseek-chat"
echo   target_language: "zh-CN"
echo.
echo logging:
echo   level: "INFO"
echo   file: "email_monitor.log"
echo   max_size_mb: 10
echo   backup_count: 3
echo   max_days: 30
echo   max_total_mb: 200
) >> config.yaml

echo [OK] config.yaml 已生成

:launch
echo.
echo ====================================================
echo   部署完成！
echo ====================================================
echo.
echo   启动方式：
echo     交互模式:  .venv\Scripts\python main.py
echo     后台模式:  .venv\Scripts\python service.py start
echo     开机自启:  .venv\Scripts\python service.py install
echo.

set /p START_NOW="  现在启动交互模式? (Y/N) [Y]: "
if "!START_NOW!"=="" set START_NOW=Y
if /i "!START_NOW!"=="Y" (
    echo.
    .venv\Scripts\python main.py
)

endlocal
