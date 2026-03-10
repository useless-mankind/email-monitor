# Email Monitor & Feishu Notifier

企业邮件智能监控系统 —— 实时监控 IMAP 邮箱，按规则筛选邮件，自动翻译非中文内容，通过飞书推送通知。

## 功能特性

- **实时 IMAP 监控** — 每 30 秒轮询一次，自动检测新邮件
- **两阶段智能过滤** — 先排除无关邮件（群发、黑名单），再按关键字匹配
- **AI 翻译** — 自动检测非中文内容（英文、日文、韩文等），通过 DeepSeek 翻译为中文
- **飞书推送** — 将匹配邮件的原文和译文以富文本发送到飞书
- **Windows 后台运行** — 支持静默后台运行和开机自启
- **防重复机制** — UID 集合对比 + Message-ID 去重 + 文件锁单实例保护

## 快速开始

### 一键部署

```bash
git clone https://github.com/useless-mankind/email-monitor.git
cd email-monitor

# Windows — 双击 setup.bat 或在终端运行：
setup.bat

# Linux / macOS：
chmod +x setup.sh
./setup.sh
```

脚本自动完成环境创建、依赖安装和交互式配置引导。

### 手动部署

**Windows:**

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
copy config.example.yaml config.yaml
# 编辑 config.yaml 填入真实配置
python main.py
```

**Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
cp config.example.yaml config.yaml
# 编辑 config.yaml 填入真实配置
python main.py
```

## 项目控制

通过 `service.py` 管理监控进程：

| 命令 | 说明 |
|------|------|
| `python service.py start` | 启动监控（后台静默运行），自动清理残留进程 |
| `python service.py stop` | 停止所有监控进程 |
| `python service.py restart` | 重启监控 |
| `python service.py status` | 查看运行状态和开机自启配置 |
| `python service.py install` | 配置开机自启（Windows: 启动目录 / Linux: systemd 用户服务） |
| `python service.py uninstall` | 取消开机自启 |

### 交互模式命令

前台运行 `python main.py` 时，支持以下运行时命令：

```
add <关键字>   添加监控关键字
del <关键字>   删除监控关键字
list           查看当前关键字列表
save           保存配置并转入后台运行（关闭终端后监控继续）
quit           保存配置并退出
```

> 启动时若检测到已有实例运行，会自动终止旧实例并接管，无需手动停止。

## 配置文件说明

配置文件为项目根目录的 `config.yaml`，包含以下部分：

### email — IMAP 邮件服务器

```yaml
email:
  host: "imap.example.com"      # IMAP 服务器地址
  port: 993                      # IMAP 端口（SSL 通常为 993）
  username: "you@example.com"    # 邮箱账号（完整邮箱地址）
  password: "your-auth-code"     # 邮箱密码或客户端授权码（*）
  use_ssl: true                  # 是否使用 SSL 加密连接
  folder: "INBOX"                # 监控的邮箱文件夹
  check_interval: 30             # 轮询间隔（秒），建议 20-60
```

> **（*）关于密码**：部分企业邮箱（如 Coremail）需要在 Web 端「设置 → 客户端授权码」中生成专用密码，而非登录密码。

### filter — 邮件过滤规则

过滤采用**两阶段机制**：

**阶段 1 — 排除规则**（不满足则直接跳过）：

```yaml
filter:
  direct_only: true              # 仅处理直发给你的邮件
                                 #   true:  收件人/抄送中必须包含你的邮箱
                                 #   false: 不检查收件人（所有邮件都进入阶段2）

  sender_blacklist:              # 发件人黑名单（包含匹配，不区分大小写）
    - "smartcd_service"          #   如发件人地址包含此字符串则跳过
    - "noreply"

  subject_blacklist:             # 主题黑名单（包含匹配，不区分大小写）
    - "releasenote for"          #   如主题包含此字符串则跳过

  max_recipients: 10             # 收件人数量上限
                                 #   超过此数视为群发邮件，直接跳过
                                 #   设为 0 表示不限制
```

**阶段 2 — 关键字匹配**（通过阶段1后才检查）：

```yaml
  keywords:                      # 监控关键字列表
    - "Wei.Cheng"                #   匹配不区分大小写
    - "weicheng"                 #   留空 [] 表示所有通过阶段1的邮件都通知

  match_mode: "any"              # 匹配模式
                                 #   "any": 命中任一关键字即通知
                                 #   "all": 需全部关键字都命中

  search_fields:                 # 关键字搜索范围
    - subject                    #   subject: 搜索邮件主题
    - body                       #   body: 搜索邮件正文
                                 #   sender: 搜索发件人地址

  body_scan_lines: 10            # 正文扫描行数
                                 #   0: 扫描全文
                                 #   N: 只扫描前 N 行（适合匹配问候语中的人名）
```

### feishu — 飞书应用

```yaml
feishu:
  app_id: "cli_xxxxxxxx"        # 飞书开放平台应用的 App ID
  app_secret: "xxxxxxxxxxxxxx"   # 飞书开放平台应用的 App Secret
  receive_id: "you@example.com"  # 接收通知的标识
  receive_id_type: "email"       # 标识类型：email / open_id / user_id
```

> **飞书应用配置步骤**：
> 1. 登录 [飞书开放平台](https://open.feishu.cn/) → 创建企业自建应用
> 2. 在「应用能力」中启用**机器人**能力
> 3. 在「权限管理」中添加 `im:message:send_as_bot` 权限
> 4. 发布应用版本并通过审核
> 5. 将 App ID 和 App Secret 填入配置文件

### translation — DeepSeek AI 翻译

```yaml
translation:
  enabled: true                  # 是否启用翻译（true/false）
  api_key: "sk-xxxxxxxx"        # DeepSeek API Key（从 platform.deepseek.com 获取）
  api_base: "https://api.deepseek.com/v1"  # API 地址（一般无需修改）
  model: "deepseek-chat"         # 模型名称
  target_language: "zh-CN"       # 目标语言
```

> 翻译自动检测语言：中文内容不翻译，日文/韩文/英文等自动翻译。
> 留空 `api_key` 或设置 `enabled: false` 可禁用翻译功能。

### logging — 日志配置

日志自动按日期存放到 `logs/YYYY-MM-DD/` 目录，启动时自动清理过期和超限日志。

```yaml
logging:
  level: "INFO"                  # 日志级别：DEBUG / INFO / WARNING / ERROR
  file: "email_monitor.log"     # 日志文件名（存放在日期子目录中）
  max_size_mb: 10                # 单个日志文件最大 MB，超出后自动轮转
  backup_count: 3                # 每天目录内保留的轮转文件数
  max_days: 30                   # 保留最近 N 天的日志，过期自动删除
  max_total_mb: 200              # 日志总大小上限 MB，超出自动清理最旧的
```

日志目录结构：
```
logs/
├── 2026-03-08/
│   └── email_monitor.log
├── 2026-03-09/
│   ├── email_monitor.log
│   └── email_monitor.log.1     # 轮转备份
└── 2026-03-10/
    └── email_monitor.log       # 当天日志
```

## 项目结构

```
email-monitor/
├── config.yaml          # 配置文件（从 config.example.yaml 复制后编辑）
├── config.example.yaml  # 配置模板（占位符，无敏感信息）
├── setup.bat            # 一键部署脚本（Windows）
├── setup.sh             # 一键部署脚本（Linux）
├── main.py              # 主程序入口
├── email_monitor.py     # IMAP 邮件监控模块
├── email_parser.py      # 邮件解析和过滤模块
├── translator.py        # 语言检测和 AI 翻译模块
├── feishu_sender.py     # 飞书消息发送模块
├── service.py           # 跨平台进程管理和开机自启
├── requirements.txt     # Python 依赖
├── README.md            # 项目文档
├── logs/                # 日志目录（自动按日期归档）
│   └── YYYY-MM-DD/
│       └── email_monitor.log
├── tools/               # 调试和测试工具
├── monitor.pid          # 进程 PID 文件（自动生成）
└── monitor.lock         # 单实例锁文件（自动生成）
```

## 资源消耗

| 指标 | 数值 |
|------|------|
| 内存 | ~50 MB |
| CPU | 空闲时 ~0%，处理邮件时短暂 <1% |
| 网络 | 每 30s 一次 IMAP 轮询（~1KB），翻译和飞书推送按需 |
| 磁盘 | 日志默认保留 30 天，总上限 200MB，自动清理 |

## 平台支持

| 功能 | Windows | Linux |
|------|---------|-------|
| 邮件监控 / 翻译 / 飞书推送 | ✅ | ✅ |
| 文件锁单实例保护 | msvcrt | fcntl |
| 后台运行 | `service.py start` | `service.py start` |
| 开机自启 | 启动目录 VBS 脚本 | systemd 用户服务 |
| 一键部署 | `setup.bat` | `setup.sh` |

> **依赖**: Python 3.10+，网络需能访问 IMAP 邮件服务器和飞书 API。

## 常见问题

**Q: 邮箱登录失败 `ERR.LOGIN.REQCODE`？**
A: 企业邮箱（Coremail）需使用「客户端授权码」而非登录密码。在 Web 邮箱「设置 → 客户端授权码」中生成。

**Q: 飞书发送失败 `Bot ability is not activated`？**
A: 需在飞书开放平台的应用设置中启用「机器人」能力，并添加消息发送权限。

**Q: 如何修改监控关键字？**
A: 两种方式：
1. 直接编辑 `config.yaml` 中的 `filter.keywords` 后重启
2. 前台运行 `python main.py`，使用 `add`/`del` 命令动态管理

**Q: 启动时报「另一个实例已在运行」？**
A: 程序会自动终止旧实例并接管。若仍失败，手动运行 `python service.py stop` 清理。
