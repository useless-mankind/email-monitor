"""测试进程查找方法"""
import subprocess, json

cmd = """Get-CimInstance Win32_Process -Filter "name='python.exe'" | Select-Object ProcessId, CommandLine | ConvertTo-Json"""
result = subprocess.run(
    ["powershell", "-Command", cmd],
    capture_output=True, text=True, timeout=10
)
if result.returncode == 0 and result.stdout.strip():
    data = json.loads(result.stdout)
    if isinstance(data, dict):
        data = [data]
    for p in data:
        pid = p.get("ProcessId")
        cmdline = p.get("CommandLine", "")
        if "main.py" in cmdline and "email-monitor" in cmdline:
            print(f"FOUND: PID={pid} CMD={cmdline}")
else:
    print("PowerShell method failed, trying tasklist...")
    result2 = subprocess.run(
        "tasklist /FI \"IMAGENAME eq python.exe\" /V /FO CSV",
        shell=True, capture_output=True, text=True, timeout=10
    )
    print(result2.stdout[:2000])
