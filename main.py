"""邮件监控 & 飞书推送 - 主程序入口"""

import io
import logging
import os
import platform
import shutil
import signal
import sys
import threading
import time
from datetime import datetime, timedelta
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

IS_WINDOWS = platform.system() == "Windows"
if IS_WINDOWS:
    import msvcrt
else:
    import fcntl

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except (AttributeError, OSError):
    pass

import yaml

from email_monitor import EmailMonitor
from email_parser import EmailFilter, parse_email
from feishu_sender import FeishuSender
from translator import DeepSeekTranslator

CONFIG_PATH = Path(__file__).parent / "config.yaml"


def safe_print(*args, **kwargs):
    """print() 的安全版本，pythonw.exe 下不报错"""
    try:
        print(*args, **kwargs)
    except Exception:
        pass


def setup_logging(config: dict) -> None:
    level = getattr(logging, config.get("level", "INFO").upper(), logging.INFO)
    project_dir = Path(__file__).parent
    logs_dir = project_dir / "logs"
    logs_dir.mkdir(exist_ok=True)

    today = datetime.now().strftime("%Y-%m-%d")
    today_dir = logs_dir / today
    today_dir.mkdir(exist_ok=True)

    log_file = str(today_dir / config.get("file", "email_monitor.log"))
    max_bytes = config.get("max_size_mb", 10) * 1024 * 1024
    backup_count = config.get("backup_count", 3)

    from logging.handlers import RotatingFileHandler
    handlers: list[logging.Handler] = [
        RotatingFileHandler(
            log_file, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
        )
    ]

    if sys.stdout and hasattr(sys.stdout, 'write'):
        try:
            handlers.append(logging.StreamHandler(sys.stdout))
        except Exception:
            pass

    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
    )

    cleanup_old_logs(logs_dir, config.get("max_days", 30), config.get("max_total_mb", 200))


def cleanup_old_logs(logs_dir: Path, max_days: int = 30, max_total_mb: int = 200):
    """清理过期和超限日志"""
    logger = logging.getLogger("log_cleanup")
    cutoff = datetime.now() - timedelta(days=max_days)

    for day_dir in sorted(logs_dir.iterdir()):
        if not day_dir.is_dir():
            continue
        try:
            dir_date = datetime.strptime(day_dir.name, "%Y-%m-%d")
            if dir_date < cutoff:
                shutil.rmtree(day_dir)
                logger.info("清理过期日志: %s", day_dir.name)
        except ValueError:
            continue

    total_size = sum(f.stat().st_size for f in logs_dir.rglob("*") if f.is_file())
    total_mb = total_size / 1024 / 1024
    if total_mb > max_total_mb:
        day_dirs = sorted(
            [d for d in logs_dir.iterdir() if d.is_dir()],
            key=lambda d: d.name
        )
        for day_dir in day_dirs:
            if total_mb <= max_total_mb * 0.8:
                break
            dir_size = sum(f.stat().st_size for f in day_dir.rglob("*") if f.is_file())
            shutil.rmtree(day_dir)
            total_mb -= dir_size / 1024 / 1024
            logger.info("日志超限，清理: %s (释放 %.1fMB)", day_dir.name, dir_size / 1024 / 1024)


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        print(f"[ERROR] 配置文件不存在: {CONFIG_PATH}")
        sys.exit(1)
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def save_config(config: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        yaml.dump(config, f, allow_unicode=True, default_flow_style=False)


def interactive_setup(config: dict) -> dict:
    """交互式配置向导"""
    print("\n" + "=" * 50)
    print("   邮件监控 & 飞书推送 - 配置向导")
    print("=" * 50)

    email_cfg = config.get("email", {})
    if not email_cfg.get("host") or email_cfg["host"] == "imap.example.com":
        print("\n[邮件服务器配置]")
        email_cfg["host"] = input("  IMAP 服务器地址: ").strip()
        port_input = input(f"  IMAP 端口 [默认 {email_cfg.get('port', 993)}]: ").strip()
        if port_input:
            email_cfg["port"] = int(port_input)
        email_cfg["username"] = input("  邮箱账号: ").strip()
        email_cfg["password"] = input("  邮箱密码/授权码: ").strip()
    config["email"] = email_cfg

    filter_cfg = config.get("filter", {})
    if not filter_cfg.get("keywords"):
        print("\n[关键字过滤配置]")
        kw_input = input("  输入监控关键字（多个用逗号分隔）: ").strip()
        filter_cfg["keywords"] = [kw.strip() for kw in kw_input.split(",") if kw.strip()]
    config["filter"] = filter_cfg

    feishu_cfg = config.get("feishu", {})
    if not feishu_cfg.get("app_id"):
        print("\n[飞书配置]")
        print("  (留空则使用队列模式，可后续通过 MCP 发送)")
        feishu_cfg["app_id"] = input("  飞书 App ID [可留空]: ").strip()
        if feishu_cfg["app_id"]:
            feishu_cfg["app_secret"] = input("  飞书 App Secret: ").strip()
            feishu_cfg["receive_id"] = input("  接收者标识: ").strip()
            id_type = input("  标识类型 [email/open_id, 默认 email]: ").strip()
            feishu_cfg["receive_id_type"] = id_type if id_type else "email"
    config["feishu"] = feishu_cfg

    trans_cfg = config.get("translation", {})
    if not trans_cfg.get("api_key"):
        print("\n[DeepSeek 翻译配置]")
        api_key = input("  DeepSeek API Key [留空跳过]: ").strip()
        if api_key:
            trans_cfg["api_key"] = api_key
            trans_cfg["enabled"] = True
        else:
            trans_cfg["enabled"] = False
    config["translation"] = trans_cfg

    save_input = input("\n保存配置到文件？[Y/n]: ").strip().lower()
    if save_input != "n":
        save_config(config)
        print(f"[OK] 配置已保存到 {CONFIG_PATH}")

    return config


def create_email_handler(email_filter: EmailFilter,
                         translator: DeepSeekTranslator,
                         feishu: FeishuSender):
    """创建邮件处理回调函数"""
    logger = logging.getLogger("handler")
    seen_message_ids: set[str] = set()
    seen_lock = threading.Lock()

    def handle_email(raw_bytes: bytes):
        parsed = parse_email(raw_bytes)
        logger.info("收到邮件: [%s] from %s (MsgID: %s)", parsed.subject, parsed.sender, parsed.message_id[:50])

        if parsed.message_id:
            with seen_lock:
                if parsed.message_id in seen_message_ids:
                    logger.warning("[DEDUP] 跳过重复邮件 MsgID: %s", parsed.message_id)
                    return
                seen_message_ids.add(parsed.message_id)
                if len(seen_message_ids) > 2000:
                    oldest = sorted(seen_message_ids)[:1000]
                    seen_message_ids.difference_update(oldest)

        matched, reason = email_filter.matches(parsed)
        if not matched:
            logger.info("[SKIP] %s | 原因: %s", parsed.subject[:50], reason)
            return

        logger.info("[MATCH] %s", parsed.subject)

        translated = None
        if translator.enabled:
            translated = translator.translate(parsed.body)

        raw_data = {
            "sender": f"{parsed.sender_name} <{parsed.sender}>",
            "to": parsed.to,
            "date": parsed.date.strftime("%Y-%m-%d %H:%M:%S") if parsed.date else "unknown",
            "attachments": parsed.attachments,
        }

        success = feishu.send_email_notification(
            email_summary=parsed.summary(),
            body=parsed.body,
            translated=translated,
            subject=parsed.subject,
            raw_data=raw_data,
        )

        if success:
            logger.info("[OK] 已处理: %s", parsed.subject)
        else:
            logger.error("[FAIL] 处理失败: %s", parsed.subject)

    return handle_email


def wait_forever(monitor: EmailMonitor, config: dict):
    """非交互模式：等待直到收到停止信号"""
    print("[INFO] 非交互模式，关键字通过 config.yaml 管理")
    try:
        while not monitor._stop_event.is_set():
            monitor._stop_event.wait(timeout=60)
    except KeyboardInterrupt:
        pass
    finally:
        monitor.stop()
        save_config(config)


def manage_keywords_interactive(email_filter: EmailFilter, config: dict,
                                monitor: EmailMonitor):
    """运行时关键字管理"""
    print("\n[运行时命令]")
    print("  add <关键字>    - 添加关键字")
    print("  del <关键字>    - 删除关键字")
    print("  list           - 查看当前关键字")
    print("  save           - 保存配置并转入后台运行")
    print("  quit           - 保存配置并停止\n")

    while True:
        try:
            cmd = input().strip()
        except (EOFError, KeyboardInterrupt):
            print("\n[INFO] 输入流关闭，切换到后台等待模式...")
            save_config(config)
            wait_forever(monitor, config)
            return

        if not cmd:
            continue

        if cmd.lower() == "quit":
            print("正在停止...")
            monitor.stop()
            save_config(config)
            print("[OK] 配置已保存，监控已停止。")
            return
        elif cmd.lower() == "save":
            save_config(config)
            print("[OK] 配置已保存，切换到后台运行模式...")
            print("[INFO] 关闭此终端窗口，监控将继续在后台运行。")
            wait_forever(monitor, config)
            return
        elif cmd.lower() == "list":
            print(f"当前关键字: {email_filter.keywords}")
        elif cmd.lower().startswith("add "):
            kw = cmd[4:].strip()
            if kw and kw.lower() not in email_filter.keywords:
                email_filter.keywords.append(kw.lower())
                config["filter"]["keywords"] = list(dict.fromkeys(email_filter.keywords))
                print(f"[OK] 已添加: {kw}")
            else:
                print("关键字为空或已存在")
        elif cmd.lower().startswith("del "):
            kw = cmd[4:].strip().lower()
            if kw in email_filter.keywords:
                email_filter.keywords.remove(kw)
                config["filter"]["keywords"] = email_filter.keywords
                print(f"[OK] 已删除: {kw}")
            else:
                print(f"不存在: {kw}")
        else:
            print("未知命令。可用: add / del / list / save / quit")


_lock_file = None

def _kill_existing_instances():
    """终止所有已在运行的 email-monitor 实例（跨平台）"""
    import subprocess
    my_pid = os.getpid()
    pids_to_kill = set()

    lock_path = Path(__file__).parent / "monitor.lock"
    try:
        with open(lock_path, "r") as f:
            lock_pid = f.read().strip()
        if lock_pid.isdigit() and int(lock_pid) != my_pid:
            pids_to_kill.add(lock_pid)
    except (OSError, ValueError):
        pass

    if IS_WINDOWS:
        import json
        ps_cmd = (
            "Get-CimInstance Win32_Process "
            "| Where-Object { ($_.Name -eq 'python.exe' -or $_.Name -eq 'pythonw.exe') "
            "-and $_.CommandLine -like '*main.py*' -and $_.CommandLine -like '*email-monitor*' } "
            "| Select-Object ProcessId | ConvertTo-Json"
        )
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode == 0 and result.stdout.strip():
                data = json.loads(result.stdout)
                if isinstance(data, dict):
                    data = [data]
                for p in data:
                    pid = p.get("ProcessId")
                    if pid and int(pid) != my_pid:
                        pids_to_kill.add(str(pid))
        except Exception:
            pass
    else:
        try:
            result = subprocess.run(
                ["pgrep", "-f", "python.*main\\.py"],
                capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.strip().splitlines():
                pid = line.strip()
                if pid.isdigit() and int(pid) != my_pid:
                    pids_to_kill.add(pid)
        except Exception:
            pass

    killed = 0
    for pid in pids_to_kill:
        try:
            if IS_WINDOWS:
                subprocess.run(f"taskkill /PID {pid} /F /T", shell=True,
                               capture_output=True, timeout=5)
            else:
                os.kill(int(pid), signal.SIGTERM)
            killed += 1
        except (ProcessLookupError, PermissionError, Exception):
            pass
    return killed


def _try_lock(fd):
    """尝试获取文件锁（非阻塞），成功返回 True"""
    if IS_WINDOWS:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return True


def acquire_single_instance_lock():
    """获取单实例锁，若已有实例则自动终止后重试"""
    global _lock_file
    lock_path = Path(__file__).parent / "monitor.lock"

    for attempt in range(2):
        try:
            if _lock_file:
                _lock_file.close()
            _lock_file = open(lock_path, "w")
            _try_lock(_lock_file.fileno())
            _lock_file.write(str(os.getpid()))
            _lock_file.flush()
            return True
        except (OSError, IOError):
            if attempt == 0:
                killed = _kill_existing_instances()
                print(f"[INFO] 已终止 {killed} 个旧实例，正在接管..." if killed else
                      "[INFO] 未找到旧进程，等待锁释放...")
                time.sleep(2)
    return False


def main():
    if not acquire_single_instance_lock():
        print("[ERROR] 无法获取锁，请手动检查残留进程。")
        sys.exit(1)

    config = load_config()
    setup_logging(config.get("logging", {}))
    logger = logging.getLogger("main")

    email_cfg = config.get("email", {})
    needs_setup = (
        not email_cfg.get("host") or email_cfg.get("host") == "imap.example.com"
    )

    if needs_setup:
        config = interactive_setup(config)

    monitor = EmailMonitor(config["email"])
    email_filter = EmailFilter(config, my_email=config["email"]["username"])
    translator = DeepSeekTranslator(config.get("translation", {}))
    feishu = FeishuSender(config.get("feishu", {}))

    print(f"\n[OK] 飞书连接: {'API 模式' if feishu.api_mode else '队列模式 (pending_emails.json)'}")
    if feishu.api_mode:
        feishu.test_connection()

    handler = create_email_handler(email_filter, translator, feishu)

    def signal_handler(sig, frame):
        logger.info("收到退出信号")
        monitor.stop()
        save_config(config)
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    filter_cfg = config.get("filter", {})
    print("\n" + "=" * 50)
    print(f"  邮箱:     {config['email']['username']}")
    print(f"  关键字:   {filter_cfg.get('keywords', []) or '(无，仅用过滤规则)'}")
    print(f"  仅直发:   {filter_cfg.get('direct_only', False)}")
    print(f"  发件人黑名单: {filter_cfg.get('sender_blacklist', [])}")
    print(f"  飞书:     {'API' if feishu.api_mode else '队列文件'}")
    print(f"  翻译:     {'启用' if translator.enabled else '未启用'}")
    print("=" * 50)
    print("  监控已启动! Ctrl+C 或输入 quit 停止\n")

    monitor_thread = threading.Thread(target=monitor.watch, args=(handler,), daemon=True)
    monitor_thread.start()

    manage_keywords_interactive(email_filter, config, monitor)


if __name__ == "__main__":
    main()
