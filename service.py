"""Windows 服务管理脚本 - 开机自启 & 进程管理"""
import io
import json
import os
import subprocess
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.join(PROJECT_DIR, ".venv", "Scripts", "python.exe")
MAIN_SCRIPT = os.path.join(PROJECT_DIR, "main.py")
PID_FILE = os.path.join(PROJECT_DIR, "monitor.pid")
STARTUP_NAME = "EmailMonitorFeishu"


def _find_monitor_pids() -> list[str]:
    """通过 PowerShell Get-CimInstance 查找所有 email-monitor 进程（含 python.exe 和 pythonw.exe）"""
    try:
        ps_cmd = (
            "Get-CimInstance Win32_Process "
            "| Where-Object { ($_.Name -eq 'python.exe' -or $_.Name -eq 'pythonw.exe') } "
            "| Select-Object ProcessId, CommandLine | ConvertTo-Json"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True, text=True, timeout=15
        )
        if result.returncode != 0 or not result.stdout.strip():
            return _find_monitor_pids_fallback()

        data = json.loads(result.stdout)
        if isinstance(data, dict):
            data = [data]

        pids = []
        for p in data:
            pid = str(p.get("ProcessId", ""))
            cmdline = p.get("CommandLine", "") or ""
            if pid and "main.py" in cmdline and "email-monitor" in cmdline:
                pids.append(pid)
        return pids
    except Exception:
        return _find_monitor_pids_fallback()


def _find_monitor_pids_fallback() -> list[str]:
    """回退方案：通过 PID 文件"""
    pids = []
    if os.path.exists(PID_FILE):
        with open(PID_FILE) as f:
            pid = f.read().strip()
        if pid and _is_pid_alive(pid):
            pids.append(pid)
    return pids


def _is_pid_alive(pid: str) -> bool:
    try:
        result = subprocess.run(
            f'tasklist /FI "PID eq {pid}" /NH',
            shell=True, capture_output=True, text=True, timeout=5
        )
        return pid in result.stdout and "python" in result.stdout.lower()
    except Exception:
        return False


def _kill_all_monitors() -> int:
    """杀掉所有 email-monitor 进程"""
    pids = set(_find_monitor_pids())

    if os.path.exists(PID_FILE):
        with open(PID_FILE) as f:
            file_pid = f.read().strip()
        if file_pid:
            pids.add(file_pid)

    killed = 0
    for pid in pids:
        try:
            subprocess.run(
                f"taskkill /PID {pid} /F /T",
                shell=True, capture_output=True, text=True, timeout=5
            )
            killed += 1
        except Exception:
            pass

    if os.path.exists(PID_FILE):
        os.remove(PID_FILE)
    return killed


def install():
    """添加到 Windows 启动项（当前用户，无需管理员）"""
    startup_dir = os.path.join(
        os.environ["APPDATA"],
        "Microsoft", "Windows", "Start Menu", "Programs", "Startup"
    )
    vbs_path = os.path.join(startup_dir, f"{STARTUP_NAME}.vbs")

    vbs_content = f'''Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "{PROJECT_DIR}"
WshShell.Run "cmd /c """"{PYTHON}"""" """"{MAIN_SCRIPT}""""", 0, False
'''

    with open(vbs_path, "w", encoding="utf-8") as f:
        f.write(vbs_content)

    print("[OK] 开机自启已配置")
    print(f"  启动脚本: {vbs_path}")


def uninstall():
    """移除开机自启"""
    startup_dir = os.path.join(
        os.environ["APPDATA"],
        "Microsoft", "Windows", "Start Menu", "Programs", "Startup"
    )
    vbs_path = os.path.join(startup_dir, f"{STARTUP_NAME}.vbs")

    if os.path.exists(vbs_path):
        os.remove(vbs_path)
        print("[OK] 开机自启已移除")
    else:
        print("[INFO] 未配置开机自启")


def status():
    """查看运行状态"""
    startup_dir = os.path.join(
        os.environ["APPDATA"],
        "Microsoft", "Windows", "Start Menu", "Programs", "Startup"
    )
    vbs_path = os.path.join(startup_dir, f"{STARTUP_NAME}.vbs")
    print(f"开机自启: {'已配置' if os.path.exists(vbs_path) else '未配置'}")

    pids = _find_monitor_pids()
    if pids:
        print(f"监控进程: 运行中 (PID: {', '.join(pids)})")
        if len(pids) > 1:
            print(f"  [!] 检测到 {len(pids)} 个实例，建议执行 restart 清理")
    else:
        print("监控进程: 未运行")


def start():
    """启动监控（先清理所有旧实例）"""
    existing = _find_monitor_pids()
    if existing:
        print(f"[INFO] 发现 {len(existing)} 个旧实例，正在清理...")
        _kill_all_monitors()
        time.sleep(1)

    proc = subprocess.Popen(
        [PYTHON, MAIN_SCRIPT],
        cwd=PROJECT_DIR,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )

    with open(PID_FILE, "w") as f:
        f.write(str(proc.pid))

    print(f"[OK] 监控已启动 (PID: {proc.pid})")


def stop():
    """停止所有监控实例"""
    killed = _kill_all_monitors()
    if killed:
        print(f"[OK] 已停止 {killed} 个监控进程")
    else:
        print("[INFO] 没有找到运行中的监控进程")


def restart():
    """重启监控"""
    stop()
    time.sleep(1)
    start()


def usage():
    print("邮件监控服务管理")
    print("=" * 40)
    print("  python service.py install   - 设置开机自启")
    print("  python service.py uninstall - 取消开机自启")
    print("  python service.py start     - 启动监控")
    print("  python service.py stop      - 停止监控")
    print("  python service.py restart   - 重启监控")
    print("  python service.py status    - 查看状态")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        usage()
        sys.exit(0)

    action = sys.argv[1].lower()
    actions = {
        "install": install,
        "uninstall": uninstall,
        "start": start,
        "stop": stop,
        "restart": restart,
        "status": status,
    }

    if action in actions:
        actions[action]()
    else:
        print(f"未知命令: {action}")
        usage()
