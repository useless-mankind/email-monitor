#!/usr/bin/env bash
set -e

echo "===================================================="
echo "  Email Monitor 一键部署脚本 (Linux)"
echo "===================================================="
echo

# ─── 检查 Python ───
if ! command -v python3 &>/dev/null; then
    echo "[ERROR] 未检测到 python3，请先安装:"
    echo "  Ubuntu/Debian: sudo apt install python3 python3-venv python3-pip"
    echo "  CentOS/RHEL:   sudo yum install python3"
    exit 1
fi
PY_VER=$(python3 --version 2>&1)
echo "[OK] $PY_VER"

# ─── 创建虚拟环境 ───
if [ ! -d ".venv" ]; then
    echo
    echo "[1/3] 创建虚拟环境..."
    python3 -m venv .venv
    echo "[OK] 虚拟环境已创建"
else
    echo "[OK] 虚拟环境已存在"
fi

# ─── 安装依赖 ───
echo
echo "[2/3] 安装依赖包..."
.venv/bin/pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple -q
echo "[OK] 依赖安装完成"

# ─── 配置文件 ───
echo
echo "[3/3] 配置文件设置"
if [ -f "config.yaml" ]; then
    echo "[OK] config.yaml 已存在，跳过配置"
else
    echo
    echo "  请输入以下配置信息（按回车确认）："
    echo "  ─────────────────────────────────"
    echo

    read -rp "  IMAP 服务器地址 (如 mail.example.com): " EMAIL_HOST
    read -rp "  IMAP 端口 [993]: " EMAIL_PORT
    EMAIL_PORT=${EMAIL_PORT:-993}
    read -rp "  邮箱账号 (完整邮箱): " EMAIL_USER
    read -rsp "  邮箱密码/授权码: " EMAIL_PASS
    echo

    echo
    read -rp "  飞书 App ID: " FEISHU_ID
    read -rp "  飞书 App Secret: " FEISHU_SECRET
    read -rp "  飞书接收人标识 (邮箱或 open_id): " FEISHU_RECV
    read -rp "  标识类型 [email]: " FEISHU_RECV_TYPE
    FEISHU_RECV_TYPE=${FEISHU_RECV_TYPE:-email}

    echo
    read -rp "  启用 DeepSeek 翻译? (true/false) [true]: " TRANS_ENABLED
    TRANS_ENABLED=${TRANS_ENABLED:-true}
    TRANS_KEY=""
    if [ "$TRANS_ENABLED" = "true" ]; then
        read -rp "  DeepSeek API Key: " TRANS_KEY
    fi

    echo
    read -rp "  监控关键字 (多个用逗号分隔): " KEYWORDS_RAW

    # 生成 config.yaml
    cat > config.yaml <<YAML
email:
  host: "${EMAIL_HOST}"
  port: ${EMAIL_PORT}
  username: "${EMAIL_USER}"
  password: "${EMAIL_PASS}"
  use_ssl: true
  folder: "INBOX"
  check_interval: 30

filter:
  direct_only: true
  sender_blacklist: []
  subject_blacklist: []
  max_recipients: 10
  keywords:
YAML

    IFS=',' read -ra KW_ARRAY <<< "$KEYWORDS_RAW"
    for kw in "${KW_ARRAY[@]}"; do
        kw=$(echo "$kw" | xargs)
        [ -n "$kw" ] && echo "  - \"$kw\"" >> config.yaml
    done

    cat >> config.yaml <<YAML
  match_mode: "any"
  search_fields:
  - subject
  - body
  body_scan_lines: 10

feishu:
  app_id: "${FEISHU_ID}"
  app_secret: "${FEISHU_SECRET}"
  receive_id: "${FEISHU_RECV}"
  receive_id_type: "${FEISHU_RECV_TYPE}"

translation:
  enabled: ${TRANS_ENABLED}
  api_key: "${TRANS_KEY}"
  api_base: "https://api.deepseek.com/v1"
  model: "deepseek-chat"
  target_language: "zh-CN"

logging:
  level: "INFO"
  file: "email_monitor.log"
  max_size_mb: 10
  backup_count: 3
  max_days: 30
  max_total_mb: 200
YAML

    echo "[OK] config.yaml 已生成"
fi

echo
echo "===================================================="
echo "  部署完成！"
echo "===================================================="
echo
echo "  启动方式："
echo "    交互模式:  .venv/bin/python main.py"
echo "    后台模式:  .venv/bin/python service.py start"
echo "    开机自启:  .venv/bin/python service.py install"
echo

read -rp "  现在启动交互模式? (Y/N) [Y]: " START_NOW
START_NOW=${START_NOW:-Y}
if [[ "${START_NOW^^}" == "Y" ]]; then
    echo
    .venv/bin/python main.py
fi
